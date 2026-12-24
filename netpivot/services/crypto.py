"""敏感配置静态加密：使用本地主密钥 + AES-GCM 保护凭据、密钥与远程密码。"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
from typing import Any

from Crypto.Cipher import AES

from .. import config

ENC_PREFIX = "enc:v1:"
_KEY: bytes | None = None


def _derive_key(raw: bytes) -> bytes:
    return hashlib.sha256(raw).digest()


def _load_key() -> bytes:
    global _KEY
    if _KEY is not None:
        return _KEY
    env = (os.environ.get("NETPIVOT_SECRET_KEY") or "").strip()
    if env:
        _KEY = _derive_key(env.encode("utf-8"))
        return _KEY
    key_file = config.DATA_DIR / ".master.key"
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    if key_file.exists():
        try:
            raw = key_file.read_bytes().strip()
            if len(raw) >= 32:
                _KEY = _derive_key(raw)
                return _KEY
        except OSError:
            pass
    raw = secrets.token_hex(32).encode("ascii")
    try:
        key_file.write_bytes(raw)
    except OSError:
        pass
    _KEY = _derive_key(raw)
    return _KEY


def is_encrypted(value: str | None) -> bool:
    return isinstance(value, str) and value.startswith(ENC_PREFIX)


def encrypt(plain: Any) -> str:
    text = "" if plain is None else str(plain)
    if not text:
        return ""
    if is_encrypted(text):
        return text
    cipher = AES.new(_load_key(), AES.MODE_GCM, nonce=secrets.token_bytes(12))
    ct, tag = cipher.encrypt_and_digest(text.encode("utf-8"))
    blob = cipher.nonce + tag + ct
    return ENC_PREFIX + base64.urlsafe_b64encode(blob).decode("ascii")


def decrypt(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    if not text or not is_encrypted(text):
        return text
    try:
        blob = base64.urlsafe_b64decode(text[len(ENC_PREFIX):].encode("ascii"))
        nonce, tag, ct = blob[:12], blob[12:28], blob[28:]
        cipher = AES.new(_load_key(), AES.MODE_GCM, nonce=nonce)
        return cipher.decrypt_and_verify(ct, tag).decode("utf-8")
    except Exception:  # noqa: BLE001
        return ""


def migrate_plaintext_secrets() -> dict[str, int]:
    """启动时把历史明文敏感字段加密存储（幂等）。"""
    from .. import db

    stats = {"credentials": 0, "wecom": 0, "remote": 0, "snmp": 0, "totp": 0, "wecom_callback": 0, "sms": 0}
    try:
        with db.session() as conn:
            for r in conn.execute("SELECT id, password, secret FROM credentials").fetchall():
                pw, sec = r["password"] or "", r["secret"] or ""
                new_pw = encrypt(pw) if pw and not is_encrypted(pw) else pw
                new_sec = encrypt(sec) if sec and not is_encrypted(sec) else sec
                if new_pw != pw or new_sec != sec:
                    conn.execute("UPDATE credentials SET password = ?, secret = ? WHERE id = ?",
                                 (new_pw, new_sec, r["id"]))
                    stats["credentials"] += 1
            row = conn.execute("SELECT id, app_secret FROM wecom_config WHERE id = 1").fetchone()
            if row and row["app_secret"] and not is_encrypted(row["app_secret"]):
                conn.execute("UPDATE wecom_config SET app_secret = ? WHERE id = 1",
                             (encrypt(row["app_secret"]),))
                stats["wecom"] += 1
            row = conn.execute("SELECT id, password FROM remote_server WHERE id = 1").fetchone()
            if row and row["password"] and not is_encrypted(row["password"]):
                conn.execute("UPDATE remote_server SET password = ? WHERE id = 1",
                             (encrypt(row["password"]),))
                stats["remote"] += 1
            row = conn.execute("SELECT value FROM settings WHERE key = 'snmp_targets'").fetchone()
            if row and row["value"]:
                try:
                    targets = json.loads(row["value"])
                except (TypeError, ValueError):
                    targets = []
                changed = False
                if isinstance(targets, list):
                    for item in targets:
                        if isinstance(item, dict):
                            comm = str(item.get("community") or "")
                            if comm and not is_encrypted(comm):
                                item["community"] = encrypt(comm[:64])
                                changed = True
                if changed:
                    conn.execute("UPDATE settings SET value = ? WHERE key = 'snmp_targets'",
                                 (json.dumps(targets, ensure_ascii=False),))
                    stats["snmp"] += 1
            for r in conn.execute("SELECT id, totp_secret FROM users").fetchall():
                secret = r["totp_secret"] or ""
                if secret and not is_encrypted(secret):
                    conn.execute("UPDATE users SET totp_secret = ? WHERE id = ?",
                                 (encrypt(secret), r["id"]))
                    stats["totp"] += 1
            for key in ("wecom_callback_token", "wecom_callback_aes_key"):
                row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
                val = (row["value"] if row else "") or ""
                if val and not is_encrypted(val):
                    conn.execute("UPDATE settings SET value = ? WHERE key = ?", (encrypt(val), key))
                    stats["wecom_callback"] += 1
            row = conn.execute("SELECT value FROM settings WHERE key = 'sms_config'").fetchone()
            if row and row["value"]:
                try:
                    sms_cfg = json.loads(row["value"])
                except (TypeError, ValueError):
                    sms_cfg = {}
                if isinstance(sms_cfg, dict):
                    headers = str(sms_cfg.get("headers") or "")
                    if headers and not is_encrypted(headers):
                        sms_cfg["headers"] = encrypt(headers)
                        conn.execute("UPDATE settings SET value = ? WHERE key = 'sms_config'",
                                     (json.dumps(sms_cfg, ensure_ascii=False),))
                        stats["sms"] += 1
    except Exception:  # noqa: BLE001
        pass
    return stats
