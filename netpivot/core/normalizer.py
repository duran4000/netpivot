"""设备名 / 端口名 / MAC 地址的归一化与展示缩写。"""
from __future__ import annotations

import re

# 接口长名 -> 归一化前缀（按长度倒序，避免先匹配短串）
_IFACE_PREFIX_RULES: list[tuple[str, str]] = [
    ("hundredgigabitethernet", "hge"),
    ("hundredgige", "hge"),
    ("hundredgig", "hge"),
    ("tengigabitethernet", "xge"),
    ("ten-gigabitethernet", "xge"),
    ("tengige", "xge"),
    ("xgigabitethernet", "xge"),
    ("fortygigabitethernet", "fge"),
    ("fortygige", "fge"),
    ("twentyfivegigabitethernet", "25ge"),
    ("twentyfivegige", "25ge"),
    ("gigabitethernet", "ge"),
    ("fastethernet", "fe"),
    ("ethernet", "eth"),
    ("bridge-aggregation", "bagg"),
    ("eth-trunk", "eth-trunk"),
    ("port-channel", "po"),
    ("vlan-interface", "vlan"),
    ("vlanif", "vlan"),
    ("tunnel", "tunnel"),
    ("tun", "tunnel"),
    ("dialer", "dialer"),
    ("dia", "dialer"),
    ("cellular", "cellular"),
    ("cell", "cellular"),
    ("loopback", "lo"),
    ("inloopback", "inlo"),
    ("null", "null"),
    # 常见厂商简写（长名前缀已在上方优先匹配；带下划线的中兴写法需连同下划线一起替换）
    ("twe", "25ge"),
    ("hu", "hge"),
    ("fo", "fge"),
    ("fa", "fe"),
    ("vl", "vlan"),
    ("xgei_", "xge"),
    ("gei_", "ge"),
    ("fei_", "fe"),
    ("gi", "ge"),
    ("te", "xge"),
]
# 兼容带数字前缀的简写：10GE -> xge, 100GE -> hge, 40GE -> fge, 25GE -> 25ge
_IFACE_NUM_RULES: list[tuple[str, str]] = [
    ("100ge", "hge"),
    ("40ge", "fge"),
    ("25ge", "25ge"),
    ("10ge", "xge"),
]

# 展示用缩写
_DISPLAY_ABBREV: list[tuple[str, str]] = [
    ("HundredGigabitEthernet", "HGE"),
    ("HundredGigE", "HGE"),
    ("Ten-GigabitEthernet", "XGE"),
    ("XGigabitEthernet", "XGE"),
    ("TenGigabitEthernet", "XGE"),
    ("FortyGigabitEthernet", "FGE"),
    ("FortyGigE", "FGE"),
    ("TwentyFiveGigE", "25GE"),
    ("GigabitEthernet", "GE"),
    ("FastEthernet", "FE"),
    ("Ethernet", "Eth"),
    ("Bridge-Aggregation", "BAGG"),
    ("Eth-Trunk", "Eth-Trunk"),
    ("Port-Channel", "Po"),
    ("Vlan-interface", "Vlan"),
    ("Vlanif", "Vlan"),
    ("LoopBack", "Lo"),
    ("InLoopBack", "InLo"),
    ("100GE", "HGE"),
    ("40GE", "FGE"),
    ("10GE", "XGE"),
    # 厂商简写统一为标准缩写展示（长名前缀已按长度优先匹配）
    ("Twe", "25GE"),
    ("Hu", "HGE"),
    ("Fo", "FGE"),
    ("Fa", "FE"),
    ("Vl", "Vlan"),
    ("xgei_", "XGE"),
    ("gei_", "GE"),
    ("fei_", "FE"),
    ("Gi", "GE"),
    ("Te", "XGE"),
]
_DISPLAY_ABBREV_SORTED = sorted(_DISPLAY_ABBREV, key=lambda x: len(x[0]), reverse=True)

_IFACE_OWN_RE = re.compile(r"^[A-Za-z][A-Za-z0-9\-_]*\d+(?:/\d+)*(?:\.\d+)?$")


def normalize_interface(name: str) -> str:
    """接口名归一化：小写、去空格、长名缩写映射（用于跨来源比较）。"""
    if not name:
        return ""
    s = re.sub(r"\s+", "", name.strip()).lower()
    for prefix, repl in _IFACE_PREFIX_RULES:
        if s.startswith(prefix):
            rest = s[len(prefix):]
            # 防止 "ethernet" 误伤 "eth-trunk" 等（前缀匹配已按长度倒序）
            return repl + rest
    for prefix, repl in _IFACE_NUM_RULES:
        if s.startswith(prefix):
            return repl + s[len(prefix):]
    return s


_IFACE_SLOT_RE = re.compile(r"(\d+(?:/\d+)+)$")


def interface_slot(name: str) -> str:
    """提取端口名尾部的槽位/端口数字串（Gi1/0/28、GE1/0/28、1/0/28 都得到 1/0/28）。"""
    s = re.sub(r"\s+", "", name or "")
    m = _IFACE_SLOT_RE.search(s)
    return m.group(1) if m else ""


def build_interface_index(names) -> dict[str, dict[str, str]]:
    """按设备自身接口清单建立索引：by_canon（归一化名 -> 名称）、by_slot（槽位号 -> 名称，槽位冲突时不收录）。"""
    by_canon: dict[str, str] = {}
    slot_canons: dict[str, set[str]] = {}
    for raw in names or []:
        name = (raw or "").strip()
        if not name:
            continue
        canon = normalize_interface(name)
        if canon and canon not in by_canon:
            by_canon[canon] = name
        slot = interface_slot(name)
        if slot and canon:
            slot_canons.setdefault(slot, set()).add(canon)
    by_slot = {
        slot: by_canon[next(iter(canons))]
        for slot, canons in slot_canons.items()
        if len(canons) == 1
    }
    return {"by_canon": by_canon, "by_slot": by_slot}


def align_interface_name(name: str, index: dict[str, dict[str, str]] | None) -> str:
    """把 LLDP 上报的端口名对齐到设备接口清单中的名称（先按归一化名，再按槽位号）；无法对齐时原样返回。"""
    raw = (name or "").strip()
    if not raw or not index:
        return raw
    hit = (index.get("by_canon") or {}).get(normalize_interface(raw))
    if hit:
        return hit
    slot = interface_slot(raw)
    if slot:
        hit = (index.get("by_slot") or {}).get(slot)
        if hit:
            return hit
    return raw


def display_port(name: str) -> str:
    """展示用端口缩写（保留原大小写语义，仅替换前缀）。"""
    if not name:
        return ""
    s = name.strip()
    low = s.lower()
    for full, abbr in _DISPLAY_ABBREV_SORTED:
        if low.startswith(full.lower()):
            return abbr + s[len(full):]
    return s


_IFACE_NUM_OWN_RE = re.compile(r"^(?:100|50|40|25|10)GE\d+(?:/\d+)*(?:\.\d+)?$", re.I)


def look_like_interface(token: str) -> bool:
    return bool(_IFACE_OWN_RE.match(token or "")) or bool(_IFACE_NUM_OWN_RE.match(token or "")) or bool(
        re.match(r"^(?:NULL|Vlanif|Vlan|LoopBack|InLoopBack|MEth|Tunnel|Eth-Trunk|Bridge-Aggregation|Port-Channel)\d", token or "", re.I)
    )


def normalize_device_name(name: str) -> str:
    """设备名归一化（用于匹配与稳定 ID）：去空白、小写、剥离域名后缀。"""
    if not name:
        return ""
    s = name.strip().strip('"').strip("'")
    s = re.sub(r"\s+", "", s)
    s = s.rstrip(".")
    low = s.lower()
    if "." in low and not re.match(r"^\d+\.\d+\.\d+\.\d+$", low):
        low = low.split(".")[0]
    return low


def normalize_mac(mac: str) -> str:
    """把任意格式 MAC 归一化为 12 位小写十六进制。非法返回空串。"""
    if not mac:
        return ""
    hexs = re.sub(r"[^0-9a-fA-F]", "", mac).lower()
    if len(hexs) != 12:
        return ""
    return hexs


def format_mac(normalized: str) -> str:
    if len(normalized) == 12:
        return f"{normalized[0:4]}-{normalized[4:8]}-{normalized[8:12]}"
    return normalized


def is_valid_ipv4(value: str) -> bool:
    if not value:
        return False
    parts = value.strip().split(".")
    if len(parts) != 4:
        return False
    for p in parts:
        if not p.isdigit() or len(p) > 3 or int(p) > 255:
            return False
    return True


def in_subnet(ip: str, network: str) -> bool:
    """简单 IPv4 子网判定（network 形如 'a.b.c.d/len'）。"""
    try:
        ip_int = int.from_bytes(bytes(int(x) for x in ip.split(".")), "big")
        if "/" in network:
            base, plen = network.split("/")
            prefix = int(plen)
        else:
            base, prefix = network, 32
        base_int = int.from_bytes(bytes(int(x) for x in base.split(".")), "big")
        mask = (0xFFFFFFFF << (32 - prefix)) & 0xFFFFFFFF if prefix else 0
        return (ip_int & mask) == (base_int & mask)
    except Exception:
        return False
