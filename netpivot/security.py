"""密码哈希、密码安全规范与随机密码生成。"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import string

ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 200_000
SALT_BYTES = 16

# 常见弱口令黑名单（小写比较）
WEAK_PASSWORDS = {
    "12345678", "123456789", "1234567890", "password", "password1", "password123",
    "qwerty123", "abc12345", "admin123", "admin888", "netpivot", "11111111",
    "88888888", "00000000", "iloveyou", "welcome1", "passw0rd", "q1w2e3r4",
}


def hash_password(password: str, iterations: int = ITERATIONS) -> str:
    """生成形如 pbkdf2_sha256$iterations$salt$hash 的密码摘要。"""
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{ALGORITHM}${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """校验明文密码与存储摘要是否匹配。"""
    try:
        alg, iter_s, salt_hex, hash_hex = (stored or "").split("$", 3)
        if alg != ALGORITHM:
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iter_s))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def check_password_policy(password: str, username: str = "") -> None:
    """密码安全规范校验，不符合时抛出 ValueError。"""
    pwd = password or ""
    if len(pwd) < 8:
        raise ValueError("密码长度至少 8 位")
    if len(pwd) > 128:
        raise ValueError("密码长度不能超过 128 位")
    if any(ch.isspace() for ch in pwd):
        raise ValueError("密码不能包含空格")
    classes = 0
    if any(c.islower() for c in pwd):
        classes += 1
    if any(c.isupper() for c in pwd):
        classes += 1
    if any(c.isdigit() for c in pwd):
        classes += 1
    if any(c in string.punctuation for c in pwd):
        classes += 1
    if classes < 3:
        raise ValueError("密码需包含大写字母、小写字母、数字、特殊符号中的至少 3 类")
    low = pwd.lower()
    if low in WEAK_PASSWORDS:
        raise ValueError("密码过于简单，请更换更复杂的密码")
    if username and len(username) >= 3 and username.lower() in low:
        raise ValueError("密码不能包含用户名")
    if len(set(pwd)) < 4:
        raise ValueError("密码字符重复度过高，请更换更复杂的密码")


def generate_random_password(length: int = 12) -> str:
    """生成满足密码安全规范的随机密码（至少包含四类字符）。"""
    length = max(length, 10)
    upper = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    lower = "abcdefghijkmnpqrstuvwxyz"
    digits = "23456789"
    special = "!@#$%&*?"
    pools = [upper, lower, digits, special]
    chars = [secrets.choice(p) for p in pools]
    all_chars = "".join(pools)
    chars += [secrets.choice(all_chars) for _ in range(length - len(chars))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)
