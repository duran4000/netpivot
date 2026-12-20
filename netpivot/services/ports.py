"""交换机端口面板：接口状态、流量/错包、LLDP 邻居与接入终端聚合。"""
from __future__ import annotations

import re
from typing import Any

from .. import db
from ..core.normalizer import (align_interface_name, build_interface_index, format_mac,
                                normalize_interface, normalize_mac)

_UP_STATES = {"up", "connected"}
_DOWN_STATES = {"down", "disabled", "administratively down", "notconnect", "err-disabled", "sfpabsent", "offline"}
_BLOCK_STATES = {"discarding", "blocking", "blk"}

# 逻辑接口（非物理端口）：VLAN 接口、NULL0、LoopBack、Tunnel、Dialer、聚合口等
_LOGICAL_IFACE_RE = re.compile(
    r"^(?:"
    r"vlan(?:if|-?interface)?\d+.*|"
    r"null\d*.*|"
    r"inloop\S*|loopback\S*|lo\d+(?:/\d+)*\S*|"
    r"tunnel\S*|"
    r"dialer\S*|"
    r"cellular\S*|"
    r"virtual\S*|vt\d+\S*|"
    r"nve\S*|vbdif\S*|vxlan\S*|"
    r"eth-trunk\S*|bridge-aggregation\S*|bagg\S*|port-channel\S*|po\d+\S*|"
    r"stack-port\S*|"
    r"register\S*|reg\d+\S*|"
    r"aux\S*|console\S*"
    r")"
)


def is_logical_interface(name: str) -> bool:
    """判断接口是否为逻辑接口（非物理端口）。"""
    raw = (name or "").strip()
    if not raw:
        return False
    # 子接口（如 GE0/0.1701）属于逻辑接口
    if "." in raw:
        return True
    return bool(_LOGICAL_IFACE_RE.match(normalize_interface(raw)))


def _natural_key(name: str) -> tuple:
    parts = [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", name or "")]
    return tuple(parts)


def _port_status(phy: str, proto: str) -> str:
    p = (phy or "").strip().lower()
    pr = (proto or "").strip().lower()
    if p in _UP_STATES:
        return "up"
    if p in _DOWN_STATES or pr in ("down", "down(down)"):
        return "down"
    if not p and not pr:
        return "unknown"
    if "up" in p or p in ("*down",):
        return "up" if p == "up" else "down"
    return "unknown"


def _collect_network(network: str) -> dict[str, Any]:
    asset_sql = "SELECT * FROM device_assets"
    params: list[Any] = []
    if network:
        asset_sql += " WHERE network_name = ?"
        params.append(network)
    assets = db.query(asset_sql + " ORDER BY device_ip", params)

    w = " WHERE network_name = ?" if network else ""
    wp = (network,) if network else ()
    ifaces = db.query("SELECT * FROM interface_table" + w, wp)
    lldp = db.query("SELECT * FROM lldp_neighbors" + w, wp)
    macs = db.query("SELECT * FROM mac_table" + w, wp)
    arp = db.query("SELECT * FROM arp_table" + w, wp)
    stp = db.query("SELECT * FROM stp_table" + w, wp)
    ipam_rows = db.query("SELECT * FROM ip_addresses" + w, wp)

    ipam_map = {(r["network_name"], r["ip_address"]): r for r in ipam_rows}
    # 设备自身接口清单索引：把 LLDP / MAC / STP 中上报的端口写法对齐到真实接口名
    iface_names: dict[tuple[str, str], list[str]] = {}
    for r in ifaces:
        iface_names.setdefault((r.get("network_name", ""), r["device_ip"]), []).append(r.get("name") or "")
    iface_index = {k: build_interface_index(v) for k, v in iface_names.items()}
    arp_by_mac: dict[tuple[str, str], list[str]] = {}
    for r in arp:
        mac = normalize_mac(r.get("mac_address") or "")
        ip = (r.get("ip_address") or "").strip()
        if mac and ip:
            arp_by_mac.setdefault((r.get("network_name", ""), mac), [])
            if ip not in arp_by_mac[(r.get("network_name", ""), mac)]:
                arp_by_mac[(r.get("network_name", ""), mac)].append(ip)

    lldp_map: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in lldp:
        net = r.get("network_name", "")
        local = align_interface_name(r.get("local_interface") or "", iface_index.get((net, r["device_ip"])))
        key = (net, r["device_ip"], normalize_interface(local))
        lldp_map[key] = {
            "device": r.get("remote_device_name") or r.get("remote_ip") or "-",
            "ip": r.get("remote_ip") or "",
            "interface": r.get("remote_interface") or "",
            "chassis": r.get("remote_chassis") or "",
        }

    stp_map: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in stp:
        net = r.get("network_name", "")
        iface = align_interface_name(r.get("interface") or "", iface_index.get((net, r["device_ip"])))
        key = (net, r["device_ip"], normalize_interface(iface))
        state = (r.get("state") or "").strip()
        prev = stp_map.get(key)
        if prev is None or (state.lower() in _BLOCK_STATES and prev.get("state", "").lower() not in _BLOCK_STATES):
            stp_map[key] = {"state": state, "role": r.get("role") or "", "vlan": r.get("vlan") or ""}

    macs_by_port: dict[tuple[str, str, str], set[str]] = {}
    for r in macs:
        mac = normalize_mac(r.get("mac_address") or "")
        if not mac:
            continue
        net = r.get("network_name", "")
        iface = align_interface_name(r.get("interface") or "", iface_index.get((net, r["device_ip"])))
        key = (net, r["device_ip"], normalize_interface(iface))
        macs_by_port.setdefault(key, set()).add(mac)

    iface_by_device: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in ifaces:
        iface_by_device.setdefault((r.get("network_name", ""), r["device_ip"]), []).append(r)

    result: dict[str, Any] = {}
    for a in assets:
        net = a.get("network_name", "")
        ip = a["device_ip"]
        key = (net, ip)
        # 同一接口的长名/缩写重复记录先按归一化名称合并（长名优先展示）
        merged_ifaces: dict[str, dict[str, Any]] = {}
        for r in sorted(iface_by_device.get(key, []), key=lambda x: _natural_key(x.get("name") or "")):
            name = (r.get("name") or "").strip()
            if not name:
                continue
            canon = normalize_interface(name)
            prev = merged_ifaces.get(canon)
            if prev is None:
                row = dict(r)
                row["name"] = name
                merged_ifaces[canon] = row
                continue
            if len(name) > len(prev.get("name") or ""):
                prev["name"] = name
            for field in ("phy_status", "proto_status", "speed", "duplex", "description", "mode", "vlan"):
                if not prev.get(field) and r.get(field):
                    prev[field] = r[field]
            for field in ("in_util", "out_util"):
                if not float(prev.get(field) or 0) and r.get(field):
                    prev[field] = r[field]
            for field in ("in_errors", "out_errors"):
                if not int(prev.get(field) or 0) and r.get(field):
                    prev[field] = r[field]

        ports: list[dict[str, Any]] = []
        logical_ports: list[dict[str, Any]] = []
        for canon, r in sorted(merged_ifaces.items(), key=lambda kv: _natural_key(kv[1].get("name") or "")):
            name = r.get("name") or ""
            logical = is_logical_interface(name)
            st = _port_status(r.get("phy_status") or "", r.get("proto_status") or "")
            stp_info = stp_map.get((net, ip, canon)) or {}
            neighbor = lldp_map.get((net, ip, canon))
            port_macs = sorted(macs_by_port.get((net, ip, canon), set()))
            terminals: list[dict[str, Any]] = []
            for mac in port_macs:
                ips = arp_by_mac.get((net, mac), [])
                ip_val = ips[0] if ips else ""
                ledger = ipam_map.get((net, ip_val)) if ip_val else None
                terminals.append({
                    "mac": mac, "mac_display": format_mac(mac), "ip": ip_val,
                    "hostname": (ledger or {}).get("hostname") or (ledger or {}).get("observed_hostname") or "",
                    "owner": (ledger or {}).get("owner") or "",
                    "ipam_status": (ledger or {}).get("status") or ("observed" if ip_val else ""),
                })
            in_util = float(r.get("in_util") or 0)
            out_util = float(r.get("out_util") or 0)
            in_err = int(r.get("in_errors") or 0)
            out_err = int(r.get("out_errors") or 0)
            port = {
                "name": name, "canon": canon, "id": f"{ip}|{name}",
                "kind": "logical" if logical else "physical", "logical": logical,
                "phy_status": r.get("phy_status") or "", "proto_status": r.get("proto_status") or "",
                "status": st, "speed": r.get("speed") or "", "duplex": r.get("duplex") or "",
                "description": r.get("description") or "", "mode": r.get("mode") or "", "vlan": r.get("vlan") or "",
                "in_util": in_util, "out_util": out_util, "in_errors": in_err, "out_errors": out_err,
                "stp_state": stp_info.get("state", ""), "stp_role": stp_info.get("role", ""),
                "stp_blocking": str(stp_info.get("state", "")).lower() in _BLOCK_STATES,
                "neighbor": neighbor,
                "terminals": terminals, "terminal_count": len(terminals),
            }
            if logical:
                logical_ports.append(port)
            else:
                ports.append(port)
        counts = {
            "total": len(ports),
            "up": sum(1 for p in ports if p["status"] == "up"),
            "down": sum(1 for p in ports if p["status"] == "down"),
            "unknown": sum(1 for p in ports if p["status"] == "unknown"),
            "with_terminals": sum(1 for p in ports if p["terminal_count"] > 0),
            "terminals": len({t["mac"] for p in ports for t in p["terminals"]}),
            "high_util": sum(1 for p in ports if max(p["in_util"], p["out_util"]) >= 80),
            "errors": sum(1 for p in ports if p["in_errors"] > 0 or p["out_errors"] > 0),
            "logical_total": len(logical_ports),
            "logical_up": sum(1 for p in logical_ports if p["status"] == "up"),
        }
        result[f"{net}|{ip}"] = {
            "network": net, "device_ip": ip, "hostname": a.get("hostname") or ip,
            "vendor": a.get("vendor") or "", "model": a.get("model") or "",
            "software_version": a.get("software_version") or "", "updated_at": a.get("updated_at") or "",
            "counts": counts, "ports": ports, "logical_ports": logical_ports,
        }
    return result


def wall(network: str = "") -> dict[str, Any]:
    """端口墙：按设备返回端口概览与端口列表（含终端）。"""
    devices = list(_collect_network(network).values())
    devices.sort(key=lambda d: (d["network"], d["device_ip"]))
    return {
        "network": network,
        "devices": devices,
        "totals": {
            "devices": len(devices),
            "ports": sum(d["counts"]["total"] for d in devices),
            "up": sum(d["counts"]["up"] for d in devices),
            "down": sum(d["counts"]["down"] for d in devices),
            "terminals": sum(d["counts"]["terminals"] for d in devices),
            "high_util": sum(d["counts"]["high_util"] for d in devices),
            "errors": sum(d["counts"]["errors"] for d in devices),
            "logical_ports": sum(d["counts"]["logical_total"] for d in devices),
        },
    }


def panel(network: str, device_ip: str) -> dict[str, Any] | None:
    data = _collect_network(network) if network else {}
    if not network:
        # 未指定网络时按 IP 匹配
        row = db.query_one("SELECT DISTINCT network_name FROM device_assets WHERE device_ip = ? LIMIT 1", (device_ip,))
        if row:
            data = _collect_network(row["network_name"])
            network = row["network_name"]
    return data.get(f"{network}|{device_ip}")


def problem_ports(network: str = "", limit: int = 12) -> list[dict[str, Any]]:
    """高负载 / 错包 / 端口异常清单，用于巡检报告与首页。"""
    data = _collect_network(network)
    items: list[dict[str, Any]] = []
    for d in data.values():
        for p in d["ports"]:
            reasons: list[str] = []
            if max(p["in_util"], p["out_util"]) >= 80:
                reasons.append(f"利用率 {max(p['in_util'], p['out_util']):.0f}%")
            if p["in_errors"] or p["out_errors"]:
                reasons.append(f"错包 {p['in_errors']}/{p['out_errors']}")
            if p["stp_blocking"]:
                reasons.append(f"STP {p['stp_state']}")
            if not reasons:
                continue
            severity = "critical" if max(p["in_util"], p["out_util"]) >= 90 or p["stp_blocking"] else "warning"
            items.append({
                "network": d["network"], "device_ip": d["device_ip"], "hostname": d["hostname"],
                "port": p["name"], "description": p["description"], "severity": severity,
                "reasons": reasons, "in_util": p["in_util"], "out_util": p["out_util"],
                "in_errors": p["in_errors"], "out_errors": p["out_errors"],
                "neighbor": p["neighbor"], "terminal_count": p["terminal_count"],
            })
    items.sort(key=lambda x: (0 if x["severity"] == "critical" else 1, -max(x["in_util"], x["out_util"])))
    return items[:limit]
