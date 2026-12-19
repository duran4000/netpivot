"""站内通知与审批结果消息下发。"""
from __future__ import annotations

import threading
from typing import Any

from .. import db


def create_user_notification(user_id: int, title: str, content: str = "", level: str = "info") -> None:
    try:
        if not user_id:
            return
        db.execute(
            "INSERT INTO user_notifications(user_id, title, content, level) VALUES (?,?,?,?)",
            (user_id, title[:200], content[:1000], level),
        )
    except Exception:  # noqa: BLE001
        pass


def list_user_notifications(user_id: int, limit: int = 30) -> dict[str, Any]:
    rows = db.query(
        "SELECT * FROM user_notifications WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, max(1, min(limit, 100))),
    )
    unread = db.query_one(
        "SELECT COUNT(*) AS c FROM user_notifications WHERE user_id = ? AND read = 0", (user_id,)
    )["c"]
    return {"items": rows, "unread": unread}


def mark_read(user_id: int, notification_id: int | None = None) -> None:
    with db.session() as conn:
        if notification_id:
            conn.execute("UPDATE user_notifications SET read = 1 WHERE id = ? AND user_id = ?",
                         (notification_id, user_id))
        else:
            conn.execute("UPDATE user_notifications SET read = 1 WHERE user_id = ?", (user_id,))


def _deliver_request_result_text(req: dict[str, Any], status: str, note: str) -> str:
    type_labels = {
        "allocate_ip": "申请分配空闲 IP",
        "bind_ip_mac": "申请绑定 IP-MAC",
        "unbind_ip_mac": "申请解绑 IP-MAC",
    }
    kind = type_labels.get(req.get("request_type", ""), req.get("request_type", ""))
    result = "已通过" if status == "approved" else "已驳回"
    parts = [f"【NetPivot】网络申请审批结果", f"申请编号：#{req.get('id')}",
             f"类型：{kind}", f"网络：{req.get('network_name') or '-'}", f"结果：{result}"]
    if status == "approved" and req.get("ip_address"):
        parts.append(f"分配/处理 IP：{req.get('ip_address')}")
    if note:
        parts.append(f"处理意见：{note}")
    return "\n".join(parts)


def notify_request_result(request_row: dict[str, Any], status: str, note: str = "") -> dict[str, Any]:
    """审批结果写入站内通知，并尽力通过企业微信/短信触达申请人。"""
    user_id = int(request_row.get("requester_id") or 0)
    title = f"网络申请 #{request_row.get('id')} 已{'通过' if status == 'approved' else '驳回'}"
    detail = _deliver_request_result_text(request_row, status, note)
    create_user_notification(user_id, title, detail, "success" if status == "approved" else "warning")

    user = db.query_one("SELECT * FROM users WHERE id = ?", (user_id,)) if user_id else None
    phone = (user or {}).get("phone") or request_row.get("requester_phone") or ""
    wecom_account = (user or {}).get("wecom_account") or ""
    result: dict[str, Any] = {"ok": False, "channel": "", "message": "未找到申请人联系方式"}
    if not phone and not wecom_account:
        return result

    def _send() -> dict[str, Any]:
        from . import notifier, sms, wecom

        details: list[dict[str, Any]] = []
        if wecom_account and notifier.wecom_configured():
            res = wecom.send_text(detail, touser=wecom_account)
            details.append({"ok": bool(res.get("ok")), "channel": "wecom",
                            "message": "企业微信发送成功" if res.get("ok") else f"企业微信发送失败: {res.get('message')}"})
            if details[-1]["ok"]:
                return details[-1]
        if phone:
            res = sms.send_sms(phone, detail)
            details.append({"ok": bool(res.get("ok")), "channel": "sms", "message": res.get("message", "")})
            if details[-1]["ok"]:
                return details[-1]
        return details[-1] if details else {"ok": False, "channel": "", "message": "未配置可用通道"}

    try:
        # 同步下发（消息体小，失败不影响审批结果）；避免在后台线程里丢失结果
        result = _send()
    except Exception as exc:  # noqa: BLE001
        result = {"ok": False, "channel": "", "message": f"通知发送失败: {exc}"}
    return result
