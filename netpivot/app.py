"""FastAPI 应用装配：路由、静态资源与生命周期。"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, db
from .api import auth_api, device_exec_api, integrations, ipam_api, ops_api, platform_api, requests_api, routes
from .permissions import has_permission, required_permission
from .services import api_tokens
from .services import auth as auth_service
from .services import crypto as crypto_service
from .services import guard
from .services import ipam as ipam_service
from .services import ip_user as ip_user_service
from .services import observability
from .services.scheduler import scheduler

logger = logging.getLogger("netpivot.app")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    try:
        guard.migrate_defaults()
    except Exception as exc:  # noqa: BLE001
        logger.warning("安全默认值迁移失败: %s", exc)
    try:
        crypto_service.migrate_plaintext_secrets()
    except Exception as exc:  # noqa: BLE001
        logger.warning("敏感配置加密迁移失败: %s", exc)
    try:
        ipam_service.reconcile()
    except Exception as exc:  # noqa: BLE001
        logger.warning("IPAM 启动对账失败: %s", exc)
    try:
        # 历史台账中的使用人信息补齐到「IP-使用者对应」表（幂等，不覆盖已人工维护的内容）
        res = ip_user_service.sync_from_ledger()
        if res.get("inserted") or res.get("updated"):
            logger.info("已从 IP 台账同步使用者对应关系：新增 %s，补全 %s",
                        res.get("inserted"), res.get("updated"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("IP 台账使用者信息同步失败: %s", exc)
    scheduler.start()
    try:
        sys_cfg = observability.syslog_settings()
        if sys_cfg["enabled"]:
            observability.syslog_server.start(port=sys_cfg["port"])
    except Exception as exc:  # noqa: BLE001
        logger.warning("Syslog 服务启动失败: %s", exc)
    if guard.public_mode() and guard.default_admin_password_in_use():
        logger.warning("安全提示：已启用公网模式，但内置管理员仍在使用默认密码，非认证接口将被拒绝，请先登录修改密码")
    yield
    scheduler.stop()
    try:
        observability.syslog_server.stop()
    except Exception:  # noqa: BLE001
        pass


app = FastAPI(title="NetPivot", version="1.0.0", lifespan=lifespan)
# 认证使用 Authorization Bearer，不依赖 Cookie，因此关闭跨域凭据并收窄方法/请求头
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(routes.router)
app.include_router(integrations.router)
app.include_router(auth_api.router)
app.include_router(requests_api.router)
app.include_router(ipam_api.router)
app.include_router(ops_api.router)
app.include_router(device_exec_api.router)
app.include_router(platform_api.router)

# 无需登录即可访问的接口（健康检查供托盘 Watchdog 使用，登录/注册与企微回调供外部调用）
PUBLIC_API_PATHS = {
    "/api/health",
    "/api/auth/login",
    "/api/auth/register",
    "/api/wecom/callback",
    "/api/tray/networks",
    "/api/tray/collect",
}


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """兜底异常处理：接口统一返回 JSON，不把内部堆栈暴露给前端。"""
    logger.exception("未处理异常: %s %s", request.method, request.url.path)
    resp = JSONResponse({"detail": "服务器内部错误，请查看服务端日志"}, status_code=500)
    guard.apply_headers(resp, request.url.scheme == "https", request.url.path)
    return resp


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    path = request.url.path
    if request.method == "OPTIONS" or not path.startswith("/api/") or path in PUBLIC_API_PATHS:
        return await call_next(request)
    auth_header = request.headers.get("authorization", "")
    token = ""
    parts = auth_header.split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        token = parts[1].strip()
    user = auth_service.get_user_by_token(token) if token else None
    if not user and token:
        user = api_tokens.authenticate(token)
    if not user:
        return JSONResponse({"detail": "未登录或登录已过期"}, status_code=401)
    # 初始/重置密码用户、以及仍在使用默认口令的内置 admin 必须先修改密码
    if user.get("must_change_password") and path not in guard.PASSWORD_CHANGE_ALLOWED_PATHS:
        test_exempt = (
            os.environ.get("NETPIVOT_TEST_MODE") == "1"
            and guard.client_ip(request) == "testclient"
            and not user.get("password_reset_required")
        )
        if not test_exempt:
            return JSONResponse(
                {"detail": "当前账号仍在使用默认/初始密码，请先修改密码后再使用系统"}, status_code=403
            )
    perm = required_permission(request.method, path)
    if perm and not has_permission(user.get("role"), perm):
        return JSONResponse({"detail": "无权限执行此操作（当前角色权限不足）"}, status_code=403)
    request.state.user = user
    from .services import audit as audit_service

    audit_token = audit_service.set_request_user(user)
    try:
        return await call_next(request)
    finally:
        audit_service.reset_request_user(audit_token)


@app.middleware("http")
async def security_guard(request: Request, call_next):
    """最外层安全网关：IP 白名单/封禁、限流、Host/Origin 校验、请求体限制、公网模式限制与安全响应头。"""
    path = request.url.path
    method = request.method
    ip = guard.client_ip(request)
    request.state.client_ip = ip
    https = request.url.scheme == "https" or (
        request.headers.get("x-forwarded-proto", "").lower() == "https"
        and guard.is_trusted_proxy(request.client.host if request.client else "")
    )

    def deny(status_code: int, detail: str, action: str) -> JSONResponse:
        ip_val = guard.client_ip(request)
        guard.event(action, detail, ip_val)
        resp = JSONResponse({"detail": detail}, status_code=status_code)
        guard.apply_headers(resp, https, path)
        return resp

    # 1) Host 头校验（防止 Host 头注入 / 重绑定）
    allowed_hosts = guard.parse_entries(guard.setting("sec_allowed_hosts"))
    if allowed_hosts:
        host_header = (request.headers.get("host") or "").split(":")[0].strip().lower()
        if host_header and not guard._match(host_header, allowed_hosts) and not guard.is_loopback(host_header):
            return deny(400, "非法的 Host 请求头", "Host 校验拦截")

    if method == "OPTIONS":
        response = await call_next(request)
        guard.apply_headers(response, https, path)
        return response

    # 2) 已封禁 IP
    remain = guard.blocked_remaining(ip)
    if remain:
        return deny(403, f"来源 IP 已被临时封禁，请 {remain} 秒后再试", "IP 封禁拦截")

    # 3) IP 白名单（本机健康检查始终放行，供托盘 Watchdog 使用）
    if path.startswith("/api") and not guard.ip_allowed(ip):
        if not (path == "/api/health" and guard.is_loopback(ip)):
            return deny(403, "来源 IP 不在允许访问的网段内", "IP 白名单拦截")

    # 4) 请求体大小限制
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit():
        limit_mb = guard.max_body_mb(path)
        if int(content_length) > limit_mb * 1024 * 1024:
            return deny(413, f"请求体过大（上限 {limit_mb} MB）", "请求体超限拦截")

    # 5) 公网模式下关闭接口文档
    if guard.public_mode() and path in ("/docs", "/redoc", "/openapi.json"):
        return deny(404, "接口文档在公网模式下已关闭", "接口文档拦截")

    # 6) 跨域来源校验（公网模式或配置了允许来源时，仅放行同源/白名单来源）
    origin = request.headers.get("origin")
    if origin and path.startswith("/api") and not guard.origin_allowed(origin, request.headers.get("host", "")):
        return deny(403, "跨域请求被拒绝", "跨域来源拦截")

    # 7) 限流（API 与登录/注册分级）
    if path.startswith("/api") and guard.rate_enabled():
        if path in ("/api/auth/login", "/api/auth/register"):
            allowed = guard.check_rate(f"login|{ip}", guard.login_rate_per_min())
        else:
            allowed = guard.check_rate(f"api|{ip}", guard.rate_per_min())
        if not allowed:
            if guard.should_block(ip):
                guard.block(ip, int(guard.int_setting("sec_block_minutes", 30)), "持续高频请求触发限流")
            return deny(429, "请求过于频繁，请稍后再试", "限流拦截")

    # 8) 公网模式下限制高危接口（仅本机可调用）
    if guard.public_mode() and not guard.is_loopback(ip) and path.startswith("/api"):
        if path in guard.RESTRICTED_EXTERNAL_PATHS or any(path.startswith(p) for p in guard.RESTRICTED_EXTERNAL_PREFIXES):
            return deny(403, "公网模式下该高危接口仅允许本机访问", "高危接口拦截")

    # 9) 公网模式且管理员仍使用默认密码：除认证接口外一律拒绝
    if guard.public_mode() and path.startswith("/api") and path not in PUBLIC_API_PATHS and not path.startswith("/api/auth"):
        if guard.default_admin_password_in_use():
            return deny(403, "公网模式下必须先修改默认管理员密码（admin / netpivot），请登录后立即改密", "默认口令拦截")

    response = await call_next(request)
    guard.apply_headers(response, https, path)
    return response


@app.get("/wecom/callback", include_in_schema=False)
def wecom_callback_alias_get(msg_signature: str = "", timestamp: str = "", nonce: str = "", echostr: str = ""):
    """兼容回调路径：同时挂在根路径 /wecom/callback。"""
    return integrations.wecom_verify(msg_signature, timestamp, nonce, echostr)


@app.post("/wecom/callback", include_in_schema=False)
async def wecom_callback_alias_post(request: Request, msg_signature: str = "", timestamp: str = "", nonce: str = ""):
    return await integrations.wecom_callback(request, msg_signature, timestamp, nonce)


# 前端静态资源
if config.WEB_DIR.exists() and (config.WEB_DIR / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=str(config.WEB_DIR / "assets")), name="assets")
    app.mount("/static", StaticFiles(directory=str(config.WEB_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        # 入口页要求每次协商缓存（no-cache，不加 no-store），保证前端重新构建后刷新即可拿到新的资源哈希
        return FileResponse(str(config.WEB_DIR / "index.html"), headers={"Cache-Control": "no-cache"})

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        p = config.WEB_DIR / "favicon.ico"
        if p.exists():
            return FileResponse(str(p))
        return FileResponse(str(config.WEB_DIR / "index.html"))
