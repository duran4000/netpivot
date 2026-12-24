"""用户认证、注册审批与用户管理接口。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request

from ..permissions import has_permission
from ..services import api_tokens, audit, guard
from ..services import auth as auth_service
from ..services import registration as reg_service

router = APIRouter(prefix="/api/auth")


def _extract_token(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(401, "未登录", headers={"WWW-Authenticate": "Bearer"})
    parts = authorization.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(401, "认证信息格式错误", headers={"WWW-Authenticate": "Bearer"})
    return parts[1].strip()


def get_current_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    token = _extract_token(authorization)
    user = auth_service.get_user_by_token(token)
    if not user:
        # 会话令牌无效时尝试按 API 令牌认证（仅限集成/只读或管理员显式签发的令牌）
        user = api_tokens.authenticate(token)
    if not user:
        raise HTTPException(401, "登录已过期，请重新登录", headers={"WWW-Authenticate": "Bearer"})
    return user


def require_perm(permission: str):
    def _dep(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if not has_permission(user.get("role"), permission):
            raise HTTPException(403, "无权限执行此操作")
        return user
    return _dep


require_admin = require_perm("users.manage")


# ================= 公开接口 =================
@router.post("/login")
def login(request: Request, payload: dict[str, Any] = Body(...)):
    client_key = guard.client_ip(request)
    username = payload.get("username", "")
    try:
        res = auth_service.login_and_issue(username, payload.get("password", ""), client_key,
                                           otp_code=str(payload.get("otp_code") or ""),
                                           user_agent=request.headers.get("user-agent", ""))
    except ValueError as exc:
        audit.log("登录失败", username, str(exc), {"username": username, "role": ""}, ip=client_key)
        guard.note_login_failure(client_key)
        raise HTTPException(400, str(exc)) from exc
    guard.clear_login_failures(client_key)
    audit.log("登录成功", username, "登录系统", {"username": username, "role": (res.get("user") or {}).get("role", "")}, ip=client_key)
    return res


@router.post("/register")
def register(payload: dict[str, Any] = Body(...)):
    """提交注册申请（不直接创建账号），等待管理员审批。"""
    try:
        return reg_service.submit_request(payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# ================= 当前用户 =================
@router.get("/me")
def me(user: dict[str, Any] = Depends(get_current_user)):
    return {k: v for k, v in user.items() if k != "token"}


# ================= 登录会话管理 =================
@router.get("/sessions")
def my_sessions(user: dict[str, Any] = Depends(get_current_user)):
    return {"items": auth_service.list_sessions(int(user["id"]), user.get("token", ""))}


@router.delete("/sessions")
def revoke_other_sessions(user: dict[str, Any] = Depends(get_current_user)):
    count = auth_service.revoke_other_sessions(int(user["id"]), user.get("token", ""))
    audit.log("下线其他登录会话", user.get("username", ""), f"共 {count} 个", user)
    return {"ok": True, "revoked": count}


@router.delete("/sessions/{sid}")
def revoke_session(sid: int, user: dict[str, Any] = Depends(get_current_user)):
    count = auth_service.revoke_session(int(user["id"]), sid)
    if not count:
        raise HTTPException(404, "会话不存在或已下线")
    audit.log("下线登录会话", user.get("username", ""), f"会话 #{sid}", user)
    return {"ok": True, "revoked": count}


@router.post("/logout")
def logout(user: dict[str, Any] = Depends(get_current_user)):
    auth_service.revoke_token(user.get("token", ""))
    audit.log("退出登录", user.get("username", ""), "", user)
    return {"ok": True}


@router.post("/change-password")
def change_password(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        auth_service.change_password(user["id"], payload.get("old_password", ""), payload.get("new_password", ""))
    except ValueError as exc:
        audit.log("修改密码失败", user.get("username", ""), str(exc), user)
        raise HTTPException(400, str(exc)) from exc
    audit.log("修改密码", user.get("username", ""), "用户自行修改密码并注销全部会话", user)
    return {"ok": True}


# ================= 管理员：用户管理 =================
@router.get("/users")
def list_users(user: dict[str, Any] = Depends(require_admin)):
    return auth_service.list_users()


@router.post("/users")
def create_user(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(require_admin)):
    try:
        created, generated = auth_service.create_user(
            payload.get("username", ""), payload.get("password") or None,
            role=payload.get("role") or "maintainer", enabled=bool(payload.get("enabled", True)),
            name=payload.get("name") or "", phone=payload.get("phone") or "",
            org=payload.get("org") or "", wecom_account=payload.get("wecom_account") or "",
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("创建用户", created.get("username", ""), f"角色={created.get('role')}", user)
    return {"ok": True, "user": created, "generated_password": generated}


@router.put("/users/{user_id}")
def update_user(user_id: int, payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(require_admin)):
    try:
        password = payload.get("password") or None
        updated = auth_service.update_user(
            user_id,
            username=payload.get("username") if "username" in payload else None,
            role=payload.get("role") if "role" in payload else None,
            enabled=bool(payload.get("enabled")) if "enabled" in payload else None,
            password=password,
            name=payload.get("name") if "name" in payload else None,
            phone=payload.get("phone") if "phone" in payload else None,
            org=payload.get("org") if "org" in payload else None,
            wecom_account=payload.get("wecom_account") if "wecom_account" in payload else None,
        )
        audit.log("修改用户", updated.get("username", f"#{user_id}"),
                  "字段：" + ",".join(k for k in payload.keys() if k != "password") + ("（重置密码）" if payload.get("password") else ""), user)
        return {"ok": True, "user": updated}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.delete("/users/{user_id}")
def delete_user(user_id: int, user: dict[str, Any] = Depends(require_admin)):
    try:
        auth_service.delete_user(user_id, operator_id=user.get("id"))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("删除用户", f"#{user_id}", "", user)
    return {"ok": True}


# ================= 管理员：注册申请审批 =================
@router.get("/registration-requests")
def list_registration_requests(status: str | None = Query(default=None), user: dict[str, Any] = Depends(require_admin)):
    return reg_service.list_requests(status)


@router.post("/registration-requests/{req_id}/approve")
def approve_registration(req_id: int, payload: dict[str, Any] = Body(default={}),
                         user: dict[str, Any] = Depends(require_admin)):
    try:
        res = reg_service.approve_request(
            req_id, user, channel=payload.get("channel") or "auto", origin=payload.get("origin") or "",
        )
        audit.log("注册审批通过", f"#{req_id}", f"审批人={user.get('username', '')}", user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/registration-requests/{req_id}/reject")
def reject_registration(req_id: int, payload: dict[str, Any] = Body(default={}),
                        user: dict[str, Any] = Depends(require_admin)):
    try:
        res = reg_service.reject_request(req_id, user, note=payload.get("note") or "")
        audit.log("注册审批驳回", f"#{req_id}", payload.get("note") or "", user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# ================= 双因子认证（TOTP） =================
@router.post("/totp/setup")
def totp_setup(user: dict[str, Any] = Depends(get_current_user)):
    if user.get("api_token"):
        raise HTTPException(400, "API 令牌无法绑定双因子认证")
    try:
        res = auth_service.totp_setup(int(user["id"]), user.get("username", ""))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("生成双因子密钥", user.get("username", ""), "待验证启用", user)
    return res


@router.post("/totp/enable")
def totp_enable(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    if user.get("api_token"):
        raise HTTPException(400, "API 令牌无法启用双因子认证")
    try:
        res = auth_service.totp_enable(int(user["id"]), str(payload.get("code") or ""))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("启用双因子认证", user.get("username", ""), "", user)
    return res


@router.post("/totp/disable")
def totp_disable(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    if user.get("api_token"):
        raise HTTPException(400, "API 令牌无法关闭双因子认证")
    try:
        res = auth_service.totp_disable(int(user["id"]), str(payload.get("password") or ""))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("关闭双因子认证", user.get("username", ""), "", user)
    return res


# ================= 管理员：API 令牌 =================
@router.get("/tokens")
def list_api_tokens(user: dict[str, Any] = Depends(require_admin)):
    return {"items": api_tokens.list_tokens()}


@router.post("/tokens")
def create_api_token(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(require_admin)):
    try:
        item, raw = api_tokens.create_token(
            payload.get("name", ""), role=payload.get("role") or "maintainer",
            days=int(payload.get("days") or 90), created_by=user.get("username", ""),
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("创建 API 令牌", item.get("name", ""), f"角色={item.get('role')} 过期={item.get('expires_at')}", user)
    return {"ok": True, "token": raw, "item": item}


@router.delete("/tokens/{tid}")
def revoke_api_token(tid: int, user: dict[str, Any] = Depends(require_admin)):
    try:
        api_tokens.revoke_token(tid)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("吊销 API 令牌", f"#{tid}", "", user)
    return {"ok": True}
