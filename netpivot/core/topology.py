"""拓扑构建：合并双向 LLDP 链路、设备角色推断、Mermaid / GraphML / LLM 导出。"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

import httpx

from .. import config, db
from . import vendor as V
from .normalizer import (align_interface_name, build_interface_index, display_port,
                          normalize_device_name, normalize_interface)

ROLE_COLORS: dict[str, str] = {
    "core": "#ff6b6b",
    "router": "#ffd43b",
    "firewall": "#ff8787",
    "aggregation": "#4dabf7",
    "server": "#69db7c",
    "access": "#adb5bd",
    "unknown": "#dee2e6",
}
ROLE_SHAPES: dict[str, str] = {
    "core": "roundrectangle",
    "router": "hexagon",
    "firewall": "diamond",
    "aggregation": "roundrectangle",
    "access": "rectangle",
    "server": "database",
    "unknown": "rectangle",
}


def infer_role(name: str, vendor: str = "", model: str = "") -> str:
    """根据主机名与型号推断设备角色。"""
    n = (name or "").lower()
    m = (model or "").strip()
    for pat, role in V.ROLE_NAME_PATTERNS:
        if re.search(pat, n, re.I):
            if role == "access" and ("core" in n or "agg" in n):
                continue
            return role
    if m:
        for pat, role in V.ROLE_MODEL_RULES:
            if re.search(pat, m, re.I):
                return role
    return "unknown"


def _role_for(ip: str, hostname: str, vendor: str, model: str, configured: dict[str, str]) -> str:
    configured_role = configured.get(ip, "")
    if configured_role and configured_role != "unknown":
        # 用户显式标注优先；若配置为默认 access 但名称明显是核心/汇聚，则采用推断
        if configured_role == "access":
            inferred = infer_role(hostname, vendor, model)
            if inferred in ("core", "aggregation", "router", "firewall"):
                return inferred
        return configured_role
    return infer_role(hostname, vendor, model)


def load_configured_roles(network: str) -> dict[str, str]:
    rows = db.query(
        """SELECT d.ip, d.device_type FROM devices d
           JOIN network_devices nd ON d.id = nd.device_id
           JOIN networks n ON n.id = nd.network_id
           WHERE n.name = ? AND COALESCE(d.parent_ip, '') = ''""",
        (network,),
    )
    return {r["ip"]: (r["device_type"] or "") for r in rows}


def get_network_root_ip(network: str) -> str:
    """网络配置的根设备 IP；未配置返回空字符串。"""
    if not network:
        return ""
    try:
        row = db.query_one("SELECT root_ip FROM networks WHERE name = ?", (network,))
    except Exception:  # noqa: BLE001
        return ""
    return str((row or {}).get("root_ip") or "").strip()


def _attached_ip_map() -> dict[str, str]:
    """附属 IP -> 主 IP 映射。"""
    try:
        rows = db.query(
            """SELECT d.ip, d.parent_ip FROM devices d
               WHERE COALESCE(d.parent_ip, '') <> ''
                 AND EXISTS (SELECT 1 FROM devices p WHERE p.ip = d.parent_ip)"""
        )
    except Exception:  # noqa: BLE001
        return {}
    out: dict[str, str] = {}
    for r in rows:
        child = (r.get("ip") or "").strip()
        parent = (r.get("parent_ip") or "").strip()
        if child and parent and child != parent:
            out[child] = parent
    return out


def _ip_sort_key(ip: str) -> tuple[int, Any]:
    import ipaddress

    try:
        addr = ipaddress.ip_address(ip)
        return (addr.version, int(addr))
    except ValueError:
        return (9, ip)


def build_graph(network: str) -> dict[str, Any]:
    """从已解析数据构建拓扑图模型。"""
    attached_to = _attached_ip_map()

    def canonical_ip(ip: str) -> str:
        ip = (ip or "").strip()
        return attached_to.get(ip, ip)

    assets = db.query("SELECT * FROM device_assets WHERE network_name = ?", (network,))
    # 附属 IP 不单独成节点，其数据归并到主 IP
    assets = [a for a in assets if canonical_ip(a.get("device_ip") or "") == (a.get("device_ip") or "").strip()]
    lldp_rows = db.query("SELECT * FROM lldp_neighbors WHERE network_name = ?", (network,))
    configured = load_configured_roles(network)

    # 设备自身接口清单索引：用于把 LLDP 上报的端口写法（缩写/裸槽位号）对齐到设备真实接口名
    iface_names: dict[str, list[str]] = defaultdict(list)
    for r in db.query("SELECT device_ip, name FROM interface_table WHERE network_name = ?", (network,)):
        iface_names[r["device_ip"]].append(r["name"])
    iface_index = {ip: build_interface_index(names) for ip, names in iface_names.items()}

    nodes: dict[str, dict[str, Any]] = {}
    # 对端名称 -> 节点 id 映射（归一化），以及 IP -> 节点 id
    by_name: dict[str, str] = {}
    by_ip: dict[str, str] = {}

    def ensure_node(hostname: str, ip: str, *, managed: bool, vendor: str = "", model: str = "",
                    role: str = "", vendor_hint: str = "", model_hint: str = "") -> str:
        norm = normalize_device_name(hostname) or ip
        # 优先按归一化名称复用节点；按 IP 复用需为已纳管节点，避免不同设备上报相同默认管理 IP 被合并成假节点
        nid = by_name.get(norm)
        if nid is None and ip:
            cand = by_ip.get(ip)
            if cand and (managed or (nodes.get(cand) or {}).get("managed")):
                nid = cand
        if nid is None:
            nid = f"n{len(nodes) + 1}"
        node = nodes.get(nid)
        if node is None:
            if role == "" and managed:
                role = _role_for(ip, hostname, vendor, model, configured)
            elif role == "":
                role = infer_role(hostname, vendor_hint, model_hint) if (vendor_hint or model_hint) else "unknown"
                if role == "unknown" and hostname:
                    role = infer_role(hostname, "", "")
            node = {
                "id": nid, "label": hostname or ip or nid, "ip": ip or "", "vendor": vendor or vendor_hint or "",
                "model": model or model_hint or "", "role": role, "managed": managed,
                "hostname_key": norm,
            }
            nodes[nid] = node
        else:
            # 用管理侧信息覆盖更完整的数据
            if managed:
                node["managed"] = True
                if hostname and node["label"] in ("", ip):
                    node["label"] = hostname
                if ip and not node["ip"]:
                    node["ip"] = ip
                if role:
                    node["role"] = role
                if vendor:
                    node["vendor"] = vendor
                if model:
                    node["model"] = model
            else:
                if hostname and (not node["label"] or node["label"] == node["ip"]):
                    node["label"] = hostname
                if ip and not node["ip"]:
                    node["ip"] = ip
                if vendor_hint and not node["vendor"]:
                    node["vendor"] = vendor_hint
                if model_hint and not node["model"]:
                    node["model"] = model_hint
        if ip and (managed or ip not in by_ip):
            by_ip[ip] = nid
        if norm:
            by_name[norm] = nid
        return nid

    # 1) 纳管设备节点
    for a in assets:
        ensure_node(a.get("hostname") or a["device_ip"], a["device_ip"], managed=True,
                    vendor=a.get("vendor", ""), model=a.get("model", ""),
                    role=(configured.get(a["device_ip"], "") or ""))

    assets_by_ip: dict[str, dict[str, Any]] = {}
    assets_by_name: dict[str, dict[str, Any]] = {}
    for a in assets:
        aip = canonical_ip(a.get("device_ip") or "")
        if aip:
            assets_by_ip[aip] = a
        an = normalize_device_name(a.get("hostname") or "")
        if an:
            assets_by_name.setdefault(an, a)
    # 反向 LLDP 索引：归一化本端端口 -> 上报该端口的 LLDP 记录（用于用邻居侧的数据纠正本端错误/默认的邻居名或管理 IP）
    lldp_by_local_iface: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in lldp_rows:
        key = normalize_interface(row.get("local_interface") or "")
        if key:
            lldp_by_local_iface[key].append(row)

    # 2) LLDP 有向记录
    directed: list[dict[str, Any]] = []
    for r in lldp_rows:
        src_ip = canonical_ip(r["device_ip"])
        src_asset = assets_by_ip.get(src_ip)
        src_name = (src_asset or {}).get("hostname") or src_ip
        src_nid = ensure_node(src_name, src_ip, managed=src_asset is not None,
                              vendor=(src_asset or {}).get("vendor", ""),
                              model=(src_asset or {}).get("model", ""))
        remote_name = (r.get("remote_device_name") or "").strip()
        remote_ip = canonical_ip(r.get("remote_ip") or "")
        if not remote_name and not remote_ip:
            continue
        rn = normalize_device_name(remote_name)
        dst_nid = None
        # 1) 优先匹配已纳管的名称/IP
        if rn and rn in by_name and (nodes.get(by_name[rn]) or {}).get("managed"):
            dst_nid = by_name[rn]
        if dst_nid is None and remote_ip and remote_ip in by_ip and (nodes.get(by_ip[remote_ip]) or {}).get("managed"):
            dst_nid = by_ip[remote_ip]
        if dst_nid is None and rn and rn in assets_by_name:
            match = assets_by_name[rn]
            mip = canonical_ip(match.get("device_ip") or "")
            dst_nid = ensure_node(match.get("hostname") or mip, mip, managed=True,
                                  vendor=match.get("vendor", ""), model=match.get("model", ""),
                                  role=configured.get(mip, ""))
        if dst_nid is None and remote_ip and remote_ip in assets_by_ip:
            match = assets_by_ip[remote_ip]
            mip = canonical_ip(match.get("device_ip") or "")
            dst_nid = ensure_node(match.get("hostname") or mip, mip, managed=True,
                                  vendor=match.get("vendor", ""), model=match.get("model", ""),
                                  role=configured.get(mip, ""))
        # 2) 反向 LLDP 校验：部分设备（如 TP-Link）上报的邻居 sysname/管理 IP 与实际不一致，
        #    此时根据邻居设备自己上报的「本端端口 -> 当前设备」记录确认对端真实身份，避免生成假节点和假环路
        if dst_nid is None:
            rev_remote_port = normalize_interface(r.get("remote_interface") or "")
            rev_local_port = normalize_interface(r.get("local_interface") or "")
            src_norm = normalize_device_name((src_asset or {}).get("hostname") or src_ip)
            if rev_remote_port:
                for other in lldp_by_local_iface.get(rev_remote_port, ()):
                    other_ip = canonical_ip(other.get("device_ip") or "")
                    if not other_ip or other_ip == src_ip:
                        continue
                    other_asset = assets_by_ip.get(other_ip)
                    if other_asset is None:
                        continue
                    other_remote_port = normalize_interface(other.get("remote_interface") or "")
                    if rev_local_port and other_remote_port and other_remote_port != rev_local_port:
                        continue
                    other_remote_name = normalize_device_name(other.get("remote_device_name") or "")
                    other_remote_ip = canonical_ip(other.get("remote_ip") or "")
                    # 对端设备必须明确声称自己连接的是当前设备（按名称或 IP），端口号一致仅作辅助校验
                    claims_src = (
                        (other_remote_name and other_remote_name == src_norm)
                        or (other_remote_ip and other_remote_ip == src_ip)
                    )
                    if not claims_src:
                        continue
                    dst_nid = ensure_node(other_asset.get("hostname") or other_ip, other_ip, managed=True,
                                          vendor=other_asset.get("vendor", ""), model=other_asset.get("model", ""),
                                          role=configured.get(other_ip, ""))
                    break
        # 3) 仍无法确认时按上报信息生成/复用未纳管节点
        if dst_nid is None:
            dst_nid = ensure_node(remote_name, remote_ip, managed=False,
                                  vendor_hint=r.get("remote_vendor_hint", ""),
                                  model_hint=r.get("remote_model_hint", ""))
        if src_nid == dst_nid:
            continue  # 堆叠/自环不计入拓扑边
        dst_ip = (nodes.get(dst_nid) or {}).get("ip") or ""
        directed.append({
            "src": src_nid, "dst": dst_nid,
            "src_port": align_interface_name(r.get("local_interface") or "", iface_index.get(src_ip)),
            "dst_port": align_interface_name(r.get("remote_interface") or "", iface_index.get(dst_ip)),
        })

    # 3) 合并同一链路的重复记录（LLDP 简表与详表端口缩写不同，如 XGE0/0/1 与 XGigabitEthernet0/0/1）
    def _prefer_port(x: str, y: str) -> str:
        return x if len(x or "") >= len(y or "") else (y or "")

    deduped: list[dict[str, Any]] = []
    seen_directed: dict[tuple[str, str, str, str], int] = {}
    for rec in directed:
        key = (
            rec["src"], rec["dst"],
            normalize_interface(rec["src_port"]), normalize_interface(rec["dst_port"]),
        )
        if key not in seen_directed:
            seen_directed[key] = len(deduped)
            deduped.append(rec)
        else:
            # 重复记录保留更完整的端口名用于展示
            prev = deduped[seen_directed[key]]
            prev["src_port"] = _prefer_port(prev["src_port"], rec["src_port"])
            prev["dst_port"] = _prefer_port(prev["dst_port"], rec["dst_port"])
    directed = deduped

    # 4) 合并双向记录
    edges: list[dict[str, Any]] = []
    used = [False] * len(directed)
    for i, a in enumerate(directed):
        if used[i]:
            continue
        used[i] = True
        link = {
            "source": a["src"], "target": a["dst"],
            "sourcePort": a["src_port"], "targetPort": a["dst_port"],
            "mutual": False,
        }
        # 在未使用的反向记录中寻找匹配
        for j in range(i + 1, len(directed)):
            if used[j]:
                continue
            b = directed[j]
            if b["src"] == a["dst"] and b["dst"] == a["src"]:
                same_ports = (
                    normalize_interface(a["src_port"]) == normalize_interface(b["dst_port"])
                    and normalize_interface(a["dst_port"]) == normalize_interface(b["src_port"])
                )
                if same_ports:
                    link["mutual"] = True
                    link["sourcePort"] = _prefer_port(a["src_port"], b["dst_port"])
                    link["targetPort"] = _prefer_port(a["dst_port"], b["src_port"])
                    used[j] = True
                    break
        edges.append(link)

    # 4.5) 人工补充链路：跨传输电路等 LLDP 无法自动发现的逻辑直连
    manual_rows = db.query(
        "SELECT * FROM manual_links WHERE network_name = ? AND enabled = 1 ORDER BY id", (network,))
    for m in manual_rows:
        src_nid = by_ip.get(canonical_ip(m.get("a_device_ip") or ""))
        dst_nid = by_ip.get(canonical_ip(m.get("b_device_ip") or ""))
        if not src_nid or not dst_nid or src_nid == dst_nid:
            continue
        link_type = (m.get("link_type") or "transit").strip().lower() or "transit"
        default_label = "手工链路" if link_type == "manual" else "经传输链路"
        label = (m.get("label") or "").strip() or (m.get("circuit_no") or "").strip() \
            or (m.get("transport_desc") or "").strip() or default_label
        edges.append({
            "source": src_nid, "target": dst_nid,
            "sourcePort": align_interface_name(m.get("a_port") or "", iface_index.get((m.get("a_device_ip") or "").strip())),
            "targetPort": align_interface_name(m.get("b_port") or "", iface_index.get((m.get("b_device_ip") or "").strip())),
            "mutual": True, "manual": True, "kind": link_type, "linkType": link_type,
            "manualId": m.get("id"),
            "circuitNo": (m.get("circuit_no") or "").strip(),
            "transportDesc": (m.get("transport_desc") or "").strip(),
            "transportLabel": label,
            "bandwidth": (m.get("bandwidth") or "").strip(),
            "remark": (m.get("remark") or "").strip(),
        })

    # 4.6) 自动推断经传输/三层可达链路：两台纳管设备之间没有 LLDP（如经过传输设备），
    #      但双方 ARP 中都解析到对方 Vlan 接口 IP/MAC，且两端端口均不是已识别的纳管 LLDP 互联端口时，
    #      自动补一条逻辑链路，供拓扑展示与终端接入路径追踪使用。
    def _norm_mac(v: str) -> str:
        return re.sub(r"[^0-9a-f]", "", (v or "").lower())

    arp_rows = db.query(
        "SELECT device_ip, ip_address, mac_address, vlan, interface, type, vpn_instance "
        "FROM arp_table WHERE network_name = ?", (network,))
    own_iface: dict[str, dict[str, tuple[str, str]]] = defaultdict(dict)  # dev -> {own_ip: (mac, iface)}
    arp_by_dev: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in arp_rows:
        dip = canonical_ip(r.get("device_ip") or "")
        if not dip:
            continue
        ipx = (r.get("ip_address") or "").strip()
        macx = _norm_mac(r.get("mac_address") or "")
        rtype = (r.get("type") or "").strip().lower()
        if rtype == "interface" and ipx and macx:
            own_iface[dip][ipx] = (macx, (r.get("interface") or "").strip())
        arp_by_dev[dip].append(r)
    # 部分设备（如 Raisecom）ARP 表不包含自身接口条目，用资产管理 IP 兜底参与互证
    for dip in assets_by_ip:
        own_iface.setdefault(dip, {})
        if dip not in own_iface[dip]:
            own_iface[dip][dip] = ("", "")
    own_owner: dict[str, tuple[str, str]] = {}
    for dip, mapping in own_iface.items():
        if dip not in assets_by_ip:
            continue
        for ipx, (macx, _if) in mapping.items():
            own_owner[ipx] = (dip, macx)

    # 已被 LLDP 明确识别为纳管设备互联的本端端口 / 只连未纳管设备的 LLDP 端口
    mgmt_lldp_ports: set[tuple[str, str]] = set()
    unmanaged_lldp_ports: dict[str, list[str]] = defaultdict(list)
    for r in lldp_rows:
        dip = canonical_ip(r.get("device_ip") or "")
        rip = canonical_ip(r.get("remote_ip") or "")
        rn = normalize_device_name(r.get("remote_device_name") or "")
        lp_raw = (r.get("local_interface") or "").strip()
        lp = normalize_interface(lp_raw)
        if not dip or not lp:
            continue
        if rip in assets_by_ip or (rn and rn in assets_by_name):
            mgmt_lldp_ports.add((dip, lp))
        elif lp_raw and lp_raw not in unmanaged_lldp_ports[dip]:
            unmanaged_lldp_ports[dip].append(lp_raw)

    def _usable_port(port: str) -> bool:
        p = (port or "").strip()
        if not p or p.isdigit():
            return False
        pl = p.lower()
        if pl.startswith(("vlanif", "loopback", "null", "meth")):
            return False
        return True

    existing_pairs = {tuple(sorted((e["source"], e["target"]))) for e in edges}

    # 计算当前连通分量，只在跨分量之间补链，避免同广播域产生多条推断边
    node_adj: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        node_adj[e["source"]].append(e["target"])
        node_adj[e["target"]].append(e["source"])
    comp: dict[str, int] = {}
    cid = 0
    for nid in nodes:
        if nid in comp:
            continue
        stack = [nid]
        comp[nid] = cid
        while stack:
            cur = stack.pop()
            for nxt in node_adj.get(cur, []):
                if nxt not in comp:
                    comp[nxt] = cid
                    stack.append(nxt)
        cid += 1

    candidates: list[dict[str, Any]] = []
    seen_cand: set[tuple[str, str]] = set()
    for a_ip in list(assets_by_ip):
        a_nid = by_ip.get(a_ip)
        if not a_nid or a_nid not in nodes:
            continue
        a_own = own_iface.get(a_ip, {})
        for r in arp_by_dev.get(a_ip, []):
            if (r.get("type") or "").strip().lower() == "interface":
                continue
            ipx = (r.get("ip_address") or "").strip()
            macx = _norm_mac(r.get("mac_address") or "")
            if not ipx or not macx or macx == "111111111111":
                continue
            owner = own_owner.get(ipx)
            if not owner:
                continue
            b_ip, b_own_mac = owner
            if b_ip == a_ip or (b_own_mac and b_own_mac != macx):
                continue
            b_nid = by_ip.get(b_ip)
            if not b_nid or b_nid not in nodes or not nodes[b_nid].get("managed"):
                continue
            if tuple(sorted((a_nid, b_nid))) in existing_pairs:
                continue
            if comp.get(a_nid) == comp.get(b_nid):
                continue
            a_port = (r.get("interface") or "").strip()
            if not _usable_port(a_port) or (a_ip, normalize_interface(a_port)) in mgmt_lldp_ports:
                continue
            # B 侧证据：B 的 ARP 记录 A 接口 IP/MAC 时给出的出接口
            b_port = ""
            for a_if_ip, (a_if_mac, _) in a_own.items():
                for rb in arp_by_dev.get(b_ip, []):
                    if (rb.get("type") or "").strip().lower() == "interface":
                        continue
                    if (rb.get("ip_address") or "").strip() != a_if_ip:
                        continue
                    if a_if_mac and _norm_mac(rb.get("mac_address") or "") != a_if_mac:
                        continue
                    bp = (rb.get("interface") or "").strip()
                    if _usable_port(bp):
                        b_port = bp
                        break
                if b_port:
                    break
            if not _usable_port(b_port) or (b_ip, normalize_interface(b_port)) in mgmt_lldp_ports:
                # 回退：B 只有一个只连接未纳管设备的 LLDP 端口时，视为其传输上联口
                only_up = unmanaged_lldp_ports.get(b_ip, [])
                b_port = only_up[0] if len(only_up) == 1 else ""
            if not _usable_port(b_port) or (b_ip, normalize_interface(b_port)) in mgmt_lldp_ports:
                continue
            key = tuple(sorted((a_nid, b_nid)))
            if key in seen_cand:
                continue
            seen_cand.add(key)
            score = (
                len(node_adj.get(b_nid, [])) + len(node_adj.get(a_nid, [])),
                nodes[b_nid].get("role") in ("aggregation", "core", "router"),
                nodes[a_nid].get("role") in ("core", "aggregation", "router"),
            )
            candidates.append({
                "a_ip": a_ip, "b_ip": b_ip, "a_nid": a_nid, "b_nid": b_nid,
                "a_port": a_port, "b_port": b_port,
                "comp_key": tuple(sorted((comp.get(a_nid), comp.get(b_nid)))),
                "score": score,
            })

    best_by_comp: dict[tuple[int, int], dict[str, Any]] = {}
    for cand in candidates:
        ck = cand["comp_key"]
        if ck not in best_by_comp or cand["score"] > best_by_comp[ck]["score"]:
            best_by_comp[ck] = cand
    for cand in best_by_comp.values():
        a_ip, b_ip = cand["a_ip"], cand["b_ip"]
        a_nid, b_nid = cand["a_nid"], cand["b_nid"]
        edges.append({
            "source": a_nid, "target": b_nid,
            "sourcePort": align_interface_name(cand["a_port"], iface_index.get(a_ip)),
            "targetPort": align_interface_name(cand["b_port"], iface_index.get(b_ip)),
            "mutual": True, "manual": True, "autoInferred": True,
            "kind": "transit", "linkType": "transit",
            "transportLabel": "自推",
            "transportDesc": (
                f"{a_ip}:{cand['a_port']} 与 {b_ip}:{cand['b_port']} 存在 ARP 互通证据但无 LLDP 邻居"
                "（可能经过传输设备），已自动补充逻辑链路"
            ),
        })
        existing_pairs.add(tuple(sorted((a_nid, b_nid))))

    # 5) 并行链路统计
    pair_count: dict[tuple[str, str], int] = defaultdict(int)
    for e in edges:
        key = tuple(sorted((e["source"], e["target"])))
        pair_count[key] += 1
    pair_index: dict[tuple[str, str], int] = defaultdict(int)
    for idx, e in enumerate(edges, 1):
        key = tuple(sorted((e["source"], e["target"])))
        pair_index[key] += 1
        e["id"] = f"e{idx}"
        e["parallelIndex"] = pair_index[key]
        e["parallelCount"] = pair_count[key]
        e["aggregated"] = pair_count[key] > 1

    # 6) 统计节点度数
    for n in nodes.values():
        n["degree"] = 0
        n["displayPort"] = ""
        n["color"] = ROLE_COLORS.get(n["role"], ROLE_COLORS["unknown"])
    for e in edges:
        if e["source"] in nodes:
            nodes[e["source"]]["degree"] += 1
        if e["target"] in nodes:
            nodes[e["target"]]["degree"] += 1

    # 设备别名优先展示（友好的中文名称）；拓扑内部匹配已按真实名称/IP 完成，此处仅替换展示标签
    alias_map: dict[str, str] = {}
    try:
        for r in db.query("SELECT ip, alias FROM devices WHERE COALESCE(alias, '') <> ''"):
            if r.get("ip") and (r.get("alias") or "").strip():
                alias_map[r["ip"]] = r["alias"].strip()
    except Exception:  # noqa: BLE001
        alias_map = {}
    for n in nodes.values():
        al = alias_map.get(n.get("ip") or "")
        if al and n.get("managed"):
            n["alias"] = al
            n["name"] = n["label"]
            n["label"] = al

    # 附属 IP 挂到主 IP 节点上展示（不单独成节点）
    attached_children: dict[str, list[str]] = defaultdict(list)
    for child_ip, parent_ip in attached_to.items():
        attached_children[parent_ip].append(child_ip)
    for n in nodes.values():
        kids = attached_children.get(n.get("ip") or "")
        if kids and n.get("managed"):
            n["attachedIps"] = sorted(set(kids), key=_ip_sort_key)

    node_list = sorted(nodes.values(), key=lambda n: (not n["managed"], n["label"].lower()))

    # 网络根设备：拓扑以该设备为根进行分层与连线排布
    root_info: dict[str, Any] | None = None
    configured_root = canonical_ip(get_network_root_ip(network))
    if configured_root:
        root_node = next(
            (n for n in node_list if n.get("managed") and (n.get("ip") or "") == configured_root),
            None,
        )
        if root_node:
            root_node["isRoot"] = True
            root_info = {"id": root_node["id"], "ip": root_node["ip"], "label": root_node["label"]}
        else:
            root_info = {"id": "", "ip": configured_root, "label": ""}

    return {
        "network": network,
        "root": root_info,
        "nodes": node_list,
        "edges": edges,
        "stats": {
            "nodes": len(node_list),
            "managedNodes": sum(1 for n in node_list if n["managed"]),
            "unmanagedNodes": sum(1 for n in node_list if not n["managed"]),
            "edges": len(edges),
            "mutualEdges": sum(1 for e in edges if e["mutual"]),
            "aggregatedPairs": sum(1 for c in pair_count.values() if c > 1),
            "manualEdges": sum(1 for e in edges if e.get("manual")),
        },
    }


# ============ Mermaid ============
def _mid(node_id: str) -> str:
    return "n_" + re.sub(r"[^A-Za-z0-9_]", "_", node_id)


def _esc_mermaid(text: str) -> str:
    return (text or "").replace('"', "#quot;").replace("\n", " ")


def mermaid_source(graph: dict[str, Any], highlights: dict | None = None,
                   focus_mode: bool = False, direction: str = "TD") -> str:
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    edges = graph.get("edges", [])
    hl_nodes: dict[str, dict] = {}
    hl_links: list[dict] = []
    if highlights:
        for item in highlights.get("nodes", []) or []:
            if isinstance(item, str):
                item = {"name": item}
            key = item.get("id") or item.get("name") or ""
            hl_nodes[str(key).lower()] = item
        hl_links = highlights.get("links", []) or []

    def node_match(n: dict, item: dict) -> bool:
        for k in ("id", "name", "label", "ip"):
            v = item.get(k)
            if v and (str(v).lower() == str(n.get(k, "")).lower() or str(v).lower() == str(n.get("label", "")).lower()
                      or str(v).lower() == str(n.get("ip", "")).lower()):
                return True
        return False

    def get_hl(node: dict) -> dict | None:
        for item in hl_nodes.values():
            if node_match(node, item):
                return item
        return None

    def edge_match(e: dict, item: dict) -> tuple[bool, bool]:
        """返回 (是否匹配, 是否翻转方向)。"""
        src = nodes.get(e["source"], {})
        dst = nodes.get(e["target"], {})
        hsrc = str(item.get("src", "")).lower()
        hdst = str(item.get("dst", "")).lower()
        if not hsrc or not hdst:
            return False, False
        names = {
            "src": {str(src.get("id", "")).lower(), str(src.get("label", "")).lower(), str(src.get("ip", "")).lower()},
            "dst": {str(dst.get("id", "")).lower(), str(dst.get("label", "")).lower(), str(dst.get("ip", "")).lower()},
        }
        if hsrc in names["src"] and hdst in names["dst"]:
            return True, False
        if item.get("bidirectional") and hsrc in names["dst"] and hdst in names["src"]:
            return True, True
        return False, False

    lines: list[str] = []
    lines.append("%%{init: {'flowchart': {'nodeSpacing': 50, 'rankSpacing': " + str(50 if focus_mode else 80) + "}}}%%")
    lines.append(f"flowchart {direction}")
    lines.append("")

    role_classes = {
        "core": "fill:#ff6b6b,stroke:#c92a2a,stroke-width:3px,color:#fff",
        "router": "fill:#ffd43b,stroke:#f08c00,stroke-width:3px,color:#000",
        "firewall": "fill:#ff8787,stroke:#c92a2a,stroke-width:3px,color:#fff",
        "aggregation": "fill:#4dabf7,stroke:#1971c2,stroke-width:3px,color:#fff",
        "server": "fill:#69db7c,stroke:#2f9e44,stroke-width:3px,color:#000",
        "access": "fill:#adb5bd,stroke:#495057,stroke-width:2px,color:#000",
        "unknown": "fill:#dee2e6,stroke:#868e96,stroke-width:2px,color:#000",
        "unmanaged": "fill:#ffffff,stroke:#868e96,stroke-width:1.5px,stroke-dasharray: 4 3,color:#333",
    }
    for cls, style in role_classes.items():
        lines.append(f"    classDef {cls} {style};")
    lines.append("")

    added_nodes: set[str] = set()
    highlight_node_colors: dict[str, str] = {}
    link_lines: list[tuple[int, str]] = []  # (edge index, style)
    edge_order = 0
    has_link_highlight = False

    def node_line(n: dict) -> str:
        nid = _mid(n["id"])
        label = _esc_mermaid(n["label"])
        ips = [n.get("ip")] if n.get("ip") else []
        if n.get("attachedIps"):
            ips.extend(n["attachedIps"])
        if ips:
            label += "\\n" + _esc_mermaid(" / ".join(ips))
        cls = n.get("role", "unknown") if n.get("managed", True) else "unmanaged"
        lbl = f'["{label}"]'
        if n.get("role") == "router":
            lbl = f'{{{{"{label}"}}}}'
        elif n.get("role") == "aggregation":
            lbl = f'("{label}")'
        elif n.get("role") == "core":
            lbl = f'([" {label} "])'
        return f"    {nid}{lbl}:::{cls}"

    edge_lines: list[str] = []
    for e in edges:
        src = nodes.get(e["source"])
        dst = nodes.get(e["target"])
        if not src or not dst:
            continue
        is_hl, reversed_dir = False, False
        hl = None
        for item in hl_links:
            ok, rev = edge_match(e, item)
            if ok:
                is_hl, reversed_dir, hl = True, rev, item
                break
        src_hl = get_hl(src)
        dst_hl = get_hl(dst)
        if focus_mode and not (is_hl or (src_hl is not None and dst_hl is not None)):
            continue
        a, b = (dst, src) if reversed_dir else (src, dst)
        port_a = display_port(e["targetPort"] if reversed_dir else e["sourcePort"])
        port_b = display_port(e["sourcePort"] if reversed_dir else e["targetPort"])
        if hl and hl.get("label"):
            label = hl["label"]
        elif port_a and port_b:
            label = f"{port_a} -- {port_b}"
        else:
            label = port_a or port_b or ""
        if a["id"] not in added_nodes:
            added_nodes.add(a["id"])
            edge_lines.append(node_line(a))
        if b["id"] not in added_nodes:
            added_nodes.add(b["id"])
            edge_lines.append(node_line(b))
        arrow = f'-- "{_esc_mermaid(label)}" -->' if label else "-->"
        edge_lines.append(f"    {_mid(a['id'])} {arrow} {_mid(b['id'])}")
        if is_hl:
            has_link_highlight = True
            link_lines.append((edge_order, hl.get("color", "#ff0000")))
        edge_order += 1

    # 未出现在边中的节点（孤立节点）
    for n in graph.get("nodes", []):
        if n["id"] in added_nodes:
            continue
        if focus_mode and get_hl(n) is None:
            continue
        added_nodes.add(n["id"])
        edge_lines.append(node_line(n))
    # 高亮但拓扑中不存在的虚拟节点
    for item in hl_nodes.values():
        name = item.get("name") or item.get("id")
        if not name:
            continue
        if any(node_match(n, item) for n in graph.get("nodes", [])):
            continue
        vid = "v_" + re.sub(r"[^A-Za-z0-9_]", "_", str(name))
        lbl = _esc_mermaid(item.get("label") or str(name))
        edge_lines.append(f'    {vid}["{lbl}"]')
    lines.extend(edge_lines)

    # 高亮节点样式
    for n in graph.get("nodes", []):
        item = get_hl(n)
        if item and item.get("color"):
            highlight_node_colors.setdefault(item["color"], []).append(_mid(n["id"]))
    idx = 0
    for color, nids in highlight_node_colors.items():
        lines.append(f"    classDef style{idx} fill:{color},stroke:#333,stroke-width:3px,color:#222;")
        lines.append(f"    class {','.join(nids)} style{idx};")
        idx += 1
    if has_link_highlight and link_lines:
        by_color: dict[str, list[int]] = defaultdict(list)
        for i, c in link_lines:
            by_color[c].append(i)
        for color, idxs in by_color.items():
            lines.append(f"    linkStyle {','.join(str(i) for i in idxs)} stroke:{color},stroke-width:4px;")
    return "```mermaid\n" + "\n".join(lines) + "\n```"


# ============ GraphML (yEd) ============
def _xml_escape(text: str) -> str:
    return (str(text or "").replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;").replace("'", "&apos;"))


def graphml(graph: dict[str, Any]) -> str:
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    # 按角色层级横向排列
    layer_order = {"core": 0, "router": 0, "firewall": 1, "aggregation": 1, "server": 2, "access": 2, "unknown": 3}
    layers: dict[int, list[dict]] = defaultdict(list)
    for n in nodes:
        layers[layer_order.get(n.get("role", "unknown"), 3)].append(n)
    pos: dict[str, tuple[float, float]] = {}
    for li, layer in sorted(layers.items()):
        y = li * 140.0
        for i, n in enumerate(layer):
            pos[n["id"]] = (i * 200.0, y)

    out: list[str] = []
    out.append('<?xml version="1.0" encoding="UTF-8" standalone="no"?>')
    out.append('<graphml xmlns="http://graphml.graphdrawing.org/xmlns" '
               'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
               'xmlns:y="http://www.yworks.com/xml/graphml" '
               'xsi:schemaLocation="http://graphml.graphdrawing.org/xmlns http://www.yworks.com/xml/schema/graphml/1.1/ygraphml.xsd">')
    out.append('  <key for="node" id="d6" yfiles.type="nodegraphics"/>')
    out.append('  <key for="edge" id="d10" yfiles.type="edgegraphics"/>')
    out.append('  <key attr.name="description" attr.type="string" for="node" id="d5"/>')
    out.append('  <graph edgedefault="undirected" id="G">')
    for n in nodes:
        x, y = pos.get(n["id"], (0.0, 0.0))
        color = ROLE_COLORS.get(n.get("role", "unknown"), ROLE_COLORS["unknown"])
        label_lines = [_xml_escape(n.get("label", n["id"]))]
        sub = " / ".join(x for x in [n.get("ip", ""), n.get("role", "")] if x)
        if sub:
            label_lines.append(_xml_escape(sub))
        label = "&#10;".join(label_lines)
        shape = ROLE_SHAPES.get(n.get("role", "unknown"), "rectangle")
        desc = _xml_escape(f"{n.get('label','')} | {n.get('ip','')} | {n.get('vendor','')} {n.get('model','')} | role={n.get('role','')}")
        out.append(f'    <node id="{_xml_escape(n["id"])}">')
        out.append(f'      <data key="d5">{desc}</data>')
        out.append('      <data key="d6"><y:ShapeNode>')
        out.append(f'        <y:Geometry height="60.0" width="170.0" x="{x:.1f}" y="{y:.1f}"/>')
        out.append(f'        <y:Fill color="{color}" transparent="false"/>')
        out.append('        <y:BorderStyle color="#333333" type="line" width="1.5"/>')
        out.append(f'        <y:NodeLabel alignment="center" autoSizePolicy="content" fontFamily="Dialog" fontSize="12" '
                   f'fontStyle="plain" hasBackgroundColor="false" hasLineColor="false" '
                   f'modelName="internal" modelPosition="c" textColor="#111111" visible="true">{label}</y:NodeLabel>')
        out.append(f'        <y:Shape type="{shape}"/>')
        out.append('      </y:ShapeNode></data>')
        out.append('    </node>')
    for e in edges:
        label = ""
        pa = display_port(e.get("sourcePort", ""))
        pb = display_port(e.get("targetPort", ""))
        if pa and pb:
            label = f"{pa} -- {pb}"
        else:
            label = pa or pb
        arrow = "standard" if not e.get("mutual") else "none"
        out.append(f'    <edge id="{_xml_escape(e["id"])}" source="{_xml_escape(e["source"])}" target="{_xml_escape(e["target"])}">')
        out.append('      <data key="d10"><y:PolyLineEdge>')
        out.append('        <y:LineStyle color="#555555" type="line" width="1.5"/>')
        out.append(f'        <y:Arrows source="none" target="{arrow}"/>')
        if label:
            out.append(f'        <y:EdgeLabel alignment="center" fontFamily="Dialog" fontSize="10" '
                       f'hasBackgroundColor="false" hasLineColor="false" modelName="six_pos" modelPosition="tail" '
                       f'textColor="#333333" visible="true">{_xml_escape(label)}</y:EdgeLabel>')
        out.append('        <y:BendStyle smoothed="false"/>')
        out.append('      </y:PolyLineEdge></data>')
        out.append('    </edge>')
    out.append('  </graph>')
    out.append('</graphml>')
    return "\n".join(out)


# ============ LLM 辅助生成 ============
DEFAULT_SYSTEM_PROMPT = """你是一位网络拓扑专家。请根据提供的网络连接列表生成 Mermaid flowchart 代码。
要求：
1. 只返回有效的 Mermaid 代码（以 flowchart TD 或 flowchart LR 开头），不要 Markdown 代码围栏或解释。
2. 节点 ID 使用 N1、N2 等安全标识，设备真实名称写在标签中。
3. 每条连线上标注两端端口："源端口 -- 目的端口"，多条并行链路都要画或用带数量标签的粗线表示。
4. 按核心/汇聚/接入/路由/防火墙等角色使用 classDef 设置不同颜色。
5. 可用 subgraph 将同一区域或角色的设备分组。"""


def build_connection_text(graph: dict[str, Any]) -> str:
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    lines = []
    for n in graph.get("nodes", []):
        extra = " ".join(x for x in [n.get("ip"), n.get("role"), n.get("model")] if x)
        lines.append(f"设备: {n['label']} ({extra})")
    for e in graph.get("edges", []):
        s = nodes.get(e["source"], {}).get("label", e["source"])
        t = nodes.get(e["target"], {}).get("label", e["target"])
        lines.append(f"连接: {s} [{e.get('sourcePort','')}] -- [{e.get('targetPort','')}] {t}")
    return "\n".join(lines)


def generate_mermaid_via_llm(graph: dict[str, Any], llm_config: dict[str, Any]) -> str:
    """调用 OpenAI 兼容接口生成 Mermaid；失败抛异常由调用方处理。"""
    api_base = (llm_config.get("api_base") or "").rstrip("/")
    api_key = llm_config.get("api_key") or ""
    model = llm_config.get("model") or ""
    if not api_base or not api_key or not model:
        raise ValueError("大模型配置不完整（需要 api_base / api_key / model）")
    system_prompt = llm_config.get("system_prompt") or DEFAULT_SYSTEM_PROMPT
    user_prompt = "网络连接列表：\n" + build_connection_text(graph) + "\n\n请生成 Mermaid 代码。"
    url = f"{api_base}/chat/completions"
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
        "temperature": 0.1,
    }
    with httpx.Client(timeout=90) as client:
        resp = client.post(url, json=payload, headers={"Authorization": f"Bearer {api_key}"})
        resp.raise_for_status()
        data = resp.json()
    content = data["choices"][0]["message"]["content"]
    m = re.search(r"```(?:mermaid)?\s*(.*?)```", content, re.S)
    code = m.group(1).strip() if m else content.strip()
    if not code:
        raise ValueError("大模型返回内容为空")
    return "```mermaid\n" + code + "\n```"


def save_mermaid(network: str, content: str) -> str:
    config.TOPO_DIR.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]', "_", network)
    path = config.TOPO_DIR / f"{safe}.md"
    path.write_text(content if content.endswith("\n") else content + "\n", encoding="utf-8")
    return str(path)
