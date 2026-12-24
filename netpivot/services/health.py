"""网络健康分、指标采样与规则告警评估。"""
from __future__ import annotations

import datetime
from typing import Any

from .. import db
from . import alerts, ipam

DIMENSION_WEIGHTS = {
    "coverage": 0.15,
    "freshness": 0.10,
    "topology": 0.20,
    "stp": 0.10,
    "ipam": 0.20,
    "collection": 0.10,
    "alerts": 0.15,
}


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _parse_dt(text: str) -> datetime.datetime | None:
    if not text:
        return None
    try:
        return datetime.datetime.strptime(str(text)[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def _status(score: float) -> str:
    if score >= 85:
        return "good"
    if score >= 65:
        return "warn"
    return "bad"


def _scope_networks(network: str | None) -> list[str]:
    if network:
        return [network]
    rows = db.query(
        "SELECT DISTINCT network_name AS n FROM device_assets "
        "UNION SELECT DISTINCT name AS n FROM networks "
        "UNION SELECT DISTINCT network_name AS n FROM ip_subnets"
    )
    return sorted({r["n"] for r in rows if r.get("n")})


def _ipam_metrics(network: str | None) -> dict[str, Any]:
    try:
        subs = ipam.list_subnets(network or "")
    except Exception:  # noqa: BLE001
        subs = []
    enabled = [s for s in subs if s.get("enabled", True)]
    total = sum(int(s.get("usable_total") or 0) for s in enabled)
    allocated = sum(int(s.get("allocated") or 0) for s in enabled)
    observed = sum(int(s.get("observed") or 0) for s in enabled)
    reserved = sum(int(s.get("reserved") or 0) for s in enabled)
    disabled = sum(int(s.get("disabled") or 0) for s in enabled)
    free = sum(int(s.get("free") or 0) for s in enabled)
    utilization = round((allocated + observed) / max(total, 1) * 100, 1) if total else 0.0
    try:
        conflicts = ipam.compute_conflicts(network or None)
    except Exception:  # noqa: BLE001
        conflicts = []
    errors = [c for c in conflicts if c.get("severity") == "error"]
    warnings = [c for c in conflicts if c.get("severity") == "warning" and c.get("type") != "unregistered"]
    unregistered = sum(1 for c in conflicts if c.get("type") == "unregistered")
    return {
        "subnet_count": len(enabled), "total_ips": total, "allocated": allocated, "reserved": reserved,
        "observed": observed, "disabled": disabled, "free": free, "utilization": utilization,
        "errors": len(errors), "warnings": len(warnings), "conflicts": len(errors) + len(warnings),
        "unregistered": unregistered, "conflict_items": errors + warnings,
    }


def _raw_metrics(network: str | None) -> dict[str, Any]:
    nets = _scope_networks(network)
    where = " WHERE network_name = ?" if network else ""
    params = (network,) if network else ()
    # 附属 IP 归属到主设备，不计入已解析/已配置设备数
    attached_sub = "SELECT ip FROM devices WHERE COALESCE(parent_ip, '') <> ''"
    where_asset = (f"{where} AND " if where else " WHERE ") + f"device_ip NOT IN ({attached_sub})"
    assets = db.query_one(f"SELECT COUNT(*) AS c FROM device_assets{where_asset}", params)["c"]
    lldp = db.query_one(f"SELECT COUNT(*) AS c FROM lldp_neighbors{where}", params)["c"]
    arp = db.query_one(f"SELECT COUNT(*) AS c FROM arp_table{where}", params)["c"]
    mac = db.query_one(f"SELECT COUNT(*) AS c FROM mac_table{where}", params)["c"]
    last_parsed = db.query_one(f"SELECT MAX(updated_at) AS t FROM device_assets{where_asset}", params)["t"] or ""
    if network:
        configured = db.query_one(
            """SELECT COUNT(*) AS c FROM network_devices nd
               JOIN networks n ON n.id = nd.network_id
               JOIN devices d ON d.id = nd.device_id
               WHERE n.name = ? AND COALESCE(d.parent_ip, '') = ''""",
            (network,),
        )["c"]
    else:
        configured = db.query_one(
            """SELECT COUNT(DISTINCT nd.device_id) AS c FROM network_devices nd
               JOIN devices d ON d.id = nd.device_id
               WHERE COALESCE(d.parent_ip, '') = ''"""
        )["c"]
    iface_stats = db.query_one(
        f"""SELECT
              SUM(CASE WHEN lower(COALESCE(phy_status,'')) IN ('up','connected') THEN 1 ELSE 0 END) AS up,
              SUM(CASE WHEN lower(COALESCE(phy_status,'')) NOT IN ('up','connected') THEN 1 ELSE 0 END) AS down,
              SUM(CASE WHEN COALESCE(in_util,0) >= 80 OR COALESCE(out_util,0) >= 80 THEN 1 ELSE 0 END) AS high,
              SUM(CASE WHEN COALESCE(in_errors,0) > 0 OR COALESCE(out_errors,0) > 0 THEN 1 ELSE 0 END) AS errs
            FROM interface_table{where}""", params
    ) or {}
    return {
        "networks": nets, "devices": assets, "configured": configured, "lldp": lldp, "arp": arp, "mac": mac,
        "last_parsed": last_parsed,
        "ports_up": int(iface_stats.get("up") or 0),
        "ports_down": int(iface_stats.get("down") or 0),
        "high_util_ports": int(iface_stats.get("high") or 0),
        "error_ports": int(iface_stats.get("errs") or 0),
        "ip": _ipam_metrics(network),
    }


def _topology_totals(networks: list[str]) -> dict[str, int]:
    from ..core import analysis

    totals = {"cycles": 0, "bridges": 0, "isolated": 0, "articulations": 0}
    for net in networks:
        has_asset = db.query_one("SELECT 1 AS ok FROM device_assets WHERE network_name = ? LIMIT 1", (net,))
        if not has_asset:
            continue
        try:
            res = analysis.audit(net)
            s = res.get("summary") or {}
            for k in totals:
                totals[k] += int(s.get(k) or 0)
        except Exception:  # noqa: BLE001
            continue
    return totals


def _stp_blocking(network: str | None) -> list[dict[str, Any]]:
    sql = ("SELECT s.*, a.hostname FROM stp_table s LEFT JOIN device_assets a "
           "ON a.network_name = s.network_name AND a.device_ip = s.device_ip")
    where = " WHERE lower(COALESCE(s.state,'')) IN ('discarding','blocking','blk')"
    params: list[Any] = []
    if network:
        where += " AND s.network_name = ?"
        params.append(network)
    return db.query(sql + where, params)


def _collection_stats(network: str | None) -> dict[str, Any]:
    sql = "SELECT * FROM backup_logs"
    params: list[Any] = []
    if network:
        sql += " WHERE network_name = ?"
        params.append(network)
    sql += " ORDER BY id DESC LIMIT 10"
    rows = db.query(sql, params)
    if not rows:
        return {"total": 0, "success": 0, "success_rate": 0.0, "last_status": ""}
    score = sum(1.0 if r.get("status") == "success" else 0.5 if r.get("status") == "partial" else 0.0 for r in rows)
    return {
        "total": len(rows), "success": sum(1 for r in rows if r.get("status") == "success"),
        "success_rate": round(score / len(rows) * 100, 1), "last_status": rows[0].get("status", ""),
        "last_time": rows[0].get("end_time") or rows[0].get("start_time") or "",
    }


def compute(network: str | None = None, include_trends: bool = True) -> dict[str, Any]:
    """计算健康分与分项（可针对单个网络或全局聚合）。"""
    raw = _raw_metrics(network)
    nets = raw["networks"]
    now = datetime.datetime.now()

    # 1) 设备快照覆盖
    parsed, configured = raw["devices"], raw["configured"]
    if configured > 0:
        coverage_score = min(100.0, parsed / configured * 100)
        coverage_detail = f"已解析 {parsed} 台 / 已配置 {configured} 台"
    elif parsed > 0:
        coverage_score = 100.0
        coverage_detail = f"已解析 {parsed} 台（未配置设备台账）"
    else:
        coverage_score = 0.0
        coverage_detail = "尚未解析任何设备快照"
    coverage_value = f"{parsed}/{configured if configured else parsed}" if (parsed or configured) else "0/0"

    # 2) 数据新鲜度
    last_dt = _parse_dt(raw["last_parsed"])
    if last_dt is None:
        fresh_score = 0.0
        fresh_detail = "暂无解析记录"
    else:
        age_days = (now - last_dt).total_seconds() / 86400
        if age_days <= 1:
            fresh_score = 100.0
        elif age_days <= 3:
            fresh_score = 85.0
        elif age_days <= 7:
            fresh_score = 70.0
        elif age_days <= 30:
            fresh_score = 45.0
        else:
            fresh_score = 20.0
        fresh_detail = f"最近解析：{raw['last_parsed'][:16]}（{age_days:.1f} 天前）"

    # 3) 拓扑健康
    topo = _topology_totals(nets)
    # 单链路不视为故障：不计入扣分与告警项
    topo_score = max(0.0, 100.0 - topo["cycles"] * 15 - topo["isolated"] * 10)
    topo_detail = f"环路 {topo['cycles']} · 孤立设备 {topo['isolated']}"

    # 4) 生成树
    blocking = _stp_blocking(network)
    stp_score = max(0.0, 100.0 - len(blocking) * 10)
    stp_detail = f"阻塞端口 {len(blocking)} 个" if blocking else "未发现阻塞端口"

    # 5) IP 地址
    ipm = raw["ip"]
    if ipm["subnet_count"] == 0:
        ip_score = 100.0
        ip_detail = "尚未配置 IP 网段"
    else:
        ip_score = max(0.0, 100.0 - ipm["errors"] * 12 - min(ipm["warnings"], 10) * 5
                       - min(ipm["unregistered"], 20) * 1.5 - max(0.0, ipm["utilization"] - 85) * 1.5)
        ip_detail = (f"使用率 {ipm['utilization']}% · 冲突 {ipm['conflicts']} · "
                     f"未登记 {ipm['unregistered']}")

    # 6) 采集成功率
    coll = _collection_stats(network)
    if coll["total"] == 0:
        coll_score = 85.0
        coll_detail = "暂无采集执行记录"
    else:
        coll_score = coll["success_rate"]
        coll_detail = f"最近 {coll['total']} 次采集成功率 {coll['success_rate']}%"
    coll_value = f"{coll['success_rate']}%" if coll["total"] else "-"

    # 7) 告警
    al = alerts.summary(network or "")
    al_score = max(0.0, 100.0 - al.get("critical", 0) * 20 - al.get("warning", 0) * 8 - al.get("info", 0) * 2)
    al_detail = f"未关闭告警 {al.get('active', 0)} 条（严重 {al.get('critical', 0)} / 告警 {al.get('warning', 0)}）"

    dims = [
        {"key": "coverage", "label": "设备快照覆盖", "value": coverage_value, "score": round(coverage_score),
         "detail": coverage_detail, "route": "/snapshots"},
        {"key": "freshness", "label": "数据新鲜度", "value": f"{fresh_score:.0f}", "score": round(fresh_score),
         "detail": fresh_detail, "route": "/collect"},
        {"key": "topology", "label": "拓扑健康", "value": str(topo["cycles"] + topo["isolated"]),
         "score": round(topo_score), "detail": topo_detail, "route": "/analysis"},
        {"key": "stp", "label": "生成树", "value": str(len(blocking)), "score": round(stp_score),
         "detail": stp_detail, "route": "/analysis"},
        {"key": "ipam", "label": "IP 地址", "value": f"{ipm['utilization']}%" if ipm["subnet_count"] else "-",
         "score": round(ip_score), "detail": ip_detail, "route": "/ipam"},
        {"key": "collection", "label": "采集成功率", "value": coll_value, "score": round(coll_score),
         "detail": coll_detail, "route": "/collect"},
        {"key": "alerts", "label": "告警", "value": str(al.get("active", 0)), "score": round(al_score),
         "detail": al_detail, "route": "/alerts"},
    ]
    for d in dims:
        d["status"] = _status(d["score"])
        d["weight"] = DIMENSION_WEIGHTS.get(d["key"], 0.1)
    overall = sum(d["score"] * d["weight"] for d in dims) / max(sum(d["weight"] for d in dims), 0.001)
    overall = round(max(0.0, min(100.0, overall)))
    level = "good" if overall >= 85 else "warn" if overall >= 65 else "bad"
    level_label = {"good": "运行良好", "warn": "需要关注", "bad": "风险较高"}[level]

    result: dict[str, Any] = {
        "network": network or "",
        "score": overall, "level": level, "level_label": level_label,
        "updated_at": _now(),
        "dimensions": dims,
        "raw": {
            "devices": parsed, "configured": configured, "lldp": raw["lldp"], "arp": raw["arp"], "mac": raw["mac"],
            "ports_up": raw["ports_up"], "ports_down": raw["ports_down"],
            "high_util_ports": raw["high_util_ports"], "error_ports": raw["error_ports"],
            "last_parsed": raw["last_parsed"], "topology": topo, "stp_blocking": len(blocking),
            "ip": {k: v for k, v in ipm.items() if k != "conflict_items"},
            "collection": coll, "alerts": al,
        },
    }
    if include_trends:
        sql = "SELECT * FROM metric_samples"
        params: list[Any] = []
        if network:
            sql += " WHERE network_name = ?"
            params.append(network)
        sql += " ORDER BY id DESC LIMIT 12"
        samples = list(reversed(db.query(sql, params)))
        result["trends"] = [
            {"t": s["created_at"][5:16], "utilization": s["utilization"], "devices": s["devices"],
             "conflicts": s["ip_conflicts"], "score": s["health_score"], "network": s["network_name"]}
            for s in samples
        ]
        result["recent_alerts"] = db.query(
            "SELECT * FROM alerts WHERE status IN ('open','acked')"
            + (" AND network_name = ?" if network else "")
            + " ORDER BY id DESC LIMIT 6",
            (network,) if network else (),
        )
        result["recent_changes"] = db.query(
            "SELECT * FROM change_events"
            + (" WHERE network_name = ?" if network else "")
            + " ORDER BY id DESC LIMIT 8",
            (network,) if network else (),
        )
    return result


def record_sample(network: str, run_id: int = 0) -> dict[str, Any]:
    raw = _raw_metrics(network)
    h = compute(network, include_trends=False)
    ipm = raw["ip"]
    db.execute(
        """INSERT INTO metric_samples(network_name, run_id, devices, lldp, arp, mac, ports_up, ports_down,
           high_util_ports, error_ports, ip_total, ip_allocated, ip_observed, ip_conflicts, utilization, health_score)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (network, run_id, raw["devices"], raw["lldp"], raw["arp"], raw["mac"], raw["ports_up"], raw["ports_down"],
         raw["high_util_ports"], raw["error_ports"], ipm["total_ips"], ipm["allocated"], ipm["observed"],
         ipm["conflicts"], ipm["utilization"], h["score"]),
    )
    return {"score": h["score"], "metrics": raw}


def evaluate_alerts(network: str) -> None:
    """基于当前解析数据评估规则告警（STP 阻塞 / IP 冲突 / IP 使用率）。"""
    try:
        blocking = _stp_blocking(network)
        if blocking:
            detail = "；".join(
                f"{r.get('hostname') or r.get('device_ip')} {r.get('interface')} {r.get('state')}"
                for r in blocking[:12]
            )
            alerts.create(network, "stp_blocking", f"STP 存在 {len(blocking)} 个阻塞端口", detail,
                          severity="warning", object_type="network", object_id=network)
        else:
            alerts.resolve(network, "stp_blocking")
    except Exception:  # noqa: BLE001
        pass
    try:
        ipm = _ipam_metrics(network)
        if ipm["conflicts"]:
            detail = "；".join(
                f"{c.get('ip_address')}: {c.get('label')}（{c.get('message')}）" for c in ipm["conflict_items"][:12]
            )
            sev = "critical" if ipm["errors"] else "warning"
            alerts.create(network, "ip_conflict", f"IP 地址冲突/异常 {ipm['conflicts']} 项", detail,
                          severity=sev, object_type="network", object_id=network)
        else:
            alerts.resolve(network, "ip_conflict")
        try:
            threshold = float(db.get_setting("util_alert_threshold", "90") or 90)
        except ValueError:
            threshold = 90.0
        if ipm["subnet_count"] and ipm["utilization"] >= threshold:
            alerts.create(network, "ip_util_high", f"IP 使用率过高：{ipm['utilization']}%",
                          f"已超过阈值 {threshold}%（已分配 {ipm['allocated']} / 总量 {ipm['total_ips']}）",
                          severity="warning", object_type="network", object_id=network)
        else:
            alerts.resolve(network, "ip_util_high")
    except Exception:  # noqa: BLE001
        pass
