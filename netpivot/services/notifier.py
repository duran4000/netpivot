"""账号凭据下发：短信 / 企业微信应用消息。"""
from __future__ import annotations

from typing import Any

from . import sms, wecom


def _message_text(username: str, password: str, name: str = "", org: str = "", origin: str = "") -> str:
    parts = ["【NetPivot】账号开通通知"]
    if name:
        parts.append(f"姓名：{name}")
    if org:
        parts.append(f"单位：{org}")
    parts.append(f"用户名：{username}")
    parts.append(f"初始密码：{password}")
    if origin:
        parts.append(f"登录地址：{origin}")
    parts.append("请登录后及时修改密码。")
    return "\n".join(parts)


def wecom_configured() -> bool:
    cfg = wecom.get_config()
    return bool(cfg.get("company_id") and cfg.get("app_secret") and cfg.get("app_id"))


def deliver_credentials(channel: str, *, username: str, password: str, phone: str = "",
                        wecom_account: str = "", name: str = "", org: str = "",
                        origin: str = "") -> dict[str, Any]:
    """下发账号密码。channel: auto / sms / wecom。

    返回 {ok, channel, message, detail}；失败不影响账号已创建，管理员界面会展示随机密码。
    """
    channel = (channel or "auto").lower()
    text = _message_text(username, password, name=name, org=org, origin=origin)
    detail: list[dict[str, Any]] = []

    def try_wecom() -> dict[str, Any]:
        if not wecom_account:
            return {"ok": False, "channel": "wecom", "message": "申请人未填写企业微信账号"}
        if not wecom_configured():
            return {"ok": False, "channel": "wecom", "message": "企业微信未配置"}
        res = wecom.send_text(text, touser=wecom_account)
        return {"ok": bool(res.get("ok")), "channel": "wecom",
                "message": "企业微信发送成功" if res.get("ok") else f"企业微信发送失败: {res.get('message')}"}

    def try_sms() -> dict[str, Any]:
        if not phone:
            return {"ok": False, "channel": "sms", "message": "申请人未填写手机号"}
        res = sms.send_sms(phone, text)
        return {"ok": bool(res.get("ok")), "channel": "sms", "message": res.get("message", "")}

    if channel == "wecom":
        result = try_wecom()
        detail.append(result)
    elif channel == "sms":
        result = try_sms()
        detail.append(result)
    else:  # auto: 优先企业微信，其次短信
        prefer_wecom = bool(wecom_account) and wecom_configured()
        order = [try_wecom, try_sms] if prefer_wecom else [try_sms, try_wecom]
        result = None
        for fn in order:
            candidate = fn()
            detail.append(candidate)
            if candidate.get("ok"):
                result = candidate
                break
        if result is None:
            result = detail[-1]
    if result.get("ok"):
        return {"ok": True, "channel": result["channel"], "message": result["message"], "detail": detail}
    return {
        "ok": False, "channel": result.get("channel", ""),
        "message": f"自动发送失败：{result.get('message', '未知原因')}，请管理员手动将密码告知申请人",
        "detail": detail,
    }
