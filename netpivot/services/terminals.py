"""终端画像：IP-MAC-交换机端口台账、OUI 厂商识别与异常检测。"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from .. import db
from ..core.normalizer import format_mac, normalize_interface, normalize_mac

# 常见厂商 OUI 前缀（6 位十六进制小写）；本地管理位 MAC 会单独标记
OUI_VENDORS: dict[str, str] = {
    "00000c": "Cisco",
    "000c29": "VMware",
    "005056": "VMware",
    "001c42": "Parallels",
    "00155d": "Microsoft",
    "525400": "QEMU",
    "00163e": "Xen",
    "080027": "VirtualBox",
    "001b21": "Intel",
    "001e67": "Intel",
    "a82bcd": "Huawei",
    "646e97": "TP-Link",
}


def oui_vendor(mac: str) -> str:
    norm = normalize_mac(mac)
    if len(norm) != 12:
        return ""
    return OUI_VENDORS.get(norm[:6], "")


def is_local_mac(mac: str) -> bool:
    norm = normalize_mac(mac)
    if len(norm) != 12:
        return False
    return bool(int(norm[1], 16) & 0x02)


def guess_kind(mac: str, hostname: str = "") -> str:
    host = (hostname or "").lower()
    if re.search(r"(cam|ipc|nvr|dvr|hik)", host):
        return "摄像头/录像机"
    if re.search(r"(print|prn|pnt)", host):
        return "打印机"
    if re.search(r"(^|[^a-z])(ap|wifi|wlan)([^a-z]|$)", host):
        return "无线 AP"
    if re.search(r"(srv|server|nas)", host):
        return "服务器"
    vendor = oui_vendor(mac)
    if vendor in ("Cisco", "Huawei", "TP-Link"):
        return "网络设备"
    if vendor:
        return f"{vendor} 设备"
    return "终端"


def _uplinks(network: str = "") -> set[tuple[str, str]]:
    w = " WHERE network_name = ?" if network else ""
    params: tuple[Any, ...] = (network,) if network else ()
    rows = db.query("SELECT network_name, device_ip, local_interface FROM lldp_neighbors" + w, params)
    out: set[tuple[str, str]] = set()
    for r in rows:
        out.add((r["network_name"] or "", normalize_interface(r.get("local_interface") or "")))
    return out


def terminal_ledger(network: str = "", q: str = "", only_anomaly: bool = False,
                    page: int = 1, page_size: int = 100) -> dict[str, Any]:
    """构建终端台账（以 MAC 为主键，聚合 IP、接入位置、IPAM 归属与异常标记）。"""
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 100), 200))
    net = (network or "").strip()
    w = " WHERE network_name = ?" if net else ""
    params: tuple[Any, ...] = (net,) if net else ()

    mac_rows = db.query("SELECT network_name, device_ip, mac_address, vlan, interface, type, status FROM mac_table" + w, params)
    arp_rows = db.query("SELECT network_name, ip_address, mac_address, interface, device_ip FROM arp_table" + w, params)
    ipam_rows = db.query("SELECT network_name, ip_address, status, mac_address, hostname, owner, org, purpose FROM ip_addresses" + w, params)
    asset_rows = db.query("SELECT network_name, device_ip, hostname FROM device_assets" + w, params)
    assets = {(r["network_name"] or "", r["device_ip"]): r.get("hostname") or r["device_ip"] for r in asset_rows}
    uplinks = _uplinks(net)

    arp_by_mac: dict[str, list[str]] = defaultdict(list)
    macs_by_ip: dict[str, set[str]] = defaultdict(set)
    for r in arp_rows:
        m = normalize_mac(r.get("mac_address") or "")
        ip = (r.get("ip_address") or "").strip()
        if not m or not ip:
            continue
        if ip not in arp_by_mac[m]:
            arp_by_mac[m].append(ip)
        macs_by_ip[ip].add(m)
    ipam_map = {(r["network_name"] or "", r["ip_address"] or ""): r for r in ipam_rows}

    # MAC -> 交换机端口候选
    locs_by_mac: dict[str, list[dict[str, Any]]] = defaultdict(list)
    nets_by_mac: dict[str, str] = {}
    for r in mac_rows:
        m = normalize_mac(r.get("mac_address") or "")
        if not m:
            continue
        nl = r["network_name"] or ""
        nets_by_mac.setdefault(m, nl)
        locs_by_mac[m].append({
            "network": nl, "switch_ip": r["device_ip"] or "", "interface": r.get("interface") or "",
            "vlan": r.get("vlan") or "", "entry_type": r.get("type") or "",
        })

    all_macs = sorted(set(locs_by_mac) | set(arp_by_mac))
    rows: list[dict[str, Any]] = []
    for m in all_macs:
        nl = nets_by_mac.get(m, "")
        if net and nl and nl != net:
            continue
        if net and not nl:
            # ARP 中有但 MAC 表没有的终端，归属无法确定，仍纳入当前网络
            nl = net
        locs = locs_by_mac.get(m, [])
        access = [x for x in locs if (x["network"], normalize_interface(x["interface"])) not in uplinks]
        chosen = None
        if access:
            chosen = sorted(access, key=lambda x: (x["network"], x["switch_ip"], x["interface"]))[0]
        elif locs:
            chosen = sorted(locs, key=lambda x: (x["network"], x["switch_ip"], x["interface"]))[0]
        ips = arp_by_mac.get(m, [])
        ip_list = sorted(ips, key=lambda ip: (0 if (nl, ip) in ipam_map else 1, ip))
        ip = ip_list[0] if ip_list else ""
        ipam = ipam_map.get((nl, ip)) or {}
        hostname = (ipam.get("hostname") or "").strip()
        if not hostname and len(ips) == 1 and (nl, ip) in ipam_map:
            hostname = (ipam.get("hostname") or "")
        anomalies: list[dict[str, str]] = []
        if ip and len(macs_by_ip.get(ip, set())) > 1:
            anomalies.append({"key": "ip_conflict", "label": "IP 冲突（同一 IP 对应多个 MAC）", "severity": "critical"})
        if ip and not ipam:
            anomalies.append({"key": "unregistered_ip", "label": "未登记 IP（IPAM 无记录）", "severity": "warning"})
        elif ipam:
            bound = normalize_mac(ipam.get("mac_address") or "")
            if bound and bound != m:
                anomalies.append({"key": "ipam_mac_mismatch", "label": "IP-MAC 与 IPAM 绑定不一致", "severity": "warning"})
            if (ipam.get("status") or "") in ("free",):
                anomalies.append({"key": "free_ip_in_use", "label": "IPAM 标记空闲但实际在用", "severity": "warning"})
        if not chosen:
            anomalies.append({"key": "no_location", "label": "未定位到接入端口", "severity": "info"})
        else:
            access_switches = {x["switch_ip"] for x in access}
            if len(access_switches) > 1:
                anomalies.append({"key": "multi_location", "label": "同一 MAC 出现在多台接入交换机", "severity": "warning"})
        if is_local_mac(m):
            anomalies.append({"key": "random_mac", "label": "本地管理/随机 MAC", "severity": "info"})

        item = {
            "network_name": nl,
            "mac": m, "mac_display": format_mac(m),
            "ip": ip, "ips": ip_list,
            "hostname": hostname,
            "vendor": oui_vendor(m),
            "kind": guess_kind(m, hostname),
            "ipam_status": ipam.get("status") or ("observed" if ip else ""),
            "owner": ipam.get("owner") or "",
            "org": ipam.get("org") or "",
            "switch_ip": chosen["switch_ip"] if chosen else "",
            "switch_name": assets.get((chosen["network"], chosen["switch_ip"]), "") if chosen else "",
            "interface": chosen["interface"] if chosen else "",
            "vlan": chosen["vlan"] if chosen else "",
            "anomalies": anomalies,
        }
        if q:
            kw = q.lower()
            hay = " ".join([m, format_mac(m), ip, " ".join(ip_list), hostname, item["vendor"],
                            item["switch_ip"], item["interface"], item["owner"]]).lower()
            if kw not in hay:
                continue
        if only_anomaly and not anomalies:
            continue
        rows.append(item)

    rows.sort(key=lambda x: (0 if any(a["severity"] in ("critical", "warning") for a in x["anomalies"]) else 1,
                             x["network_name"], x["switch_ip"], x["interface"], x["mac"]))
    total = len(rows)
    start = (page - 1) * page_size
    counts: dict[str, int] = defaultdict(int)
    for r in rows:
        for a in r["anomalies"]:
            counts[a["key"]] += 1
    return {
        "network": net, "total": total, "page": page, "page_size": page_size,
        "items": rows[start:start + page_size],
        "summary": {
            "total": total,
            "with_anomaly": sum(1 for r in rows if r["anomalies"]),
            "anomaly_counts": dict(counts),
            "vendors": dict(sorted(
                {v: sum(1 for r in rows if r["vendor"] == v) for v in {r["vendor"] for r in rows if r["vendor"]}}.items(),
                key=lambda kv: -kv[1])),
        },
    }
