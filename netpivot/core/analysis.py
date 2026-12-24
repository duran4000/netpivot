"""网络分析：路径追踪、终端定位、资产盘点、VLAN / STP 分析与拓扑体检。"""
from __future__ import annotations

import ipaddress
import re
from collections import defaultdict, deque
from typing import Any

from .. import db
from .normalizer import (
    format_mac, in_subnet, look_like_interface, normalize_device_name, normalize_interface, normalize_mac,
)
from . import topology as topo


# ============ 资产 / 已知 IP ============
def inventory(network: str | None = None) -> dict[str, Any]:
    attached_ips = {
        r["ip"] for r in db.query("SELECT ip FROM devices WHERE COALESCE(parent_ip, '') <> ''")
    }
    if network:
        rows = db.query("SELECT * FROM device_assets WHERE network_name = ? ORDER BY device_ip", (network,))
    else:
        rows = db.query("SELECT * FROM device_assets ORDER BY network_name, device_ip")
    if attached_ips:
        rows = [r for r in rows if (r.get("device_ip") or "") not in attached_ips]
    vendors: dict[str, int] = defaultdict(int)
    models: dict[str, int] = defaultdict(int)
    networks: dict[str, int] = defaultdict(int)
    for r in rows:
        vendors[r.get("vendor") or "未知"] += 1
        models[r.get("model") or "未知"] += 1
        networks[r.get("network_name") or "未知"] += 1
    return {
        "total": len(rows),
        "vendors": dict(sorted(vendors.items(), key=lambda x: -x[1])),
        "models": dict(sorted(models.items(), key=lambda x: -x[1])),
        "networks": dict(sorted(networks.items())),
        "items": rows,
    }


def known_ips(network: str | None = None) -> list[str]:
    ips: set[str] = set()
    try:
        if network:
            for r in db.query("SELECT device_ip FROM device_assets WHERE network_name = ?", (network,)):
                ips.add(r["device_ip"])
            for r in db.query("SELECT ip_address FROM arp_table WHERE network_name = ?", (network,)):
                ips.add(r["ip_address"])
            for r in db.query("SELECT remote_ip FROM lldp_neighbors WHERE network_name = ?", (network,)):
                if r["remote_ip"]:
                    ips.add(r["remote_ip"])
        else:
            for r in db.query("SELECT device_ip FROM device_assets"):
                ips.add(r["device_ip"])
            for r in db.query("SELECT ip_address FROM arp_table"):
                ips.add(r["ip_address"])
    except Exception:
        pass
    valid = []
    for ip in ips:
        try:
            addr = ipaddress.ip_address((ip or "").strip())
        except ValueError:
            continue
        if addr.version != 4:
            continue
        if addr.is_loopback or addr.is_multicast or addr.is_unspecified or addr.is_link_local:
            continue
        if str(addr) in ("0.0.0.0", "255.255.255.255"):
            continue
        valid.append(str(addr))
    valid = sorted(set(valid), key=lambda x: int(ipaddress.IPv4Address(x)))
    return valid


# ============ 终端追踪 ============
_AGG_PORT_RE = re.compile(r"^(eth-trunk|port-channel|bridge-aggregation|ae|po)\d+", re.I)
# 网络侧禁用占位 MAC：绑定到该 MAC 的 IP 不应被当作真实终端定位
_DISABLED_MAC = "111111111111"
_ROLE_LABELS = {"core": "核心", "aggregation": "汇聚", "access": "接入", "router": "路由", "firewall": "防火墙"}


def _canon_port(name: str) -> str:
    """接口名归一化：统一委托 normalizer，保证与拓扑/端口面板的口径一致。"""
    return normalize_interface(name or "")


def _confidence(item: dict[str, Any]) -> tuple[int, str]:
    """根据定位依据给出可信度评分（0-99）与中文等级，帮助使用者判断结果可靠性。"""
    t = item.get("type")
    if t == "Disabled":
        return 0, "无（已禁用）"
    if t == "Mapping_Only":
        return 25, "低（仅使用者登记）"
    if t == "Managed_Device":
        return 90, "高（纳管网络设备）"
    if t == "L3_Gateway":
        return 45, "中（仅网关 ARP）"
    score = 50
    kind = item.get("edge_kind")
    if kind == "access":
        score += 25
    elif kind == "unmanaged":
        score += 10
    if item.get("is_edge"):
        score += 5
    if item.get("gateway_port_match"):
        score += 15
    if any(str(x).lower() == "dynamic" for x in (item.get("mac_types") or [])):
        score += 5
    if item.get("is_uplink"):
        score -= 15
    score = max(5, min(score, 99))
    label = "高" if score >= 80 else ("中" if score >= 60 else "较低")
    return score, label


def _fresh_label(value: str) -> str:
    """把最近观测时间转换为“3 小时前”这类易读描述。"""
    import datetime

    text = (value or "").strip()
    if not text:
        return ""
    try:
        dt = datetime.datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return text
    delta = datetime.datetime.now() - dt
    seconds = delta.total_seconds()
    if seconds < 0:
        return text
    if seconds < 300:
        return "刚刚"
    if seconds < 3600:
        return f"{int(seconds // 60)} 分钟前"
    if seconds < 86400:
        return f"{int(seconds // 3600)} 小时前"
    if seconds < 86400 * 30:
        return f"{int(seconds // 86400)} 天前"
    return text


def find_terminal(query: str, network: str | None = None) -> list[dict[str, Any]]:
    """追踪终端 IP/MAC 的接入位置。

    同时返回 MAC 表中所有命中（含上联/互联端口），通过 LLDP 本地端口与聚合口判断出
    “末端接入端口”（is_edge），并附带端口描述/状态与网关设备信息，供拓扑高亮使用。
    """
    q = (query or "").strip()
    if not q:
        return []
    is_ip = bool(re.match(r"^\d{1,3}(?:\.\d{1,3}){3}$", q))
    qmac = ""
    if not is_ip:
        mac_compact = re.sub(r"[:\-.\s]", "", q)
        if re.fullmatch(r"[0-9a-fA-F]{12}", mac_compact):
            qmac = mac_compact.lower()
    user_search = not is_ip and not qmac
    if network:
        arp_rows = db.query("SELECT * FROM arp_table WHERE network_name = ?", (network,))
        mac_rows = db.query("SELECT * FROM mac_table WHERE network_name = ?", (network,))
        assets = {r["device_ip"]: r for r in db.query("SELECT * FROM device_assets WHERE network_name = ?", (network,))}
        lldp_rows = db.query("SELECT * FROM lldp_neighbors WHERE network_name = ?", (network,))
        iface_rows = db.query("SELECT * FROM interface_table WHERE network_name = ?", (network,))
    else:
        arp_rows = db.query("SELECT * FROM arp_table")
        mac_rows = db.query("SELECT * FROM mac_table")
        assets = {r["device_ip"]: r for r in db.query("SELECT * FROM device_assets")}
        lldp_rows = db.query("SELECT * FROM lldp_neighbors")
        iface_rows = db.query("SELECT * FROM interface_table")

    # 设备别名：展示名称优先使用用户填写的中文别名
    alias_map: dict[str, str] = {}
    try:
        for r in db.query("SELECT ip, alias FROM devices WHERE COALESCE(alias, '') <> ''"):
            if r.get("ip") and (r.get("alias") or "").strip():
                alias_map[r["ip"]] = r["alias"].strip()
    except Exception:  # noqa: BLE001
        alias_map = {}

    def _disp(ip: str, fallback: str) -> str:
        return alias_map.get(ip or "") or fallback

    # IP-使用者对应关系与 IPAM 台账：用于按姓名/单位检索以及为定位结果补充使用人信息
    try:
        user_mappings = db.query("SELECT * FROM ip_user_mappings")
    except Exception:  # noqa: BLE001
        user_mappings = []
    try:
        ledger_rows = db.query("SELECT * FROM ip_addresses")
    except Exception:  # noqa: BLE001
        ledger_rows = []

    target_ips: set[str] = set()
    target_macs: set[str] = set()
    if is_ip:
        target_ips.add(q)
    elif qmac:
        target_macs.add(qmac)
    else:
        kw = q.lower()

        def _in_scope(net_val: str) -> bool:
            return (not network) or (not net_val) or net_val == network

        for m in user_mappings:
            if not _in_scope(m.get("network_name") or ""):
                continue
            hay = " ".join(str(m.get(k) or "") for k in
                           ("ip_address", "mac_address", "owner", "org", "phone", "note")).lower()
            if kw in hay:
                if (m.get("ip_address") or "").strip():
                    target_ips.add(m["ip_address"].strip())
                mac_m = normalize_mac(m.get("mac_address") or "")
                # 禁用占位 MAC 不是真实终端标识，不能作为检索条件去匹配全部禁用 IP
                if mac_m and mac_m != _DISABLED_MAC:
                    target_macs.add(mac_m)
        for lr in ledger_rows:
            if network and (lr.get("network_name") or "") != network:
                continue
            hay = " ".join(str(lr.get(k) or "") for k in
                           ("ip_address", "mac_address", "owner", "org", "phone", "hostname", "note")).lower()
            if kw in hay:
                if (lr.get("ip_address") or "").strip():
                    target_ips.add(lr["ip_address"].strip())
                mac_l = normalize_mac(lr.get("mac_address") or "")
                if mac_l and mac_l != _DISABLED_MAC:
                    target_macs.add(mac_l)
        # 限制追踪目标数量，避免宽泛关键字导致查询过慢
        target_ips = set(sorted(target_ips)[:50])
        target_macs = set(sorted(target_macs)[:50])
        if not target_ips and not target_macs:
            return []

    # 纳管设备主机名索引：判断 LLDP 对端是否为已纳管设备
    host_index: dict[str, set[str]] = defaultdict(set)
    net_host_index: dict[tuple[str, str], str] = {}
    for ip_k, a in assets.items():
        net_k = a.get("network_name", "") or ""
        hn = normalize_device_name(a.get("hostname") or "")
        if hn:
            host_index[hn].add(ip_k)
            net_host_index[(net_k, hn)] = ip_k

    # LLDP 邻居映射：本地端口 -> 对端信息（含是否纳管），同端口多条记录合并取更完整信息
    lldp_map: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in lldp_rows:
        loc = _canon_port(r.get("local_interface") or "")
        if not loc or loc == "-":
            continue
        net_r = r.get("network_name", "") or ""
        sw_ip_r = r["device_ip"]
        rname = (r.get("remote_device_name") or "").strip()
        rip = (r.get("remote_ip") or "").strip()
        ndev_ip = ""
        if rip and rip in assets and rip != sw_ip_r:
            ndev_ip = rip
        elif rname:
            hn = normalize_device_name(rname)
            cand = net_host_index.get((net_r, hn), "")
            if not cand:
                ips = host_index.get(hn, set()) - {sw_ip_r}
                cand = sorted(ips)[0] if ips else ""
            if cand and cand != sw_ip_r:
                ndev_ip = cand
        info = {
            "device": rname or rip or "-", "ip": rip,
            "interface": r.get("remote_interface") or "",
            "managed": bool(ndev_ip), "managed_ip": ndev_ip,
        }
        key = (net_r, sw_ip_r, loc)
        prev = lldp_map.get(key)
        if prev is None:
            lldp_map[key] = info
        else:
            if len(info["device"]) > len(prev.get("device") or ""):
                prev["device"] = info["device"]
            if not prev.get("ip") and info.get("ip"):
                prev["ip"] = info["ip"]
            if len(info["interface"]) > len(prev.get("interface") or ""):
                prev["interface"] = info["interface"]
            if not prev.get("managed") and info.get("managed"):
                prev["managed"] = True
                prev["managed_ip"] = ndev_ip

    # 纳管设备之间的 LLDP 邻接图（无向），用于计算各命中设备到网关的拓扑跳数
    net_adj: dict[tuple[str, str], set[str]] = defaultdict(set)
    for (net_r, sw_ip_r, _loc), nb in lldp_map.items():
        if nb.get("managed") and nb.get("managed_ip") and nb["managed_ip"] != sw_ip_r:
            net_adj[(net_r, sw_ip_r)].add(nb["managed_ip"])
            net_adj[(net_r, nb["managed_ip"])].add(sw_ip_r)

    # 设备角色（core / aggregation / access），用于在 LLDP 拓扑不连通时选取组件根节点
    dev_roles: dict[tuple[str, str], str] = {}
    try:
        for r in db.query("SELECT a.network_name, a.device_ip, d.device_type FROM device_assets a "
                          "LEFT JOIN devices d ON d.ip = a.device_ip"):
            dev_roles[(r.get("network_name", "") or "", r["device_ip"])] = (r.get("device_type") or "").lower()
    except Exception:  # noqa: BLE001
        dev_roles = {}

    # 网络配置的根设备：层级与路径判断以根设备为参照
    root_by_network: dict[str, str] = {}
    try:
        for r in db.query("SELECT name, root_ip FROM networks"):
            rip = (r.get("root_ip") or "").strip()
            if rip:
                root_by_network[r.get("name") or ""] = rip
    except Exception:  # noqa: BLE001
        root_by_network = {}

    # 人工补充链路（跨传输电路）也纳入拓扑连通性，使被传输设备隔开的纳管设备可正常计算层级/路径
    try:
        if network:
            manual_rows = db.query("SELECT * FROM manual_links WHERE network_name = ? AND enabled = 1", (network,))
        else:
            manual_rows = db.query("SELECT * FROM manual_links WHERE enabled = 1")
        for m in manual_rows:
            net_m = m.get("network_name", "") or ""
            a_ip = (m.get("a_device_ip") or "").strip()
            b_ip = (m.get("b_device_ip") or "").strip()
            if a_ip and b_ip and a_ip != b_ip and a_ip in assets and b_ip in assets:
                net_adj[(net_m, a_ip)].add(b_ip)
                net_adj[(net_m, b_ip)].add(a_ip)
    except Exception:  # noqa: BLE001
        pass

    hop_cache: dict[tuple[str, str], dict[str, int]] = {}
    depth_cache: dict[tuple[str, str], dict[str, int]] = {}

    def _hop_distance(net_k: str, src_ip: str, dst_ip: str) -> int | None:
        if not src_ip or not dst_ip:
            return None
        key = (net_k, src_ip)
        if key not in hop_cache:
            dist = {src_ip: 0}
            queue = deque([src_ip])
            while queue:
                cur = queue.popleft()
                for nxt in net_adj.get((net_k, cur), ()):
                    if nxt not in dist:
                        dist[nxt] = dist[cur] + 1
                        queue.append(nxt)
            hop_cache[key] = dist
        return hop_cache[key].get(dst_ip)

    def _topology_depths(net_k: str, gw_ip: str) -> dict[str, int]:
        """计算各设备在其纳管 LLDP 连通分量中的层级（根为 0，离根越远越接近接入层）。

        网关所在分量以网关为根；与其他分量未连通时（如缺少部分 LLDP 采集），
        以分量内度数最高的设备（优先 core/aggregation 角色）为根。
        """
        key = (net_k, gw_ip)
        if key in depth_cache:
            return depth_cache[key]
        nodes = [ip_k for ip_k, a in assets.items() if (a.get("network_name", "") or "") == net_k]
        node_set = set(nodes)
        seen: set[str] = set()
        depths: dict[str, int] = {}
        role_score = {"core": 3, "aggregation": 2, "access": 1}
        for start in nodes:
            if start in seen:
                continue
            comp: list[str] = []
            queue = deque([start])
            seen.add(start)
            while queue:
                cur = queue.popleft()
                comp.append(cur)
                for nxt in net_adj.get((net_k, cur), ()):
                    if nxt in node_set and nxt not in seen:
                        seen.add(nxt)
                        queue.append(nxt)
            if gw_ip and gw_ip in comp:
                root = gw_ip
            else:
                root = max(
                    comp,
                    key=lambda ip_k: (
                        sum(1 for n in net_adj.get((net_k, ip_k), ()) if n in node_set),
                        role_score.get(dev_roles.get((net_k, ip_k), ""), 0),
                    ),
                )
            # 网络设置了根设备且与当前分量连通时，优先以根设备为基准计算层级
            configured_root = root_by_network.get(net_k, "")
            if configured_root and configured_root in comp:
                root = configured_root
            depths[root] = 0
            q2 = deque([root])
            while q2:
                cur = q2.popleft()
                for nxt in net_adj.get((net_k, cur), ()):
                    if nxt in node_set and nxt not in depths:
                        depths[nxt] = depths[cur] + 1
                        q2.append(nxt)
        depth_cache[key] = depths
        return depths

    iface_map: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in iface_rows:
        iface_map[(r.get("network_name", ""), r["device_ip"], _canon_port(r.get("name") or ""))] = r

    # 识别被禁用占位 MAC 绑定的 IP：台账绑定占位 MAC，或快照仅观测到占位 MAC，且没有真实 MAC
    def _scoped_ledger(ip: str) -> list[dict[str, Any]]:
        return [l for l in ledger_rows
                if (l.get("ip_address") or "") == ip
                and (not network or (l.get("network_name") or "") in (network, ""))]

    disabled_ips: set[str] = set()
    for ip in target_ips:
        if not ip:
            continue
        bound_disabled = any(normalize_mac(l.get("mac_address") or "") == _DISABLED_MAC
                             for l in _scoped_ledger(ip))
        observed = {normalize_mac(r.get("mac_address") or "") for r in arp_rows
                    if (r.get("ip_address") or "") == ip}
        real_observed = {m for m in observed if m and m != _DISABLED_MAC}
        if not real_observed and (bound_disabled or _DISABLED_MAC in observed):
            disabled_ips.add(ip)

    # 目标 IP 属于纳管网络设备时，不按终端 MAC 泛洪结果定位，改走 LLDP 上联关系
    managed_target_ips = {ip for ip in target_ips if ip in assets}

    matched_arp = []
    for r in arp_rows:
        # 占位 MAC 是禁用标记，不是在线终端，不参与任何接入定位匹配
        if normalize_mac(r.get("mac_address") or "") == _DISABLED_MAC:
            continue
        if is_ip and r["ip_address"] in target_ips:
            if r["ip_address"] in managed_target_ips:
                continue
            if r["ip_address"] in disabled_ips:
                continue
            matched_arp.append(r)
        elif qmac and normalize_mac(r["mac_address"]) == qmac:
            matched_arp.append(r)
        elif user_search and (r["ip_address"] in target_ips
                              or normalize_mac(r["mac_address"] or "") in target_macs):
            if r["ip_address"] in disabled_ips or r["ip_address"] in managed_target_ips:
                continue
            matched_arp.append(r)

    results: list[dict[str, Any]] = []
    seen: set[tuple] = set()

    def add_result(item: dict) -> None:
        key = (item["target_ip"], normalize_mac(item["target_mac"]), item["switch_ip"],
               _canon_port(item["interface"]), item["type"])
        if key not in seen:
            seen.add(key)
            results.append(item)

    # 纳管网络设备：用 LLDP 上联关系给出真实的互联端口，避免被 MAC 表泛洪误判为终端
    for ip in sorted(managed_target_ips):
        dev = assets.get(ip, {})
        host = (dev.get("hostname") or ip).strip()
        net_val = dev.get("network_name") or (network or "")
        role_code = dev_roles.get((net_val, ip), "")
        role = _ROLE_LABELS.get(role_code, role_code or "网络设备")
        tmac = ""
        for r in arp_rows:
            if (r.get("ip_address") or "") != ip:
                continue
            m = normalize_mac(r.get("mac_address") or "")
            if m and m != _DISABLED_MAC:
                tmac = m
                break
        host_key = normalize_device_name(host)
        uplinks: list[dict[str, Any]] = []
        seen_up: set[tuple] = set()
        for r in lldp_rows:
            sw_ip = (r.get("device_ip") or "").strip()
            if not sw_ip or sw_ip == ip:
                continue
            rip = (r.get("remote_ip") or "").strip()
            rname = normalize_device_name(r.get("remote_device_name") or "")
            if rip != ip and (rip or not host_key or rname != host_key):
                continue
            key = (sw_ip, _canon_port(r.get("local_interface") or ""), (r.get("remote_interface") or "").strip())
            if key in seen_up:
                continue
            seen_up.add(key)
            uplinks.append(r)
        if not uplinks:
            add_result({
                "network": net_val, "target_ip": ip,
                "target_mac": format_mac(tmac) if tmac else "",
                "switch_ip": "", "switch_name": "-", "interface": "", "vlan": "",
                "last_seen": dev.get("updated_at", ""), "type": "Managed_Device", "edge_kind": "device",
                "hop_distance": None, "topology_depth": None,
                "is_edge": False, "is_uplink": False, "gateway_port_match": False,
                "mac_types": [],
                "neighbor_device": "", "neighbor_interface": "", "neighbor_ip": "", "neighbor_managed": False,
                "gateway_ip": "", "gateway_name": "",
                "port_desc": "", "port_status": "", "port_speed": "", "port_mode": "",
                "extra": f"该 IP 属于纳管网络设备 {host}（{role}），未找到上联 LLDP 记录，不能按终端接入端口定位",
            })
            continue
        for r in uplinks:
            sw_ip = (r.get("device_ip") or "").strip()
            sw_asset = assets.get(sw_ip, {})
            sw_net = sw_asset.get("network_name") or net_val
            iface = (r.get("local_interface") or "").strip()
            remote_iface = (r.get("remote_interface") or "").strip()
            info = iface_map.get((sw_net, sw_ip, _canon_port(iface)), {})
            add_result({
                "network": sw_net, "target_ip": ip,
                "target_mac": format_mac(tmac) if tmac else "",
                "switch_ip": sw_ip, "switch_name": _disp(sw_ip, sw_asset.get("hostname") or sw_ip),
                "interface": iface, "vlan": str(info.get("vlan") or ""),
                "last_seen": sw_asset.get("updated_at", ""), "type": "Managed_Device", "edge_kind": "device",
                "hop_distance": None, "topology_depth": None,
                "is_edge": False, "is_uplink": True, "gateway_port_match": False,
                "mac_types": [],
                "neighbor_device": host, "neighbor_interface": remote_iface, "neighbor_ip": ip,
                "neighbor_managed": True,
                "gateway_ip": "", "gateway_name": "",
                "port_desc": str(info.get("description") or ""),
                "port_status": " / ".join(x for x in (info.get("phy_status"), info.get("proto_status")) if x),
                "port_speed": str(info.get("speed") or ""),
                "port_mode": str(info.get("mode") or ""),
                "extra": (f"该 IP 属于纳管网络设备 {host}（{role}），"
                          f"{iface or '-'} ⇄ {remote_iface or '-'} 为其上联/互联端口，不是终端接入端口"),
            })

    def mac_hits(mac: str) -> list[dict[str, Any]]:
        """按交换机+端口聚合 MAC 表命中，合并同一端口上的多个 VLAN。"""
        grouped: dict[tuple[str, str], dict[str, Any]] = {}
        for m in mac_rows:
            if not mac or normalize_mac(m.get("mac_address") or "") != mac:
                continue
            iface = (m.get("interface") or "").strip()
            if not iface or iface == "-":
                continue
            dev = m["device_ip"]
            key = (dev, _canon_port(iface))
            g = grouped.setdefault(key, {"device_ip": dev, "interface": iface, "types": set(), "vlans": []})
            mt = (m.get("type") or "").strip()
            if mt:
                g["types"].add(mt)
            v = (m.get("vlan") or "").strip()
            if v and v not in g["vlans"]:
                g["vlans"].append(v)
        return list(grouped.values())

    def _arp_interface(arp: dict[str, Any]) -> str:
        """ARP 接口名；兼容旧版解析把 10GE 接口误写入 vpn_instance 的历史数据。"""
        iface = (arp.get("interface") or "").strip()
        if not iface:
            legacy = (arp.get("vpn_instance") or "").strip()
            if legacy and look_like_interface(legacy):
                iface = legacy
        return iface

    def add_l2(hit: dict[str, Any], target_ip: str, target_mac: str, gw_ip: str, gw_name: str,
               arp_vlan: str, net_hint: str, arp_iface: str = "") -> None:
        sw_ip = hit["device_ip"]
        sw_asset = assets.get(sw_ip, {})
        net = sw_asset.get("network_name") or net_hint or ""
        iface = hit["interface"]
        canon = _canon_port(iface)
        neighbor = lldp_map.get((net, sw_ip, canon))
        is_agg = bool(_AGG_PORT_RE.match(iface))
        nb_managed = bool(neighbor and neighbor.get("managed"))
        is_uplink = is_agg or nb_managed
        # edge_kind: access=无 LLDP 邻居的非聚合口；unmanaged=对端是未纳管设备（纳管范围内最接近终端）；
        #            uplink=与纳管设备互联或聚合口
        if is_uplink:
            edge_kind = "uplink"
        elif neighbor:
            edge_kind = "unmanaged"
        else:
            edge_kind = "access"
        is_edge = edge_kind in ("access", "unmanaged")
        info = iface_map.get((net, sw_ip, canon), {})
        vlans = hit["vlans"]
        av = (arp_vlan or "").strip()
        if av and (not vlans or av in vlans):
            vlan = av
        elif vlans:
            vlan = "/".join(vlans[:3]) + ("…" if len(vlans) > 3 else "")
        else:
            vlan = av
        nb_display = _disp((neighbor or {}).get("managed_ip") or "", (neighbor or {}).get("device") or "")
        extra_parts: list[str] = []
        if edge_kind == "unmanaged" and neighbor:
            extra_parts.append(
                f"端口对端为未纳管设备 {nb_display}"
                + (f" {neighbor.get('interface')}" if neighbor.get("interface") else "")
                + "，终端可能位于该设备之后"
            )
        elif is_uplink:
            if nb_managed and neighbor:
                extra_parts.append(
                    f"与纳管设备 {nb_display}（{neighbor.get('managed_ip') or neighbor.get('ip') or '-'}）互联，判断为上联/互联端口"
                )
            else:
                extra_parts.append("存在 LLDP 邻居或为聚合口，判断为上联/互联端口")
        if hit["types"]:
            extra_parts.append("MAC 类型: " + "/".join(sorted(hit["types"])))
        if info.get("description"):
            extra_parts.append("端口描述: " + str(info["description"]))
        if info.get("mode"):
            extra_parts.append("模式: " + str(info["mode"]))
        add_result({
            "network": net, "target_ip": target_ip, "target_mac": target_mac,
            "switch_ip": sw_ip, "switch_name": _disp(sw_ip, sw_asset.get("hostname") or sw_ip),
            "interface": iface, "vlan": vlan, "last_seen": sw_asset.get("updated_at", ""),
            "type": "L2_Access",
            "edge_kind": edge_kind,
            "hop_distance": _hop_distance(net, gw_ip, sw_ip),
            "topology_depth": _topology_depths(net, gw_ip).get(sw_ip),
            "is_edge": is_edge, "is_uplink": is_uplink,
            "gateway_port_match": bool(gw_ip and sw_ip == gw_ip and arp_iface and canon == _canon_port(arp_iface)),
            "mac_types": sorted(hit["types"]),
            "neighbor_device": nb_display,
            "neighbor_interface": (neighbor or {}).get("interface", ""),
            "neighbor_ip": (neighbor or {}).get("ip", ""),
            "neighbor_managed": nb_managed,
            "gateway_ip": gw_ip, "gateway_name": gw_name,
            "port_desc": str(info.get("description") or ""),
            "port_status": " / ".join(x for x in (info.get("phy_status"), info.get("proto_status")) if x),
            "port_speed": str(info.get("speed") or ""),
            "port_mode": str(info.get("mode") or ""),
            "extra": "；".join(extra_parts),
        })

    for arp in matched_arp:
        mac = normalize_mac(arp.get("mac_address") or "")
        ip = arp["ip_address"]
        gw_ip = arp["device_ip"]
        gw_asset = assets.get(gw_ip, {})
        gw_name = _disp(gw_ip, gw_asset.get("hostname") or gw_ip)
        gw_net = gw_asset.get("network_name", network or "")
        arp_iface = _arp_interface(arp)
        hits = mac_hits(mac)
        for h in hits:
            add_l2(h, ip, arp["mac_address"], gw_ip, gw_name, arp.get("vlan", ""), gw_net, arp_iface)
        if not hits:
            add_result({
                "network": gw_net, "target_ip": ip, "target_mac": arp["mac_address"],
                "switch_ip": gw_ip, "switch_name": gw_name,
                "interface": arp_iface, "vlan": arp.get("vlan", ""),
                "last_seen": gw_asset.get("updated_at", ""),
                "type": "L3_Gateway", "edge_kind": "gateway",
                "hop_distance": 0, "topology_depth": 0,
                "is_edge": False, "is_uplink": False,
                "gateway_port_match": bool(arp_iface),
                "mac_types": [],
                "neighbor_device": "", "neighbor_interface": "", "neighbor_ip": "", "neighbor_managed": False,
                "gateway_ip": gw_ip, "gateway_name": gw_name,
                "port_desc": "", "port_status": "", "port_speed": "", "port_mode": "",
                "extra": f"ARP 类型: {arp.get('type','')}",
            })
    # 被禁用占位 MAC 绑定的 IP：明确标记为已禁用，不伪造网关/接入端口定位
    for ip in sorted(disabled_ips):
        led = next(iter(_scoped_ledger(ip)), {}) or {}
        net_val = (led.get("network_name") or "") or (network or "")
        results.append({
            "network": net_val, "target_ip": ip, "target_mac": "",
            "switch_ip": "", "switch_name": "-", "interface": "", "vlan": "",
            "last_seen": "", "type": "Disabled", "edge_kind": "disabled",
            "hop_distance": None, "topology_depth": None,
            "is_edge": False, "is_uplink": False, "gateway_port_match": False,
            "mac_types": [],
            "neighbor_device": "", "neighbor_interface": "", "neighbor_ip": "", "neighbor_managed": False,
            "gateway_ip": "", "gateway_name": "",
            "port_desc": "", "port_status": "", "port_speed": "", "port_mode": "",
            "extra": "该 IP 已绑定禁用占位 MAC（1111-1111-1111），网络侧处于禁用状态，不作为在线终端定位",
        })

    # 按 MAC 查询（或按使用者检索得到 MAC）且 ARP 无命中：直接用 MAC 表查
    if not matched_arp and target_macs:
        for tmac in sorted(target_macs):
            for h in mac_hits(tmac):
                add_l2(h, "", q if qmac else tmac, "", "", "", network or "")

    def _rank(r: dict[str, Any]) -> tuple:
        if r["type"] == "Managed_Device":
            return (0, 0, 0, 0, 0, r.get("network", ""), r.get("target_ip", ""), r.get("interface", ""))
        if r["type"] == "Disabled":
            return (0, 0, 1, 1, 1, r.get("network", ""), r.get("target_ip", ""), "")
        if r["type"] == "Mapping_Only":
            return (3, 0, 1, 1, 1, r.get("network", ""), r.get("target_ip", ""), r.get("interface", ""))
        if r["type"] == "L3_Gateway":
            return (2, 0, 1, 1, 1, r.get("network", ""), r.get("switch_name", ""), r.get("interface", ""))
        kind = r.get("edge_kind") or ("uplink" if r.get("is_uplink") else "access")
        # 1) 末端候选（接入/未纳管对端）优先于上联/互联端口
        edge_flag = 0 if kind in ("access", "unmanaged") else 1
        # 2) 拓扑层级越深（离根/接入层越近）越优先：从总拓扑看，越靠下的设备越接近终端
        td = r.get("topology_depth")
        depth_key = -(td if isinstance(td, int) and td >= 0 else -1)
        # 3) 同层级：非网关本机命中 > 网关本机命中
        not_gw = 1 if (r.get("gateway_ip") and r.get("switch_ip") == r.get("gateway_ip")) else 0
        # 4) 同设备：直连普通口(access) > 对端未纳管设备(unmanaged) > 上联(uplink)
        kind_rank = {"access": 0, "unmanaged": 1}.get(kind, 2)
        # 5) 其余：网关 ARP 接口一致 > 动态 MAC 学习 > 名称
        gw_match = 0 if r.get("gateway_port_match") else 1
        dynamic = 0 if any(str(t).lower() == "dynamic" for t in (r.get("mac_types") or [])) else 1
        return (edge_flag, depth_key, not_gw, kind_rank, gw_match, dynamic,
                r.get("network", ""), r.get("switch_name", ""), r.get("interface", ""))

    def _lookup_user(net_k: str, ip: str, mac: str) -> dict[str, str]:
        ip = (ip or "").strip()
        mac_n = normalize_mac(mac or "")
        map_row = None
        if ip:
            for key_net in (net_k, ""):
                map_row = next((m for m in user_mappings
                                if (m.get("network_name") or "") == key_net
                                and (m.get("ip_address") or "") == ip), None)
                if map_row:
                    break
        if not map_row and mac_n:
            map_row = next((m for m in user_mappings
                            if normalize_mac(m.get("mac_address") or "") == mac_n
                            and ((not net_k) or (m.get("network_name") or "") in (net_k, ""))), None)
        led_row = None
        if ip:
            led_row = next((l for l in ledger_rows
                            if (l.get("ip_address") or "") == ip
                            and (not net_k or (l.get("network_name") or "") == net_k)), None)
            if not led_row:
                led_row = next((l for l in ledger_rows if (l.get("ip_address") or "") == ip), None)
        map_mac = (map_row or {}).get("mac_address") or ""
        owner = (map_row or {}).get("owner") or (led_row or {}).get("owner") or ""
        org = (map_row or {}).get("org") or (led_row or {}).get("org") or ""
        phone = (map_row or {}).get("phone") or (led_row or {}).get("phone") or ""
        source = ""
        if owner or org or phone:
            if map_row and any((map_row.get(k) or "") for k in ("owner", "org", "phone")):
                source = "mapping"
            else:
                source = "ipam"
        return {
            "owner": owner, "org": org, "user_phone": phone, "user_source": source,
            "mapping_mac": format_mac(map_mac) if map_mac else "",
            "user_note": (map_row or {}).get("note") or (led_row or {}).get("note") or "",
        }

    # 仅有使用者登记（对应关系表 / IPAM 台账）、未在 ARP/MAC 表中定位到接入端口时，补充展示使用者信息
    located_ips = {r.get("target_ip") for r in results if r.get("target_ip")}
    for ip in sorted(target_ips):
        if ip in located_ips:
            continue
        map_row = None
        for key_net in ((network or ""), ""):
            map_row = next((m for m in user_mappings
                            if (m.get("ip_address") or "") == ip
                            and (m.get("network_name") or "") == key_net), None)
            if map_row:
                break
        led_row = next((l for l in ledger_rows
                        if (l.get("ip_address") or "") == ip
                        and (not network or (l.get("network_name") or "") == network)), None)
        if not map_row and not led_row:
            continue
        net_val = (map_row or {}).get("network_name") or (led_row or {}).get("network_name") or (network or "")
        mac_raw = (map_row or {}).get("mac_address") or (led_row or {}).get("mac_address") or ""
        results.append({
            "network": net_val, "target_ip": ip,
            "target_mac": format_mac(mac_raw) if mac_raw else "",
            "switch_ip": "", "switch_name": "-", "interface": "", "vlan": "", "last_seen": "",
            "type": "Mapping_Only", "edge_kind": "mapping",
            "hop_distance": None, "topology_depth": None,
            "is_edge": False, "is_uplink": False, "gateway_port_match": False,
            "mac_types": [],
            "neighbor_device": "", "neighbor_interface": "", "neighbor_ip": "", "neighbor_managed": False,
            "gateway_ip": "", "gateway_name": "",
            "port_desc": "", "port_status": "", "port_speed": "", "port_mode": "",
            "extra": "仅有使用者登记，未在 ARP / MAC 表中定位到接入端口",
        })

    for r in results:
        r.update(_lookup_user(r.get("network") or "", r.get("target_ip") or "", r.get("target_mac") or ""))
        r["root_ip"] = root_by_network.get(r.get("network") or "", "")
        score, label = _confidence(r)
        r["confidence"] = score
        r["confidence_label"] = label
        r["last_seen_label"] = _fresh_label(r.get("last_seen"))

    results.sort(key=_rank)
    return results


# ============ VLAN ============
def _vlan_contains(vlan_str: str, target: int) -> bool:
    if not vlan_str:
        return False
    s = re.sub(r"\([^)]*\)", " ", vlan_str)  # 去掉 (PVID) 等标记
    s = s.replace(",", " ").replace("到", "to")
    s = re.sub(r"(\d+)\s*(?:to|-)\s*(\d+)", r"\1-\2", s)
    for token in s.split():
        if "-" in token:
            try:
                a, b = token.split("-", 1)
                if int(a) <= target <= int(b):
                    return True
            except ValueError:
                continue
        else:
            try:
                if int(token) == target:
                    return True
            except ValueError:
                continue
    return False


def vlan_distribution(network: str | None, vlan_id: int) -> dict[str, Any]:
    if network:
        rows = db.query("SELECT * FROM interface_table WHERE network_name = ? AND vlan IS NOT NULL AND vlan != ''", (network,))
        assets = {r["device_ip"]: r for r in db.query("SELECT * FROM device_assets WHERE network_name = ?", (network,))}
    else:
        rows = db.query("SELECT * FROM interface_table WHERE vlan IS NOT NULL AND vlan != ''")
        assets = {r["device_ip"]: r for r in db.query("SELECT * FROM device_assets")}
    devices: set[str] = set()
    links: list[dict] = []
    for r in rows:
        if _vlan_contains(r.get("vlan", ""), vlan_id):
            devices.add(r["device_ip"])
            links.append({
                "device_ip": r["device_ip"],
                "device": assets.get(r["device_ip"], {}).get("hostname", r["device_ip"]),
                "interface": r["name"], "mode": r.get("mode", ""), "vlan": r.get("vlan", ""),
            })
    return {"vlan": vlan_id, "devices": sorted(devices), "links": links}


# ============ STP ============
def stp_topology(network: str | None) -> list[dict]:
    if network:
        rows = db.query("SELECT * FROM stp_table WHERE network_name = ?", (network,))
        assets = {r["device_ip"]: r for r in db.query("SELECT * FROM device_assets WHERE network_name = ?", (network,))}
    else:
        rows = db.query("SELECT * FROM stp_table")
        assets = {r["device_ip"]: r for r in db.query("SELECT * FROM device_assets")}
    for r in rows:
        r["device"] = assets.get(r["device_ip"], {}).get("hostname", r["device_ip"])
        r["blocking"] = (r.get("state") or "").lower() in ("discarding", "blocking", "blk")
    return rows


# ============ 路径追踪 ============
class PathTracer:
    def __init__(self, network: str):
        self.network = network
        self.assets: dict[str, dict] = {r["device_ip"]: r for r in
                                        db.query("SELECT * FROM device_assets WHERE network_name = ?", (network,))}
        self.lldp = db.query("SELECT * FROM lldp_neighbors WHERE network_name = ?", (network,))
        self.arp = db.query("SELECT * FROM arp_table WHERE network_name = ?", (network,))
        self.mac = db.query("SELECT * FROM mac_table WHERE network_name = ?", (network,))
        self.routes = db.query("SELECT * FROM route_table WHERE network_name = ?", (network,))
        self.by_hostname: dict[str, str] = {}
        for ip, a in self.assets.items():
            k = normalize_device_name(a.get("hostname", ""))
            if k:
                self.by_hostname[k] = ip

    # --- 基础查询 ---
    def _dev_type(self, ip: str) -> str:
        a = self.assets.get(ip, {})
        model = (a.get("model") or "").lower()
        name = (a.get("hostname") or "").lower()
        role = topo.infer_role(a.get("hostname", ""), a.get("vendor", ""), a.get("model", ""))
        if role in ("router", "firewall") or "router" in model or "firewall" in model or "ar" in model[:3]:
            return "router"
        return "switch"

    def _resolve_remote(self, row: dict) -> str:
        rip = (row.get("remote_ip") or "").strip()
        if rip and rip in self.assets:
            return rip
        rn = normalize_device_name(row.get("remote_device_name") or "")
        if rn and rn in self.by_hostname:
            return self.by_hostname[rn]
        return rip

    def _find_lldp(self, device_ip: str, interface: str) -> dict | None:
        norm = normalize_interface(interface)
        rows = [r for r in self.lldp if r["device_ip"] == device_ip]
        for r in rows:
            if normalize_interface(r["local_interface"]) == norm:
                return r
        return None

    def _arp_mac(self, device_ip: str, ip: str) -> str:
        for r in self.arp:
            if r["device_ip"] == device_ip and r["ip_address"] == ip:
                return r["mac_address"]
        # 任意设备 ARP
        for r in self.arp:
            if r["ip_address"] == ip:
                return r["mac_address"]
        return ""

    def _mac_interface(self, device_ip: str, mac: str) -> str:
        target = normalize_mac(mac)
        if not target:
            return ""
        for r in self.mac:
            if r["device_ip"] == device_ip and normalize_mac(r["mac_address"]) == target:
                return r["interface"]
        return ""

    def _find_gateway(self, ip: str) -> str | None:
        best_ip, best_len = None, -1
        for r in self.routes:
            proto = (r.get("proto") or "").lower()
            if proto != "direct":
                continue
            net = f"{r['dest_network']}/{r['mask']}" if r.get("mask") else r["dest_network"]
            if not in_subnet(ip, net):
                continue
            try:
                plen = int(r["mask"]) if r.get("mask") else 32
            except ValueError:
                plen = 32
            if plen > best_len:
                best_len, best_ip = plen, r["device_ip"]
        if best_ip:
            return best_ip
        for r in self.arp:
            if r["ip_address"] == ip:
                return r["device_ip"]
        return None

    def _lookup_route(self, device_ip: str, dst_ip: str) -> dict | None:
        routes = self._lookup_routes(device_ip, dst_ip)
        return routes[0] if routes else None

    def _lookup_routes(self, device_ip: str, dst_ip: str) -> list[dict]:
        """返回最长前缀匹配下的所有路由（用于发现等价多路径 ECMP 备选下一跳）。"""
        matched: list[tuple[int, int, int, dict]] = []
        for r in self.routes:
            if r["device_ip"] != device_ip:
                continue
            net = f"{r['dest_network']}/{r['mask']}" if r.get("mask") else r["dest_network"]
            if not in_subnet(dst_ip, net):
                continue
            try:
                plen = int(r["mask"]) if r.get("mask") else 32
            except ValueError:
                plen = 32
            try:
                pre = int(r.get("pre") or 0)
            except (TypeError, ValueError):
                pre = 0
            try:
                cost = int(r.get("cost") or 0)
            except (TypeError, ValueError):
                cost = 0
            matched.append((plen, -pre, -cost, r))
        if not matched:
            return []
        best_plen = max(m[0] for m in matched)
        same = [m for m in matched if m[0] == best_plen]
        best_pre = max(m[1] for m in same)
        best_cost = max(m[2] for m in same if m[1] == best_pre)
        return [m[3] for m in same if m[1] == best_pre and m[2] >= best_cost]

    def _build_mac_chain(self, mac: str) -> list[dict]:
        target = normalize_mac(mac)
        if not target:
            return []
        ports: dict[str, str] = {}
        for r in self.mac:
            if normalize_mac(r["mac_address"]) != target:
                continue
            dev = r["device_ip"]
            if dev not in self.assets:
                continue
            ports.setdefault(dev, r["interface"])
        if not ports:
            return []
        all_nodes = set(ports.keys())
        adj: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
        children: set[str] = set()
        for dev, iface in ports.items():
            nb = self._find_lldp(dev, iface)
            if not nb:
                continue
            remote_ip = self._resolve_remote(nb)
            if remote_ip in all_nodes and remote_ip != dev:
                adj[dev].append((remote_ip, nb["local_interface"], nb["remote_interface"]))
                children.add(remote_ip)
        roots = [n for n in all_nodes if n not in children] or [next(iter(all_nodes))]

        def dfs(node: str, visited: set[str]) -> list[dict]:
            info = self.assets.get(node, {})
            node_data = {
                "ip": node, "device": info.get("hostname") or node, "type": self._dev_type(node),
                "mac_entry_interface": ports.get(node, ""),
            }
            best_sub: list[dict] = []
            best_down = ""
            best_up = ""
            for child, local_if, remote_if in adj.get(node, []):
                if child in visited:
                    continue
                sub = dfs(child, visited | {child})
                if len(sub) > len(best_sub):
                    best_sub, best_down, best_up = sub, local_if, remote_if
            if best_sub:
                node_data["downlink_interface"] = best_down
                best_sub[0]["uplink_interface"] = best_up
                return [node_data] + best_sub
            # Ghost 末端推断
            iface = ports.get(node, "")
            nb = self._find_lldp(node, iface) if iface else None
            if nb:
                rip = self._resolve_remote(nb) or (nb.get("remote_ip") or "").strip()
                rname = nb.get("remote_device_name") or rip
                asset = self.assets.get(rip)
                if asset and asset.get("hostname"):
                    rname = asset["hostname"]
                if not rip or rip not in all_nodes:
                    node_data["downlink_interface"] = iface
                    return [node_data, {
                        "ip": rip, "device": rname, "type": self._dev_type(rip) if asset else "switch",
                        "uplink_interface": nb.get("remote_interface", ""),
                        "downlink_interface": None, "status": "LLDP 推断",
                    }]
            return [node_data]

        best: list[dict] = []
        for root in roots:
            chain = dfs(root, {root})
            if len(chain) > len(best):
                best = chain
        return best

    def trace(self, src_ip: str, dst_ip: str, include_reverse: bool = True) -> dict[str, Any]:
        forward = self._trace_one(src_ip, dst_ip)
        forward["reverse_hops"] = []
        forward["reverse_found"] = False
        forward["asymmetric"] = False
        if include_reverse:
            try:
                reverse = self._trace_one(dst_ip, src_ip)
                forward["reverse_hops"] = reverse.get("hops", [])
                forward["reverse_found"] = bool(reverse.get("found"))
                f_seq = [h.get("ip") for h in forward.get("hops", []) if h.get("type") != "host" and h.get("ip")]
                r_seq = [h.get("ip") for h in forward["reverse_hops"] if h.get("type") != "host" and h.get("ip")]
                forward["asymmetric"] = bool(f_seq and r_seq and f_seq != list(reversed(r_seq)))
            except Exception:  # noqa: BLE001
                pass
        forward["ecmp_count"] = sum(len(h.get("ecmp_alternatives") or []) for h in forward.get("hops", []))
        return forward

    def _trace_one(self, src_ip: str, dst_ip: str) -> dict[str, Any]:
        hops: list[dict] = []
        notes: list[str] = []
        src_gw = self._find_gateway(src_ip)
        dst_gw = self._find_gateway(dst_ip)
        src_mac = self._arp_mac(src_gw, src_ip) if src_gw else self._arp_mac("", src_ip)
        dst_mac = self._arp_mac(dst_gw, dst_ip) if dst_gw else self._arp_mac("", dst_ip)
        if not src_mac:
            notes.append(f"未在 ARP 表中找到源地址 {src_ip} 的 MAC")
        if not dst_mac:
            notes.append(f"未在 ARP 表中找到目的地址 {dst_ip} 的 MAC")

        src_chain_down = self._build_mac_chain(src_mac) if src_mac else []
        dst_chain_down = self._build_mac_chain(dst_mac) if dst_mac else []
        src_chain: list[dict] = []
        for node in reversed(src_chain_down):
            src_chain.append({
                "device": node["device"], "ip": node["ip"], "type": node.get("type", "switch"),
                "interface": node.get("uplink_interface"),
                "ingress_interface": node.get("downlink_interface"),
                "status": "L2 源侧链路",
            })
        for i in range(len(src_chain) - 1):
            src_chain[i]["next_ingress_interface"] = src_chain[i + 1].get("ingress_interface")

        dst_chain: list[dict] = []
        for node in dst_chain_down:
            dst_chain.append({
                "device": node["device"], "ip": node["ip"], "type": node.get("type", "switch"),
                "interface": node.get("downlink_interface"),
                "ingress_interface": node.get("uplink_interface"),
                "status": "L2 目的侧链路",
            })
        for i in range(len(dst_chain) - 1):
            dst_chain[i]["next_ingress_interface"] = dst_chain[i + 1].get("ingress_interface")

        src_host = {"device": "源主机", "ip": src_ip, "mac": src_mac, "type": "host", "interface": None}
        dst_host = {"device": "目的主机", "ip": dst_ip, "mac": dst_mac, "type": "host", "interface": None}
        if src_chain:
            src_host["next_ingress_interface"] = src_chain[0].get("ingress_interface")
        path: list[dict] = [src_host] + src_chain
        merged = False

        # 1) 同一台边缘交换机本地交换
        if src_chain and dst_chain:
            src_edge, dst_edge = src_chain[0], dst_chain[-1]
            same = (src_edge["ip"] and src_edge["ip"] == dst_edge["ip"]) or (
                src_edge["device"] and src_edge["device"] == dst_edge["device"])
            if same:
                node = dict(src_edge)
                node["interface"] = dst_edge.get("interface")
                node["status"] = "L2 本地交换"
                path = [src_host, node]
                merged = True

        # 2) L2 交集合并
        if not merged and src_chain and dst_chain:
            for i, sn in enumerate(src_chain):
                j = next((k for k, dn in enumerate(dst_chain)
                          if (dn["ip"] and dn["ip"] == sn["ip"]) or
                          (not sn["ip"] and dn["device"] == sn["device"])), None)
                if j is not None:
                    inter = dict(sn)
                    inter["interface"] = dst_chain[j].get("interface")
                    inter["status"] = "L2 桥接"
                    final = src_chain[:i] + [inter] + dst_chain[j + 1:]
                    path = [src_host] + final
                    merged = True
                    break

        # 3) 三层路由桥接
        if not merged:
            start_ip = src_chain[-1]["ip"] if src_chain else (src_gw or src_ip)
            target_ip = dst_chain[0]["ip"] if dst_chain else (dst_gw or dst_ip)
            curr = start_ip
            visited: set[str] = set()
            l3_path: list[dict] = []
            for _ in range(16):
                if curr in visited or not curr:
                    break
                visited.add(curr)
                if curr in (target_ip, dst_ip) or (dst_chain and curr == dst_chain[0]["ip"]):
                    break
                route = self._lookup_route(curr, dst_ip)
                if not route:
                    break
                info = self.assets.get(curr, {})
                next_hop = route.get("next_hop") or ""
                next_ip = next_hop if next_hop in self.assets else next_hop
                hop = {
                    "device": info.get("hostname") or curr, "ip": curr,
                    "type": self._dev_type(curr) if info else "router",
                    "interface": route.get("interface", ""), "next_hop": next_hop,
                    "status": "L3 路由",
                }
                # 等价多路径（ECMP）：记录同一路由下的其他下一跳，供拓扑与分析展示
                alt: list[dict[str, str]] = []
                seen_nh = {next_hop or ""}
                for r2 in self._lookup_routes(curr, dst_ip):
                    nh2 = r2.get("next_hop") or ""
                    if nh2 and nh2 not in seen_nh and nh2.lower() not in ("direct", "0.0.0.0"):
                        seen_nh.add(nh2)
                        alt.append({"next_hop": nh2, "interface": r2.get("interface", "")})
                if alt:
                    hop["ecmp_alternatives"] = alt
                if not l3_path or l3_path[-1]["ip"] != curr:
                    l3_path.append(hop)
                if not next_hop or next_hop == curr:
                    break
                nb = self._find_lldp(curr, route.get("interface", ""))
                if nb:
                    hop["next_ingress_interface"] = nb.get("remote_interface", "")
                curr = next_ip
                if route.get("interface", "").upper().startswith(("NULL", "INLOOP", "LOOP")):
                    break
            if l3_path:
                if path and path[-1]["ip"] == l3_path[0]["ip"]:
                    path[-1]["interface"] = l3_path[0].get("interface")
                    path[-1]["status"] = (path[-1].get("status") or "") + " / L3 起点"
                    l3_path = l3_path[1:]
                path.extend(l3_path)
            if dst_chain:
                if path and path[-1]["ip"] == dst_chain[0]["ip"]:
                    path[-1]["interface"] = dst_chain[0].get("interface")
                    dst_chain = dst_chain[1:]
                path.extend(dst_chain)

        path.append(dst_host)
        # 补齐 next_ingress_interface
        for i in range(len(path) - 1):
            if not path[i].get("next_ingress_interface") and path[i + 1].get("ingress_interface"):
                path[i]["next_ingress_interface"] = path[i + 1]["ingress_interface"]

        for i, h in enumerate(path, 1):
            h["step"] = i
            h["ingress_interface"] = h.get("ingress_interface")
        return {
            "network": self.network, "src_ip": src_ip, "dst_ip": dst_ip,
            "found": len(path) > 2,
            "message": "；".join(notes) if notes else ("" if len(path) > 2 else "未找到完整路径（可能缺少网关/ARP/MAC/LLDP 数据）"),
            "hops": path,
        }


# ============ 拓扑体检（环路 / 单点故障 / 冗余） ============
def _simple_graph(graph: dict) -> tuple[dict[str, set[str]], dict[tuple[str, str], int]]:
    adj: dict[str, set[str]] = defaultdict(set)
    pair_count: dict[tuple[str, str], int] = defaultdict(int)
    for e in graph.get("edges", []):
        a, b = e["source"], e["target"]
        pair_count[tuple(sorted((a, b)))] += 1
        adj[a].add(b)
        adj[b].add(a)
    return adj, pair_count


def audit(network: str) -> dict[str, Any]:
    graph = topo.build_graph(network)
    nodes = {n["id"]: n for n in graph["nodes"]}
    adj, pair_count = _simple_graph(graph)

    # 1) 并行链路（冗余）
    parallel = [{"a": nodes.get(a, {}).get("label", a), "b": nodes.get(b, {}).get("label", b), "count": c,
                 "a_id": a, "b_id": b} for (a, b), c in pair_count.items() if c > 1]

    # 2) 环路（DFS 找 back edge）
    cycles: list[list[str]] = []
    state: dict[str, int] = {}
    stack: list[str] = []

    def dfs(u: str, parent: str | None):
        state[u] = 1
        stack.append(u)
        for v in sorted(adj.get(u, ())):
            if state.get(v, 0) == 0:
                dfs(v, u)
            elif state.get(v) == 1 and v != parent:
                try:
                    idx = stack.index(v)
                    cyc = stack[idx:] + [v]
                    cycles.append(list(cyc))
                except ValueError:
                    pass
        stack.pop()
        state[u] = 2

    for n in nodes:
        if state.get(n, 0) == 0:
            dfs(n, None)

    # 3) 桥与割点（Tarjan，忽略并行边确保并行链路仍判为冗余）
    disc: dict[str, int] = {}
    low: dict[str, int] = {}
    bridges: list[tuple[str, str]] = []
    articulations: set[str] = set()
    timer = [0]

    def tarjan(u: str, parent: str | None):
        disc[u] = low[u] = timer[0]
        timer[0] += 1
        children = 0
        for v in adj.get(u, ()):
            if v == parent and pair_count.get(tuple(sorted((u, v))), 0) <= 1:
                continue
            if v not in disc:
                children += 1
                tarjan(v, u)
                low[u] = min(low[u], low[v])
                if low[v] > disc[u]:
                    bridges.append((u, v))
                if parent is not None and low[v] >= disc[u]:
                    articulations.add(u)
            elif v != parent:
                low[u] = min(low[u], disc[v])
        if parent is None and children > 1:
            articulations.add(u)

    for n in nodes:
        if n not in disc:
            tarjan(n, None)

    # 4) 其它发现
    isolated = [n["label"] for n in graph["nodes"] if n["managed"] and n.get("degree", 0) == 0]
    unmanaged = [n["label"] for n in graph["nodes"] if not n["managed"]]

    # 环路链路端口索引：用于在发现项中标出环路经过的具体端口，并支持拓扑高亮
    edges_by_pair: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for e in graph.get("edges", []):
        key = tuple(sorted((e.get("source", ""), e.get("target", ""))))
        edges_by_pair[key].append(e)

    findings: list[dict[str, Any]] = []
    for c in cycles:
        if len(c) <= 2:
            continue
        cycle_links: list[dict[str, Any]] = []
        hops: list[str] = []
        for i in range(len(c) - 1):
            u, v = c[i], c[i + 1]
            u_label = nodes.get(u, {}).get("label", u)
            v_label = nodes.get(v, {}).get("label", v)
            pair_edges = edges_by_pair.get(tuple(sorted((u, v))), [])
            e = next((x for x in pair_edges if x.get("mutual")), pair_edges[0] if pair_edges else None)
            if e is not None:
                if e.get("source") == u:
                    u_port, v_port = e.get("sourcePort") or "", e.get("targetPort") or ""
                else:
                    u_port, v_port = e.get("targetPort") or "", e.get("sourcePort") or ""
                hops.append(f"{u_label}[{u_port or '端口未知'}] ↔ {v_label}[{v_port or '端口未知'}]")
                cycle_links.append({"src": u_label, "dst": v_label, "srcPort": u_port, "dstPort": v_port,
                                    "bidirectional": True})
            else:
                hops.append(f"{u_label} ↔ {v_label}")
        findings.append({
            "severity": "warning", "type": "loop", "title": "存在环路/冗余路径",
            "detail": "；".join(hops),
            "nodes": [nodes.get(x, {}).get("label", x) for x in c[:-1]],
            "links": cycle_links,
        })
    # 单链路仅为拓扑统计信息（接入树等场景属正常结构），不作为告警/发现项
    for a in articulations:
        if adj.get(a):
            findings.append({
                "severity": "info", "type": "spof_node", "title": "关键节点（割点）",
                "detail": f"{nodes.get(a, {}).get('label', a)} 失效会导致网络分裂",
                "nodes": [nodes.get(a, {}).get("label", a)],
            })
    for p in parallel:
        findings.append({
            "severity": "info", "type": "redundant_links", "title": "多链路冗余/聚合",
            "detail": f"{p['a']} ↔ {p['b']} 之间存在 {p['count']} 条链路",
            "nodes": [p["a"], p["b"]],
        })
    for n in isolated:
        findings.append({"severity": "info", "type": "isolated", "title": "孤立设备",
                         "detail": f"{n} 未发现任何 LLDP 邻居", "nodes": [n]})

    severity_rank = {"critical": 3, "warning": 2, "info": 1}
    findings.sort(key=lambda f: -severity_rank.get(f["severity"], 0))
    return {
        "network": network,
        "stats": graph["stats"],
        "summary": {
            "cycles": len([c for c in cycles if len(c) > 2]),
            "bridges": len(bridges),
            "articulations": len(articulations),
            "redundantPairs": len(parallel),
            "isolated": len(isolated),
            "unmanaged": len(unmanaged),
        },
        "parallelLinks": parallel,
        "cycles": [[nodes.get(x, {}).get("label", x) for x in c] for c in cycles if len(c) > 2],
        "bridges": [{"a": nodes.get(a, {}).get("label", a), "b": nodes.get(b, {}).get("label", b)} for a, b in bridges],
        "articulations": [nodes.get(a, {}).get("label", a) for a in articulations],
        "isolated": isolated,
        "unmanaged": unmanaged,
        "findings": findings,
    }


def network_overview() -> list[dict[str, Any]]:
    """总览：每个网络的关键指标（按常用度排序：归属设备多、已解析多的在前，default 最后）。"""
    nets = db.query(
        "SELECT DISTINCT network_name FROM device_assets UNION SELECT DISTINCT name FROM networks"
    )
    raw_names = {r.get("network_name") or r.get("name") for r in nets if (r.get("network_name") or r.get("name"))}
    names = db.sort_network_names(raw_names)
    result = []
    for name in names:
        assets = db.query_one("SELECT COUNT(*) AS c FROM device_assets WHERE network_name = ?", (name,))["c"]
        lldp = db.query_one("SELECT COUNT(*) AS c FROM lldp_neighbors WHERE network_name = ?", (name,))["c"]
        arp = db.query_one("SELECT COUNT(*) AS c FROM arp_table WHERE network_name = ?", (name,))["c"]
        mac = db.query_one("SELECT COUNT(*) AS c FROM mac_table WHERE network_name = ?", (name,))["c"]
        last_parsed = db.query_one(
            "SELECT MAX(updated_at) AS t FROM device_assets WHERE network_name = ?", (name,)
        )["t"] or ""
        net_row = db.query_one(
            "SELECT id, description, root_ip FROM networks WHERE name = ?", (name,)
        ) or {}
        result.append({"network": name, "id": net_row.get("id"),
                       "description": net_row.get("description") or "",
                       "root_ip": (net_row.get("root_ip") or "").strip(),
                       "devices": assets, "lldp": lldp, "arp": arp, "mac": mac,
                       "last_parsed": last_parsed})
    return result
