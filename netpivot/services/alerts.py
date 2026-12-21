"""告警中心：规则告警去重、自动恢复、确认/关闭与可选企业微信推送。"""
from __future__ import annotations

import threading
from typing import Any

from .. import db

SEVERITY_LABELS = {"critical": "严重", "warning": "告警", "info": "提示"}
RULE_LABELS = {
    "device_removed": "设备离线/快照缺失",
    "link_removed": "链路消失",
    "stp_blocking": "STP 阻塞端口",
    "ip_conflict": "IP 地址冲突",
    "unregistered_new": "新增未登记占用 IP",
    "collection_failed": "设备采集失败",
    "ip_util_high": "IP 使用率过高",
    "device_added": "新增设备",
    "parse_failed": "快照解析异常",
    "probe_down": "探测目标不可达",
    "snmp_down": "SNMP 采集失败",
    "syslog_keyword": "Syslog 关键字告警",
    "asset_eol": "资产 EOL 到期",
    "asset_warranty": "资产保修到期",
    "device_duplicate": "疑似重复设备",
}


def _now() -> str:
    import datetime

    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _notify_wecom(alert: dict[str, Any]) -> None:
    try:
        if db.get_setting("alert_wecom_enabled", "false").lower() != "true":
            return
        from . import notifier, wecom

        if not notifier.wecom_configured():
            return
        text = (
            f"【NetPivot 告警】{SEVERITY_LABELS.get(alert.get('severity'), alert.get('severity'))}\n"
            f"网络：{alert.get('network_name') or '-'}\n"
            f"标题：{alert.get('title')}\n"
            f"详情：{(alert.get('detail') or '')[:400]}"
        )
        threading.Thread(target=lambda: wecom.send_text(text), daemon=True).start()
    except Exception:  # noqa: BLE001
        pass


def _notify_all(alert: dict[str, Any]) -> None:
    _notify_wecom(alert)
    try:
        from . import webhook

        webhook.send_alert(alert)
    except Exception:  # noqa: BLE001
        pass


def create(network_name: str, rule_key: str, title: str, detail: str = "", *,
           severity: str = "warning", object_type: str = "", object_id: str = "",
           fingerprint: str = "", notify: bool = True) -> dict[str, Any] | None:
    network = network_name or ""
    fp = fingerprint or f"{network}|{rule_key}|{object_type}|{object_id}"
    now = _now()
    existing = db.query_one(
        "SELECT * FROM alerts WHERE fingerprint = ? ORDER BY id DESC LIMIT 1", (fp,)
    )
    if existing:
        if existing["status"] in ("open", "acked"):
            db.execute(
                "UPDATE alerts SET title=?, detail=?, severity=?, last_seen=?, count=count+1 WHERE id=?",
                (title[:240], detail[:2000], severity, now, existing["id"]),
            )
            return db.query_one("SELECT * FROM alerts WHERE id = ?", (existing["id"],))
        # 已关闭的告警重新出现：复用记录并重新打开
        db.execute(
            """UPDATE alerts SET status='open', title=?, detail=?, severity=?, first_seen=?, last_seen=?,
               count=1, acked_by='', acked_at='', closed_by='', closed_at='' WHERE id=?""",
            (title[:240], detail[:2000], severity, now, now, existing["id"]),
        )
        row = db.query_one("SELECT * FROM alerts WHERE id = ?", (existing["id"],))
    else:
        aid = db.execute(
            """INSERT INTO alerts(fingerprint, network_name, rule_key, severity, title, detail,
               object_type, object_id, status, first_seen, last_seen, count)
               VALUES (?,?,?,?,?, ?,?,?, 'open', ?, ?, 1)""",
            (fp, network, rule_key, severity, title[:240], detail[:2000],
             object_type, str(object_id or ""), now, now),
        )
        row = db.query_one("SELECT * FROM alerts WHERE id = ?", (aid,))
    if row and notify:
        _notify_all(row)
    return row


def resolve(network_name: str = "", rule_key: str = "", object_id: str | None = None,
            fingerprint: str = "") -> int:
    """自动恢复符合条件且仍处于 open/acked 的告警。"""
    now = _now()
    where = ["status IN ('open','acked')"]
    params: list[Any] = []
    if fingerprint:
        where = ["status IN ('open','acked')", "fingerprint = ?"]
        params.append(fingerprint)
    else:
        if network_name:
            where.append("network_name = ?")
            params.append(network_name)
        if rule_key:
            where.append("rule_key = ?")
            params.append(rule_key)
        if object_id is not None:
            where.append("object_id = ?")
            params.append(str(object_id))
    with db.session() as conn:
        cur = conn.execute(
            f"UPDATE alerts SET status='closed', closed_by='system', closed_at=? WHERE {' AND '.join(where)}",
            [now] + params,
        )
        return cur.rowcount


def get_alert(alert_id: int) -> dict[str, Any] | None:
    return db.query_one("SELECT * FROM alerts WHERE id = ?", (alert_id,))


def ack(alert_id: int, user: dict[str, Any]) -> dict[str, Any]:
    row = get_alert(alert_id)
    if not row:
        raise ValueError("告警不存在")
    if row["status"] == "closed":
        raise ValueError("告警已关闭")
    db.execute("UPDATE alerts SET status='acked', acked_by=?, acked_at=? WHERE id=?",
               (user.get("username", ""), _now(), alert_id))
    return get_alert(alert_id)  # type: ignore[return-value]


def close(alert_id: int, user: dict[str, Any]) -> dict[str, Any]:
    row = get_alert(alert_id)
    if not row:
        raise ValueError("告警不存在")
    db.execute("UPDATE alerts SET status='closed', closed_by=?, closed_at=? WHERE id=?",
               (user.get("username", ""), _now(), alert_id))
    return get_alert(alert_id)  # type: ignore[return-value]


def list_alerts(status: str = "", network: str = "", severity: str = "", q: str = "",
                page: int = 1, page_size: int = 50) -> dict[str, Any]:
    where: list[str] = []
    params: list[Any] = []
    if status:
        if status == "active":
            where.append("status IN ('open','acked')")
        else:
            where.append("status = ?")
            params.append(status)
    if network:
        where.append("network_name = ?")
        params.append(network)
    if severity:
        where.append("severity = ?")
        params.append(severity)
    if q:
        where.append("(title LIKE ? OR detail LIKE ? OR network_name LIKE ? OR rule_key LIKE ?)")
        params.extend([f"%{q}%"] * 4)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    total = db.query_one(f"SELECT COUNT(*) AS c FROM alerts{clause}", params)["c"]
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 50), 200))
    rows = db.query(
        f"SELECT * FROM alerts{clause} ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'acked' THEN 1 ELSE 2 END, "
        "CASE severity WHEN 'critical' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END, id DESC LIMIT ? OFFSET ?",
        params + [page_size, (page - 1) * page_size],
    )
    for r in rows:
        r["severity_label"] = SEVERITY_LABELS.get(r.get("severity", ""), r.get("severity", ""))
        r["rule_label"] = RULE_LABELS.get(r.get("rule_key", ""), r.get("rule_key", ""))
    return {"items": rows, "total": total, "page": page, "page_size": page_size}


def summary(network: str = "") -> dict[str, int]:
    sql = "SELECT status, severity, COUNT(*) AS c FROM alerts"
    params: list[Any] = []
    if network:
        sql += " WHERE network_name = ?"
        params.append(network)
    sql += " GROUP BY status, severity"
    out = {"active": 0, "open": 0, "acked": 0, "closed": 0, "critical": 0, "warning": 0, "info": 0}
    for r in db.query(sql, params):
        c = r["c"]
        if r["status"] in ("open", "acked"):
            out["active"] += c
        out[r["status"]] = out.get(r["status"], 0) + c
        if r["status"] in ("open", "acked"):
            out[r["severity"]] = out.get(r["severity"], 0) + c
    return out


def networks() -> list[str]:
    rows = db.query("SELECT DISTINCT network_name AS n FROM alerts WHERE network_name != '' ORDER BY network_name")
    return [r["n"] for r in rows]
