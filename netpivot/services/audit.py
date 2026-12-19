"""操作审计日志：记录关键管理与变更动作，支持检索与统计。"""
from __future__ import annotations

from contextvars import ContextVar
from typing import Any

from .. import db

_REQUEST_USER: ContextVar[dict[str, Any] | None] = ContextVar("netpivot_audit_user", default=None)


def set_request_user(user: dict[str, Any] | None):
    return _REQUEST_USER.set(user)


def reset_request_user(token) -> None:
    try:
        _REQUEST_USER.reset(token)
    except Exception:  # noqa: BLE001
        pass


def _who(user: Any) -> tuple[str, str]:
    if user is None:
        user = _REQUEST_USER.get()
    if isinstance(user, dict):
        return user.get("username", "") or "", user.get("role", "") or ""
    if isinstance(user, str):
        return user, ""
    return "", ""


def log(action: str, target: str = "", detail: str = "", user: Any = None, ip: str = "") -> None:
    """写入审计日志；失败不影响主流程。"""
    username, role = _who(user)
    try:
        db.execute(
            "INSERT INTO audit_logs(username, role, action, target, detail, ip) VALUES (?,?,?,?,?,?)",
            (username, role, action, str(target or "")[:240], str(detail or "")[:2000], str(ip or "")[:64]),
        )
    except Exception:  # noqa: BLE001
        pass


def list_logs(action: str = "", username: str = "", q: str = "", start: str = "", end: str = "",
              page: int = 1, page_size: int = 50) -> dict[str, Any]:
    where: list[str] = []
    params: list[Any] = []
    if action:
        where.append("action LIKE ?")
        params.append(f"%{action}%")
    if username:
        where.append("username LIKE ?")
        params.append(f"%{username}%")
    if q:
        where.append("(target LIKE ? OR detail LIKE ? OR action LIKE ? OR username LIKE ?)")
        params.extend([f"%{q}%"] * 4)
    if start:
        where.append("ts >= ?")
        params.append(f"{start} 00:00:00" if len(start) <= 10 else start)
    if end:
        where.append("ts <= ?")
        params.append(f"{end} 23:59:59" if len(end) <= 10 else end)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    total = db.query_one(f"SELECT COUNT(*) AS c FROM audit_logs{clause}", params)["c"]
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 50), 200))
    rows = db.query(
        f"SELECT * FROM audit_logs{clause} ORDER BY id DESC LIMIT ? OFFSET ?",
        params + [page_size, (page - 1) * page_size],
    )
    actions = [r["action"] for r in db.query("SELECT DISTINCT action FROM audit_logs ORDER BY action")]
    return {"items": rows, "total": total, "page": page, "page_size": page_size, "actions": actions}
