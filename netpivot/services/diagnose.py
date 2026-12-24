"""一键排障向导：针对 IP / MAC / 设备名生成可视化诊断步骤与结论。"""
from __future__ import annotations

import re
from collections import deque
from typing import Any

from .. import db
from ..core import analysis
from ..core import topology as topo
from ..core.normalizer import format_mac, is_valid_ipv4, normalize_interface, normalize_mac
from . import ipam

_STATUS_RANK = {"fail": 3, "warn": 2, "ok": 1, "info": 0}


def _step(key: str, title: str, status: str, detail: str, evidence: list[str] | None = None,
          suggestion: str = "") -> dict[str, Any]:
    return {"key": key, "title": title, "status": status, "detail": detail,
            "evidence": evidence or [], "suggestion": suggestion}


def _worst(steps: list[dict[str, Any]]) -> str:
    worst = "info"
    for s in steps:
        if _STATUS_RANK.get(s["status"], 0) > _STATUS_RANK.get(worst, 0):
            worst = s["status"]
    return worst


def _resolve_network(q: str, qmac: str, network: str) -> str:
    if network:
        return network
    if is_valid_ipv4(q):
        row = db.query_one("SELECT network_name FROM arp_table WHERE ip_address = ? LIMIT 1", (q,))
        if row:
            return row["network_name"]
        row = db.query_one("SELECT network_name FROM ip_addresses WHERE ip_address = ? LIMIT 1", (q,))
        if row:
            return row["network_name"]
    if qmac:
        row = db.query_one(
            "SELECT network_name FROM arp_table WHERE lower(replace(replace(replace(mac_address,'-',''),':',''),'.','')) LIKE ? LIMIT 1",
            (f"%{qmac[-4:]}%",),
        )
        if row:
            return row["network_name"]
        row = db.query_one("SELECT network_name FROM mac_table WHERE mac_address LIKE ? LIMIT 1", (f"%{qmac[-4:]}%",))
        if row:
            return row["network_name"]
    return ""


def _bfs_path(network: str, src_ip: str, src_name: str, dst_ip: str, dst_name: str) -> dict[str, Any] | None:
    try:
        graph = topo.build_graph(network)
    except Exception:  # noqa: BLE001
        return None
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])

    def find(ip: str, name: str) -> dict[str, Any] | None:
        if ip:
            m = next((n for n in nodes if n.get("ip") == ip), None)
            if m:
                return m
        if name:
            low = name.strip().lower()
            return next((n for n in nodes if (n.get("label") or "").strip().lower() == low), None)
        return None

    src = find(src_ip, src_name)
    dst = find(dst_ip, dst_name)
    if not dst:
        return None
    if not src:
        return {"found": False, "reason": "未找到网关设备节点", "nodes": [], "edges": []}
    if src["id"] == dst["id"]:
        return {"found": True, "same": True, "nodes": [{"label": src.get("label"), "ip": src.get("ip", "")}], "edges": []}
    adj: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for e in edges:
        adj.setdefault(e["source"], []).append((e["target"], e))
        adj.setdefault(e["target"], []).append((e["source"], e))
    prev: dict[str, tuple[str, dict[str, Any]] | None] = {src["id"]: None}
    queue = deque([src["id"]])
    while queue:
        cur = queue.popleft()
        if cur == dst["id"]:
            break
        for nxt, edge in adj.get(cur, []):
            if nxt not in prev:
                prev[nxt] = (cur, edge)
                queue.append(nxt)
    if dst["id"] not in prev:
        return {"found": False, "reason": "网关与接入交换机之间未找到 LLDP 路径", "nodes": [], "edges": []}
    by_id = {n["id"]: n for n in nodes}
    ids: list[str] = []
    edge_list: list[dict[str, Any]] = []
    cur = dst["id"]
    while cur is not None:
        ids.append(cur)
        step = prev.get(cur)
        if step is None:
            break
        parent, edge = step
        edge_list.append(edge)
        cur = parent
    ids.reverse()
    edge_list.reverse()
    return {
        "found": True, "same": False,
        "nodes": [{"id": i, "label": by_id[i].get("label"), "ip": by_id[i].get("ip", ""),
                   "role": by_id[i].get("role", "")} for i in ids],
        "edges": [{"source": e.get("source"), "target": e.get("target"),
                   "sourcePort": e.get("sourcePort", ""), "targetPort": e.get("targetPort", "")} for e in edge_list],
        "hops": len(ids) - 1,
    }


def _diagnose_device(network: str, device_ip: str, asset: dict[str, Any], query: str) -> dict[str, Any]:
    steps: list[dict[str, Any]] = []
    hostname = asset.get("hostname") or device_ip
    steps.append(_step(
        "asset", "设备资产与快照", "ok",
        f"{hostname}（{device_ip}）{asset.get('vendor') or '-'} {asset.get('model') or '-'}，"
        f"软件版本 {asset.get('software_version') or '-'}，最近解析 {asset.get('updated_at') or '-'}",
        [f"序列号：{asset.get('serial_number') or '-'}", f"运行时间：{asset.get('uptime') or '-'}"],
    ))
    ifaces = db.query(
        "SELECT * FROM interface_table WHERE network_name = ? AND device_ip = ?", (network, device_ip)
    )
    up = [r for r in ifaces if (r.get("phy_status") or "").lower() in ("up", "connected")]
    down = [r for r in ifaces if (r.get("phy_status") or "").lower() in ("down", "disabled", "notconnect", "administratively down")]
    if not ifaces:
        steps.append(_step("ports", "端口状态", "info", "该设备暂无接口快照数据",
                           suggestion="可重新采集该设备快照（确认命令模板包含接口概览）"))
    elif not up:
        steps.append(_step("ports", "端口状态", "fail", f"采集到 {len(ifaces)} 个接口，但没有任何 UP 端口",
                           [f"{r.get('name')} {r.get('phy_status')}" for r in down[:8]],
                           suggestion="检查设备是否刚重启、上联是否断开或采集数据是否异常"))
    else:
        high = [r for r in ifaces if max(float(r.get("in_util") or 0), float(r.get("out_util") or 0)) >= 80]
        errs = [r for r in ifaces if int(r.get("in_errors") or 0) + int(r.get("out_errors") or 0) > 0]
        st = "warn" if (down or high or errs) else "ok"
        detail = f"接口 {len(ifaces)} 个：UP {len(up)}，DOWN {len(down)}"
        if high:
            detail += f"，高负载 {len(high)}"
        if errs:
            detail += f"，有错包 {len(errs)}"
        ev = [f"{r.get('name')} {r.get('phy_status')}/{r.get('proto_status')} {r.get('description') or ''}".strip()
              for r in (down + high + errs)[:10]]
        steps.append(_step("ports", "端口状态", st, detail, ev,
                           "检查 DOWN 端口是否符合预期，关注高负载与错包端口" if st == "warn" else ""))
    lldp = db.query("SELECT * FROM lldp_neighbors WHERE network_name = ? AND device_ip = ?", (network, device_ip))
    if lldp:
        steps.append(_step("lldp", "LLDP 邻居", "ok", f"发现 {len(lldp)} 条 LLDP 邻居记录",
                           [f"{r.get('local_interface')} → {r.get('remote_device_name')} ({r.get('remote_interface')})"
                            for r in lldp[:10]]))
    else:
        steps.append(_step("lldp", "LLDP 邻居", "warn", "未发现 LLDP 邻居记录",
                           suggestion="确认 LLDP 是否启用，或该设备是否为边缘/未纳管对端"))
    stp_rows = db.query("SELECT * FROM stp_table WHERE network_name = ? AND device_ip = ?", (network, device_ip))
    blocking = [r for r in stp_rows if (r.get("state") or "").lower() in ("discarding", "blocking", "blk")]
    if blocking:
        steps.append(_step("stp", "生成树状态", "warn", f"存在 {len(blocking)} 个 STP 阻塞端口（正常冗余保护，也可能影响转发）",
                           [f"{r.get('interface')} {r.get('role')} {r.get('state')} VLAN {r.get('vlan')}" for r in blocking[:10]],
                           "确认阻塞端口是否为预期的冗余链路；若业务不通可排查 STP 拓扑与根桥"))
    elif stp_rows:
        steps.append(_step("stp", "生成树状态", "ok", f"STP 记录 {len(stp_rows)} 条，未发现阻塞端口"))
    else:
        steps.append(_step("stp", "生成树状态", "info", "未采集到 STP 数据"))
    routes = db.query("SELECT * FROM route_table WHERE network_name = ? AND device_ip = ?", (network, device_ip))
    default_routes = [r for r in routes if str(r.get("dest_network") or "") in ("0.0.0.0", "0.0.0.0/0")]
    if default_routes:
        steps.append(_step("route", "路由表", "ok", f"路由 {len(routes)} 条，存在默认路由 {len(default_routes)} 条",
                           [f"默认路由 → {r.get('next_hop') or '直连'} 接口 {r.get('interface') or '-'}" for r in default_routes[:4]]))
    elif routes:
        steps.append(_step("route", "路由表", "info", f"路由 {len(routes)} 条，未发现默认路由", suggestion="如为三层出口/汇聚设备，请确认默认路由配置"))
    else:
        steps.append(_step("route", "路由表", "info", "未采集到路由表数据"))
    open_alerts = db.query(
        "SELECT * FROM alerts WHERE status IN ('open','acked') AND (object_id = ? OR detail LIKE ? OR title LIKE ?) ORDER BY id DESC LIMIT 5",
        (device_ip, f"%{device_ip}%", f"%{device_ip}%"),
    )
    if open_alerts:
        steps.append(_step("alerts", "关联告警", "warn", f"存在 {len(open_alerts)} 条关联告警",
                           [f"[{a.get('severity')}] {a.get('title')}" for a in open_alerts],
                           "前往告警中心查看并处理"))
    else:
        steps.append(_step("alerts", "关联告警", "ok", "当前没有与该设备关联的未关闭告警"))
    worst = _worst(steps)
    suggestions = [s["suggestion"] for s in steps if s.get("suggestion")]
    summary_title = {
        "ok": "设备运行状态基本正常",
        "info": "已生成设备诊断，部分数据缺失",
        "warn": "设备存在需要关注的异常项",
        "fail": "设备存在严重异常",
    }[worst]
    return {
        "query": query, "kind": "device", "network": network,
        "target": {"ip": device_ip, "hostname": hostname, "role": "device", "vendor": asset.get("vendor") or "",
                   "model": asset.get("model") or ""},
        "steps": steps,
        "summary": {"status": worst, "title": summary_title, "suggestions": suggestions[:5]},
        "path": None,
    }


def diagnose(q: str, network: str = "") -> dict[str, Any]:
    query = (q or "").strip()
    if not query:
        raise ValueError("请输入要诊断的 IP、MAC 或设备名")
    is_ip = is_valid_ipv4(query)
    is_mac = (not is_ip) and bool(re.match(r"^[0-9a-fA-F:.\-]{12,17}$", query)) and bool(normalize_mac(query))
    qmac = normalize_mac(query) if is_mac else ""

    # 设备诊断分支
    if is_ip or not is_mac:
        sql = "SELECT * FROM device_assets WHERE "
        params: list[Any] = []
        if is_ip:
            sql += "device_ip = ?"
            params.append(query)
        else:
            sql += "lower(hostname) = ? OR lower(hostname) LIKE ?"
            params.extend([query.lower(), f"%{query.lower()}%"])
        if network:
            sql += " AND network_name = ?"
            params.append(network)
        sql += " LIMIT 1"
        asset = db.query_one(sql, params)
        if asset:
            return _diagnose_device(asset["network_name"], asset["device_ip"], asset, query)

    net = _resolve_network(query, qmac, network)
    if not net:
        raise ValueError(f"未能确定「{query}」所属网络，请先选择网络后再诊断")
    steps: list[dict[str, Any]] = []

    # 目标与台账
    ledger = None
    if is_ip:
        ledger = db.query_one("SELECT * FROM ip_addresses WHERE network_name = ? AND ip_address = ?", (net, query))
    elif qmac:
        ledger = db.query_one(
            "SELECT * FROM ip_addresses WHERE network_name = ? AND (mac_address = ? OR observed_mac = ?) LIMIT 1",
            (net, qmac, qmac),
        )
    target_ip = query if is_ip else (ledger["ip_address"] if ledger else "")
    conflicts_all = ipam.compute_conflicts(net)
    related_conflicts = [
        c for c in conflicts_all
        if (target_ip and c.get("ip_address") == target_ip)
        or (qmac and normalize_mac(c.get("observed_mac") or "") == qmac)
    ]
    ip_conflicts = [c for c in related_conflicts if c.get("type") != "unregistered"]
    unregistered = next((c for c in related_conflicts if c.get("type") == "unregistered"), None)

    arp_rows = []
    if is_ip:
        arp_rows = db.query(
            "SELECT a.*, d.hostname AS device_name FROM arp_table a LEFT JOIN device_assets d "
            "ON d.network_name = a.network_name AND d.device_ip = a.device_ip "
            "WHERE a.network_name = ? AND a.ip_address = ? ORDER BY a.id LIMIT 20", (net, query)
        )
    elif qmac:
        for r in db.query(
                "SELECT a.*, d.hostname AS device_name FROM arp_table a LEFT JOIN device_assets d "
                "ON d.network_name = a.network_name AND d.device_ip = a.device_ip WHERE a.network_name = ?",
                (net,)):
            if normalize_mac(r.get("mac_address") or "") == qmac:
                arp_rows.append(r)
    managed_ips = ipam.managed_device_ips(net).get(net) or set()
    if managed_ips:
        arp_rows = [r for r in arp_rows if (r.get("device_ip") or "").strip() in managed_ips]
    arp_macs = {normalize_mac(r.get("mac_address") or "") for r in arp_rows if normalize_mac(r.get("mac_address") or "")}
    target_mac = (ledger or {}).get("observed_mac") or (ledger or {}).get("mac_address") or (next(iter(arp_macs)) if len(arp_macs) == 1 else "")

    steps.append(_step(
        "target", "目标识别", "info",
        f"{'IP 地址' if is_ip else 'MAC / 名称' if not qmac else 'MAC 地址'}：{query}"
        + (f"（MAC {format_mac(target_mac)}）" if target_mac else "")
        + (f"，所属网络：{net}" if net else ""),
        [f"匹配到台账记录：{ledger.get('ip_address')}，状态 {ledger.get('status')}" if ledger else "IPAM 台账中无直接匹配记录"],
    ))

    # IP 台账步骤
    if ledger:
        status = ledger.get("status") or ""
        eff_status = ipam.effective_status(
            ledger, sorted(ipam.observed_bindings(net).get((net, ledger.get("ip_address") or "")) or {}))
        if ip_conflicts:
            st = "fail" if any(c.get("severity") == "error" for c in ip_conflicts) else "warn"
            steps.append(_step("ipam", "IP 地址台账", st, f"台账状态：{ledger.get('status_label') or status}，但检测到冲突/异常",
                               [f"{c.get('label')}：{c.get('message')}" for c in ip_conflicts[:8]],
                               "处理 IP 冲突：核对实际使用人/MAC，修正绑定或释放错误占用"))
        elif eff_status == ipam.STATUS_DISABLED:
            steps.append(_step("ipam", "IP 地址台账", "ok",
                               "该 IP 已绑定到禁用占位 MAC（1111-1111-1111），网络侧处于禁用状态",
                               [f"台账状态：{ledger.get('status_label') or status or '-'}",
                                f"观测 MAC：{format_mac(normalize_mac(ledger.get('observed_mac') or '')) or format_mac(ipam.DISABLED_MAC)}"]))
        elif status == "observed" or unregistered:
            steps.append(_step("ipam", "IP 地址台账", "warn",
                               f"{ledger.get('ip_address') or target_ip} 在快照中被观测到在用，但尚未登记归属",
                               [f"观测 MAC：{format_mac(ledger.get('observed_mac') or '') or '-'}",
                                f"观测主机名：{ledger.get('observed_hostname') or '-'}"],
                               "在 IP 地址管理中登记归属（或提交网络使用申请由管理员分配）"))
        elif status == "allocated":
            steps.append(_step("ipam", "IP 地址台账", "ok",
                               f"状态：已分配（占用），使用人 {ledger.get('owner') or '-'}",
                               [f"用途：{ledger.get('purpose') or '-'}",
                                f"绑定 MAC：{format_mac(ledger.get('mac_address') or '') or '-'}"]))
        elif status == "reserved":
            steps.append(_step("ipam", "IP 地址台账", "ok", "状态：保留（网关/保留地址）",
                               [f"用途：{ledger.get('purpose') or '-'}"]))
        else:
            steps.append(_step("ipam", "IP 地址台账", "warn", "台账状态为空闲，但可能仍有终端在使用",
                               suggestion="确认是否仍有终端占用，必要时分配或释放该 IP"))
    else:
        steps.append(_step("ipam", "IP 地址台账", "warn", "未在 IPAM 台账中找到该目标",
                           suggestion="确认是否已配置对应网段并对账；未登记终端建议登记归属"))

    # ARP 表项
    if arp_rows:
        if len(arp_macs) > 1:
            steps.append(_step("arp", "ARP 表项", "fail",
                               f"同一 IP 在 ARP 表中对应 {len(arp_macs)} 个不同 MAC，疑似 IP 冲突",
                               [f"{r.get('device_name') or r.get('device_ip')} {r.get('interface')} → {format_mac(normalize_mac(r.get('mac_address') or ''))}" for r in arp_rows[:8]],
                               "排查重复使用该 IP 的终端，必要时隔离其中一台"))
        else:
            steps.append(_step("arp", "ARP 表项", "ok", f"在 {len(arp_rows)} 台设备的 ARP 表中找到记录",
                               [f"{r.get('device_name') or r.get('device_ip')} {r.get('interface') or ''} VLAN {r.get('vlan') or '-'} → {r.get('mac_address')}" for r in arp_rows[:6]]))
    else:
        steps.append(_step("arp", "ARP 表项", "fail", "网络中未找到该目标的 ARP 记录",
                           suggestion="确认终端是否开机并接入网络、网线/端口是否正常，或是否需要跨网段路由/网关"))

    # 终端定位
    results = []
    try:
        results = analysis.find_terminal(query, net)
    except Exception:  # noqa: BLE001
        results = []
    chosen = next((r for r in results if r.get("is_edge")), results[0] if results else None)
    path_info = None
    if chosen:
        kind = chosen.get("edge_kind") or (
            "access" if chosen.get("is_edge") else ("gateway" if chosen.get("type") == "L3_Gateway" else "uplink"))
        if kind == "access":
            judgement = "末端接入端口"
        elif kind == "unmanaged":
            nb_txt = f"{chosen.get('neighbor_device') or '-'}" + (
                f" {chosen.get('neighbor_interface')}" if chosen.get("neighbor_interface") else "")
            judgement = f"下联未纳管设备（对端 {nb_txt}）"
        elif kind == "uplink":
            judgement = "上联/互联端口"
        else:
            judgement = "三层网关"
        st = "ok" if kind == "access" else ("info" if kind == "unmanaged" else ("ok" if chosen.get("is_edge") else "warn"))
        detail = f"接入设备 {chosen.get('switch_name')}（{chosen.get('switch_ip')}）端口 {chosen.get('interface') or '-'}，判定：{judgement}"
        ev = [f"VLAN：{chosen.get('vlan') or '-'}",
              f"端口描述：{chosen.get('port_desc') or '-'}",
              f"端口状态：{chosen.get('port_status') or '-'}"]
        if chosen.get("neighbor_device"):
            ev.append(
                "LLDP 对端："
                + f"{chosen.get('neighbor_device')} {chosen.get('neighbor_interface') or ''}".strip()
                + f"（{'已纳管' if chosen.get('neighbor_managed') else '未纳管'}）"
            )
        if chosen.get("port_mode"):
            ev.append(f"端口模式：{chosen.get('port_mode')}")
        if chosen.get("port_speed"):
            ev.append(f"速率：{chosen.get('port_speed')}")
        tips = ""
        if kind == "unmanaged":
            tips = "终端位于未纳管设备之后，建议完善该设备纳管或在其上进一步查询下联端口"
        elif not chosen.get("is_edge"):
            tips = "命中端口为上联/网关端口，建议核对终端 MAC 是否在多个端口学习到或查询其他定位结果"
        steps.append(_step("terminal", "接入端口定位", st, detail, ev, tips))
        # 端口详情
        sw_ip = chosen.get("switch_ip") or ""
        iface = chosen.get("interface") or ""
        canon = normalize_interface(iface)
        if_rows = db.query("SELECT * FROM interface_table WHERE network_name = ? AND device_ip = ?", (net, sw_ip))
        iface_row = next((r for r in if_rows if normalize_interface(r.get("name") or "") == canon), None)
        if iface_row:
            phy = (iface_row.get("phy_status") or "").lower()
            proto = (iface_row.get("proto_status") or "").lower()
            proto_bad = "down" in proto or proto in ("disabled", "blocked", "discarding")
            if phy in ("up", "connected") and not proto_bad:
                steps.append(_step("port", "接入端口状态", "ok",
                                   f"{iface_row.get('name')} 状态 UP，速率 {iface_row.get('speed') or '-'}，双工 {iface_row.get('duplex') or '-'}",
                                   [f"入方向利用率 {iface_row.get('in_util') or 0}% / 出方向 {iface_row.get('out_util') or 0}%",
                                    f"错包 入 {iface_row.get('in_errors') or 0} / 出 {iface_row.get('out_errors') or 0}"]))
            else:
                steps.append(_step("port", "接入端口状态", "fail",
                                   f"{iface_row.get('name')} 状态 {iface_row.get('phy_status') or '-'}/{iface_row.get('proto_status') or '-'}",
                                   [f"端口描述：{iface_row.get('description') or '-'}"],
                                   "检查网线、终端网卡与端口是否被关闭/隔离"))
        else:
            steps.append(_step("port", "接入端口状态", "info", f"未采集到 {sw_ip} 端口 {iface} 的详情数据"))
        # STP
        stp_rows = db.query(
            "SELECT * FROM stp_table WHERE network_name = ? AND device_ip = ?", (net, sw_ip)
        )
        stp_hit = [r for r in stp_rows if normalize_interface(r.get("interface") or "") == canon]
        blocking_hit = [r for r in stp_hit if (r.get("state") or "").lower() in ("discarding", "blocking", "blk")]
        if blocking_hit:
            steps.append(_step("stp", "STP 阻塞检查", "warn",
                               f"接入端口处于 STP 阻塞状态：{blocking_hit[0].get('state')}",
                               [f"{r.get('interface')} {r.get('role')} {r.get('state')} VLAN {r.get('vlan')}" for r in blocking_hit[:5]],
                               "确认 STP 根桥与冗余拓扑，必要时调整端口角色/边缘端口配置"))
        elif stp_rows:
            steps.append(_step("stp", "STP 阻塞检查", "ok", "接入端口未处于 STP 阻塞状态"))
        else:
            steps.append(_step("stp", "STP 阻塞检查", "info", "未采集到该设备的 STP 数据"))
        # 网关路径
        gw_ip, gw_name = chosen.get("gateway_ip") or "", chosen.get("gateway_name") or ""
        if gw_ip or gw_name:
            path_info = _bfs_path(net, gw_ip, gw_name, sw_ip, chosen.get("switch_name") or "")
            if path_info and path_info.get("found"):
                if path_info.get("same"):
                    steps.append(_step("path", "网关路径", "ok", f"终端网关即接入设备 {sw_ip}", []))
                else:
                    labels = " → ".join(n.get("label") or n.get("ip") or "-" for n in path_info.get("nodes", []))
                    steps.append(_step("path", "网关路径", "ok",
                                       f"网关 {gw_name or gw_ip} 到接入交换机 {chosen.get('switch_name')} 存在 LLDP 路径（{path_info.get('hops')} 跳）",
                                       [labels]))
            else:
                steps.append(_step("path", "网关路径", "warn",
                                   (path_info or {}).get("reason") or "未找到网关到接入交换机的 LLDP 路径",
                                   suggestion="确认网关与接入交换机之间的 LLDP 邻居是否完整采集"))
    else:
        steps.append(_step("terminal", "接入端口定位", "fail", "未在 MAC 表中定位到接入端口",
                           suggestion="确认交换机快照已解析、终端 MAC 在 MAC 表中有学习记录，且终端位于已纳管接入设备下"))

    # MAC 漂移 / 多端口
    l2_hits = [r for r in results if r.get("type") == "L2_Access"]
    edge_hits = [r for r in l2_hits if r.get("is_edge")]
    distinct_ports = {(r.get("switch_ip"), normalize_interface(r.get("interface") or "")) for r in edge_hits}
    if len(distinct_ports) > 1:
        steps.append(_step("drift", "MAC 漂移检查", "warn",
                           f"该目标同时在 {len(distinct_ports)} 个末端接入端口出现，可能存在 MAC 漂移/漫游或环路",
                           [f"{r.get('switch_name')} {r.get('interface')} (VLAN {r.get('vlan') or '-'})" for r in edge_hits[:8]],
                           "若为无线漫游可忽略；有线终端在多端口间漂移需排查环路或私接设备"))
    elif l2_hits:
        detail = "仅在一个末端接入端口学习到该 MAC" if edge_hits else "命中端口均为上联/互联端口（MAC 可能属于网络设备或共享设备）"
        steps.append(_step("drift", "MAC 漂移检查", "ok", f"未发现多端口同时学习到的 MAC 漂移：{detail}",
                           [f"{r.get('switch_name')} {r.get('interface')} ("
                            f"{'未纳管对端' if r.get('edge_kind') == 'unmanaged' else ('接入' if r.get('is_edge') else '上联')})"
                            for r in l2_hits[:5]]))

    worst = _worst(steps)
    suggestions = [s["suggestion"] for s in steps if s.get("suggestion")]
    title = {
        "ok": "终端接入链路正常，未发现明显问题",
        "info": "诊断完成，部分检查项缺少数据",
        "warn": "发现若干需要关注的异常项",
        "fail": "发现影响接入的关键问题",
    }[worst]
    if worst == "ok":
        suggestions.insert(0, "如终端仍无法上网，请检查终端 IP/掩码/DNS 配置及准入策略")
    return {
        "query": query, "kind": "terminal", "network": net,
        "target": {"ip": target_ip or query, "mac": target_mac, "mac_display": format_mac(target_mac) if target_mac else "",
                   "hostname": (ledger or {}).get("hostname") or (ledger or {}).get("observed_hostname") or "",
                   "owner": (ledger or {}).get("owner") or "", "role": "terminal"},
        "steps": steps,
        "summary": {"status": worst, "title": title, "suggestions": suggestions[:5]},
        "terminal": chosen, "terminal_results": results, "ipam": ledger,
        "conflicts": related_conflicts,
        "path": path_info,
    }
