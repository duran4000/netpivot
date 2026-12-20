"""通用 Webhook 通知：告警与工单事件以 JSON POST 推送到外部地址。"""
from __future__ import annotations

import json
import threading
import urllib.request
from typing import Any

from .. import db


def config() -> dict[str, Any]:
    return {
        "enabled": (db.get_setting("webhook_enabled", "false") or "").lower() == "true",
        "url": (db.get_setting("webhook_url", "") or "").strip(),
    }


def configured() -> bool:
    cfg = config()
    return bool(cfg["enabled"] and cfg["url"].startswith(("http://", "https://")))


def post_json(url: str, payload: dict[str, Any], timeout: int = 5) -> tuple[bool, str]:
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        return False, "Webhook 地址必须为 http(s) 链接"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            status = getattr(resp, "status", 200)
            return 200 <= int(status) < 300, f"HTTP {status}"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:200]


def build_alert_payload(alert: dict[str, Any]) -> dict[str, Any]:
    return {
        "event": "alert",
        "id": alert.get("id"),
        "fingerprint": alert.get("fingerprint", ""),
        "network": alert.get("network_name", ""),
        "rule": alert.get("rule_key", ""),
        "severity": alert.get("severity", "warning"),
        "title": alert.get("title", ""),
        "detail": alert.get("detail", ""),
        "object_type": alert.get("object_type", ""),
        "object_id": alert.get("object_id", ""),
        "status": alert.get("status", "open"),
        "first_seen": alert.get("first_seen", ""),
        "last_seen": alert.get("last_seen", ""),
    }


def send_alert(alert: dict[str, Any]) -> None:
    """异步推送告警到已配置的 Webhook（未启用时静默跳过）。"""
    try:
        if not configured():
            return
        cfg = config()
        payload = build_alert_payload(alert)
        threading.Thread(target=post_json, args=(cfg["url"], payload), daemon=True).start()
    except Exception:  # noqa: BLE001
        pass
