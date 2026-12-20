"""TOTP 双因子认证（RFC 6238，基于标准库实现）。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
import urllib.parse


def generate_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _decode_secret(secret: str) -> bytes:
    s = (secret or "").strip().replace(" ", "").upper()
    pad = "=" * ((8 - len(s) % 8) % 8)
    return base64.b32decode(s + pad, casefold=True)


def hotp(secret: str, counter: int, digits: int = 6) -> str:
    key = _decode_secret(secret)
    digest = hmac.new(key, struct.pack(">Q", int(counter)), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


def totp(secret: str, for_time: float | None = None, step: int = 30, digits: int = 6) -> str:
    ts = time.time() if for_time is None else float(for_time)
    return hotp(secret, int(ts // step), digits)


def verify(secret: str, code: str, *, window: int = 1, for_time: float | None = None) -> bool:
    sec = (secret or "").strip()
    entered = "".join(ch for ch in str(code or "") if ch.isdigit())
    if not sec or len(entered) != 6:
        return False
    ts = time.time() if for_time is None else float(for_time)
    counter = int(ts // 30)
    for delta in range(-window, window + 1):
        if hmac.compare_digest(entered, hotp(sec, counter + delta)):
            return True
    return False


def otpauth_uri(secret: str, account: str, issuer: str = "NetPivot") -> str:
    label = urllib.parse.quote(f"{issuer}:{account}")
    params = urllib.parse.urlencode({"secret": secret, "issuer": issuer, "algorithm": "SHA1",
                                     "digits": 6, "period": 30})
    return f"otpauth://totp/{label}?{params}"
