"""托盘与本地服务之间的内部令牌。

令牌文件位于数据目录，仅本机托盘进程与服务进程共享；托盘调用仅供本机使用的
/api/tray/* 接口时携带该令牌，避免把采集接口直接暴露成免认证接口。
"""
from __future__ import annotations

import secrets
from pathlib import Path

from . import config


def token_path() -> Path:
    return config.DATA_DIR / "tray.token"


def ensure_token() -> str:
    path = token_path()
    try:
        if path.exists():
            text = path.read_text(encoding="utf-8").strip()
            if text:
                return text
    except Exception:
        pass
    text = secrets.token_hex(24)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text


def read_token() -> str:
    return ensure_token()
