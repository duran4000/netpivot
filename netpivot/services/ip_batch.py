"""批量 IP 解析：支持单个 IP、逗号/换行分隔列表、末段范围（192.168.1.3-6）、完整范围与 CIDR 网段。"""
from __future__ import annotations

import ipaddress
import re
from typing import Any

_SHORT_RANGE_RE = re.compile(r"^(\d{1,3}\.\d{1,3}\.\d{1,3}\.)(\d{1,3})\s*[-~]\s*(\d{1,3})$")


def _split_tokens(text: str) -> list[str]:
    s = (text or "").replace("，", ",").replace("；", ",").replace(";", ",").replace("、", ",")
    return [t.strip() for t in re.split(r"[\s,]+", s) if t.strip()]


def parse_ip_spec(text: str, max_ips: int = 1024) -> tuple[list[str], list[dict[str, str]]]:
    """解析 IP 列表/地址段，返回 (去重后的 IPv4 列表, 无效项列表)。

    支持的写法：
      - 192.168.1.1, 192.168.1.4, 192.168.1.200
      - 192.168.1.3-6（同网段末段范围）
      - 192.168.1.3-192.168.1.10（完整起止范围）
      - 192.168.1.0/28 或 192.168.1.3/28（按所在网段展开可用主机地址，自动去除网络地址与广播地址）
    """
    limit = max(1, min(int(max_ips or 1024), 4096))
    tokens = _split_tokens(text or "")
    ips: list[str] = []
    seen: set[str] = set()
    errors: list[dict[str, str]] = []

    def add(ip: str) -> None:
        if ip not in seen:
            seen.add(ip)
            ips.append(ip)

    for token in tokens:
        try:
            if "/" in token:
                # CIDR：支持主机位非零写法（如 192.168.1.3/28 归一化为 192.168.1.0/28）
                net = ipaddress.ip_network(token, strict=False)
                if net.version != 4:
                    raise ValueError("仅支持 IPv4")
                hosts = list(net.hosts())
                # /32 的 hosts() 返回单个地址；/31 返回两个；其他去除网络号与广播地址
                if not hosts:
                    hosts = [net.network_address]
                if len(ips) + len(hosts) > limit:
                    raise ValueError(f"IP 总数超过上限 {limit}")
                for h in hosts:
                    add(str(h))
            elif "-" in token:
                m = _SHORT_RANGE_RE.match(token)
                if m:
                    prefix, start_s, end_s = m.group(1), int(m.group(2)), int(m.group(3))
                    if start_s > 255 or end_s > 255 or start_s > end_s:
                        raise ValueError("范围端点需在 0-255 且起始不大于结束")
                    # 校验前缀为合法 IPv4
                    ipaddress.IPv4Address(prefix + "0")
                    if len(ips) + (end_s - start_s + 1) > limit:
                        raise ValueError(f"IP 总数超过上限 {limit}")
                    for last in range(start_s, end_s + 1):
                        add(f"{prefix}{last}")
                else:
                    left, right = [x.strip() for x in token.split("-", 1)]
                    a = ipaddress.IPv4Address(left)
                    b = ipaddress.IPv4Address(right)
                    if int(a) > int(b):
                        raise ValueError("范围起始地址大于结束地址")
                    count = int(b) - int(a) + 1
                    if len(ips) + count > limit:
                        raise ValueError(f"IP 总数超过上限 {limit}")
                    for n in range(int(a), int(b) + 1):
                        add(str(ipaddress.IPv4Address(n)))
            else:
                addr = ipaddress.IPv4Address(token)
                if len(ips) + 1 > limit:
                    raise ValueError(f"IP 总数超过上限 {limit}")
                add(str(addr))
        except ValueError as exc:
            errors.append({"token": token, "reason": str(exc) or "格式不正确"})
    return ips, errors
