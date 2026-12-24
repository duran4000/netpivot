"""设备快照解析器：分段、厂商识别、多厂商结构化解析。"""
from __future__ import annotations

import re
from typing import Any

from . import vendor as V
from .normalizer import (
    is_valid_ipv4,
    look_like_interface,
    normalize_device_name,
    normalize_interface,
    normalize_mac,
)

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_PAGER_RE = re.compile(r"^\s*(?:-{2,}\s*More\s*-{2,}|--More--|Press any key(?: to continue.*?)?|\x08+)\s*$", re.I)

# 排除 "management address" 等字段误取
_PORT_FIELD_KEYS = {"portid"}
_NAME_FIELD_KEYS = {"systemname", "sysname"}
_IP_FIELD_KEYS = {"managementaddress", "managementaddressvalue", "managementip"}
_CHASSIS_KEYS = {"chassisid"}
_DESC_KEYS = {"systemdescription", "sysdesc"}


def clean_output(text: str) -> str:
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _ANSI_RE.sub("", text)
    text = text.replace("\x08", "")
    lines = []
    for line in text.split("\n"):
        if _PAGER_RE.match(line):
            continue
        line = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", line)
        lines.append(line.rstrip())
    return "\n".join(lines)


def _is_header_line(line: str) -> tuple[str | None, str]:
    """判断一行是否为 '<prompt><cmd>' 形式的命令回显行，返回 (命令key, 提示符)。"""
    if not line or line[0].isspace():
        return None, ""
    stripped = line.strip()
    for cmd in V.ALL_KNOWN_COMMANDS:
        if len(stripped) <= len(cmd) or not stripped.endswith(cmd):
            continue
        prefix = stripped[: -len(cmd)]
        if len(prefix) > 160 or not prefix.endswith((">", "]", "#", ")")):
            continue
        key = V.COMMAND_TO_KEY.get(cmd)
        if key:
            return key, prefix
    return None, ""


def split_sections(content: str) -> dict[str, str]:
    """将快照文本按命令回显行切分为 {canonical_key: output}。"""
    text = clean_output(content)
    lines = text.split("\n")
    sections: dict[str, list[str]] = {}
    cur_key: str | None = None
    cur_lines: list[str] = []
    cur_prompt = ""

    def flush():
        nonlocal cur_key, cur_lines, cur_prompt
        if cur_key is None:
            return
        # 去掉段尾孤立的提示符行
        while cur_lines:
            tail = cur_lines[-1].strip()
            if tail == "":
                cur_lines.pop()
                continue
            if cur_prompt and tail == cur_prompt:
                cur_lines.pop()
                continue
            if re.match(r"^[<\[][^<>\[\]]+[>\]]$", tail) or re.match(r"^[A-Za-z0-9._-]+[>#]$", tail):
                cur_lines.pop()
                continue
            break
        body = "\n".join(cur_lines).strip("\n")
        old = sections.get(cur_key)
        # 同一命令多次出现时保留内容最完整的一次
        if old is None or _section_weight(body) > _section_weight("\n".join(old)):
            sections[cur_key] = cur_lines[:]
        cur_key, cur_lines, cur_prompt = None, [], ""

    for line in lines:
        key, prompt = _is_header_line(line)
        if key:
            flush()
            cur_key, cur_lines, cur_prompt = key, [], prompt
        elif cur_key is not None:
            cur_lines.append(line)
    flush()
    return {k: "\n".join(v).strip("\n") for k, v in sections.items()}


def _section_weight(body: str) -> int:
    lines = [l for l in body.split("\n") if l.strip()]
    error_only = any("Error:" in l or "Unrecognized command" in l for l in lines)
    return len(lines) * (1 if not error_only else 0)


# ============ 提示信息（远端厂商/型号） ============
def _hints_from_description(desc: str) -> tuple[str, str]:
    if not desc:
        return "", ""
    low = desc.lower()
    if "h3c" in low or "comware" in low or "secpath" in low or "procurve" in low:
        v = "h3c"
    elif "huawei" in low or "versatile routing" in low:
        v = "huawei"
    elif "cisco" in low or "ios software" in low:
        v = "cisco"
    elif "zte" in low or "zxr10" in low or "wtctn" in low:
        v = "zte"
    elif "tplink" in low or "tp-link" in low:
        v = "tplink"
    else:
        v = ""
    model = ""
    patterns = [
        (r"\(([A-Z]{1,5}\d{2,5}[A-Za-z0-9\-/]*)\s+V\d{3}R", re.M),
        (r"\bHUAWEI\s+((?=[A-Za-z0-9\-/]*\d)[A-Z][A-Za-z0-9\-/]+)", re.M),
        (r"\bH3C(?:\s+SecPath)?\s+((?=[A-Za-z0-9\-/]*\d)[A-Za-z0-9][A-Za-z0-9\-/]*)", re.I | re.M),
        (r"\b[Cc]isco\s+((?=[A-Za-z0-9\-/]*\d)[A-Za-z0-9][A-Za-z0-9\-/]+)", re.M),
        (r"ZXR10[\s\-]*([A-Za-z0-9\-]*)", re.M),
        (r"^([A-Z]{1,4}\d{2,5}[A-Za-z0-9\-/]*)\s*$", re.M),
    ]
    for p, flags in patterns:
        m = re.search(p, desc, flags)
        if m:
            model = m.group(1).strip()
            if model:
                break
    return v, model


def _clean_key(raw: str) -> str:
    return re.sub(r"[^a-z0-9]", "", raw.lower())


def _norm_type_huawei(raw: str) -> tuple[str, str]:
    """把华为 ARP 类型列（D-0 / S/19 / I - 等）拆成 (type, vlan)。"""
    t = (raw or "").strip().strip("-")
    vlan = ""
    if "/" in t:
        t, vlan = t.split("/", 1)
        vlan = vlan.strip()
    elif "-" in t:
        t, vlan = t.split("-", 1)
        vlan = vlan.strip()
        if vlan == "0":
            vlan = ""
    code = t.strip().upper()[:2]
    mapping = {
        "D": "Dynamic", "S": "Static", "I": "Interface", "O": "OpenFlow",
        "R": "Rule", "M": "Multiport", "RD": "Redirect", "DF": "Dynamic",
    }
    if code in mapping:
        return mapping[code], vlan
    if t.strip().upper() in mapping:
        return mapping[t.strip().upper()], vlan
    return (t.strip() or "Dynamic"), vlan


# ============ LLDP 通用（华为 / H3C / 中兴风格） ============
def parse_lldp_blocks(text: str) -> list[dict[str, Any]]:
    """解析 'X has N neighbors' 风格的详细 LLDP 输出（华为/H3C/中兴）。"""
    if not text:
        return []
    records: list[dict[str, Any]] = []
    cur_if: str | None = None
    cur: dict[str, str] = {}

    def flush():
        nonlocal cur
        if not cur_if or not cur:
            cur = {}
            return
        name = (cur.get("name") or "").strip()
        port = (cur.get("port") or "").strip()
        ip = (cur.get("ip") or "").strip()
        if ip and not is_valid_ipv4(ip):
            ip = ""
        if ip in ("0.0.0.0",):
            ip = ""
        if not name or name.upper() in ("NA", "-", "--", "NONE"):
            # 无系统名的邻居（AP/终端/异常数据）跳过，避免污染拓扑
            cur = {}
            return
        desc = cur.get("desc") or ""
        vhint, mhint = _hints_from_description(desc)
        records.append({
            "local_interface": cur_if,
            "remote_device_name": name,
            "remote_interface": port,
            "remote_ip": ip,
            "remote_chassis": (cur.get("chassis") or "").strip(),
            "remote_vendor_hint": vhint,
            "remote_model_hint": mhint,
        })
        cur = {}

    port_header_re = re.compile(r"^(\S+)\s+has\s+\d+\s+neighbor", re.I)
    h3c_header_re = re.compile(r"^LLDP neighbor-information of port\s+(.+?)\s*:\s*$", re.I)
    neighbor_new_re = re.compile(r"^(?:Neighbor\s+\d+\s*:|Neighbor index\s*:)", re.I)
    desc_open = False

    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        m = port_header_re.match(line)
        if m:
            flush()
            cur_if = m.group(1)
            desc_open = False
            continue
        m = h3c_header_re.match(line)
        if m:
            flush()
            iface = m.group(1).strip()
            mm = re.search(r"\d+\[([^\]]+)\]", iface)
            cur_if = mm.group(1) if mm else iface
            desc_open = False
            continue
        if neighbor_new_re.match(line):
            flush()
            desc_open = False
            continue
        if ":" not in line:
            # System description 可能跨多行（如型号单独一行）
            if desc_open and cur_if and cur:
                cur["desc"] = (cur.get("desc", "") + " " + line).strip()
            continue
        desc_open = False
        k, _, v = line.partition(":")
        ck = _clean_key(k)
        v = v.strip()
        if ck in _NAME_FIELD_KEYS:
            cur["name"] = v
        elif ck in _PORT_FIELD_KEYS:
            cur["port"] = v
        elif ck in _IP_FIELD_KEYS:
            cand = v.split()[0] if v else ""
            if is_valid_ipv4(cand):
                cur["ip"] = cand
        elif ck in _CHASSIS_KEYS:
            cur["chassis"] = v
        elif ck in _DESC_KEYS:
            cur["desc"] = v
            desc_open = True
    flush()
    return records


def parse_lldp_brief(text: str) -> list[dict[str, Any]]:
    """解析 LLDP 简表（华为/中兴/TP-Link 风格的列表）。"""
    if not text:
        return []
    lines = [l for l in text.split("\n") if l.strip()]
    layout = None
    for line in lines:
        low = line.lower()
        if "local intf" in low or "local interface" in low:
            if "exptime(s)" in low or re.search(r"local interface\s+exptime", low):
                layout = "A"
            elif "neighbor dev" in low and "neighbor intf" in low:
                layout = "B"
            elif "chassis id" in low:
                layout = "C"
            break
    records: list[dict[str, Any]] = []
    for line in lines:
        low = line.lower()
        if "local intf" in low or "local interface" in low or "---" in line or "neighbor dev" in low:
            continue
        if not line[0].isalnum():
            continue
        rec = None
        if layout == "A":
            m = re.match(r"^(\S+)\s+(\d+)\s+(\S+)\s+(.+?)\s*$", line)
            if m:
                rec = (m.group(1), m.group(4).strip(), m.group(3))
        elif layout == "B":
            m = re.match(r"^(\S+)\s+(\S+)\s+(\S+)\s+(\d+)\s*$", line)
            if m:
                rec = (m.group(1), m.group(2), m.group(3))
        elif layout == "C":
            parts = re.split(r"\s{2,}|\s+", line.strip(), maxsplit=3)
            if len(parts) >= 4:
                rec = (parts[0], parts[3].strip(), parts[2])
        if rec is None:
            m = re.match(r"^(\S+)\s+(\S+)\s+(\S+)\s+(\d+)\s*$", line)
            if m:
                rec = (m.group(1), m.group(2), m.group(3))
        if rec:
            local, name, rport = rec
            if not local or not name:
                continue
            records.append({
                "local_interface": local,
                "remote_device_name": name,
                "remote_interface": rport,
                "remote_ip": "",
                "remote_chassis": "",
                "remote_vendor_hint": "",
                "remote_model_hint": "",
            })
    return records


def merge_lldp(verbose: list[dict], brief: list[dict]) -> list[dict]:
    """详细优先，简表仅补充详细未覆盖的本地接口。

    比较时对接口名做归一化，避免简表中的缩写端口（如 XGE0/0/1）被误判为
    与详表中的长名端口（XGigabitEthernet0/0/1）不同而重复入库。
    """
    def _key(r: dict) -> tuple[str, str, str]:
        return (
            normalize_interface(r.get("local_interface") or ""),
            normalize_device_name(r.get("remote_device_name") or ""),
            normalize_interface(r.get("remote_interface") or ""),
        )

    covered = {_key(r)[0] for r in verbose if r.get("local_interface")}
    out = list(verbose)
    seen = {_key(r) for r in verbose}
    for r in brief:
        key = _key(r)
        if key[0] in covered:
            continue
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


# ============ 华为 / H3C 共有解析器 ============
def parse_arp_huawei(text: str) -> list[dict]:
    out: list[dict] = []
    last: dict | None = None
    main_re = re.compile(
        r"^(\d{1,3}(?:\.\d{1,3}){3})\s+([0-9a-fA-F]{4}[-.][0-9a-fA-F]{4}[-.][0-9a-fA-F]{4})\s*(.*)$"
    )
    for raw in text.split("\n"):
        line = raw.rstrip()
        if not line.strip():
            continue
        if line[0].isspace():
            # 续行：VLAN 行
            token = line.strip().split()[0]
            if last is not None and token.isdigit():
                if not last["vlan"] or last["vlan"] == "0":
                    last["vlan"] = token
                elif token not in last["vlan"].split():
                    last["vlan"] = f"{last['vlan']} {token}".strip()
            continue
        m = main_re.match(line.strip())
        if not m:
            continue
        ip, mac, rest = m.group(1), m.group(2), m.group(3)
        if not is_valid_ipv4(ip):
            continue
        if not normalize_mac(mac) or normalize_mac(mac) == "0" * 12:
            continue
        tokens = rest.split()
        expire = ""
        type_raw = ""
        iface = ""
        vlan = ""
        vpn = ""
        # 先识别类型列（D-0 / S/19 / I / DF0 ...）
        for tok in tokens:
            up = tok.upper()
            if not type_raw and re.match(r"^(?:D|S|I|O|R|M|DF|RD|DYN|STATIC)(?:[-/][0-9A-Za-z]+)?$", up):
                type_raw = tok
                continue
            if not iface and look_like_interface(tok):
                iface = tok
                continue
            if tok.isdigit() and not expire:
                expire = tok
                continue
            if tok in ("-", "--"):
                continue
            if not vpn and not tok.isdigit():
                vpn = tok
        if not type_raw and tokens:
            # 例如 "D/7" 被匹配到；否则取首个非接口非数字 token
            type_raw = next((t for t in tokens if not look_like_interface(t) and not t.isdigit() and t not in ("-", "--")), "")
        if not iface:
            iface = next((t for t in tokens if look_like_interface(t)), "")
        typ, t_vlan = _norm_type_huawei(type_raw)
        if t_vlan and t_vlan != "0":
            vlan = t_vlan
        out.append({
            "ip_address": ip, "mac_address": mac, "vlan": vlan, "interface": iface,
            "type": typ, "vpn_instance": vpn,
        })
        last = out[-1]
    return out


def parse_mac_huawei(text: str) -> list[dict]:
    out: list[dict] = []
    mac_re = re.compile(r"^([0-9a-fA-F]{4}[-.][0-9a-fA-F]{4}[-.][0-9a-fA-F]{4})\s+(.*)$")
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        m = mac_re.match(line)
        if not m:
            continue
        mac, rest = m.group(1), m.group(2)
        if not normalize_mac(mac) or normalize_mac(mac) == "0" * 12:
            continue
        tokens = rest.split()
        if not tokens:
            continue
        vlan = ""
        iface = ""
        typ = ""
        status = ""
        if "/" in tokens[0]:
            vlan = tokens[0].split("/")[0]
            if len(tokens) > 1:
                iface = tokens[1]
            if len(tokens) > 2:
                typ = tokens[2]
            if len(tokens) > 3:
                status = tokens[3]
        else:
            if tokens[0].isdigit():
                vlan = tokens[0]
            for tok in tokens[1:]:
                if not iface and look_like_interface(tok):
                    iface = tok
                    continue
                if iface and not typ and tok.lower() in ("dynamic", "static", "secure", "sticky", "blackhole", "drop", "learned"):
                    typ = tok
                    continue
                if tok.isdigit() and not status:
                    status = tok
        if not iface:
            iface = next((t for t in tokens if look_like_interface(t)), "")
        if not typ:
            typ = next((t for t in tokens if t.lower() in ("dynamic", "static", "secure", "sticky")), "")
        out.append({
            "mac_address": mac, "vlan": vlan, "interface": iface,
            "type": typ, "status": status,
        })
    return out


def parse_route_huawei(text: str) -> list[dict]:
    out: list[dict] = []
    main_re = re.compile(
        r"^\s*(\d{1,3}(?:\.\d{1,3}){3})/(\d{1,2})\s+(\S+)\s+(\d+)\s+(\d+)\s+(?:[A-Za-z]+\s+)?"
        r"(\d{1,3}(?:\.\d{1,3}){3})\s+(\S+)\s*$"
    )
    cont_re = re.compile(
        r"^\s+([A-Za-z][A-Za-z0-9_]*)\s+(\d+)\s+(\d+)\s+(?:[A-Za-z]+\s+)?(\d{1,3}(?:\.\d{1,3}){3})\s+(\S+)\s*$"
    )
    last_dest = ""
    for raw in text.split("\n"):
        line = raw.rstrip()
        if not line.strip():
            continue
        m = main_re.match(line)
        if m:
            dest, mask, proto, pre, cost, next_hop, iface = m.groups()
            last_dest = f"{dest}/{mask}"
            out.append({
                "dest_network": dest, "mask": mask, "proto": proto,
                "pre": int(pre), "cost": int(cost), "next_hop": next_hop, "interface": iface,
            })
            continue
        if last_dest and line.startswith(" "):
            m = cont_re.match(line)
            if m:
                proto, pre, cost, next_hop, iface = m.groups()
                dest, mask = last_dest.split("/")
                out.append({
                    "dest_network": dest, "mask": mask, "proto": proto,
                    "pre": int(pre), "cost": int(cost), "next_hop": next_hop, "interface": iface,
                })
    return out


def _to_float(token: str) -> float:
    try:
        return float(str(token).strip().rstrip("%"))
    except (TypeError, ValueError):
        return 0.0


def _to_int(token: str) -> int:
    try:
        return int(float(str(token).strip()))
    except (TypeError, ValueError):
        return 0


def parse_interface_brief_huawei(text: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for raw in text.split("\n"):
        line = raw.rstrip()
        if not line or line[0].isspace():
            continue
        tokens = line.split()
        if len(tokens) < 3 or not look_like_interface(tokens[0]):
            continue
        name, phy, proto = tokens[0], tokens[1], tokens[2]
        in_util = _to_float(tokens[3]) if len(tokens) > 3 else 0.0
        out_util = _to_float(tokens[4]) if len(tokens) > 4 else 0.0
        in_err = _to_int(tokens[5]) if len(tokens) > 5 else 0
        out_err = _to_int(tokens[6]) if len(tokens) > 6 else 0
        out[name.lower()] = {
            "name": name, "phy_status": phy, "proto_status": proto,
            "speed": "", "duplex": "", "description": "", "mode": "", "vlan": "",
            "in_util": in_util, "out_util": out_util, "in_errors": in_err, "out_errors": out_err,
        }
    return out


def parse_interface_desc_huawei(text: str) -> dict[str, str]:
    """返回 {接口名(小写): 描述}，支持 2 列与 4 列格式及折行。"""
    lines = text.split("\n")
    header_idx = -1
    has_phy_proto = False
    for i, l in enumerate(lines):
        low = l.lower()
        if "interface" in low and "description" in low and not l.startswith(" "):
            header_idx = i
            has_phy_proto = ("phy" in low and "protocol" in low)
            break
    result: dict[str, str] = {}
    cur_name = None
    for i, raw in enumerate(lines):
        if i <= header_idx:
            continue
        line = raw.rstrip()
        if not line.strip():
            continue
        if line[0].isspace():
            if cur_name is not None:
                result[cur_name] = (result[cur_name] + line.strip()).strip()
            continue
        if has_phy_proto:
            parts = line.split(None, 3)
            if len(parts) < 3:
                cur_name = None
                continue
            name = parts[0]
            desc = parts[3].strip() if len(parts) > 3 else ""
        else:
            parts = line.split(None, 1)
            name = parts[0]
            desc = parts[1].strip() if len(parts) > 1 else ""
        if not look_like_interface(name):
            cur_name = None
            continue
        cur_name = name.lower()
        result[cur_name] = desc
    return result


def parse_interface_detail_huawei(text: str) -> dict[str, dict]:
    """从 display interface 详细输出补充描述/速率/双工。"""
    out: dict[str, dict] = {}
    cur = None
    for raw in text.split("\n"):
        line = raw.strip()
        m = re.match(r"^(\S+)\s+current state\s*:\s*(\S+)", line, re.I)
        if m:
            cur = m.group(1).lower()
            out.setdefault(cur, {})
            continue
        if cur is None:
            continue
        if line.lower().startswith("line protocol current state"):
            out[cur]["proto_status"] = line.split(":", 1)[-1].strip().lower()
        elif line.lower().startswith("description:"):
            out[cur]["description"] = line.split(":", 1)[-1].strip()
        elif line.lower().startswith("speed :") or line.lower().startswith("speed:"):
            val = line.split(":", 1)[-1].strip().split(",")[0].strip()
            out[cur]["speed"] = val
        elif line.lower().startswith("duplex:"):
            val = line.split(":", 1)[-1].split(",")[0].strip()
            out[cur]["duplex"] = val
    return out


def parse_config_interfaces_huawei(text: str) -> dict[str, dict]:
    """解析配置中的 interface 块：mode / vlan / speed / duplex / description。"""
    out: dict[str, dict] = {}
    cur_name = None
    cur: dict = {}

    def flush():
        nonlocal cur_name, cur
        if cur_name:
            out[cur_name.lower()] = cur
        cur_name, cur = None, {}

    for raw in text.split("\n"):
        line = raw.rstrip()
        s = line.strip()
        if raw.startswith("interface "):
            flush()
            cur_name = s.split(None, 1)[1].strip()
            cur = {"name": cur_name, "mode": "", "vlan": "", "speed": "", "duplex": "", "description": ""}
            continue
        if cur_name is None:
            continue
        if s == "#" or (raw and not raw.startswith(" ") and s):
            flush()
            continue
        if s.startswith("port link-type "):
            cur["mode"] = s[len("port link-type "):].strip()
        elif s.startswith("port default vlan "):
            cur["vlan"] = s[len("port default vlan "):].strip()
        elif s.startswith("port trunk allow-pass vlan "):
            val = s[len("port trunk allow-pass vlan "):].strip()
            cur["vlan"] = _merge_vlan_str(cur["vlan"], val)
        elif s.startswith("port trunk pvid vlan "):
            val = s[len("port trunk pvid vlan "):].strip()
            cur["vlan"] = _merge_vlan_str(cur["vlan"], f"{val} (PVID)")
        elif s.startswith("port hybrid pvid vlan "):
            val = s[len("port hybrid pvid vlan "):].strip()
            cur["vlan"] = _merge_vlan_str(cur["vlan"], f"{val} (PVID)")
        elif s.startswith("port hybrid tagged vlan "):
            cur["vlan"] = _merge_vlan_str(cur["vlan"], s[len("port hybrid tagged vlan "):].strip())
        elif s.startswith("port hybrid untagged vlan "):
            cur["vlan"] = _merge_vlan_str(cur["vlan"], s[len("port hybrid untagged vlan "):].strip())
        elif s.startswith("description "):
            cur["description"] = s[len("description "):].strip()
        elif s.startswith("speed "):
            cur["speed"] = s[len("speed "):].strip()
        elif s.startswith("duplex "):
            cur["duplex"] = s[len("duplex "):].strip()
    flush()
    return out


def _merge_vlan_str(existing: str, new: str) -> str:
    if not existing:
        return new
    if new in existing:
        return existing
    return f"{existing} {new}"


def parse_stp_huawei(text: str) -> list[dict]:
    out = []
    for raw in text.split("\n"):
        line = raw.strip()
        if not line or "MSTID" in line or line.startswith("-"):
            continue
        parts = line.split()
        if len(parts) >= 4 and parts[0].isdigit():
            out.append({
                "vlan": parts[0], "interface": parts[1], "role": parts[2],
                "state": parts[3], "protection": parts[4] if len(parts) > 4 else "NONE",
            })
    return out


def merge_interfaces(brief: dict, desc: dict, detail: dict, config: dict, vendor_note: str = "") -> list[dict]:
    """合并接口各来源信息：按归一化接口名去重，保留更完整的展示名。"""
    merged: dict[str, dict] = {}

    def slot(raw_name: str) -> dict:
        name = (raw_name or "").strip()
        canon = normalize_interface(name) or name.lower()
        rec = merged.get(canon)
        if rec is None:
            rec = {
                "name": name, "phy_status": "", "proto_status": "", "speed": "", "duplex": "",
                "description": "", "mode": "", "vlan": "",
                "in_util": 0.0, "out_util": 0.0, "in_errors": 0, "out_errors": 0,
            }
            merged[canon] = rec
        elif name and len(name) > len(rec.get("name") or ""):
            # 长名优先用于展示（如 GigabitEthernet0/0/1 优先于 GE0/0/1）
            rec["name"] = name
        return rec

    for k, rec in brief.items():
        r = slot(rec.get("name") or k)
        for field in ("phy_status", "proto_status", "speed", "duplex", "description", "mode", "vlan"):
            if rec.get(field):
                r[field] = rec[field]
        for field in ("in_util", "out_util"):
            if rec.get(field):
                r[field] = float(rec[field] or 0)
        for field in ("in_errors", "out_errors"):
            if rec.get(field):
                r[field] = int(rec[field] or 0)
    for k, d in desc.items():
        r = slot(k)
        if d:
            r["description"] = d
    for k, cfg in config.items():
        r = slot(cfg.get("name") or k)
        for field in ("mode", "vlan", "speed", "duplex"):
            if cfg.get(field):
                r[field] = cfg[field]
        if cfg.get("description") and not r.get("description"):
            r["description"] = cfg["description"]
    for k, dt in detail.items():
        rec = merged.get(normalize_interface(k))
        if rec is None:
            continue
        for field in ("speed", "duplex", "description"):
            if dt.get(field) and not rec.get(field):
                rec[field] = dt[field]
        if dt.get("proto_status") and not rec.get("proto_status"):
            rec["proto_status"] = dt["proto_status"]
    return list(merged.values())


def parse_asset_huawei(sections: dict[str, str], file_text: str, vendor: str = "huawei") -> dict:
    ver = sections.get("get_version", "")
    cfg = sections.get("get_config", "")
    hostname = ""
    m = re.search(r"^\s*sysname\s+(\S+)", cfg, re.M)
    if m:
        hostname = m.group(1)
    if not hostname:
        m = re.search(r"^[<\[]([^>\]\[]+)[>\]]\s*(?:display|disp)\s+version", file_text, re.M)
        if m:
            hostname = m.group(1).strip().lstrip("*")
    if not hostname:
        m = re.search(r"<([^<>\s]+)>", ver)
        if m:
            hostname = m.group(1)
    model = ""
    ver_short = ""
    if vendor == "huawei":
        m = re.search(r"HUAWEI\s+([A-Z0-9][A-Za-z0-9\-/]+)\s+uptime is", ver, re.I)
        if not m:
            m = re.search(r"Huawei\s+([A-Z0-9][A-Za-z0-9\-/]+)\s+(?:Router|Switch)\s+uptime is", ver, re.I)
        if m:
            model = m.group(1)
        if not model:
            m = re.search(r"Quidway\s+([A-Z0-9][A-Za-z0-9\-/]+)\s+(?:Routing Switch|Switch|Router)", ver, re.I)
            if m:
                model = m.group(1)
        if not model:
            m = re.search(r"\(([A-Z]{1,4}\d{2,5}[A-Za-z0-9\-/]*)\s+V\d{3}R\d{3}", ver)
            if m:
                model = m.group(1)
        if not model:
            m = re.search(r"HIK\s+(\S+)\s+uptime is", ver, re.I)
            if m:
                model = m.group(1)
        if not model:
            m = re.search(r"Board\s+Type\s*:\s*(\S+)", ver)
            if m:
                model = m.group(1)
        m = re.search(r"\([A-Z0-9]+\s+(V\d{3}R\d{3}[A-Za-z0-9]*)\)", ver)
        if m:
            ver_short = m.group(1)
        if not ver_short:
            m = re.search(r"Version\s+([0-9]+\.[0-9]+(?:\.[0-9]+)?)", ver)
            if m:
                ver_short = m.group(1)
        if not ver_short:
            m = re.search(r"Version\s+(\S+)", ver)
            if m:
                ver_short = m.group(1)
        if not ver_short:
            m = re.search(r"Software Version\s+(\S+)", cfg)
            if m:
                ver_short = m.group(1)
    else:  # h3c / hp
        m = re.search(r"(?:H3C|HP)\s+([A-Za-z0-9][A-Za-z0-9\-/]+)\s+System", ver, re.I)
        if not m:
            m = re.search(r"(?:H3C|HP)\s+([A-Za-z0-9][A-Za-z0-9\-/]+)\s+uptime", ver, re.I)
        if m:
            model = m.group(1)
        m = re.search(r"Comware Software,?\s+Version\s+(\S+)", ver)
        if m:
            ver_short = m.group(1)
    uptime = ""
    m = re.search(r"uptime is\s+(.+)", ver)
    if m:
        uptime = m.group(1).strip()
    serial = ""
    for pat in (r"Equipment Serial Number\s*:\s*(\S+)", r"BarCode\s*:\s*(\S+)", r"ESN\s*:\s*(\S+)",
                r"Device serial number\s*:\s*(\S+)"):
        m = re.search(pat, ver, re.I)
        if m:
            serial = m.group(1)
            break
    vendor_label = "Huawei" if vendor == "huawei" else "HP/H3C"
    if vendor == "huawei" and re.search(r"HIK\s+Router|Hikvision", ver):
        vendor_label = "Hikvision"
    return {
        "hostname": hostname or "Unknown",
        "vendor": vendor_label,
        "model": model or "Unknown",
        "serial_number": serial,
        "software_version": ver_short or "Unknown",
        "uptime": uptime,
    }


def parse_huawei_like(sections: dict[str, str], file_text: str, vendor: str = "huawei") -> dict:
    lldp_verbose = parse_lldp_blocks(sections.get("get_lldp_detail", ""))
    lldp_brief = parse_lldp_brief(sections.get("get_lldp_brief", ""))
    lldp = merge_lldp(lldp_verbose, lldp_brief)
    arp = parse_arp_huawei(sections.get("get_arp", ""))
    macs = parse_mac_huawei(sections.get("get_mac", ""))
    routes = parse_route_huawei(sections.get("get_route", ""))
    iface_brief = parse_interface_brief_huawei(sections.get("get_interface_brief", ""))
    iface_desc = parse_interface_desc_huawei(sections.get("get_interface_desc", ""))
    iface_detail = parse_interface_detail_huawei(sections.get("get_interface_detail", ""))
    iface_cfg = parse_config_interfaces_huawei(sections.get("get_config", ""))
    interfaces = merge_interfaces(iface_brief, iface_desc, iface_detail, iface_cfg)
    stp = parse_stp_huawei(sections.get("get_stp", ""))
    asset = parse_asset_huawei(sections, file_text, vendor)
    return {
        "asset": asset, "lldp": lldp, "arp": arp, "mac": macs, "route": routes,
        "interfaces": interfaces, "stp": stp, "issues": [],
    }


# ============ Cisco ============
def parse_cisco(sections: dict[str, str], file_text: str) -> dict:
    issues: list[str] = []
    # LLDP
    lldp: list[dict] = []
    detail = sections.get("get_lldp_detail", "")
    if detail:
        blocks = re.split(r"-{10,}", detail)
        for b in blocks:
            name_m = re.search(r"System Name\s*:\s*(\S+)", b)
            if not name_m:
                continue
            port_m = re.search(r"Port [Ii][Dd]\s*:\s*(\S+)", b)
            local_m = re.search(r"Local (?:Interface|Intf)\s*:\s*(\S+)", b)
            ip_m = re.search(r"(?:Management Address(?:es)?|IP(?:v4)?)\s*:\s*(\d{1,3}(?:\.\d{1,3}){3})", b)
            if not local_m or local_m.group(1).lower() == "unknown":
                continue
            desc = ""
            desc_m = re.search(r"System Description\s*:\s*(.+)", b)
            if desc_m:
                desc = desc_m.group(1).strip()
            vh, mh = _hints_from_description(desc)
            lldp.append({
                "local_interface": local_m.group(1),
                "remote_device_name": name_m.group(1),
                "remote_interface": port_m.group(1) if port_m else "",
                "remote_ip": ip_m.group(1) if ip_m and is_valid_ipv4(ip_m.group(1)) else "",
                "remote_chassis": "",
                "remote_vendor_hint": vh,
                "remote_model_hint": mh,
            })
    if not lldp:
        brief = sections.get("get_lldp_brief", "")
        for line in brief.split("\n"):
            if not line.strip() or "Device ID" in line or line.strip().startswith("-") or "Total entries" in line:
                continue
            parts = re.split(r"\s{2,}", line.strip())
            if len(parts) >= 5:
                lldp.append({
                    "local_interface": parts[1],
                    "remote_device_name": parts[0],
                    "remote_interface": parts[4],
                    "remote_ip": "", "remote_chassis": "",
                    "remote_vendor_hint": "", "remote_model_hint": "",
                })
    # ARP
    arp: list[dict] = []
    for line in sections.get("get_arp", "").split("\n"):
        m = re.match(r"^Internet\s+(\d{1,3}(?:\.\d{1,3}){3})\s+(\S+)\s+([0-9a-fA-F.]+)\s+(\S+)\s+(\S+)", line.strip())
        if m and normalize_mac(m.group(3)) and normalize_mac(m.group(3)) != "0" * 12:
            arp.append({
                "ip_address": m.group(1), "mac_address": m.group(3), "vlan": "",
                "interface": m.group(5), "type": m.group(4), "vpn_instance": "",
            })
    # MAC
    macs: list[dict] = []
    for line in sections.get("get_mac", "").split("\n"):
        m = re.match(r"^\s*(\d+)\s+([0-9a-fA-F.]+)\s+(\S+)\s+(\S+)", line)
        if m and normalize_mac(m.group(2)) and normalize_mac(m.group(2)) != "0" * 12:
            macs.append({
                "mac_address": m.group(2), "vlan": m.group(1), "interface": m.group(4),
                "type": m.group(3), "status": "",
            })
    # Route
    routes: list[dict] = []
    for line in sections.get("get_route", "").split("\n"):
        m = re.match(r"^\s*([A-Za-z][\w*]*)\s+(\d{1,3}(?:\.\d{1,3}){3})/(\d{1,2})\s+is directly connected,\s+(\S+)", line)
        if m:
            routes.append({
                "dest_network": m.group(2), "mask": m.group(3), "proto": m.group(1),
                "pre": 0, "cost": 0, "next_hop": "Direct", "interface": m.group(4),
            })
            continue
        m = re.match(r"^\s*([A-Za-z][\w*]*)\s+(\d{1,3}(?:\.\d{1,3}){3})/(\d{1,2})\s+\[(\d+)/(\d+)\]\s+via\s+(\d{1,3}(?:\.\d{1,3}){3})(?:,\s+[\d:]+)?(?:\s+(\S+))?", line)
        if m:
            routes.append({
                "dest_network": m.group(2), "mask": m.group(3), "proto": m.group(1),
                "pre": int(m.group(4)), "cost": int(m.group(5)), "next_hop": m.group(6),
                "interface": m.group(7) or "",
            })
    # interfaces
    brief_ifaces: dict[str, dict] = {}
    for line in sections.get("get_interface_brief", "").split("\n"):
        parts = line.split()
        if len(parts) >= 6 and look_like_interface(parts[0]):
            brief_ifaces[parts[0].lower()] = {
                "name": parts[0], "phy_status": parts[4], "proto_status": parts[5],
                "speed": "", "duplex": "", "description": "", "mode": "", "vlan": "",
            }
    desc_ifaces: dict[str, str] = {}
    for line in sections.get("get_interface_desc", "").split("\n"):
        parts = line.split(None, 3)
        if len(parts) >= 3 and look_like_interface(parts[0]):
            desc_ifaces[parts[0].lower()] = parts[3].strip() if len(parts) > 3 else ""
    interfaces = merge_interfaces(brief_ifaces, desc_ifaces, {}, {})
    # STP
    stp: list[dict] = []
    current_vlan = ""
    for line in sections.get("get_stp", "").split("\n"):
        vm = re.match(r"^(VLAN\d+|MST\d+)", line.strip())
        if vm:
            current_vlan = re.sub(r"\D", "", vm.group(1))
        parts = line.split()
        if len(parts) >= 6 and parts[2] in ("FWD", "BLK", "LRN", "LIS", "DSB"):
            stp.append({
                "interface": parts[1], "role": parts[0], "state": parts[2],
                "protection": "", "vlan": current_vlan,
            })
    # asset
    ver = sections.get("get_version", "")
    cfg = sections.get("get_config", "")
    hostname = ""
    m = re.search(r"^hostname\s+(\S+)", cfg, re.M)
    if m:
        hostname = m.group(1)
    if not hostname:
        m = re.search(r"^([A-Za-z0-9._\-]+)[>#]\s*(?:show|sh)\s+", file_text, re.M)
        if m:
            hostname = m.group(1)
    model = ""
    m = re.search(r"[Cc]isco\s+(\S+)\s+\(.+processor", ver)
    if m:
        model = m.group(1)
    version = ""
    m = re.search(r"Version\s+([^,]+),", ver)
    if m:
        version = m.group(1).strip()
    uptime = ""
    m = re.search(r"uptime is\s+(.+)", ver)
    if m:
        uptime = m.group(1).strip()
    serial = ""
    m = re.search(r"Processor board ID\s+(\S+)", ver, re.I)
    if m:
        serial = m.group(1)
    asset = {
        "hostname": hostname or "Unknown", "vendor": "Cisco", "model": model or "Unknown",
        "serial_number": serial, "software_version": version or "Unknown", "uptime": uptime,
    }
    return {"asset": asset, "lldp": lldp, "arp": arp, "mac": macs, "route": routes,
            "interfaces": interfaces, "stp": stp, "issues": issues}


# ============ 中兴 ============
def parse_zte(sections: dict[str, str], file_text: str) -> dict:
    lldp = merge_lldp(parse_lldp_blocks(sections.get("get_lldp_detail", "")),
                      parse_lldp_brief(sections.get("get_lldp_brief", "")))
    arp: list[dict] = []
    for line in sections.get("get_arp", "").split("\n"):
        m = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})", line)
        mm = re.search(r"([0-9a-fA-F]{4}[.\-][0-9a-fA-F]{4}[.\-][0-9a-fA-F]{4})", line)
        if m and mm and normalize_mac(mm.group(1)) != "0" * 12:
            parts = line.split()
            iface = parts[-1] if parts else ""
            vlan = re.sub(r"\D", "", iface) if "vlan" in iface.lower() else ""
            arp.append({"ip_address": m.group(1), "mac_address": mm.group(1), "vlan": vlan,
                        "interface": iface, "type": "dynamic", "vpn_instance": ""})
    macs: list[dict] = []
    for line in sections.get("get_mac", "").split("\n"):
        mm = re.search(r"([0-9a-fA-F]{4}[.\-][0-9a-fA-F]{4}[.\-][0-9a-fA-F]{4})", line)
        if not mm or normalize_mac(mm.group(1)) == "0" * 12:
            continue
        parts = line.split()
        vlan = next((p for p in parts if p.isdigit()), "")
        iface = next((p for p in parts if ("/" in p or p.lower().startswith("ge")) and not p.isdigit()), "")
        macs.append({"mac_address": mm.group(1), "vlan": vlan, "interface": iface,
                     "type": "dynamic", "status": ""})
    routes: list[dict] = []
    for line in sections.get("get_route", "").split("\n"):
        m = re.search(r"(\d{1,3}(?:\.\d{1,3}){3}/(\d{1,2}))", line)
        if not m:
            continue
        parts = line.split()
        if len(parts) < 4:
            continue
        dest, mask = m.group(1).split("/")
        proto = parts[1] if len(parts) > 1 else ""
        iface = parts[-1]
        next_hop = next((p for p in parts[2:-1] if is_valid_ipv4(p)), "")
        routes.append({"dest_network": dest, "mask": mask, "proto": proto, "pre": 0, "cost": 0,
                       "next_hop": next_hop, "interface": iface})
    ifaces: dict[str, dict] = {}
    for line in sections.get("get_interface_desc", "").split("\n"):
        parts = line.split(None, 3)
        if len(parts) >= 3 and look_like_interface(parts[0]):
            ifaces[parts[0].lower()] = {
                "name": parts[0], "phy_status": parts[1], "proto_status": parts[1],
                "speed": "", "duplex": "", "description": parts[3].strip() if len(parts) > 3 else "",
                "mode": "", "vlan": "",
            }
    interfaces = merge_interfaces(ifaces, {}, {}, {})
    ver = sections.get("get_version", "")
    hostname = ""
    m = re.search(r"hostname\s+(\S+)", ver) or re.search(r"^([A-Za-z0-9._-]+)[>#]", file_text, re.M)
    if m:
        hostname = m.group(1)
    model = ""
    m = re.search(r"ZXR10\s+(\S+)", ver)
    if m:
        model = m.group(1)
    version = ""
    m = re.search(r"Version\s+(\S+)", ver)
    if m:
        version = m.group(1)
    uptime = ""
    m = re.search(r"uptime is\s+(.+)", ver)
    if m:
        uptime = m.group(1).strip()
    asset = {"hostname": hostname or "Unknown", "vendor": "ZTE", "model": model or "Unknown",
             "serial_number": "", "software_version": version or "Unknown", "uptime": uptime}
    return {"asset": asset, "lldp": lldp, "arp": arp, "mac": macs, "route": routes,
            "interfaces": interfaces, "stp": [], "issues": []}


# ============ TP-Link ============
def parse_tplink(sections: dict[str, str], file_text: str) -> dict:
    ver = sections.get("get_version", "")
    asset = {
        "hostname": "", "vendor": "TP-Link", "model": "Unknown", "serial_number": "",
        "software_version": "Unknown", "uptime": "",
    }
    for field, pat in (
        ("hostname", r"Device Name\s*-\s*(.+)"),
        ("model", r"Device Module\s*-\s*(.+)"),
        ("software_version", r"Software Version\s*-\s*(.+)"),
        ("uptime", r"Running Time\s*-\s*(.+)"),
    ):
        m = re.search(pat, ver)
        if m:
            asset[field] = m.group(1).strip()
    if not asset["hostname"]:
        asset["hostname"] = "Unknown"
    interfaces: list[dict] = []
    for line in sections.get("get_interface_brief", "").split("\n"):
        m = re.match(r"^(\S+)\s+(LinkUp|LinkDown)\s+(\S+)\s+(\S+)\s+(\S+)", line.strip())
        if m:
            interfaces.append({
                "name": m.group(1), "phy_status": "up" if m.group(2) == "LinkUp" else "down",
                "proto_status": "up" if m.group(2) == "LinkUp" else "down",
                "speed": m.group(3), "duplex": m.group(4), "description": "", "mode": "", "vlan": "",
            })
    # 接口表中的端口名形如 Gi1/0/28，而 LLDP 本端接口只给出槽位/端口（1/0/28），统一映射为接口表名称
    slot_to_iface: dict[str, str] = {}
    for it in interfaces:
        mm = re.search(r"(\d+(?:/\d+)+)$", it["name"])
        if mm:
            slot_to_iface.setdefault(mm.group(1), it["name"])
    lldp: list[dict] = []
    text = sections.get("get_lldp_detail", "")
    cur_if = ""
    neighbors: list[tuple[str, dict]] = []
    cur: dict = {}
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        if line.endswith(":") and not any(k in line for k in ("Neighbor index", "Description", "System")):
            if cur:
                neighbors.append((cur_if, cur))
                cur = {}
            cur_if = line[:-1].strip()
            continue
        if "Neighbor index" in line:
            if cur:
                neighbors.append((cur_if, cur))
            cur = {}
            continue
        if ":" in line:
            k, _, v = line.partition(":")
            cur[k.strip().lower()] = v.strip()
    if cur:
        neighbors.append((cur_if, cur))
    for local_if, nb in neighbors:
        name = nb.get("system name") or nb.get("system description") or ""
        if not name:
            continue
        if re.fullmatch(r"\d+(?:/\d+)+", local_if):
            local_if = slot_to_iface.get(local_if) or f"GE{local_if}"
        lldp.append({
            "local_interface": local_if, "remote_device_name": name,
            "remote_interface": nb.get("port id") or nb.get("port description") or "",
            "remote_ip": nb.get("management address", "") if is_valid_ipv4(nb.get("management address", "")) else "",
            "remote_chassis": "", "remote_vendor_hint": "", "remote_model_hint": "",
        })
    macs: list[dict] = []
    for line in sections.get("get_mac", "").split("\n"):
        m = re.match(r"^([0-9a-fA-F:]{12,17})\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)", line.strip())
        if m and normalize_mac(m.group(1)) != "0" * 12:
            macs.append({"mac_address": m.group(1), "vlan": m.group(2), "interface": m.group(3),
                         "type": m.group(4), "status": m.group(5)})
    return {"asset": asset, "lldp": lldp, "arp": [], "mac": macs, "route": [],
            "interfaces": interfaces, "stp": [], "issues": []}


# ============ Linux ============
def parse_linux(sections: dict[str, str], file_text: str) -> dict:
    ver = sections.get("get_version", "")
    parts = ver.strip().split()
    asset = {
        "hostname": parts[1] if len(parts) > 1 else "Unknown",
        "vendor": "Linux", "model": "Generic", "serial_number": "",
        "software_version": parts[2] if len(parts) > 2 else "Unknown", "uptime": "",
    }
    arp: list[dict] = []
    for line in sections.get("get_arp", "").split("\n"):
        m = re.match(r"^(\d{1,3}(?:\.\d{1,3}){3})\s+dev\s+(\S+)\s+lladdr\s+([0-9a-fA-F:]+)\s+(\S+)", line.strip())
        if m:
            arp.append({"ip_address": m.group(1), "mac_address": m.group(3), "vlan": "",
                        "interface": m.group(2), "type": m.group(4), "vpn_instance": ""})
    routes: list[dict] = []
    for line in sections.get("get_route", "").split("\n"):
        t = line.split()
        if not t:
            continue
        dest = "0.0.0.0" if t[0] == "default" else t[0].split("/")[0]
        mask = "0" if t[0] == "default" else (t[0].split("/")[1] if "/" in t[0] else "32")
        next_hop = t[t.index("via") + 1] if "via" in t and t.index("via") + 1 < len(t) else "Direct"
        iface = t[t.index("dev") + 1] if "dev" in t and t.index("dev") + 1 < len(t) else ""
        proto = t[t.index("proto") + 1] if "proto" in t and t.index("proto") + 1 < len(t) else "kernel"
        routes.append({"dest_network": dest, "mask": mask, "proto": proto, "pre": 0, "cost": 0,
                       "next_hop": next_hop, "interface": iface})
    interfaces: list[dict] = []
    for line in sections.get("get_interface_brief", "").split("\n"):
        m = re.match(r"^\d+:\s+([^:@]+)(?:@[^:]+)?:.*state\s+(\S+)", line.strip())
        if m:
            interfaces.append({
                "name": m.group(1), "phy_status": m.group(2), "proto_status": m.group(2),
                "speed": "", "duplex": "", "description": "", "mode": "", "vlan": "",
            })
    return {"asset": asset, "lldp": [], "arp": arp, "mac": [], "route": routes,
            "interfaces": interfaces, "stp": [], "issues": []}


# ============ Raisecom（瑞斯康达 ROS） ============
def parse_lldp_raisecom(text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """解析 Raisecom `show lldp remote` 固定列宽表格。

    返回 (网络设备邻居, 终端类邻居)：只有同时带 SysName 和合法管理 IP 的条目才作为网络邻居进入拓扑；
    SysName 为空、PortId 为 MAC、管理地址为 N/A 的条目是接入终端（用于终端追踪，不画入拓扑）。
    """
    rows: list[dict[str, Any]] = []
    terminals: list[dict[str, Any]] = []
    starts: list[tuple[str, int]] = []
    in_table = False
    names = ["Port", "ChassisId", "PortId", "SysName", "MgtAddress", "ExpiredTime"]
    for raw in (text or "").split("\n"):
        line = raw.rstrip()
        if "ChassisId" in line and "PortId" in line and "Port" in line:
            pos: list[tuple[str, int]] = []
            for nm in names:
                m = re.search(rf"(?<!\S){nm}(?!\S)", line)
                if m:
                    pos.append((nm, m.start()))
            pos.sort(key=lambda x: x[1])
            starts = pos
            in_table = bool(starts)
            continue
        if not in_table:
            continue
        stripped = line.strip()
        if not stripped or set(stripped) <= set("-"):
            continue
        cells: dict[str, str] = {}
        for i, (nm, start) in enumerate(starts):
            end = starts[i + 1][1] if i + 1 < len(starts) else None
            cells[nm] = (line[start:end] if end is not None else line[start:]).strip()
        port = cells.get("Port", "")
        chassis = cells.get("ChassisId", "")
        portid = cells.get("PortId", "")
        sysname = cells.get("SysName", "")
        mgt = cells.get("MgtAddress", "")
        if not port or not (chassis or sysname or portid):
            continue
        if port.lower() == "port":
            continue
        name = sysname or chassis or portid
        chassis_norm = normalize_mac(chassis)
        rec = {
            "local_interface": port,
            "remote_device_name": name,
            "remote_interface": portid,
            "remote_ip": mgt if is_valid_ipv4(mgt) else "",
            "remote_chassis": (f"{chassis_norm[0:4]}-{chassis_norm[4:8]}-{chassis_norm[8:12]}"
                               if len(chassis_norm) == 12 else chassis),
            "remote_vendor_hint": "", "remote_model_hint": "",
        }
        if sysname and is_valid_ipv4(mgt):
            rows.append(rec)
        else:
            terminals.append(rec)
    return rows, terminals


def parse_arp_raisecom(text: str) -> list[dict[str, Any]]:
    """解析 Raisecom `show arp` 表格。"""
    out: list[dict[str, Any]] = []
    for raw in (text or "").split("\n"):
        line = raw.strip()
        m = re.match(
            r"^(\d{1,3}(?:\.\d{1,3}){3})\s+([0-9a-fA-F]{4}[-.][0-9a-fA-F]{4}[-.][0-9a-fA-F]{4})\s+(\S+)(?:\s+(.+))?$",
            line,
        )
        if not m:
            continue
        ip, mac, typ, rest = m.groups()
        nm = normalize_mac(mac)
        if not is_valid_ipv4(ip) or not nm or nm == "0" * 12:
            continue
        low = (typ or "").strip().lower()
        if low.startswith("d"):
            norm_type = "Dynamic"
        elif low.startswith("s"):
            norm_type = "Static"
        else:
            norm_type = (typ or "").strip().capitalize() or "Dynamic"
        out.append({
            "ip_address": ip, "mac_address": mac, "vlan": "",
            "interface": (rest or "").strip(), "type": norm_type, "vpn_instance": "",
        })
    return out


def parse_raisecom(sections: dict[str, str], file_text: str) -> dict:
    ver = sections.get("get_version", "")
    m_host = re.search(r"^([A-Za-z0-9][A-Za-z0-9_.\-]*)[#>]\s*(?:show|display)\b", file_text, re.M)
    hostname = m_host.group(1) if m_host else "Unknown"
    m_model = re.search(r"Product name:\s*(\S+)", ver)
    m_prodver = re.search(r"Product Version:\s*(.+)", ver)
    model = m_model.group(1).strip() if m_model else (
        m_prodver.group(1).strip().split()[0] if m_prodver and m_prodver.group(1).strip() else "Unknown")
    m_sw = re.search(r"Software Version:\s*(\S+)", ver)
    m_sn = re.search(r"Serial number:\s*(\S+)", ver)
    m_up = re.search(r"uptime is\s*([^\n]+)", ver, re.I)
    asset = {
        "hostname": hostname, "vendor": "Raisecom", "model": model,
        "serial_number": m_sn.group(1) if m_sn else "",
        "software_version": m_sw.group(1) if m_sw else "Unknown",
        "uptime": m_up.group(1).strip() if m_up else "",
    }
    lldp_text = sections.get("get_lldp_detail", "") or sections.get("get_lldp_brief", "")
    lldp, terminal_lldp = parse_lldp_raisecom(lldp_text)
    arp = parse_arp_raisecom(sections.get("get_arp", ""))
    return {"asset": asset, "lldp": lldp, "arp": arp, "mac": [], "route": [],
            "interfaces": [], "stp": [], "terminal_lldp": terminal_lldp, "issues": []}


def parse_snapshot_text(content: str, device_ip: str, network_name: str, vendor: str | None = None) -> dict:
    """解析一份快照文本，返回结构化结果。"""
    text = clean_output(content)
    vendor = (vendor or V.detect_vendor(text)).lower()
    sections = split_sections(text)
    issues: list[str] = []
    if not sections:
        issues.append("未能识别任何命令输出段")
    try:
        if vendor in ("huawei", "h3c", "hp"):
            result = parse_huawei_like(sections, text, "huawei" if vendor == "huawei" else "h3c")
        elif vendor == "cisco":
            result = parse_cisco(sections, text)
        elif vendor == "zte":
            result = parse_zte(sections, text)
        elif vendor == "tplink":
            result = parse_tplink(sections, text)
        elif vendor == "raisecom":
            result = parse_raisecom(sections, text)
        elif vendor == "linux":
            result = parse_linux(sections, text)
        else:
            result = parse_huawei_like(sections, text, "huawei")
    except Exception as exc:  # 防御：解析单文件失败不影响其它设备
        result = {
            "asset": {"hostname": "Unknown", "vendor": vendor, "model": "Unknown",
                      "serial_number": "", "software_version": "Unknown", "uptime": ""},
            "lldp": [], "arp": [], "mac": [], "route": [], "interfaces": [], "stp": [],
        }
        issues.append(f"解析异常: {exc}")
    result.update({
        "device_ip": device_ip, "network_name": network_name, "vendor": vendor,
        "issues": result.get("issues", []) + issues,
        "config_text": sections.get("get_config", ""),
    })
    return result
