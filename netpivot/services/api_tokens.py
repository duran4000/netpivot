"""只读/集成用 API 令牌：只存 SHA-256 摘要，支持角色、过期时间与吊销。"""
from __future__ import annotations

import datetime
import hashlib
import secrets
from typing import Any

from .. import db
from ..permissions import ROLE_ADMIN, ROLE_MAINTAINER, normalize_role


def _hash(raw: str) -> str:
    return hashlib.sha256((raw or "").encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def create_token(name: str, *, role: str = ROLE_MAINTAINER, days: int = 90,
                 created_by: str = "") -> tuple[dict[str, Any], str]:
    title = (name or "").strip()
    if not title or len(title) > 64:
        raise ValueError("令牌名称需为 1-64 个字符")
    role_ = normalize_role(role)
    if role_ not in (ROLE_ADMIN, ROLE_MAINTAINER):
        raise ValueError("API 令牌角色仅支持管理员或维护人员（只读）")
    try:
        days_i = max(1, min(int(days or 90), 3650))
    except (TypeError, ValueError):
        days_i = 90
    raw = "np_" + secrets.token_urlsafe(32)
    expires = (datetime.datetime.now() + datetime.timedelta(days=days_i)).strftime("%Y-%m-%d %H:%M:%S")
    tid = db.execute(
        """INSERT INTO api_tokens(name, token_hash, role, enabled, created_by, expires_at)
           VALUES (?,?,?,?,?,?)""",
        (title, _hash(raw), role_, 1, created_by or "", expires),
    )
    return get_token(tid), raw  # type: ignore[return-value]


def get_token(token_id: int) -> dict[str, Any] | None:
    row = db.query_one(
        """SELECT id, name, role, enabled, created_by, created_at, last_used, expires_at
           FROM api_tokens WHERE id = ?""", (int(token_id),))
    return dict(row) if row else None


def list_tokens() -> list[dict[str, Any]]:
    return db.query(
        """SELECT id, name, role, enabled, created_by, created_at, last_used, expires_at
           FROM api_tokens ORDER BY id DESC""")


def revoke_token(token_id: int) -> bool:
    if not db.query_one("SELECT id FROM api_tokens WHERE id = ?", (int(token_id),)):
        raise ValueError("API 令牌不存在")
    db.execute("DELETE FROM api_tokens WHERE id = ?", (int(token_id),))
    return True


def authenticate(raw_token: str) -> dict[str, Any] | None:
    """根据原始令牌返回等效用户信息；无效、禁用或过期返回 None。"""
    raw = (raw_token or "").strip()
    if not raw.startswith("np_"):
        return None
    row = db.query_one("SELECT * FROM api_tokens WHERE token_hash = ?", (_hash(raw),))
    if not row or not int(row.get("enabled") or 0):
        return None
    now = _now()
    if row.get("expires_at") and row["expires_at"] < now:
        return None
    try:
        # 每分钟最多回写一次 last_used，避免每个请求都写库
        if not row.get("last_used") or row["last_used"][:16] != now[:16]:
            db.execute("UPDATE api_tokens SET last_used = ? WHERE id = ?", (now, row["id"]))
    except Exception:  # noqa: BLE001
        pass
    return {
        "id": 0, "username": f"api:{row['name']}", "role": normalize_role(row.get("role")),
        "enabled": True, "name": row.get("name", ""), "phone": "", "org": "",
        "wecom_account": "", "created_at": row.get("created_at", ""), "last_login": "",
        "must_change_password": False, "password_reset_required": False, "api_token": True,
    }
