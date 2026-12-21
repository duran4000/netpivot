"""网络自动发现：按网段扫描存活主机并比对台账，提示未纳管设备。"""
from __future__ import annotations

import datetime
import ipaddress
import json
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .. import db
from .terminals import oui_vendor

DEFAULT_PORTS = (22, 23, 80, 443, 161)


def parse_ports(raw: Any) -> list[int]:
    if raw is None or raw == "":
        return list(DEFAULT_PORTS)
    if isinstance(raw, str):
        seq = [x.strip() for x in re.split(r"[,\s;]+", raw) if x.strip()]
    elif isinstance(raw, (list, tuple)):
        seq = list(raw)
    else:
        seq = []
    out: list[int] = []
    for x in seq:
        try:
            p = int(x)
        except (TypeError, ValueError):
            continue
        if 1 <= p <= 65535 and p not in out:
            out.append(p)
    return out[:32] or list(DEFAULT_PORTS)


def expand_hosts(cidr: str, max_hosts: int = 512) -> list[str]:
    net = ipaddress.ip_network((cidr or "").strip(), strict=False)
    if net.version != 4:
        raise ValueError("当前仅支持 IPv4 网段")
    hosts = list(net.hosts()) if net.prefixlen < 31 else [net.network_address]
    if len(hosts) > max_hosts:
        raise ValueError(f"网段过大（{len(hosts)} 个地址，上限 {max_hosts}），请缩小 CIDR 范围")
    return [str(h) for h in hosts]


def _probe_host(ip: str, ports: list[int], timeout: float) -> list[int]:
    open_ports: list[int] = []
    for port in ports:
        try:
            with socket.create_connection((ip, port), timeout=timeout):
                open_ports.append(port)
        except OSError:
            continue
    return open_ports


def scan_cidr(cidr: str, ports: list[int] | None = None, timeout: float = 0.6,
              max_hosts: int = 512, workers: int = 64) -> list[dict[str, Any]]:
    """并发 TCP 连接探测网段内存活主机及开放端口。"""
    hosts = expand_hosts(cidr, max_hosts=max_hosts)
    use_ports = parse_ports(ports)
    timeout = max(0.1, min(float(timeout or 0.6), 5.0))
    alive: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, min(workers, 128))) as pool:
        futs = {pool.submit(_probe_host, ip, use_ports, timeout): ip for ip in hosts}
        for fut, ip in futs.items():
            try:
                opened = fut.result()
            except Exception:  # noqa: BLE001
                opened = []
            if opened:
                alive.append({"ip": ip, "ports": opened})
    alive.sort(key=lambda x: tuple(int(p) for p in x["ip"].split(".")))
    return alive


def _enrich_mac(network: str, ip: str) -> tuple[str, str]:
    w = " AND network_name = ?" if network else ""
    params: list[Any] = [ip] + ([network] if network else [])
    row = db.query_one(f"SELECT mac_address, interface, device_ip FROM arp_table WHERE ip_address = ?{w} LIMIT 1", params)
    if not row:
        return "", ""
    mac = row.get("mac_address") or ""
    return mac, oui_vendor(mac)


def discover(network: str = "", cidr: str = "", subnet_id: int | None = None,
             ports: Any = None, timeout: float = 0.6, max_hosts: int = 512) -> dict[str, Any]:
    target_cidr = (cidr or "").strip()
    if not target_cidr and subnet_id:
        row = db.query_one("SELECT cidr FROM ip_subnets WHERE id = ?", (int(subnet_id),))
        if row:
            target_cidr = row["cidr"]
    if not target_cidr and network:
        rows = db.query("SELECT cidr FROM ip_subnets WHERE network_name = ? AND enabled = 1 ORDER BY id", (network,))
        if len(rows) == 1:
            target_cidr = rows[0]["cidr"]
    if not target_cidr:
        raise ValueError("请填写要扫描的 CIDR 网段，或在目标网络下配置唯一的 IPAM 子网")
    alive = scan_cidr(target_cidr, ports=ports, timeout=timeout, max_hosts=max_hosts)
    known_rows = db.query("SELECT ip, COALESCE(parent_ip, '') AS parent_ip FROM devices")
    known = {r["ip"] for r in known_rows}
    attached_map = {r["ip"]: r["parent_ip"] for r in known_rows if (r.get("parent_ip") or "").strip()}
    items: list[dict[str, Any]] = []
    unknown = 0
    for a in alive:
        ip = a["ip"]
        mac, vendor = _enrich_mac(network, ip)
        managed = ip in known
        if not managed:
            unknown += 1
        item = {
            "ip": ip, "ports": a["ports"], "managed": managed,
            "mac": mac, "vendor": vendor,
            "guess": "网络设备" if (22 in a["ports"] or 23 in a["ports"] or 161 in a["ports"]) else "",
        }
        if ip in attached_map:
            item["attached_to"] = attached_map[ip]
        items.append(item)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        db.execute(
            """INSERT INTO discovery_scans(network_name, cidr, found, unknown_count, result_json)
               VALUES (?,?,?,?,?)""",
            (network or "", target_cidr, len(items), unknown, json.dumps(items, ensure_ascii=False)),
        )
    except Exception:  # noqa: BLE001
        pass
    return {"network": network or "", "cidr": target_cidr, "scanned_at": now,
            "found": len(items), "unknown": unknown, "items": items}


def list_scans(limit: int = 20) -> list[dict[str, Any]]:
    rows = db.query(
        """SELECT id, network_name, cidr, created_at, found, unknown_count
           FROM discovery_scans ORDER BY id DESC LIMIT ?""", (max(1, min(int(limit or 20), 100)),))
    return rows


def last_scan() -> dict[str, Any] | None:
    row = db.query_one("SELECT * FROM discovery_scans ORDER BY id DESC LIMIT 1")
    if not row:
        return None
    out = dict(row)
    try:
        out["items"] = json.loads(out.pop("result_json", "") or "[]")
    except Exception:  # noqa: BLE001
        out["items"] = []
    return out
