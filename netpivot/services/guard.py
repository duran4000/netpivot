"""公网暴露安全防护：客户端 IP 识别、IP 白名单、限流与临时封禁、安全响应头、请求体限制与公网模式限制。"""
from __future__ import annotations

import ipaddress
import re
import threading
import time
from typing import Any
from urllib.parse import urlparse

from .. import db
from . import audit

# 高危接口：公网模式下仅允许本机（回环地址）调用
RESTRICTED_EXTERNAL_PREFIXES = ("/api/maintenance",)
RESTRICTED_EXTERNAL_PATHS = {"/api/system/restore", "/api/system/migration/import", "/api/settings/remote/upload"}
# 强制改密期间仍可访问的接口
PASSWORD_CHANGE_ALLOWED_PATHS = {"/api/auth/change-password", "/api/auth/logout", "/api/auth/me", "/api/health"}

DEFAULTS: dict[str, str] = {
    "sec_public_mode": "false",
    "sec_ip_allowlist": "100.64.0.0/28",
    "sec_allowlist_tailscale_migrated": "false",
    "sec_trusted_proxies": "",
    "sec_allowed_hosts": "",
    "sec_cors_origins": "",
    "sec_rate_limit_enabled": "true",
    "sec_rate_per_min": "600",
    "sec_login_rate_per_min": "60",
    "sec_login_fail_limit": "20",
    "sec_block_minutes": "30",
    "sec_max_body_mb": "8",
    "sec_hsts": "false",
}

_lock = threading.RLock()
_hits: dict[str, list[float]] = {}
_violations: dict[str, int] = {}
_blocked: dict[str, float] = {}
_login_fails: dict[str, list[float]] = {}
_last_sweep = 0.0
SWEEP_INTERVAL = 60.0

LOGIN_FAIL_WINDOW = 600
BLOCK_VIOLATIONS = 5


def setting(key: str, default: str = "") -> str:
    return db.get_setting(key, DEFAULTS.get(key, default))


def bool_setting(key: str, default: bool = False) -> bool:
    raw = db.get_setting(key, DEFAULTS.get(key, "true" if default else "false"))
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def int_setting(key: str, default: int) -> int:
    try:
        return int(float(str(db.get_setting(key, DEFAULTS.get(key, str(default)))).strip()))
    except (TypeError, ValueError):
        return default


def parse_entries(text: str) -> list[Any]:
    """解析逗号/空格/分号分隔的 IP、网段或主机标记列表。"""
    out: list[Any] = []
    for part in re.split(r"[\s,;]+", text or ""):
        part = part.strip()
        if not part:
            continue
        try:
            out.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            out.append(part.lower())
    return out


def _match(value: str, entries: list[Any]) -> bool:
    if not entries or not value:
        return False
    try:
        addr: Any = ipaddress.ip_address(value)
    except ValueError:
        addr = None
    low = value.lower()
    for e in entries:
        if isinstance(e, str):
            if e == low:
                return True
        elif addr is not None and addr in e:
            return True
    return False


def trusted_proxies() -> list[Any]:
    return parse_entries(setting("sec_trusted_proxies"))


def is_trusted_proxy(host: str) -> bool:
    return _match(host, trusted_proxies())


def client_ip(request: Any) -> str:
    """识别真实客户端 IP：仅当直连来源属于受信任代理时才采信 X-Forwarded-For。"""
    host = (getattr(request.client, "host", "") if getattr(request, "client", None) else "") or ""
    proxies = trusted_proxies()
    if not proxies or not _match(host, proxies):
        return host
    chain = [x.strip() for x in (request.headers.get("x-forwarded-for") or "").split(",") if x.strip()]
    for cand in reversed(chain):
        if not _match(cand, proxies):
            return cand
    return chain[0] if chain else host


def is_loopback(value: str) -> bool:
    try:
        return ipaddress.ip_address(value).is_loopback
    except ValueError:
        # "testclient" 仅出现在 Starlette TestClient（真实网络对端均为 IP）
        return value.lower() in ("localhost", "::1", "testclient")


DEFAULT_ALLOWLIST = "100.64.0.0/28"


def migrate_defaults() -> None:
    """一次性迁移：历史上留空的 IP 白名单默认纳入本机 Tailscale 网段 100.64.0.0/28。"""
    try:
        if str(db.get_setting("sec_allowlist_tailscale_migrated", "false")).lower() in ("1", "true", "yes"):
            return
        current = (db.get_setting("sec_ip_allowlist", "") or "").strip()
        if not current:
            db.set_setting("sec_ip_allowlist", DEFAULT_ALLOWLIST)
        db.set_setting("sec_allowlist_tailscale_migrated", "true")
    except Exception:  # noqa: BLE001
        pass


def ip_allowed(ip: str) -> bool:
    entries = parse_entries(setting("sec_ip_allowlist"))
    if not entries:
        return True
    if is_loopback(ip):
        return True
    return _match(ip, entries)


def public_mode() -> bool:
    return bool_setting("sec_public_mode")


def rate_enabled() -> bool:
    return bool_setting("sec_rate_limit_enabled", True)


def rate_per_min() -> int:
    return max(10, int_setting("sec_rate_per_min", 600))


def login_rate_per_min() -> int:
    return max(5, int_setting("sec_login_rate_per_min", 60))


def max_body_mb(path: str) -> int:
    if path == "/api/system/restore":
        return 350
    if path == "/api/system/migration/import":
        return 1200
    return max(1, int_setting("sec_max_body_mb", 8))


def origin_allowed(origin: str, host_header: str) -> bool:
    """公网模式或显式配置了允许来源时，仅放行同源与白名单来源。"""
    configured = [x.strip().lower().rstrip("/") for x in re.split(r"[\s,;]+", setting("sec_cors_origins")) if x.strip()]
    strict = public_mode() or bool(configured)
    if not strict:
        return True
    o = (origin or "").strip().lower().rstrip("/")
    if o in configured:
        return True
    try:
        netloc = urlparse(o).netloc.lower()
    except Exception:  # noqa: BLE001
        netloc = ""
    host = (host_header or "").strip().lower()
    if netloc and host and (netloc == host or netloc.split(":")[0] == host.split(":")[0]):
        return True
    return False


# ================= 限流 / 封禁 =================
def _prune(store: dict[str, list[float]], key: str, window: float, now: float) -> list[float]:
    items = [t for t in store.get(key, []) if now - t < window]
    store[key] = items
    return items


def _sweep_stale(now: float) -> None:
    """定期清理限流/登录失败/封禁字典中的过期项，避免长期运行时内存持续增长。"""
    global _last_sweep
    if now - _last_sweep < SWEEP_INTERVAL:
        return
    _last_sweep = now
    for key in list(_hits.keys()):
        if not _prune(_hits, key, 60.0, now):
            _hits.pop(key, None)
    for key in list(_login_fails.keys()):
        if not _prune(_login_fails, key, LOGIN_FAIL_WINDOW, now):
            _login_fails.pop(key, None)
    for ip in list(_blocked.keys()):
        until = _blocked.get(ip, 0)
        if until <= now:
            _blocked.pop(ip, None)
            _violations.pop(ip, None)


def check_rate(key: str, limit: int, window: float = 60.0) -> bool:
    now = time.time()
    with _lock:
        _sweep_stale(now)
        hits = _prune(_hits, key, window, now)
        if len(hits) >= limit:
            ip = key.split("|", 1)[-1]
            _violations[ip] = _violations.get(ip, 0) + 1
            return False
        hits.append(now)
        _hits[key] = hits
        return True


def violations(ip: str) -> int:
    with _lock:
        return _violations.get(ip, 0)


def should_block(ip: str) -> bool:
    return violations(ip) >= BLOCK_VIOLATIONS


def block(ip: str, minutes: int = 30, reason: str = "") -> None:
    with _lock:
        _blocked[ip] = time.time() + max(1, minutes) * 60
        _violations.pop(ip, None)
    event("IP 封禁", f"来源 IP {ip} 被临时封禁 {minutes} 分钟：{reason}", ip)


def unblock(ip: str) -> None:
    with _lock:
        _blocked.pop(ip, None)
        _violations.pop(ip, None)
        _login_fails.pop(ip, None)


def blocked_remaining(ip: str) -> int:
    with _lock:
        until = _blocked.get(ip)
        if not until:
            return 0
        remain = int(until - time.time())
        if remain <= 0:
            _blocked.pop(ip, None)
            return 0
        return remain


def note_login_failure(ip: str) -> bool:
    """记录登录失败；同一来源 IP 短时间大量失败时直接封禁。返回是否触发封禁。"""
    now = time.time()
    with _lock:
        fails = _prune(_login_fails, ip, LOGIN_FAIL_WINDOW, now)
        fails.append(now)
        _login_fails[ip] = fails
        count = len(fails)
    if count >= max(3, int_setting("sec_login_fail_limit", 20)):
        block(ip, int_setting("sec_block_minutes", 30), f"10 分钟内登录失败 {count} 次")
        with _lock:
            _login_fails.pop(ip, None)
        return True
    return False


def clear_login_failures(ip: str) -> None:
    with _lock:
        _login_fails.pop(ip, None)


def event(action: str, detail: str, ip: str = "") -> None:
    """记录安全事件到操作审计。"""
    try:
        audit.log(f"安全事件:{action}", ip or "-", detail, None, ip)
    except Exception:  # noqa: BLE001
        pass


# ================= 响应头 =================
def apply_headers(response: Any, https: bool = False, path: str = "") -> None:
    try:
        h = response.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "SAMEORIGIN")
        h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        h.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        h.setdefault("Cross-Site-Opener-Policy", "same-origin")
        h.setdefault("Content-Security-Policy",
                     "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                     "script-src 'self'; connect-src 'self' ws: wss:; font-src 'self' data:; frame-src 'self' blob:; "
                     "object-src 'none'; base-uri 'self'; form-action 'self'")
        if https or bool_setting("sec_hsts"):
            h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if (path or "").startswith("/api/"):
            h.setdefault("Cache-Control", "no-store")
    except Exception:  # noqa: BLE001
        pass


# ================= 默认口令 / 状态 =================
_default_pw_cache: dict[str, bool] = {}


def default_admin_password_in_use() -> bool:
    try:
        from ..permissions import BUILTIN_ADMIN
        from ..security import verify_password

        row = db.query_one("SELECT password_hash FROM users WHERE username = ?", (BUILTIN_ADMIN,))
        if not row or not row.get("password_hash"):
            return False
        pwd_hash = row["password_hash"]
        cached = _default_pw_cache.get(pwd_hash)
        if cached is None:
            cached = bool(verify_password("netpivot", pwd_hash))
            if len(_default_pw_cache) > 16:
                _default_pw_cache.clear()
            _default_pw_cache[pwd_hash] = cached
        return cached
    except Exception:  # noqa: BLE001
        return False


def status(https: bool = False, client_ip_value: str = "") -> dict[str, Any]:
    with _lock:
        blocked_list = [
            {"ip": ip, "remaining_seconds": max(0, int(until - time.time()))}
            for ip, until in _blocked.items() if until > time.time()
        ]
        tracked = len(_hits)
    return {
        "public_mode": public_mode(),
        "https": https,
        "client_ip": client_ip_value,
        "default_password_in_use": default_admin_password_in_use(),
        "ip_allowlist": setting("sec_ip_allowlist"),
        "trusted_proxies": setting("sec_trusted_proxies"),
        "allowed_hosts": setting("sec_allowed_hosts"),
        "cors_origins": setting("sec_cors_origins"),
        "rate_limit_enabled": rate_enabled(),
        "rate_per_min": rate_per_min(),
        "login_rate_per_min": login_rate_per_min(),
        "login_fail_limit": int_setting("sec_login_fail_limit", 20),
        "block_minutes": int_setting("sec_block_minutes", 30),
        "max_body_mb": int_setting("sec_max_body_mb", 8),
        "hsts": bool_setting("sec_hsts"),
        "blocked_ips": blocked_list,
        "tracked_rate_keys": tracked,
        "restricted_paths": sorted(RESTRICTED_EXTERNAL_PATHS) + list(RESTRICTED_EXTERNAL_PREFIXES),
    }
