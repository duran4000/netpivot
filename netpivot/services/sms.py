"""短信网关配置与发送（通用 HTTP 网关，URL/请求体支持 {phone}、{content} 占位符）。"""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote_plus

import httpx

from .. import db
from . import crypto

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": False,
    "api_url": "",
    "method": "GET",
    "headers": "",
    "body_template": "",
}


def get_config() -> dict[str, Any]:
    cfg = db.get_json_setting("sms_config", {}) or {}
    merged = dict(DEFAULT_CONFIG)
    merged.update(cfg)
    merged["headers"] = crypto.decrypt(merged.get("headers") or "")
    return merged


def save_config(data: dict[str, Any]) -> dict[str, Any]:
    cfg = get_config()
    for key in ("enabled", "api_url", "method", "headers", "body_template"):
        if key in data:
            cfg[key] = data[key]
    cfg["enabled"] = bool(cfg["enabled"])
    cfg["method"] = "POST" if str(cfg.get("method", "GET")).upper() == "POST" else "GET"
    cfg["api_url"] = (cfg.get("api_url") or "").strip()
    cfg["headers"] = str(cfg.get("headers") or "")
    stored = dict(cfg)
    stored["headers"] = crypto.encrypt(cfg["headers"]) if cfg["headers"] else ""
    db.set_json_setting("sms_config", stored)
    return cfg


def send_sms(phone: str, content: str) -> dict[str, Any]:
    cfg = get_config()
    if not cfg.get("enabled") or not cfg.get("api_url"):
        return {"ok": False, "channel": "sms", "message": "短信网关未配置或未启用"}
    if not phone:
        return {"ok": False, "channel": "sms", "message": "缺少手机号"}
    try:
        headers: dict[str, str] = {}
        raw_headers = (cfg.get("headers") or "").strip()
        if raw_headers:
            try:
                parsed = json.loads(raw_headers)
                if isinstance(parsed, dict):
                    headers = {str(k): str(v) for k, v in parsed.items()}
            except ValueError:
                return {"ok": False, "channel": "sms", "message": "请求头不是有效的 JSON"}
        method = cfg.get("method", "GET")
        url_tpl = cfg["api_url"]
        if method == "GET":
            url = url_tpl.replace("{phone}", quote_plus(phone)).replace("{content}", quote_plus(content))
            resp = httpx.request("GET", url, headers=headers, timeout=15)
        else:
            body_tpl = (cfg.get("body_template") or "").strip()
            url = url_tpl.replace("{phone}", quote_plus(phone)).replace("{content}", quote_plus(content))
            if body_tpl:
                escaped_content = json.dumps(content, ensure_ascii=False)[1:-1]
                body = body_tpl.replace("{phone}", phone).replace("{content}", escaped_content)
                try:
                    payload = json.loads(body)
                    resp = httpx.request("POST", url, json=payload, headers=headers, timeout=15)
                except ValueError:
                    headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
                    resp = httpx.request("POST", url, content=body.encode("utf-8"), headers=headers, timeout=15)
            else:
                resp = httpx.request("POST", url, json={"mobile": phone, "content": content}, headers=headers, timeout=15)
        ok = 200 <= resp.status_code < 300
        detail = (resp.text or "")[:200]
        return {
            "ok": ok, "channel": "sms",
            "message": "短信发送成功" if ok else f"短信发送失败: HTTP {resp.status_code}",
            "detail": detail,
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "channel": "sms", "message": f"短信发送异常: {exc}"}
