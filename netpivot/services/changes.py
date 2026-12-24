"""变更与漂移：解析前后差异记录、解析运行批次与拓扑时间线。"""
from __future__ import annotations

import datetime
import difflib
import json
from typing import Any

from .. import db
from ..core.normalizer import normalize_interface, normalize_mac

SEVERITY_RANK = {"warning": 2, "info": 1}


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _fmt_mac(mac: str) -> str:
    m = normalize_mac(mac or "")
    if len(m) != 12:
        return mac or ""
    return f"{m[0:4]}-{m[4:8]}-{m[8:12]}"


def start_run(network_name: str, batch: str = "") -> int:
    return db.execute(
        "INSERT INTO parse_runs(network_name, started_at, batch, devices, success, failed) VALUES (?,?,?,?,?,?)",
        (network_name, _now(), batch, 0, 0, 0),
    )


def snapshot_old_state(conn, network_name: str, device_ip: str) -> dict[str, Any]:
    """在覆盖设备解析数据前抓取旧状态，用于计算变更。"""
    asset = conn.execute(
        "SELECT * FROM device_assets WHERE network_name = ? AND device_ip = ?", (network_name, device_ip)
    ).fetchone()
    lldp = conn.execute(
        "SELECT local_interface, remote_device_name, remote_interface, remote_ip FROM lldp_neighbors "
        "WHERE network_name = ? AND device_ip = ?", (network_name, device_ip)
    ).fetchall()
    ifaces = conn.execute(
        "SELECT * FROM interface_table WHERE network_name = ? AND device_ip = ?", (network_name, device_ip)
    ).fetchall()
    arp = conn.execute(
        "SELECT ip_address, mac_address FROM arp_table WHERE network_name = ? AND device_ip = ?",
        (network_name, device_ip),
    ).fetchall()
    macs = conn.execute(
        "SELECT mac_address, interface, vlan FROM mac_table WHERE network_name = ? AND device_ip = ?",
        (network_name, device_ip),
    ).fetchall()
    cfg = conn.execute(
        "SELECT config_text FROM device_configs WHERE network_name = ? AND device_ip = ?",
        (network_name, device_ip),
    ).fetchone()
    return {
        "asset": dict(asset) if asset else None,
        "lldp": {
            (normalize_interface(r["local_interface"] or ""), (r["remote_device_name"] or "").strip().lower(),
             normalize_interface(r["remote_interface"] or ""))
            for r in lldp
        },
        "interfaces": {str(r["name"] or "").lower(): dict(r) for r in ifaces},
        "arp": {r["ip_address"]: normalize_mac(r["mac_address"] or "") for r in arp if r["ip_address"]},
        "mac": {
            normalize_mac(r["mac_address"] or ""): normalize_interface(r["interface"] or "")
            for r in macs if normalize_mac(r["mac_address"] or "")
        },
        "config": (cfg["config_text"] if cfg else "") or "",
    }


def _event(conn, run_id: int, network: str, device_ip: str, category: str, severity: str,
           title: str, detail: str = "", object_key: str = "", old_value: str = "", new_value: str = "") -> None:
    conn.execute(
        """INSERT INTO change_events(run_id, network_name, category, severity, title, detail,
           device_ip, object_key, old_value, new_value) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (run_id, network, category, severity, title[:200], detail[:4000], device_ip,
         object_key[:300], str(old_value or "")[:400], str(new_value or "")[:400]),
    )


def _status_up(val: str) -> bool:
    v = (val or "").strip().lower()
    return v in ("up", "connected", "forwarding", "enabled")


def diff_and_record(conn, run_id: int, network: str, device_ip: str,
                    old: dict[str, Any], result: dict[str, Any],
                    alert_actions: list[dict[str, Any]] | None = None,
                    present_sections: set[str] | None = None) -> int:
    """对比旧状态与新解析结果，写入 change_events；返回事件数。

    注意：此时外层事务尚未提交，不能在本函数内直接调用告警服务（会触发数据库写锁等待），
    需要把告警动作追加到 alert_actions，由调用方在事务提交后执行。
    present_sections 指定后仅对比快照实际包含的命令段，避免局部快照产生虚假的“消失”变更。
    """
    events = 0
    asset = result.get("asset") or {}
    old_asset = old.get("asset")
    if present_sections is None:
        flags = {k: True for k in ("asset", "lldp", "arp", "mac", "route", "interfaces", "stp", "config")}
    else:
        from ..core.sync import section_refresh_flags

        flags = section_refresh_flags(present_sections)

    def add(*args: Any, **kwargs: Any) -> None:
        nonlocal events
        _event(conn, run_id, network, device_ip, *args, **kwargs)
        events += 1

    # 1) 设备资产变化
    if flags["asset"]:
        if old_asset is None:
            add("device", "info", "新增设备", f"{asset.get('hostname', '')} ({device_ip}) {asset.get('vendor', '')} {asset.get('model', '')}".strip(),
                object_key=f"device|{device_ip}")
        else:
            if (old_asset.get("hostname") or "") != (asset.get("hostname") or ""):
                add("device", "info", "设备名称变更",
                    f"{old_asset.get('hostname') or '-'} → {asset.get('hostname') or '-'}",
                    object_key=f"device|{device_ip}",
                    old_value=old_asset.get("hostname") or "", new_value=asset.get("hostname") or "")
            if (old_asset.get("software_version") or "") != (asset.get("software_version") or "") and asset.get("software_version"):
                add("device", "info", "软件版本变更",
                    f"{old_asset.get('software_version') or '-'} → {asset.get('software_version')}",
                    object_key=f"version|{device_ip}",
                    old_value=old_asset.get("software_version") or "", new_value=asset.get("software_version") or "")
            if (old_asset.get("model") or "") != (asset.get("model") or "") and asset.get("model"):
                add("device", "info", "设备型号变更",
                    f"{old_asset.get('model') or '-'} → {asset.get('model')}",
                    object_key=f"model|{device_ip}",
                    old_value=old_asset.get("model") or "", new_value=asset.get("model") or "")

    # 2) LLDP 邻居变化
    if flags["lldp"]:
        new_links = {
            (normalize_interface(r.get("local_interface") or ""), (r.get("remote_device_name") or "").strip().lower(),
             normalize_interface(r.get("remote_interface") or ""))
            for r in result.get("lldp", [])
        }
        old_links = old.get("lldp", set())
        for local_if, remote_name, remote_if in sorted(old_links - new_links):
            label = f"{local_if or '-'} → {remote_name or '-'} ({remote_if or '-'})"
            key = f"{local_if}->{remote_name}:{remote_if}"
            add("link", "warning", "LLDP 邻居消失", label, object_key=key)
            if alert_actions is not None:
                alert_actions.append({
                    "op": "create", "network": network, "rule_key": "link_removed",
                    "title": f"链路消失：{device_ip} {label}", "detail": label, "severity": "warning",
                    "object_type": "link", "object_id": key,
                    "fingerprint": f"{network}|link_removed|{device_ip}|{key}",
                })
        for local_if, remote_name, remote_if in sorted(new_links - old_links):
            if not old_links and old_asset is None:
                continue  # 首次解析不逐条刷屏
            label = f"{local_if or '-'} → {remote_name or '-'} ({remote_if or '-'})"
            key = f"{local_if}->{remote_name}:{remote_if}"
            add("link", "info", "新增 LLDP 邻居", label, object_key=key)
            if alert_actions is not None:
                alert_actions.append({"op": "resolve", "network": network, "rule_key": "link_removed", "object_id": key})

    # 3) 端口状态 / 描述 / VLAN 变化
    old_ifaces = old.get("interfaces", {})
    if flags["interfaces"] and old_ifaces:
        for iface in result.get("interfaces", []):
            name = str(iface.get("name") or "")
            prev = old_ifaces.get(name.lower())
            if not prev:
                continue
            old_pair = f"{prev.get('phy_status') or '-'}/{prev.get('proto_status') or '-'}"
            new_pair = f"{iface.get('phy_status') or '-'}/{iface.get('proto_status') or '-'}"
            if old_pair != new_pair:
                was_up = _status_up(prev.get("phy_status") or "") or _status_up(prev.get("proto_status") or "")
                now_up = _status_up(iface.get("phy_status") or "") or _status_up(iface.get("proto_status") or "")
                sev = "warning" if was_up and not now_up else "info"
                title = "端口 DOWN" if was_up and not now_up else "端口状态变化"
                add("port", sev, title, f"{name}: {old_pair} → {new_pair}",
                    object_key=f"port|{name}|status", old_value=old_pair, new_value=new_pair)
            old_desc = str(prev.get("description") or "")
            new_desc = str(iface.get("description") or "")
            if old_desc != new_desc:
                add("port", "info", "端口描述变更", f"{name}: 「{old_desc or '-'}」 → 「{new_desc or '-'}」",
                    object_key=f"port|{name}|desc", old_value=old_desc, new_value=new_desc)
            old_vlan = f"{prev.get('mode') or ''}|{prev.get('vlan') or ''}"
            new_vlan = f"{iface.get('mode') or ''}|{iface.get('vlan') or ''}"
            if old_vlan != new_vlan:
                add("port", "info", "端口 VLAN/模式变更",
                    f"{name}: {prev.get('mode') or '-'} {prev.get('vlan') or '-'} → {iface.get('mode') or '-'} {iface.get('vlan') or '-'}",
                    object_key=f"port|{name}|vlan", old_value=old_vlan, new_value=new_vlan)

    # 4) IP-MAC 映射变化
    if flags["arp"]:
        old_arp = old.get("arp", {})
        for r in result.get("arp", []):
            ip = (r.get("ip_address") or "").strip()
            mac = normalize_mac(r.get("mac_address") or "")
            if not ip or not mac or ip not in old_arp:
                continue
            prev_mac = old_arp[ip]
            if prev_mac and prev_mac != mac:
                add("terminal", "warning", "IP-MAC 映射变化",
                    f"{ip}: {_fmt_mac(prev_mac)} → {_fmt_mac(mac)}",
                    object_key=f"arp|{ip}", old_value=prev_mac, new_value=mac)

    # 5) MAC 接入端口变化（终端迁移/漂移）
    if flags["mac"]:
        old_mac = old.get("mac", {})
        new_mac = {
            normalize_mac(r.get("mac_address") or ""): normalize_interface(r.get("interface") or "")
            for r in result.get("mac", []) if normalize_mac(r.get("mac_address") or "")
        }
        if old_mac:
            for mac, iface in new_mac.items():
                prev_if = old_mac.get(mac)
                if prev_if and iface and prev_if != iface:
                    add("terminal", "info", "MAC 接入端口变化",
                        f"{_fmt_mac(mac)}: {prev_if or '-'} → {iface}",
                        object_key=f"mac|{mac}", old_value=prev_if, new_value=iface)

    # 6) 配置差异与配置存档
    new_cfg = result.get("config_text") or ""
    old_cfg = old.get("config") or ""
    if flags["config"] and new_cfg:
        if old_cfg and old_cfg.strip() != new_cfg.strip():
            diff_lines = list(difflib.unified_diff(
                old_cfg.splitlines(), new_cfg.splitlines(), fromfile="before", tofile="after", lineterm="", n=2
            ))
            diff_text = "\n".join(diff_lines)[:4000]
            changed = sum(1 for x in diff_lines if x.startswith(("+", "-")) and not x.startswith(("+++", "---")))
            add("config", "warning" if changed >= 20 else "info", "配置变更",
                f"共 {changed} 行差异\n{diff_text}", object_key=f"config|{device_ip}")
        conn.execute(
            """INSERT INTO device_configs(network_name, device_ip, config_text, run_id, updated_at)
               VALUES (?,?,?,?,?) ON CONFLICT(network_name, device_ip) DO UPDATE SET
               config_text=excluded.config_text, run_id=excluded.run_id, updated_at=excluded.updated_at""",
            (network, device_ip, new_cfg, run_id, _now()),
        )
    return events


def finish_run(run_id: int, network: str, *, devices: int, success: int, failed: int,
               parsed_ips: list[str], batch: str = "", full_parse: bool = True) -> dict[str, Any]:
    """收尾解析运行：缺失设备检测、拓扑快照存档、汇总与告警联动。"""
    from ..core import topology as topo

    parsed_set = set(parsed_ips)
    prev = db.query_one(
        "SELECT * FROM parse_runs WHERE network_name = ? AND id < ? AND topology_json != '' ORDER BY id DESC LIMIT 1",
        (network, run_id),
    )
    missing: list[str] = []
    if prev and full_parse:
        try:
            prev_summary = json.loads(prev.get("summary_json") or "{}")
            prev_ips = set(prev_summary.get("device_ips") or [])
            if parsed_set:
                missing = sorted(prev_ips - parsed_set)
        except Exception:  # noqa: BLE001
            missing = []
    for ip in missing:
        try:
            from . import alerts

            db.execute(
                """INSERT INTO change_events(run_id, network_name, category, severity, title, detail,
                   device_ip, object_key) VALUES (?,?,?,?,?,?,?,?)""",
                (run_id, network, "device", "warning", "设备快照缺失/可能离线",
                 f"设备 {ip} 未包含在本次解析结果中（上次解析存在）", ip, f"device|{ip}"),
            )
            alerts.create(network, "device_removed", f"设备可能离线：{ip}",
                          f"设备 {ip} 未包含在最新一次解析结果中", severity="warning",
                          object_type="device", object_id=ip,
                          fingerprint=f"{network}|device_removed|{ip}")
        except Exception:  # noqa: BLE001
            pass
    try:
        from . import alerts

        for ip in parsed_set:
            alerts.resolve(network, "device_removed", object_id=ip)
    except Exception:  # noqa: BLE001
        pass

    graph = {}
    try:
        graph = topo.build_graph(network)
    except Exception:  # noqa: BLE001
        graph = {}
    counts_by_cat: dict[str, int] = {}
    counts_by_sev: dict[str, int] = {}
    for r in db.query(
        "SELECT category, severity, COUNT(*) AS c FROM change_events WHERE run_id = ? GROUP BY category, severity",
        (run_id,),
    ):
        counts_by_cat[r["category"]] = counts_by_cat.get(r["category"], 0) + r["c"]
        counts_by_sev[r["severity"]] = counts_by_sev.get(r["severity"], 0) + r["c"]
    summary = {
        "device_ips": sorted(parsed_set),
        "changes": sum(counts_by_cat.values()),
        "by_category": counts_by_cat,
        "by_severity": counts_by_sev,
        "missing_devices": missing,
        "graph_stats": graph.get("stats", {}),
    }
    db.execute(
        """UPDATE parse_runs SET finished_at=?, batch=?, devices=?, success=?, failed=?,
           topology_json=?, summary_json=? WHERE id=?""",
        (_now(), batch, devices, success, failed,
         json.dumps(graph, ensure_ascii=False) if graph else "", json.dumps(summary, ensure_ascii=False), run_id),
    )
    try:
        from . import health

        health.record_sample(network, run_id)
        health.evaluate_alerts(network)
    except Exception:  # noqa: BLE001
        pass
    return summary


# ================= 查询 / 时间线 =================
def _run_public(row: dict[str, Any], with_topology: bool = False) -> dict[str, Any]:
    try:
        summary = json.loads(row.get("summary_json") or "{}")
    except Exception:  # noqa: BLE001
        summary = {}
    event_counts = db.query_one(
        "SELECT COUNT(*) AS total, SUM(CASE WHEN severity='warning' THEN 1 ELSE 0 END) AS warnings "
        "FROM change_events WHERE run_id = ?", (row["id"],)
    )
    out = {
        "id": row["id"], "network_name": row.get("network_name", ""),
        "started_at": row.get("started_at", ""), "finished_at": row.get("finished_at", ""),
        "batch": row.get("batch", ""), "devices": row.get("devices", 0),
        "success": row.get("success", 0), "failed": row.get("failed", 0),
        "summary": summary,
        "change_count": event_counts["total"] or 0,
        "warning_count": event_counts["warnings"] or 0,
        "has_topology": bool(row.get("topology_json")),
    }
    if with_topology:
        out["topology"] = row.get("topology_json", "")
    return out


def list_runs(network: str = "", limit: int = 20) -> list[dict[str, Any]]:
    sql = "SELECT * FROM parse_runs"
    params: list[Any] = []
    if network:
        sql += " WHERE network_name = ?"
        params.append(network)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(max(1, min(int(limit or 20), 100)))
    return [_run_public(r) for r in db.query(sql, params)]


def get_run(run_id: int) -> dict[str, Any] | None:
    row = db.query_one("SELECT * FROM parse_runs WHERE id = ?", (run_id,))
    if not row:
        return None
    out = _run_public(row)
    out["events"] = db.query(
        "SELECT * FROM change_events WHERE run_id = ? ORDER BY CASE severity WHEN 'warning' THEN 0 ELSE 1 END, id",
        (run_id,),
    )
    return out


def list_changes(network: str = "", run_id: int | None = None, category: str = "", severity: str = "",
                 q: str = "", page: int = 1, page_size: int = 50) -> dict[str, Any]:
    where: list[str] = []
    params: list[Any] = []
    if network:
        where.append("network_name = ?")
        params.append(network)
    if run_id:
        where.append("run_id = ?")
        params.append(run_id)
    if category:
        where.append("category = ?")
        params.append(category)
    if severity:
        where.append("severity = ?")
        params.append(severity)
    if q:
        where.append("(title LIKE ? OR detail LIKE ? OR device_ip LIKE ?)")
        params.extend([f"%{q}%"] * 3)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    total = db.query_one(f"SELECT COUNT(*) AS c FROM change_events{clause}", params)["c"]
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 50), 200))
    items = db.query(
        f"SELECT * FROM change_events{clause} ORDER BY id DESC LIMIT ? OFFSET ?",
        params + [page_size, (page - 1) * page_size],
    )
    cats = [r["category"] for r in db.query("SELECT DISTINCT category FROM change_events ORDER BY category")]
    return {"items": items, "total": total, "page": page, "page_size": page_size, "categories": cats}


def timeline_runs(network: str, limit: int = 30) -> list[dict[str, Any]]:
    rows = db.query(
        "SELECT * FROM parse_runs WHERE network_name = ? AND topology_json != '' ORDER BY id DESC LIMIT ?",
        (network, max(1, min(int(limit or 30), 100))),
    )
    return [_run_public(r) for r in rows]


def _graph_diff(old_graph: dict[str, Any], new_graph: dict[str, Any]) -> dict[str, Any]:
    def node_key(n: dict[str, Any]) -> str:
        return (n.get("ip") or n.get("label") or n.get("id") or "").strip().lower()

    old_nodes = {node_key(n): n for n in old_graph.get("nodes", [])}
    new_nodes = {node_key(n): n for n in new_graph.get("nodes", [])}

    def edge_key(e: dict[str, Any], nodes_by_id: dict[str, dict[str, Any]]) -> tuple[str, str]:
        a = nodes_by_id.get(e.get("source"), {})
        b = nodes_by_id.get(e.get("target"), {})
        ka, kb = node_key(a) or e.get("source", ""), node_key(b) or e.get("target", "")
        return tuple(sorted((ka, kb)))  # type: ignore[return-value]

    old_by_id = {n.get("id"): n for n in old_graph.get("nodes", [])}
    new_by_id = {n.get("id"): n for n in new_graph.get("nodes", [])}
    old_edges: dict[tuple[str, str], int] = {}
    for e in old_graph.get("edges", []):
        k = edge_key(e, old_by_id)
        old_edges[k] = old_edges.get(k, 0) + 1
    new_edges: dict[tuple[str, str], int] = {}
    for e in new_graph.get("edges", []):
        k = edge_key(e, new_by_id)
        new_edges[k] = new_edges.get(k, 0) + 1

    def brief(n: dict[str, Any]) -> dict[str, Any]:
        return {"id": n.get("id"), "label": n.get("label"), "ip": n.get("ip", ""),
                "role": n.get("role", ""), "managed": n.get("managed", False)}

    nodes_added = [brief(new_nodes[k]) for k in sorted(set(new_nodes) - set(old_nodes))]
    nodes_removed = [brief(old_nodes[k]) for k in sorted(set(old_nodes) - set(new_nodes))]
    edges_added = [{"src": k[0], "dst": k[1], "count": new_edges[k]}
                   for k in sorted(set(new_edges) - set(old_edges))]
    edges_removed = [{"src": k[0], "dst": k[1], "count": old_edges[k]}
                     for k in sorted(set(old_edges) - set(new_edges))]
    return {"nodes_added": nodes_added, "nodes_removed": nodes_removed,
            "edges_added": edges_added, "edges_removed": edges_removed}


def timeline_graph(network: str, run_id: int) -> dict[str, Any] | None:
    row = db.query_one(
        "SELECT * FROM parse_runs WHERE network_name = ? AND id = ? AND topology_json != ''",
        (network, run_id),
    )
    if not row:
        return None
    try:
        graph = json.loads(row["topology_json"])
    except Exception:  # noqa: BLE001
        return None
    prev = db.query_one(
        "SELECT * FROM parse_runs WHERE network_name = ? AND id < ? AND topology_json != '' ORDER BY id DESC LIMIT 1",
        (network, run_id),
    )
    diff = None
    if prev:
        try:
            diff = _graph_diff(json.loads(prev["topology_json"]), graph)
        except Exception:  # noqa: BLE001
            diff = None
    latest = db.query_one(
        "SELECT id FROM parse_runs WHERE network_name = ? AND topology_json != '' ORDER BY id DESC LIMIT 1",
        (network,),
    )
    events = db.query(
        "SELECT * FROM change_events WHERE run_id = ? ORDER BY CASE severity WHEN 'warning' THEN 0 ELSE 1 END, id",
        (run_id,),
    )
    return {
        "run": _run_public(row),
        "graph": graph,
        "diff": diff,
        "events": events,
        "is_latest": bool(latest and latest["id"] == run_id),
    }
