"""用户、角色与会话管理（含管理员数量约束、密码规范、登录失败锁定）。"""
from __future__ import annotations

import datetime
import hashlib
import re
import secrets
import threading
import time
from typing import Any

from .. import db
from . import crypto
from ..permissions import (
    BUILTIN_ADMIN, ROLE_ADMIN, ROLE_MAINTAINER, ROLE_REQUESTER, normalize_role,
)
from ..security import check_password_policy, generate_random_password, hash_password, verify_password

ROLES = {ROLE_ADMIN, ROLE_MAINTAINER, ROLE_REQUESTER}
USERNAME_RE = re.compile(r"^[\w.\-]{2,32}$", re.UNICODE)
PHONE_RE = re.compile(r"^[0-9+\-]{6,20}$")
SESSION_DAYS = 7

# 登录失败锁定（内存级：同用户名 + 客户端 IP，10 分钟内失败 5 次则锁定）
LOGIN_FAIL_WINDOW = 600
LOGIN_FAIL_LIMIT = 5
_login_failures: dict[str, list[float]] = {}
_login_lock = threading.Lock()
# TOTP 防重放：记录每个用户最近一次成功登录使用的时间步
_totp_last_counter: dict[int, int] = {}
_totp_counter_lock = threading.Lock()


def _reset_totp_replay(user_id: int) -> None:
    with _totp_counter_lock:
        _totp_last_counter.pop(int(user_id), None)


def public_user(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    return {
        "id": row["id"],
        "username": row["username"],
        "role": normalize_role(row["role"]),
        "enabled": bool(row["enabled"]),
        "name": row.get("name", "") or "",
        "phone": row.get("phone", "") or "",
        "org": row.get("org", "") or "",
        "wecom_account": row.get("wecom_account", "") or "",
        "created_at": row.get("created_at", ""),
        "last_login": row.get("last_login", "") or "",
        "must_change_password": bool(row.get("must_change_password", 0)),
        "password_reset_required": bool(row.get("must_change_password", 0)),
        "totp_enabled": bool(row.get("totp_enabled", 0)),
    }


def _apply_default_admin_flag(user: dict[str, Any]) -> dict[str, Any]:
    """内置 admin 仍使用默认口令 netpivot 时，同样视为必须先修改密码。"""
    if user.get("username") == BUILTIN_ADMIN:
        try:
            from . import guard

            if guard.default_admin_password_in_use():
                user["must_change_password"] = True
        except Exception:  # noqa: BLE001
            pass
    return user


def validate_username(username: str) -> str:
    name = (username or "").strip()
    if not USERNAME_RE.match(name):
        raise ValueError("用户名需为 2-32 位字母、数字、下划线、点或短横线")
    return name


def validate_phone(phone: str) -> str:
    p = (phone or "").strip()
    if not PHONE_RE.match(p):
        raise ValueError("电话号码格式不正确（6-20 位数字，可含 + 或 -）")
    return p


def list_users() -> list[dict[str, Any]]:
    rows = db.query("SELECT * FROM users ORDER BY id")
    return [public_user(r) for r in rows]


def get_user(user_id: int) -> dict[str, Any] | None:
    return public_user(db.query_one("SELECT * FROM users WHERE id = ?", (user_id,)))


def get_user_row(user_id: int) -> dict[str, Any] | None:
    return db.query_one("SELECT * FROM users WHERE id = ?", (user_id,))


def count_other_admins(exclude_ids: set[int] | None = None, exclude_username: str | None = None) -> int:
    """统计除内置 admin 外的启用管理员数量（可排除指定用户）。"""
    rows = db.query("SELECT id, username FROM users WHERE role = ? AND enabled = 1", (ROLE_ADMIN,))
    count = 0
    for r in rows:
        if r["username"] == BUILTIN_ADMIN:
            continue
        if exclude_username and r["username"] == exclude_username:
            continue
        if exclude_ids and r["id"] in exclude_ids:
            continue
        count += 1
    return count


def create_user(username: str, password: str | None = None, *, role: str = ROLE_MAINTAINER,
                enabled: bool = True, name: str = "", phone: str = "", org: str = "",
                wecom_account: str = "") -> tuple[dict[str, Any], str | None]:
    """创建用户；password 为空时自动生成随机密码。返回 (用户, 生成的随机密码或 None)。"""
    name_ = validate_username(username)
    if name_ == BUILTIN_ADMIN:
        raise ValueError("内置管理员账号已存在")
    if db.query_one("SELECT id FROM users WHERE username = ?", (name_,)):
        raise ValueError(f"用户名「{name_}」已存在")
    role_ = normalize_role(role)
    if role_ not in ROLES:
        raise ValueError("无效的角色")
    if role_ == ROLE_ADMIN and count_other_admins() >= 1:
        raise ValueError("除内置 admin 外，最多只能有 1 名管理员")
    generated = None
    if not password:
        generated = generate_random_password()
        password = generated
    else:
        check_password_policy(password, name_)
    try:
        uid = db.execute(
            """INSERT INTO users(username, password_hash, role, enabled, name, phone, org, wecom_account, must_change_password)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (name_, hash_password(password), role_, 1 if enabled else 0, name_ if not name else name.strip(),
             phone.strip(), org.strip(), wecom_account.strip(), 1 if generated else 0),
        )
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"创建用户失败: {exc}") from exc
    return get_user(uid), generated  # type: ignore[return-value]


def update_user(user_id: int, *, role: str | None = None, enabled: bool | None = None,
                password: str | None = None, username: str | None = None,
                name: str | None = None, phone: str | None = None, org: str | None = None,
                wecom_account: str | None = None) -> dict[str, Any]:
    row = get_user_row(user_id)
    if not row:
        raise ValueError("用户不存在")
    is_builtin = row["username"] == BUILTIN_ADMIN
    new_name = row["username"]
    new_role = normalize_role(row["role"])
    new_enabled = int(row["enabled"])
    if username is not None and username.strip() != row["username"]:
        if is_builtin:
            raise ValueError("内置管理员账号名不可修改")
        new_name = validate_username(username)
        if db.query_one("SELECT id FROM users WHERE username = ? AND id != ?", (new_name, user_id)):
            raise ValueError(f"用户名「{new_name}」已存在")
    if role is not None:
        new_role = normalize_role(role)
        if new_role not in ROLES:
            raise ValueError("无效的角色")
    if enabled is not None:
        new_enabled = 1 if enabled else 0
    if is_builtin:
        if new_role != ROLE_ADMIN:
            raise ValueError("内置 admin 账号必须保持管理员角色")
        if not new_enabled:
            raise ValueError("内置 admin 账号不能被禁用")
    else:
        # 若提升为启用管理员，校验额外管理员数量
        becoming_admin = new_role == ROLE_ADMIN and new_enabled == 1 and not (
            normalize_role(row["role"]) == ROLE_ADMIN and int(row["enabled"]) == 1)
        if becoming_admin and count_other_admins(exclude_ids={user_id}) >= 1:
            raise ValueError("除内置 admin 外，最多只能有 1 名管理员")
    new_hash = row["password_hash"]
    must_change = int(row.get("must_change_password") or 0)
    if password:
        check_password_policy(password, new_name)
        new_hash = hash_password(password)
        must_change = 1
    with db.session() as conn:
        conn.execute(
            """UPDATE users SET username = ?, role = ?, enabled = ?, password_hash = ?,
               name = ?, phone = ?, org = ?, wecom_account = ?, must_change_password = ? WHERE id = ?""",
            (new_name, new_role, new_enabled, new_hash,
             row.get("name", "") if name is None else name.strip(),
             row.get("phone", "") if phone is None else phone.strip(),
             row.get("org", "") if org is None else org.strip(),
             row.get("wecom_account", "") if wecom_account is None else wecom_account.strip(),
             must_change, user_id),
        )
        # 禁用或重置密码后使该用户已有会话全部失效
        if (enabled is not None and not new_enabled) or password:
            conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))
    return get_user(user_id)  # type: ignore[return-value]


def delete_user(user_id: int, operator_id: int | None = None) -> None:
    row = get_user_row(user_id)
    if not row:
        raise ValueError("用户不存在")
    if row["username"] == BUILTIN_ADMIN:
        raise ValueError("内置 admin 账号不能删除")
    if operator_id is not None and operator_id == user_id:
        raise ValueError("不能删除当前登录账号")
    with db.session() as conn:
        conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    _reset_totp_replay(int(user_id))


# ================= 登录与防暴力破解 =================
def _fail_key(username: str, client_key: str = "") -> str:
    return f"{username.strip().lower()}|{client_key}"


def _ensure_not_locked(key: str) -> None:
    now = time.time()
    with _login_lock:
        fails = [t for t in _login_failures.get(key, []) if now - t < LOGIN_FAIL_WINDOW]
        _login_failures[key] = fails
        if len(fails) >= LOGIN_FAIL_LIMIT:
            wait = int((LOGIN_FAIL_WINDOW - (now - fails[0])) / 60) + 1
            raise ValueError(f"登录失败次数过多，请约 {wait} 分钟后再试")


def _record_fail(key: str) -> None:
    with _login_lock:
        _login_failures.setdefault(key, []).append(time.time())


def _clear_fail(key: str) -> None:
    with _login_lock:
        _login_failures.pop(key, None)


def authenticate(username: str, password: str, client_key: str = "", otp_code: str = "") -> dict[str, Any]:
    name = (username or "").strip()
    key = _fail_key(name, client_key)
    _ensure_not_locked(key)
    row = db.query_one("SELECT * FROM users WHERE username = ?", (name,))
    if not row or not verify_password(password or "", row["password_hash"]):
        _record_fail(key)
        raise ValueError("用户名或密码错误")
    if not row["enabled"]:
        raise ValueError("账号已被禁用，请联系管理员")
    if row.get("totp_enabled"):
        from . import totp

        counter = totp.verify_counter(crypto.decrypt(row.get("totp_secret") or ""), otp_code)
        if counter is None:
            _record_fail(key)
            if not str(otp_code or "").strip():
                raise ValueError("该账号已开启双因子认证，请输入 6 位动态验证码")
            raise ValueError("动态验证码不正确或已过期")
        uid = int(row["id"])
        with _totp_counter_lock:
            last = _totp_last_counter.get(uid)
            if last is not None and counter <= last:
                _record_fail(key)
                raise ValueError("动态验证码已被使用，请等待下一个验证码")
            _totp_last_counter[uid] = counter
    _clear_fail(key)
    return public_user(row)  # type: ignore[return-value]


def totp_setup(user_id: int, username: str = "") -> dict[str, Any]:
    """生成新的 TOTP 密钥（尚未启用，需调用 enable 验证一次动态码后生效）。"""
    from . import totp

    row = get_user_row(int(user_id))
    if not row:
        raise ValueError("用户不存在")
    secret = totp.generate_secret()
    with db.session() as conn:
        conn.execute("UPDATE users SET totp_secret = ?, totp_enabled = 0 WHERE id = ?",
                     (crypto.encrypt(secret), int(user_id)))
    _reset_totp_replay(int(user_id))
    return {"secret": secret, "enabled": False,
            "uri": totp.otpauth_uri(secret, row["username"], "NetPivot")}


def totp_enable(user_id: int, code: str) -> dict[str, Any]:
    from . import totp

    row = get_user_row(int(user_id))
    if not row:
        raise ValueError("用户不存在")
    secret = crypto.decrypt(row.get("totp_secret") or "")
    if not secret:
        raise ValueError("请先获取绑定密钥")
    if not totp.verify(secret, code):
        raise ValueError("动态验证码不正确，请核对手机时间与密钥")
    db.execute("UPDATE users SET totp_enabled = 1 WHERE id = ?", (int(user_id),))
    return {"enabled": True}


def totp_disable(user_id: int, password: str) -> dict[str, Any]:
    row = get_user_row(int(user_id))
    if not row:
        raise ValueError("用户不存在")
    if not verify_password(password or "", row["password_hash"]):
        raise ValueError("密码不正确，无法关闭双因子认证")
    db.execute("UPDATE users SET totp_secret = '', totp_enabled = 0 WHERE id = ?", (int(user_id),))
    _reset_totp_replay(int(user_id))
    return {"enabled": False}


def change_password(user_id: int, old_password: str, new_password: str) -> None:
    row = get_user_row(user_id)
    if not row:
        raise ValueError("用户不存在")
    if not verify_password(old_password or "", row["password_hash"]):
        raise ValueError("原密码错误")
    check_password_policy(new_password, row["username"])
    if new_password == old_password:
        raise ValueError("新密码不能与原密码相同")
    with db.session() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ?, must_change_password = 0 WHERE id = ?",
            (hash_password(new_password), user_id),
        )
        conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))


def token_digest(token: str) -> str:
    """会话令牌只保存 SHA-256 摘要，数据库泄露也无法直接冒用会话。"""
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def issue_token(user_id: int, days: int = SESSION_DAYS, ip: str = "", user_agent: str = "") -> str:
    token = secrets.token_urlsafe(32)
    expires = (datetime.datetime.now() + datetime.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db.session() as conn:
        conn.execute(
            "INSERT INTO user_sessions(token, user_id, created_at, expires_at, ip, user_agent) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (token_digest(token), user_id, now, expires, (ip or "")[:64], (user_agent or "")[:240]),
        )
        conn.execute("UPDATE users SET last_login = ? WHERE id = ?", (now, user_id))
        conn.execute("DELETE FROM user_sessions WHERE expires_at < ?", (now,))
    return token


def list_sessions(user_id: int, current_token: str = "") -> list[dict[str, Any]]:
    """当前账号的登录会话列表（不返回令牌本身，仅用于展示与远程下线）。"""
    cur = token_digest(current_token) if current_token else ""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rows = db.query(
        "SELECT rowid AS sid, token, created_at, expires_at, ip, user_agent FROM user_sessions "
        "WHERE user_id = ? ORDER BY created_at DESC",
        (user_id,),
    )
    for r in rows:
        r["current"] = bool(cur and r.get("token") == cur)
        r["active"] = (r.get("expires_at") or "") >= now
        r.pop("token", None)
    return rows


def revoke_session(user_id: int, sid: int) -> int:
    with db.session() as conn:
        cur = conn.execute("DELETE FROM user_sessions WHERE rowid = ? AND user_id = ?", (int(sid), int(user_id)))
        return cur.rowcount


def revoke_other_sessions(user_id: int, current_token: str) -> int:
    digest = token_digest(current_token)
    with db.session() as conn:
        cur = conn.execute("DELETE FROM user_sessions WHERE user_id = ? AND token <> ?", (int(user_id), digest))
        return cur.rowcount


def revoke_token(token: str) -> None:
    with db.session() as conn:
        conn.execute("DELETE FROM user_sessions WHERE token = ?", (token_digest(token),))


def revoke_user_sessions(user_id: int) -> None:
    with db.session() as conn:
        conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))


def get_user_by_token(token: str) -> dict[str, Any] | None:
    if not token:
        return None
    row = db.query_one(
        """SELECT u.*, s.expires_at AS session_expires_at FROM user_sessions s
           JOIN users u ON u.id = s.user_id WHERE s.token = ?""",
        (token_digest(token),),
    )
    if not row:
        return None
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if (row.get("session_expires_at") or "") < now:
        revoke_token(token)
        return None
    if not row["enabled"]:
        return None
    user = _apply_default_admin_flag(public_user(row))  # type: ignore[arg-type]
    return {**user, "token": token}


def login_and_issue(username: str, password: str, client_key: str = "", otp_code: str = "",
                    user_agent: str = "") -> dict[str, Any]:
    user = _apply_default_admin_flag(authenticate(username, password, client_key, otp_code))
    token = issue_token(user["id"], ip=client_key, user_agent=user_agent)
    return {"token": token, "user": user}
