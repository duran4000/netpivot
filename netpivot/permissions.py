"""角色与权限模型（RBAC）。

角色：
- admin       管理员：全部权限；内置 admin 账号固定为管理员，另外最多允许 1 名管理员
- maintainer  维护人员：仅查看与排障查询类权限（只读）
- requester   网络申请人员：提交/查看自己的网络使用申请（分配空闲 IP、绑定/解绑 IP-MAC）
"""
from __future__ import annotations

ROLE_ADMIN = "admin"
ROLE_MAINTAINER = "maintainer"
ROLE_REQUESTER = "requester"

BUILTIN_ADMIN = "admin"

ROLE_LABELS = {
    ROLE_ADMIN: "管理员",
    ROLE_MAINTAINER: "维护人员",
    ROLE_REQUESTER: "网络申请人员",
}

# 各角色显式权限
ROLE_PERMISSIONS: dict[str, set[str]] = {
    ROLE_ADMIN: {"*"},
    ROLE_MAINTAINER: {
        "data.view",             # 总览/拓扑/快照查看/资产/终端/分析查询 等只读
        "device.exec.readonly",  # 设备只读查询命令执行 / 只读交互终端
    },
    ROLE_REQUESTER: {
        "request.submit",  # 提交并查看自己的网络申请
    },
}

# 权限点说明（用于前端展示/校验）
ALL_PERMISSIONS = {
    "data.view": "查看与排障查询（总览、拓扑、快照查看、资产、终端、路径追踪/VLAN/STP/体检）",
    "data.manage": "数据与配置管理（网络/设备/凭证、快照解析、数据维护）",
    "settings.manage": "系统设置（大模型、企业微信、短信网关、远程服务器）",
    "collect.manage": "采集任务与执行",
    "users.manage": "用户与注册审批管理",
    "request.submit": "提交网络使用申请",
    "request.review": "审批网络使用申请",
    "device.exec.readonly": "设备命令执行与交互终端（维护人员仅只读查询；管理员可完整模式）",
}


def normalize_role(role: str | None) -> str:
    r = (role or "").strip().lower()
    if r == "user":  # 兼容旧角色
        r = ROLE_MAINTAINER
    if r in ROLE_PERMISSIONS:
        return r
    return ROLE_REQUESTER


def has_permission(role: str | None, permission: str) -> bool:
    r = normalize_role(role)
    perms = ROLE_PERMISSIONS.get(r, set())
    return "*" in perms or permission in perms


def required_permission(method: str, path: str) -> str | None:
    """根据 HTTP 方法与路径推导所需权限点；None 表示仅需已登录。"""
    m = method.upper()
    # 认证与个人中心
    if (path.startswith("/api/auth/users") or path.startswith("/api/auth/registration-requests")
            or path.startswith("/api/auth/tokens")):
        return "users.manage"
    if path.startswith("/api/auth/"):
        return None
    # 配置治理 / 可观测性 / 终端画像 / 工单 / 自动发现 / 资产生命周期
    if path.startswith("/api/config") or path.startswith("/api/discovery") or path.startswith("/api/assets"):
        return "data.view" if m == "GET" else "data.manage"
    if path.startswith("/api/observability"):
        return "data.view" if m == "GET" else "data.manage"
    if path.startswith("/api/terminals"):
        return "data.view"
    if path.startswith("/api/tickets"):
        return "data.view" if m == "GET" else "data.manage"
    if path.startswith("/api/metrics"):
        return "data.view"
    if path.startswith("/api/requests"):
        return "request.submit"
    # 系统设置与维护（仅管理员，含敏感配置）
    if path.startswith("/api/settings") or path.startswith("/api/maintenance"):
        return "settings.manage"
    # 审计日志 / 系统维护 / 安全加固 / 新手引导（仅管理员）
    if (path.startswith("/api/audit") or path.startswith("/api/system")
            or path.startswith("/api/security") or path.startswith("/api/onboarding")):
        return "settings.manage"
    # 巡检报告：查看对维护人员开放，生成仅管理员
    if path.startswith("/api/reports"):
        return "data.view" if m == "GET" else "settings.manage"
    # 告警中心：查看只读，确认/关闭仅管理员
    if path.startswith("/api/alerts"):
        return "data.view" if m == "GET" else "data.manage"
    # 变更中心 / 健康驾驶舱 / 运维查询
    if path.startswith("/api/changes") or path.startswith("/api/ops") or path == "/api/health/overview":
        return "data.view"
    # 站内通知：任意登录用户只能访问自己的通知
    if path.startswith("/api/notifications"):
        return None
    # 设备命令执行与交互终端：维护人员只读、管理员完整（权限细粒度在接口内再次校验）
    if path.startswith("/api/device-exec"):
        return "device.exec.readonly"
    # 凭证仅管理员可见
    if path.startswith("/api/credentials"):
        return "data.manage"
    # IP 地址管理：查看类接口对维护人员/管理员开放，变更类接口仅管理员
    if path.startswith("/api/ipam"):
        return "data.view" if m == "GET" else "data.manage"
    # 网络 / 设备
    if path.startswith("/api/networks") or path.startswith("/api/devices"):
        return "data.view" if m == "GET" else "data.manage"
    # 快照
    if path.startswith("/api/snapshots"):
        return "data.view" if m == "GET" else "data.manage"
    # 采集任务 / 日志
    if path.startswith("/api/backups"):
        return "data.view" if m == "GET" else "collect.manage"
    # 拓扑
    if path.startswith("/api/topology"):
        if m == "GET" or path.endswith("/export"):
            return "data.view"
        return "data.manage"
    # 分析 / 任务 / 总览
    if path.startswith("/api/analysis") or path.startswith("/api/tasks") or path == "/api/overview":
        return "data.view"
    if path == "/api/health":
        return None
    # 未显式匹配的新接口默认仅管理员可用，避免新增路由意外对低权限角色放行
    return "data.manage"
