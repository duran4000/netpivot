"""注册申请与管理员审批流程：审批通过后创建账号（随机密码）并通过短信/企业微信下发。"""
from __future__ import annotations

import datetime
from typing import Any

from .. import db
from ..permissions import ROLE_ADMIN, ROLE_MAINTAINER, ROLE_REQUESTER, normalize_role
from . import auth as auth_service
from . import notifier

APPLY_ROLES = {ROLE_MAINTAINER, ROLE_REQUESTER}


def _prior(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"], "username": row["username"], "name": row.get("name", ""),
        "phone": row.get("phone", ""), "org": row.get("org", ""),
        "role": normalize_role(row.get("role")),
        "wecom_account": row.get("wecom_account", ""), "reason": row.get("reason", ""),
        "status": row.get("status", "pending"), "review_note": row.get("review_note", ""),
        "reviewed_by": row.get("reviewed_by", ""), "reviewed_at": row.get("reviewed_at", ""),
        "delivery_channel": row.get("delivery_channel", ""), "delivery_status": row.get("delivery_status", ""),
        "delivery_detail": row.get("delivery_detail", ""), "created_at": row.get("created_at", ""),
    }


def list_requests(status: str | None = None) -> list[dict[str, Any]]:
    if status:
        rows = db.query("SELECT * FROM registration_requests WHERE status = ? ORDER BY id DESC", (status,))
    else:
        rows = db.query("SELECT * FROM registration_requests ORDER BY CASE status WHEN 'pending' THEN 0 ELSE 1 END, id DESC")
    return [_prior(r) for r in rows]


def submit_request(payload: dict[str, Any]) -> dict[str, Any]:
    username = auth_service.validate_username(payload.get("username", ""))
    name = (payload.get("name") or "").strip()
    if not name or len(name) > 50:
        raise ValueError("请填写姓名（不超过 50 字）")
    phone = auth_service.validate_phone(payload.get("phone", ""))
    org = (payload.get("org") or "").strip()
    if not org or len(org) > 100:
        raise ValueError("请填写单位（不超过 100 字）")
    role = normalize_role(payload.get("role") or ROLE_MAINTAINER)
    if role not in APPLY_ROLES:
        raise ValueError("申请角色只能选择维护人员或网络申请人员")
    wecom_account = (payload.get("wecom_account") or "").strip()
    reason = (payload.get("reason") or "").strip()[:500]
    if db.query_one("SELECT id FROM users WHERE username = ?", (username,)):
        raise ValueError(f"用户名「{username}」已被占用，请更换")
    if db.query_one("SELECT id FROM registration_requests WHERE status = 'pending' AND username = ?", (username,)):
        raise ValueError("该用户名已有待审批的申请，请耐心等待")
    if db.query_one("SELECT id FROM registration_requests WHERE status = 'pending' AND phone = ?", (phone,)):
        raise ValueError("该手机号已有待审批的申请，请耐心等待")
    rid = db.execute(
        """INSERT INTO registration_requests(username, name, phone, org, role, wecom_account, reason, status)
           VALUES (?,?,?,?,?,?,?, 'pending')""",
        (username, name, phone, org, role, wecom_account, reason),
    )
    row = db.query_one("SELECT * FROM registration_requests WHERE id = ?", (rid,))
    return {"ok": True, "request_id": rid, "request": _prior(row),
            "message": "申请已提交，请等待管理员审批；审批通过后账号与随机密码将通过短信或企业微信发送。"}


def approve_request(req_id: int, reviewer: dict[str, Any], channel: str = "auto",
                    origin: str = "") -> dict[str, Any]:
    row = db.query_one("SELECT * FROM registration_requests WHERE id = ?", (req_id,))
    if not row:
        raise ValueError("申请不存在")
    if row["status"] != "pending":
        raise ValueError("该申请已处理，不能重复审批")
    role = normalize_role(row["role"])
    if role not in APPLY_ROLES:
        raise ValueError("申请角色无效")
    if db.query_one("SELECT id FROM users WHERE username = ?", (row["username"],)):
        raise ValueError(f"用户名「{row['username']}」已被占用，无法创建账号，请驳回后让申请人更换用户名")
    # 创建账号（随机密码）
    user, generated = auth_service.create_user(
        row["username"], None, role=role, enabled=True,
        name=row.get("name", ""), phone=row.get("phone", ""), org=row.get("org", ""),
        wecom_account=row.get("wecom_account", ""),
    )
    password = generated or ""
    delivery = notifier.deliver_credentials(
        channel or "auto", username=user["username"], password=password,
        phone=row.get("phone", ""), wecom_account=row.get("wecom_account", ""),
        name=row.get("name", ""), org=row.get("org", ""), origin=origin,
    )
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db.session() as conn:
        conn.execute(
            """UPDATE registration_requests SET status = 'approved', reviewed_by = ?, reviewed_at = ?,
               delivery_channel = ?, delivery_status = ?, delivery_detail = ? WHERE id = ?""",
            (reviewer.get("username", ""), now,
             "wecom" if delivery.get("ok") and delivery.get("channel") == "wecom" else (
                 "sms" if delivery.get("ok") else "none"),
             "success" if delivery.get("ok") else "failed",
             delivery.get("message", ""), req_id),
        )
    updated = db.query_one("SELECT * FROM registration_requests WHERE id = ?", (req_id,))
    return {
        "ok": True,
        "user": user,
        "password": password,  # 仅本次返回，供管理员在发送失败时手动告知
        "delivery": delivery,
        "request": _prior(updated),
    }


def reject_request(req_id: int, reviewer: dict[str, Any], note: str = "") -> dict[str, Any]:
    row = db.query_one("SELECT * FROM registration_requests WHERE id = ?", (req_id,))
    if not row:
        raise ValueError("申请不存在")
    if row["status"] != "pending":
        raise ValueError("该申请已处理，不能重复审批")
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db.session() as conn:
        conn.execute(
            """UPDATE registration_requests SET status = 'rejected', reviewed_by = ?, reviewed_at = ?,
               review_note = ? WHERE id = ?""",
            (reviewer.get("username", ""), now, (note or "").strip()[:500], req_id),
        )
    updated = db.query_one("SELECT * FROM registration_requests WHERE id = ?", (req_id,))
    return {"ok": True, "request": _prior(updated)}
