"""运维工单：告警转工单、人工工单与处理闭环。"""
from __future__ import annotations

import datetime
from typing import Any

from .. import db

STATUSES = ("open", "in_progress", "resolved", "closed")
PRIORITIES = ("low", "normal", "high", "urgent")
STATUS_LABELS = {"open": "待处理", "in_progress": "处理中", "resolved": "已解决", "closed": "已关闭"}
PRIORITY_LABELS = {"low": "低", "normal": "普通", "high": "高", "urgent": "紧急"}


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _decorate(row: dict[str, Any]) -> dict[str, Any]:
    row = dict(row)
    row["status_label"] = STATUS_LABELS.get(row.get("status", ""), row.get("status", ""))
    row["priority_label"] = PRIORITY_LABELS.get(row.get("priority", ""), row.get("priority", ""))
    return row


def get_ticket(ticket_id: int) -> dict[str, Any] | None:
    row = db.query_one("SELECT * FROM tickets WHERE id = ?", (int(ticket_id),))
    return _decorate(row) if row else None


def create_ticket(title: str, content: str = "", *, ticket_type: str = "manual",
                  priority: str = "normal", network_name: str = "",
                  source_type: str = "", source_id: str = "",
                  assignee: str = "", created_by: str = "") -> dict[str, Any]:
    title = (title or "").strip()
    if not title:
        raise ValueError("工单标题不能为空")
    if len(title) > 200:
        raise ValueError("工单标题过长（上限 200 字）")
    pr = (priority or "normal").lower()
    if pr not in PRIORITIES:
        pr = "normal"
    tid = db.execute(
        """INSERT INTO tickets(title, content, ticket_type, priority, status, network_name,
           source_type, source_id, assignee, created_by) VALUES (?,?,?,?,'open',?,?,?,?,?)""",
        (title, (content or "")[:4000], (ticket_type or "manual")[:40], pr, network_name or "",
         source_type or "", str(source_id or ""), (assignee or "")[:64], created_by or ""),
    )
    row = get_ticket(tid)
    _emit("created", row)
    return row  # type: ignore[return-value]


def _emit(action: str, row: dict[str, Any] | None) -> None:
    if not row:
        return
    try:
        from . import webhook

        webhook.send_event("ticket", {
            "action": action, "id": row.get("id"), "title": row.get("title"),
            "status": row.get("status"), "priority": row.get("priority"),
            "network": row.get("network_name"), "assignee": row.get("assignee"),
            "created_by": row.get("created_by"),
        })
    except Exception:  # noqa: BLE001
        pass


def from_alert(alert_id: int, user: dict[str, Any]) -> dict[str, Any]:
    alert = db.query_one("SELECT * FROM alerts WHERE id = ?", (int(alert_id),))
    if not alert:
        raise ValueError("告警不存在")
    existing = db.query_one(
        """SELECT * FROM tickets WHERE source_type = 'alert' AND source_id = ? AND status IN ('open','in_progress')
           ORDER BY id DESC LIMIT 1""", (str(alert_id),))
    if existing:
        return _decorate(existing)
    severity = (alert.get("severity") or "warning").lower()
    priority = "urgent" if severity == "critical" else ("high" if severity == "warning" else "normal")
    content = (f"来源告警 #{alert.get('id')}（{alert.get('rule_key')}）\n"
               f"设备/对象：{alert.get('object_type') or '-'} {alert.get('object_id') or ''}\n"
               f"首次出现：{alert.get('first_seen') or '-'}，最近出现：{alert.get('last_seen') or '-'}\n"
               f"详情：\n{alert.get('detail') or ''}")
    return create_ticket(
        f"[告警] {alert.get('title') or '未命名告警'}", content,
        ticket_type="alert", priority=priority, network_name=alert.get("network_name") or "",
        source_type="alert", source_id=str(alert_id),
        created_by=(user or {}).get("username", ""),
    )


def list_tickets(status: str = "", network: str = "", priority: str = "", q: str = "",
                 limit: int = 100, page: int = 1, page_size: int = 50) -> dict[str, Any]:
    where: list[str] = []
    params: list[Any] = []
    if status:
        if status == "active":
            where.append("status IN ('open','in_progress')")
        else:
            where.append("status = ?")
            params.append(status)
    if network:
        where.append("network_name = ?")
        params.append(network)
    if priority:
        where.append("priority = ?")
        params.append(priority)
    if q:
        where.append("(title LIKE ? OR content LIKE ? OR assignee LIKE ? OR CAST(id AS TEXT) = ?)")
        params.extend([f"%{q}%", f"%{q}%", f"%{q}%", q.strip()])
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    total = db.query_one(f"SELECT COUNT(*) AS c FROM tickets{clause}", params)["c"]
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 50), 200))
    rows = db.query(
        f"""SELECT * FROM tickets{clause}
            ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'in_progress' THEN 1 WHEN 'resolved' THEN 2 ELSE 3 END,
                     CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END,
                     id DESC LIMIT ? OFFSET ?""",
        params + [page_size, (page - 1) * page_size],
    )
    return {"items": [_decorate(r) for r in rows], "total": total, "page": page, "page_size": page_size,
            "counts": summary()}


def summary() -> dict[str, int]:
    out = {s: 0 for s in STATUSES}
    for r in db.query("SELECT status, COUNT(*) AS c FROM tickets GROUP BY status"):
        out[r["status"]] = r["c"]
    return out


def update_ticket(ticket_id: int, payload: dict[str, Any], user: dict[str, Any]) -> dict[str, Any]:
    row = db.query_one("SELECT * FROM tickets WHERE id = ?", (int(ticket_id),))
    if not row:
        raise ValueError("工单不存在")
    fields: dict[str, Any] = {}
    if "title" in payload and str(payload.get("title") or "").strip():
        fields["title"] = str(payload["title"]).strip()[:200]
    if "content" in payload:
        fields["content"] = str(payload.get("content") or "")[:4000]
    if "priority" in payload:
        pr = str(payload.get("priority") or "normal").lower()
        if pr in PRIORITIES:
            fields["priority"] = pr
    if "assignee" in payload:
        fields["assignee"] = str(payload.get("assignee") or "").strip()[:64]
    if "network_name" in payload:
        fields["network_name"] = str(payload.get("network_name") or "").strip()
    if "resolution" in payload:
        fields["resolution"] = str(payload.get("resolution") or "")[:2000]
    new_status = str(payload.get("status") or "").strip().lower()
    if new_status:
        if new_status not in STATUSES:
            raise ValueError("无效的工单状态")
        fields["status"] = new_status
        if new_status in ("resolved", "closed"):
            fields["resolved_by"] = (user or {}).get("username", "")
            fields["resolved_at"] = _now()
    if not fields:
        return get_ticket(ticket_id)  # type: ignore[return-value]
    fields["updated_at"] = _now()
    cols = ", ".join(f"{k} = ?" for k in fields)
    db.execute(f"UPDATE tickets SET {cols} WHERE id = ?", list(fields.values()) + [int(ticket_id)])
    row = get_ticket(ticket_id)
    _emit("updated", row)
    return row  # type: ignore[return-value]
