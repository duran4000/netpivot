"""企业微信、远程服务器配置接口与企业微信回调端点。"""
from __future__ import annotations

import base64
import hashlib
import logging
import xml.etree.ElementTree as ET

from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from .. import db
from ..services import audit, crypto, remote, sms, wecom

logger = logging.getLogger("netpivot.wecom")

router = APIRouter(prefix="/api")


# ================= 企业微信配置 =================
@router.get("/settings/wecom")
def get_wecom():
    cfg = wecom.get_config()
    cfg["callback_token"] = crypto.decrypt(db.get_setting("wecom_callback_token", ""))
    cfg["callback_aes_key"] = crypto.decrypt(db.get_setting("wecom_callback_aes_key", ""))
    return cfg


@router.put("/settings/wecom")
def save_wecom(payload: dict = Body(...)):
    wecom.save_config(
        (payload.get("company_id") or "").strip(),
        str(payload.get("app_id") or "").strip(),
        (payload.get("app_secret") or "").strip(),
        bool(payload.get("enabled")),
    )
    if "callback_token" in payload:
        token = (payload.get("callback_token") or "").strip()
        db.set_setting("wecom_callback_token", crypto.encrypt(token) if token else "")
    if "callback_aes_key" in payload:
        aes_key = (payload.get("callback_aes_key") or "").strip()
        db.set_setting("wecom_callback_aes_key", crypto.encrypt(aes_key) if aes_key else "")
    audit.log("修改企业微信设置", "通知集成", f"启用={bool(payload.get('enabled'))}")
    return get_wecom()


@router.post("/settings/wecom/test")
def test_wecom(payload: dict = Body(default={})):
    text = payload.get("text") or "【NetPivot 测试消息】企业微信推送配置测试成功。"
    return wecom.send_text(text, payload.get("touser") or "@all")


@router.post("/settings/wecom/send-topo")
def send_topo_wecom(payload: dict = Body(...)):
    network = payload.get("network")
    if not network:
        raise HTTPException(400, "缺少网络名称")
    return wecom.send_topo(network, payload.get("touser") or "@all")


# ================= 短信网关配置 =================
@router.get("/settings/sms")
def get_sms():
    return sms.get_config()


@router.put("/settings/sms")
def save_sms(payload: dict = Body(...)):
    res = sms.save_config(payload)
    audit.log("修改短信网关设置", "通知集成", f"启用={bool((payload or {}).get('enabled'))}")
    return res


@router.post("/settings/sms/test")
def test_sms(payload: dict = Body(default={})):
    phone = (payload.get("phone") or "").strip()
    if not phone:
        raise HTTPException(400, "请填写测试手机号")
    content = payload.get("content") or "【NetPivot】短信网关测试消息"
    return sms.send_sms(phone, content)


# ================= 远程服务器 =================
@router.get("/settings/remote")
def get_remote():
    return remote.get_config()


@router.put("/settings/remote")
def save_remote(payload: dict = Body(...)):
    remote.save_config(payload)
    audit.log("修改远程服务器设置", "通知集成", f"主机={str((payload or {}).get('host') or '')[:80]}")
    return remote.get_config()


@router.post("/settings/remote/test")
def test_remote(payload: dict = Body(default={})):
    cfg = remote.get_config()
    cfg.update({k: v for k, v in (payload or {}).items() if v is not None and v != ""})
    return remote.test_connection(cfg)


@router.post("/settings/remote/upload")
def upload_remote(payload: dict = Body(...)):
    network = payload.get("network")
    if not network:
        raise HTTPException(400, "缺少网络名称")
    return {"results": remote.upload_topology(network)}


# ================= 企业微信回调 =================
class _PKCS7:
    block_size = 32

    @classmethod
    def decode(cls, data: bytes) -> bytes:
        if not data:
            return data
        pad = data[-1]
        if pad < 1 or pad > 32:
            return data
        return data[:-pad]

    @classmethod
    def encode(cls, data: bytes) -> bytes:
        pad = cls.block_size - (len(data) % cls.block_size)
        if pad == 0:
            pad = cls.block_size
        return data + bytes([pad]) * pad


def _get_crypto():
    token = crypto.decrypt(db.get_setting("wecom_callback_token", ""))
    aes_key = crypto.decrypt(db.get_setting("wecom_callback_aes_key", ""))
    corp_id = wecom.get_config().get("company_id", "")
    if not token or not aes_key:
        raise HTTPException(503, "未配置企业微信回调 Token / EncodingAESKey")
    try:
        from Crypto.Cipher import AES  # type: ignore
    except ImportError as exc:
        raise HTTPException(500, "缺少 pycryptodome 依赖") from exc
    try:
        key = base64.b64decode(aes_key + "=")
        assert len(key) == 32
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, "EncodingAESKey 格式错误") from exc
    return token, key, corp_id, AES


def _signature(token: str, timestamp: str, nonce: str, encrypt: str) -> str:
    items = sorted([token, timestamp, nonce, encrypt])
    return hashlib.sha1("".join(items).encode()).hexdigest()


def _decrypt(key: bytes, AES, corp_id: str, encrypt: str) -> str:
    cipher = AES.new(key, AES.MODE_CBC, key[:16])
    decrypted = _PKCS7.decode(cipher.decrypt(base64.b64decode(encrypt)))
    content = decrypted[16:]
    xml_len = int.from_bytes(content[:4], "big")
    xml_content = content[4:4 + xml_len].decode("utf-8")
    from_corp = content[4 + xml_len:].decode("utf-8")
    if corp_id and from_corp != corp_id:
        raise ValueError("Corp ID 不匹配")
    return xml_content


@router.get("/wecom/callback", include_in_schema=False)
def wecom_verify(msg_signature: str = Query(""), timestamp: str = Query(""), nonce: str = Query(""),
                 echostr: str = Query("")):
    token, key, corp_id, AES = _get_crypto()
    expected = _signature(token, timestamp, nonce, echostr)
    if expected != msg_signature:
        return PlainTextResponse("Invalid signature", status_code=403)
    try:
        return PlainTextResponse(_decrypt(key, AES, corp_id, echostr))
    except Exception as exc:  # noqa: BLE001
        return PlainTextResponse(str(exc), status_code=500)


def _process_command(content: str, sender: str) -> str:
    parts = content.strip().split(maxsplit=1)
    command = parts[0].lower() if parts else ""
    args = parts[1].strip() if len(parts) > 1 else ""
    if command == "help":
        return ("NetPivot 命令帮助:\n"
                "help - 显示帮助信息\n"
                "list - 列出可用拓扑图\n"
                "topo <网络名称> - 发送拓扑图\n"
                "status - 查看系统状态")
    if command == "list":
        from .. import config
        config.TOPO_DIR.mkdir(parents=True, exist_ok=True)
        files = sorted({p.stem for p in config.TOPO_DIR.glob("*.md")})
        return "可用拓扑图:\n" + ("\n".join(files) if files else "暂无拓扑图")
    if command == "status":
        from .. import config
        import time
        nets = db.query_one("SELECT COUNT(DISTINCT network_name) AS c FROM device_assets")["c"]
        assets = db.query_one("SELECT COUNT(*) AS c FROM device_assets")["c"]
        config.TOPO_DIR.mkdir(parents=True, exist_ok=True)
        topo_count = len(list(config.TOPO_DIR.glob("*.md")))
        return (f"系统状态:\n拓扑图数量: {topo_count}\n已解析网络: {nets}\n设备资产: {assets}\n"
                f"时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    if command == "topo":
        if not args:
            return "请指定网络名称，例如: topo OA"
        res = wecom.send_topo(args, sender)
        return "" if res.get("ok") else f"发送失败: {res.get('message')}"
    return f"未知命令: {command}\n发送 'help' 查看可用命令"


@router.post("/wecom/callback", include_in_schema=False)
async def wecom_callback(request: Request, msg_signature: str = Query(""), timestamp: str = Query(""),
                         nonce: str = Query("")):
    token, key, corp_id, AES = _get_crypto()
    body = (await request.body()).decode("utf-8", errors="ignore")
    try:
        root = ET.fromstring(body)
        encrypt = root.findtext("Encrypt") or ""
    except Exception:  # noqa: BLE001
        return PlainTextResponse("bad xml", status_code=400)
    if _signature(token, timestamp, nonce, encrypt) != msg_signature:
        return PlainTextResponse("Invalid signature", status_code=403)
    try:
        xml_content = _decrypt(key, AES, corp_id, encrypt)
        msg = ET.fromstring(xml_content)
    except Exception as exc:  # noqa: BLE001
        logger.error("解密失败: %s", exc)
        return PlainTextResponse("success")
    msg_type = msg.findtext("MsgType") or ""
    content = (msg.findtext("Content") or "").strip()
    sender = msg.findtext("FromUserName") or ""
    if msg_type == "text" and content and sender:
        try:
            reply = _process_command(content, sender)
            if reply:
                wecom.send_text(reply, sender)
        except Exception as exc:  # noqa: BLE001
            logger.error("处理命令失败: %s", exc)
    return PlainTextResponse("success")
