"""企业微信应用消息推送（带 access_token 缓存）。"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import httpx

from .. import db
from . import crypto

_TOKEN_LOCK = threading.Lock()
_TOKEN_CACHE: dict[str, Any] = {"token": "", "expires_at": 0.0, "corp": ""}
_API = "https://qyapi.weixin.qq.com/cgi-bin"


def get_config() -> dict[str, Any]:
    row = db.query_one("SELECT * FROM wecom_config WHERE id = 1") or {}
    return {
        "company_id": row.get("company_id", "") or "",
        "app_id": row.get("app_id", "") or "",
        "app_secret": crypto.decrypt(row.get("app_secret", "") or ""),
        "enabled": bool(row.get("enabled", 0)),
    }


def save_config(company_id: str, app_id: str, app_secret: str, enabled: bool) -> None:
    secret = (app_secret or "").strip()
    if not secret:
        existing = db.query_one("SELECT app_secret FROM wecom_config WHERE id = 1") or {}
        secret = crypto.decrypt(existing.get("app_secret", "") or "")
    with db.session() as conn:
        conn.execute(
            """INSERT INTO wecom_config(id, company_id, app_id, app_secret, enabled) VALUES (1,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET company_id=excluded.company_id, app_id=excluded.app_id,
               app_secret=excluded.app_secret, enabled=excluded.enabled""",
            (company_id, app_id, crypto.encrypt(secret), 1 if enabled else 0),
        )
    with _TOKEN_LOCK:
        _TOKEN_CACHE.update({"token": "", "expires_at": 0.0})


def _get_token(force: bool = False) -> str:
    cfg = get_config()
    corp = cfg["company_id"]
    secret = cfg["app_secret"]
    if not corp or not secret:
        raise ValueError("企业微信配置不完整（需要企业ID和应用Secret）")
    with _TOKEN_LOCK:
        if not force and _TOKEN_CACHE["token"] and _TOKEN_CACHE["corp"] == corp and _TOKEN_CACHE["expires_at"] > time.time():
            return _TOKEN_CACHE["token"]
        resp = httpx.get(f"{_API}/gettoken", params={"corpid": corp, "corpsecret": secret}, timeout=15)
        data = resp.json()
        if data.get("errcode") != 0:
            raise RuntimeError(f"获取 access_token 失败: {data.get('errmsg')}")
        token = data["access_token"]
        _TOKEN_CACHE.update({
            "token": token, "corp": corp,
            "expires_at": time.time() + max(int(data.get("expires_in", 7200)) - 300, 60),
        })
        return token


def _post_json(path: str, payload: dict, retry_on_token: bool = True) -> dict:
    token = _get_token()
    resp = httpx.post(f"{_API}/{path}", params={"access_token": token}, json=payload, timeout=20)
    data = resp.json()
    if retry_on_token and data.get("errcode") in (40014, 42001, 40001):
        token = _get_token(force=True)
        resp = httpx.post(f"{_API}/{path}", params={"access_token": token}, json=payload, timeout=20)
        data = resp.json()
    return data


def send_text(text: str, touser: str = "@all") -> dict:
    cfg = get_config()
    if not cfg["company_id"] or not cfg["app_secret"] or not cfg["app_id"]:
        return {"ok": False, "message": "企业微信配置不完整"}
    try:
        data = _post_json("message/send", {
            "touser": touser, "agentid": int(cfg["app_id"]) if str(cfg["app_id"]).isdigit() else cfg["app_id"],
            "msgtype": "text", "text": {"content": text}, "duplicate_check_interval": 600,
        })
        return {"ok": data.get("errcode") == 0, "message": data.get("errmsg", ""), "raw": data}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": str(exc)}


def send_markdown(content: str, touser: str = "@all") -> dict:
    cfg = get_config()
    if not cfg["company_id"] or not cfg["app_secret"] or not cfg["app_id"]:
        return {"ok": False, "message": "企业微信配置不完整"}
    try:
        data = _post_json("message/send", {
            "touser": touser, "agentid": int(cfg["app_id"]) if str(cfg["app_id"]).isdigit() else cfg["app_id"],
            "msgtype": "markdown", "markdown": {"content": content}, "duplicate_check_interval": 600,
        })
        return {"ok": data.get("errcode") == 0, "message": data.get("errmsg", ""), "raw": data}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": str(exc)}


def upload_image(image_path: str | Path) -> str:
    p = Path(image_path)
    if not p.exists():
        raise FileNotFoundError(f"图片不存在: {p}")
    token = _get_token()
    with p.open("rb") as f:
        resp = httpx.post(
            f"{_API}/media/upload",
            params={"access_token": token, "type": "image"},
            files={"media": (p.name, f, "image/png")},
            timeout=30,
        )
    data = resp.json()
    if "media_id" not in data:
        raise RuntimeError(f"上传临时素材失败: {data.get('errmsg')}")
    return data["media_id"]


def send_image(image_path: str | Path, touser: str = "@all") -> dict:
    cfg = get_config()
    if not cfg["company_id"] or not cfg["app_secret"] or not cfg["app_id"]:
        return {"ok": False, "message": "企业微信配置不完整"}
    try:
        media_id = upload_image(image_path)
        data = _post_json("message/send", {
            "touser": touser, "agentid": int(cfg["app_id"]) if str(cfg["app_id"]).isdigit() else cfg["app_id"],
            "msgtype": "image", "image": {"media_id": media_id}, "duplicate_check_interval": 600,
        })
        return {"ok": data.get("errcode") == 0, "message": data.get("errmsg", ""), "raw": data}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": str(exc)}


def find_latest_topo_image(network: str) -> Path | None:
    """在导出目录中查找某网络最新的拓扑图片。"""
    from .. import config
    config.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    candidates = []
    for p in config.EXPORT_DIR.iterdir():
        if not p.is_file():
            continue
        if p.suffix.lower() not in (".png", ".svg"):
            continue
        if p.stem == network or p.stem.startswith(network + "_") or p.stem.startswith(network + "-"):
            candidates.append(p)
    pngs = [p for p in candidates if p.suffix.lower() == ".png"]
    pool = pngs or candidates
    if not pool:
        return None
    return max(pool, key=lambda p: p.stat().st_mtime)


def send_topo(network: str, touser: str = "@all") -> dict:
    img = find_latest_topo_image(network)
    if not img:
        return {"ok": False, "message": f"未找到网络 {network} 的拓扑图片，请先在拓扑页面导出 PNG"}
    if img.suffix.lower() == ".svg":
        return {"ok": False, "message": "仅支持发送 PNG 图片，请导出 PNG 格式"}
    return send_image(img, touser)
