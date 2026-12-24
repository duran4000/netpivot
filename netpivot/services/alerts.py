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


FLAP_WINDOW_MINUTES = 10
FLAP_THRESHOLD = 3


def _now() -> str:
    import datetime

    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _parse_dt(value: str):
    import datetime

    try:
        return datetime.datetime.strptime((value or "").strip()[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


# ================= 维护窗口 / 静默 =================
def active_silence(network: str, rule_key: str, object_type: str = "", object_id: str = "",
                   severity: str = "") -> dict[str, Any] | None:
    """返回当前命中的维护窗口（网络/规则/对象/级别均为空表示不限制）。"""
    now = _now()
    rows = db.query(
        "SELECT * FROM alert_silences WHERE enabled = 1 AND (ends_at = '' OR ends_at >= ?) "
        "AND (starts_at = '' OR starts_at <= ?) ORDER BY id DESC",
        (now, now),
    )
    for s in rows:
        if (s.get("network_name") or "") and s["network_name"] != network:
            continue
        if (s.get("rule_key") or "") and s["rule_key"] != rule_key:
            continue
        if (s.get("object_type") or "") and s["object_type"] != object_type:
            continue
        if (s.get("object_id") or "") and s["object_id"] != str(object_id or ""):
            continue
        if (s.get("severity") or "") and s["severity"] != severity:
            continue
        return s
    return None


def list_silences() -> list[dict[str, Any]]:
    now = _now()
    rows = db.query("SELECT * FROM alert_silences ORDER BY id DESC")
    for r in rows:
        r["rule_label"] = RULE_LABELS.get(r.get("rule_key", ""), r.get("rule_key") or "全部规则")
        r["active"] = bool(r.get("enabled")) and (not r.get("ends_at") or r["ends_at"] >= now)
        r["expired"] = bool(r.get("ends_at")) and r["ends_at"] < now
    return rows


def create_silence(payload: dict[str, Any], user: dict[str, Any]) -> dict[str, Any]:
    import datetime

    hours = payload.get("hours")
    try:
        hours = float(hours)
    except (TypeError, ValueError):
        hours = 4.0
    hours = max(0.1, min(hours, 24 * 30))
    now_dt = datetime.datetime.now()
    ends_at = (now_dt + datetime.timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
    network = (payload.get("network_name") or "").strip()
    rule_key = (payload.get("rule_key") or "").strip()
    object_type = (payload.get("object_type") or "").strip()
    object_id = str(payload.get("object_id") or "").strip()
    severity = (payload.get("severity") or "").strip()
    reason = (payload.get("reason") or "").strip()
    if severity and severity not in SEVERITY_LABELS:
        severity = ""
    row_id = db.execute(
        """INSERT INTO alert_silences(network_name, rule_key, object_type, object_id, severity, reason,
           starts_at, ends_at, created_by, created_at, enabled)
           VALUES (?,?,?,?,?,?,?,?,?,?,1)""",
        (network, rule_key, object_type, object_id, severity, reason[:200],
         now_dt.strftime("%Y-%m-%d %H:%M:%S"), ends_at, user.get("username", "") or "", _now()),
    )
    return db.query_one("SELECT * FROM alert_silences WHERE id = ?", (row_id,))  # type: ignore[return-value]


def delete_silence(silence_id: int) -> None:
    db.execute("DELETE FROM alert_silences WHERE id = ?", (silence_id,))


def _minutes_since(value: str) -> float | None:
    import datetime

    dt = _parse_dt(value)
    if not dt:
        return None
    return (datetime.datetime.now() - dt).total_seconds() / 60.0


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
    silence = active_silence(network, rule_key, object_type, str(object_id or ""), severity)
    silenced = 1 if silence else 0
    existing = db.query_one(
        "SELECT * FROM alerts WHERE fingerprint = ? ORDER BY id DESC LIMIT 1", (fp,)
    )
    if existing:
        if existing["status"] in ("open", "acked"):
            db.execute(
                "UPDATE alerts SET title=?, detail=?, severity=?, last_seen=?, count=count+1, silenced=? WHERE id=?",
                (title[:240], detail[:2000], severity, now, silenced, existing["id"]),
            )
            row = db.query_one("SELECT * FROM alerts WHERE id = ?", (existing["id"],))
            flap = int(row.get("flap") or 0) if row else 0
        else:
            # 抖动抑制：频繁“恢复后立刻重现”的告警累计抖动次数，超过阈值只记录不再重复通知
            flap_count = int(existing.get("flap_count") or 0)
            mins = _minutes_since(existing.get("closed_at") or "")
            if mins is not None and mins <= FLAP_WINDOW_MINUTES:
                flap_count += 1
            else:
                flap_count = 0
            flap = 1 if flap_count >= FLAP_THRESHOLD else 0
            # 已关闭的告警重新出现：复用记录并重新打开
            db.execute(
                """UPDATE alerts SET status='open', title=?, detail=?, severity=?, first_seen=?, last_seen=?,
                   count=1, acked_by='', acked_at='', closed_by='', closed_at='', silenced=?,
                   flap=?, flap_count=? WHERE id=?""",
                (title[:240], detail[:2000], severity, now, now, silenced,
                 flap, flap_count, existing["id"]),
            )
            row = db.query_one("SELECT * FROM alerts WHERE id = ?", (existing["id"],))
    else:
        aid = db.execute(
            """INSERT INTO alerts(fingerprint, network_name, rule_key, severity, title, detail,
               object_type, object_id, status, first_seen, last_seen, count, silenced, flap, flap_count)
               VALUES (?,?,?,?,?, ?,?,?, 'open', ?, ?, 1, ?, 0, 0)""",
            (fp, network, rule_key, severity, title[:240], detail[:2000],
             object_type, str(object_id or ""), now, now, silenced),
        )
        row = db.query_one("SELECT * FROM alerts WHERE id = ?", (aid,))
        flap = 0
    if row and notify and not silenced and not flap:
        _notify_all(row)
        if rule_key in ("device_added", "device_removed"):
            try:
                from . import webhook

                webhook.send_event("device", {
                    "action": "added" if rule_key == "device_added" else "removed",
                    "network": network, "device": str(object_id or ""),
                    "title": title, "detail": detail,
                })
            except Exception:  # noqa: BLE001
                pass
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
        r["silenced"] = int(r.get("silenced") or 0)
        r["flap"] = int(r.get("flap") or 0)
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
