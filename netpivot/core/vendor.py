"""厂商定义、命令模板、设备类型映射与厂商识别。"""
from __future__ import annotations

import re

# 抽象命令 -> 各厂商具体命令
VENDOR_COMMANDS: dict[str, dict[str, str]] = {
    "huawei": {
        "get_version": "display version",
        "get_config": "display current-configuration",
        "get_lldp_brief": "display lldp neighbor brief",
        "get_lldp_detail": "display lldp neighbor",
        "get_mac": "display mac-address",
        "get_arp": "display arp",
        "get_route": "display ip routing-table",
        "get_interface_brief": "display interface brief",
        "get_interface_desc": "display interface description",
        "get_interface_detail": "display interface",
        "get_stp": "display stp brief",
    },
    "h3c": {
        "get_version": "display version",
        "get_config": "display current-configuration",
        "get_lldp_brief": "display lldp neighbor brief",
        "get_lldp_detail": "display lldp neighbor",
        "get_mac": "display mac-address",
        "get_arp": "display arp",
        "get_route": "display ip routing-table",
        "get_interface_brief": "display interface brief",
        "get_interface_desc": "display interface description",
        "get_interface_detail": "display interface",
        "get_stp": "display stp brief",
    },
    "cisco": {
        "get_version": "show version",
        "get_config": "show running-config",
        "get_lldp_brief": "show lldp neighbors",
        "get_lldp_detail": "show lldp neighbors detail",
        "get_mac": "show mac address-table",
        "get_arp": "show arp",
        "get_route": "show ip route",
        "get_interface_brief": "show ip interface brief",
        "get_interface_desc": "show interfaces description",
        "get_interface_detail": "show interfaces",
        "get_stp": "show spanning-tree",
    },
    "zte": {
        "get_version": "show version",
        "get_config": "show running-config",
        "get_lldp_brief": "show lldp neighbors",
        "get_lldp_detail": "show lldp neighbors detail",
        "get_mac": "show mac-address",
        "get_arp": "show arp",
        "get_route": "show ip route",
        "get_interface_brief": "show ip interface brief",
        "get_interface_desc": "show interface description",
        "get_interface_detail": "show interface",
        "get_stp": "show spanning-tree",
    },
    "tplink": {
        "get_version": "show system-info",
        "get_config": "show running-config",
        "get_lldp_brief": "show lldp neighbor-information interface",
        "get_lldp_detail": "show lldp neighbor-information interface",
        "get_mac": "show mac address-table",
        "get_arp": "show ip arp",
        "get_route": "show ip route",
        "get_interface_brief": "show interface status",
        "get_interface_desc": "show interface configuration",
        "get_interface_detail": "show interface configuration",
        "get_stp": "",
    },
    "raisecom": {
        "get_version": "show version",
        "get_config": "show running-config",
        "get_lldp_brief": "show lldp remote",
        "get_lldp_detail": "show lldp remote",
        "get_mac": "show mac-address",
        "get_arp": "show arp",
        "get_route": "show ip route",
        "get_interface_brief": "show interface",
        "get_interface_desc": "show interface",
        "get_interface_detail": "show interface",
        "get_stp": "",
    },
    "linux": {
        "get_version": "uname -a",
        "get_config": "cat /etc/hosts",
        "get_lldp_brief": "lldpcli show neighbors",
        "get_lldp_detail": "lldpcli show neighbors detail",
        "get_mac": "ip neighbor show",
        "get_arp": "arp -n",
        "get_route": "ip route show",
        "get_interface_brief": "ip -s link",
        "get_interface_desc": "echo 'No interface description command for Linux'",
        "get_interface_detail": "ip addr show",
        "get_stp": "",
    },
}

# 常用命令别名（快照中可能出现的写法）
COMMAND_ALIASES: dict[str, str] = {
    "disp version": "get_version",
    "disp cur": "get_config",
    "display current-configuration": "get_config",
    "display lldp neighbor-information list": "get_lldp_brief",
    "disp lldp neighbor-information list": "get_lldp_brief",
    "display lldp neighbor brief": "get_lldp_brief",
    "disp lldp neighbor brief": "get_lldp_brief",
    "display lldp neighbor": "get_lldp_detail",
    "disp lldp neighbor": "get_lldp_detail",
    "display lldp neighbor-information": "get_lldp_detail",
    "disp lldp neighbor-information": "get_lldp_detail",
    "display lldp neighbor-information interface": "get_lldp_detail",
    "display mac-address": "get_mac",
    "display arp": "get_arp",
    "display ip routing-table": "get_route",
    "display interface brief": "get_interface_brief",
    "display interface description": "get_interface_desc",
    "display interface": "get_interface_detail",
    "display stp brief": "get_stp",
    "show lldp neighbors": "get_lldp_brief",
    "show lldp neighbors detail": "get_lldp_detail",
    "sh lldp neighbors detail": "get_lldp_detail",
    "sh lldp neighbors": "get_lldp_brief",
    "show version": "get_version",
    "sh version": "get_version",
    "show running-config": "get_config",
    "show mac address-table": "get_mac",
    "show mac-address-table": "get_mac",
    "show mac-address": "get_mac",
    "show arp": "get_arp",
    "show ip arp": "get_arp",
    "show ip route": "get_route",
    "show ip interface brief": "get_interface_brief",
    "show interfaces description": "get_interface_desc",
    "show interfaces": "get_interface_detail",
    "show interface description": "get_interface_desc",
    "show interface status": "get_interface_brief",
    "show interface configuration": "get_interface_desc",
    "show interface": "get_interface_detail",
    "show spanning-tree": "get_stp",
    "show system-info": "get_version",
    "show lldp neighbor-information interface": "get_lldp_detail",
    "uname -a": "get_version",
    "ip neighbor show": "get_mac",
    "arp -n": "get_arp",
    "ip route show": "get_route",
    "ip -s link": "get_interface_brief",
    "ip addr show": "get_interface_detail",
    "lldpcli show neighbors": "get_lldp_detail",
    "lldpcli show neighbors detail": "get_lldp_detail",
}

# 全部已知命令（用于快照分段，长度倒序匹配）
ALL_KNOWN_COMMANDS: list[str] = sorted(
    {c for cmds in VENDOR_COMMANDS.values() for c in cmds.values() if c}
    | set(COMMAND_ALIASES.keys()),
    key=len,
    reverse=True,
)

COMMAND_TO_KEY: dict[str, str] = {}
for _vendor, _cmds in VENDOR_COMMANDS.items():
    for _k, _c in _cmds.items():
        if _c:
            COMMAND_TO_KEY[_c] = _k
COMMAND_TO_KEY.update(COMMAND_ALIASES)

COMMAND_PROFILES: dict[str, dict] = {
    "full_snapshot": {
        "name": "全面快照",
        "commands": [
            "get_version", "get_config", "get_lldp_brief", "get_lldp_detail",
            "get_mac", "get_arp", "get_route", "get_interface_brief",
            "get_interface_desc", "get_interface_detail", "get_stp",
        ],
    },
    "full_config": {"name": "完整配置", "commands": ["get_config"]},
    "lldp_info": {"name": "LLDP 邻居信息", "commands": ["get_lldp_brief", "get_lldp_detail"]},
    "l2_forwarding": {"name": "L2 转发表", "commands": ["get_mac", "get_arp"]},
    "routing": {"name": "路由表", "commands": ["get_route"]},
    "stp": {"name": "生成树状态", "commands": ["get_stp"]},
}

NO_PAGING_COMMANDS: dict[str, str] = {
    "huawei": "screen-length 0 temporary",
    "h3c": "screen-length 0 temporary",
    "cisco": "terminal length 0",
    "zte": "terminal length 0",
    "tplink": "terminal length 0",
}

VENDOR_LABELS: dict[str, str] = {
    "huawei": "华为",
    "h3c": "H3C/HP",
    "cisco": "思科",
    "zte": "中兴",
    "tplink": "TP-Link",
    "raisecom": "瑞斯康达",
    "linux": "Linux",
}

# 设备角色
DEVICE_TYPES: dict[str, str] = {
    "core": "核心交换机",
    "aggregation": "汇聚交换机",
    "access": "接入交换机",
    "router": "路由器",
    "firewall": "防火墙",
    "server": "服务器",
    "unknown": "未知",
}

# 型号 -> 设备类型（正则，按顺序匹配）
ROLE_MODEL_RULES: list[tuple[str, str]] = [
    (r"^(?:CE|NE|CX|S9\d{3}|S127\d{2}|S770\d|S930\d)", "core"),
    (r"^(?:AR|NE20|AR\s*Series)", "router"),
    (r"^(?:USG|NGFW|SecPath)", "firewall"),
    (r"^(?:S6\d{3}|S57\d{2}|S53\d{2})", "aggregation"),
    (r"^(?:S2\d{3}|S3\d{3}|S37\d{2})", "access"),
    (r"^(?:Catalyst\s*9\d{3}|C9\d{3}|Nexus|C7\d{3})", "core"),
    (r"^(?:Catalyst\s*[34]\d{3}|C[34]\d{3})", "aggregation"),
    (r"^(?:Catalyst\s*2\d{3}|C2\d{3})", "access"),
]

# 主机名关键字 -> 设备类型（词边界，避免 "rt" 命中 "port"）
ROLE_NAME_PATTERNS: list[tuple[str, str]] = [
    (r"\b(?:core|center|centre)\b|\bsw[-_]?core\b|\bcore[-_]?sw\b|核心", "core"),
    (r"\b(?:agg|aggregation|distribut\w*|dist[-_]?sw)\b|汇聚", "aggregation"),
    (r"\b(?:fw|firewall|ngfw)\b|防火墙", "firewall"),
    (r"\b(?:router|rtr|gw|gateway)\b|\bAR\d|路由", "router"),
    (r"\b(?:access|acc[-_]?sw)\b|接入", "access"),
    (r"\b(?:server|srv)\b|服务器", "server"),
]


def normalize_vendor(raw: str) -> str:
    """把厂商字符串归一化为内部键（huawei/h3c/cisco/zte/tplink/linux）。"""
    v = (raw or "").strip().lower()
    if not v:
        return "huawei"
    if "cisco" in v:
        return "cisco"
    if "h3c" in v or "comware" in v or v == "hp":
        return "h3c"
    if "zte" in v:
        return "zte"
    if "tplink" in v or "tp-link" in v or "tp-link" in v:
        return "tplink"
    if "raisecom" in v:
        return "raisecom"
    if "linux" in v:
        return "linux"
    if "huawei" in v or "hikvision" in v:
        return "huawei"
    return "huawei"


def netmiko_device_type(vendor: str, protocol: str = "telnet") -> str:
    """映射为 netmiko 的 device_type。"""
    base = normalize_vendor(vendor)
    proto = (protocol or "telnet").lower()
    mapping = {
        # 注意：netmiko 中 "huawei"/"hp_comware" 是 SSH 平台，Telnet 必须使用带 _telnet 后缀的平台，
        # 否则 netmiko 会用 paramiko 发 SSH 握手，遇到 Telnet 协商字节 0xff 时报 “Error reading SSH protocol banner”
        ("huawei", "telnet"): "huawei_telnet",
        ("huawei", "ssh"): "huawei",
        ("h3c", "telnet"): "hp_comware_telnet",
        ("h3c", "ssh"): "hp_comware",
        ("cisco", "telnet"): "cisco_ios_telnet",
        ("cisco", "ssh"): "cisco_ios",
        ("zte", "telnet"): "zte_zxros_telnet",
        ("zte", "ssh"): "zte_zxros",
        ("tplink", "telnet"): "tplink_jetstream_telnet",
        ("tplink", "ssh"): "tplink_jetstream",
        ("raisecom", "telnet"): "raisecom_ros_telnet",
        ("raisecom", "ssh"): "raisecom_ros_ssh",
        ("linux", "telnet"): "generic_telnet",
        ("linux", "ssh"): "linux",
    }
    if (base, proto) in mapping:
        return mapping[(base, proto)]
    return "generic_telnet" if proto == "telnet" else "huawei"


def detect_vendor(content: str) -> str:
    """根据快照文本识别厂商。"""
    if not content:
        return "huawei"
    low = content.lower()

    # 1) display/show version 段的精确特征
    ver_match = re.search(
        r"(?:display|disp|show)\s+version(.*?)(?=\n\s*[<\[].*(?:display|disp|show)\s+|\Z)",
        content, re.I | re.S,
    )
    ver = ver_match.group(1).lower() if ver_match else ""
    if "huawei versatile routing platform software" in ver or "vrp (r) software" in ver:
        return "huawei"
    if "h3c comware software" in ver or "comware software, version" in ver:
        return "h3c"
    if "raisecom operating system" in ver or "raisecom technology" in ver or "raisecom" in ver:
        return "raisecom"
    if "cisco ios" in ver or "cisco systems" in ver:
        return "cisco"
    if "zxr10" in ver or "zte" in ver:
        return "zte"

    # 2) 命令组合特征
    if "raisecom operating system" in low or "show lldp remote" in low:
        return "raisecom"
    if "show system-info" in low or "tl-sg" in low:
        return "tplink"
    if "uname -a" in low or "ip -s link" in low or "ip route show" in low:
        return "linux"
    if "show lldp neighbors detail" in low or "show lldp neighbors" in low or "show mac address-table" in low:
        return "cisco"
    if "display lldp" in low or "display current-configuration" in low or "display version" in low:
        if "comware" in low or "secpath" in low:
            return "h3c"
        return "huawei"
    # 3) 提示符特征
    if re.search(r"^<[^>]+>\s*(?:display|disp)\s+", content, re.M):
        return "h3c" if ("h3c" in low or "comware" in low) else "huawei"
    if re.search(r"^\[[^\]]+\]\s*(?:show|display|disp)\s+", content, re.M):
        return "huawei"
    if re.search(r"^[A-Za-z0-9._-]+[#>]\s*(?:show|display)\s+", content, re.M):
        return "cisco"
    return "huawei"
