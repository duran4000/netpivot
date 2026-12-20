"""人工补充链路（跨传输电路 / LLDP 不可见的逻辑直连）管理。"""
from __future__ import annotations

from typing import Any

from .. import db
from ..core.normalizer import normalize_device_name, normalize_interface
from .ports import is_logical_interface

_UP = {"up", "connected"}
_DOWN = {"down", "disabled", "administratively down", "notconnect", "err-disabled", "sfpabsent", "offline"}


def _port_status(phy: str, proto: str) -> str:
    p = (phy or "").strip().lower()
    pr = (proto or "").strip().lower()
    if p in _UP:
        return "up"
    if p in _DOWN or pr in ("down", "down(down)"):
        return "down"
    if not p and not pr:
        return "unknown"
    if "up" in p:
        return "up"
    return "unknown"


def list_links(network: str) -> list[dict[str, Any]]:
    rows = db.query("SELECT * FROM manual_links WHERE network_name = ? ORDER BY id DESC", (network,))
    # 补充两端设备名称，便于前端直接展示
    assets = {r["device_ip"]: r for r in db.query(
        "SELECT device_ip, hostname FROM device_assets WHERE network_name = ?", (network,))}
    for r in rows:
        r["a_device_name"] = (assets.get(r["a_device_ip"]) or {}).get("hostname") or r["a_device_ip"]
        r["b_device_name"] = (assets.get(r["b_device_ip"]) or {}).get("hostname") or r["b_device_ip"]
    return rows


def _endpoint_key(ip: str, port: str) -> tuple[str, str]:
    return (str(ip or "").strip(), normalize_interface(port or ""))


def create_link(network: str, payload: dict[str, Any], user: dict[str, Any] | None = None) -> dict[str, Any]:
    network = (network or "").strip()
    if not db.query_one("SELECT name FROM networks WHERE name = ?", (network,)):
        raise ValueError("网络不存在")
    a_ip = str(payload.get("a_device_ip") or "").strip()
    a_port = str(payload.get("a_port") or "").strip()
    b_ip = str(payload.get("b_device_ip") or "").strip()
    b_port = str(payload.get("b_port") or "").strip()
    if not a_ip or not a_port or not b_ip or not b_port:
        raise ValueError("请完整选择 A、B 两端设备与端口")
    assets = {r["device_ip"] for r in db.query(
        "SELECT device_ip FROM device_assets WHERE network_name = ?", (network,))}
    if a_ip not in assets or b_ip not in assets:
        raise ValueError("所选设备不在该网络的已解析资产中")
    if a_ip == b_ip and normalize_interface(a_port) == normalize_interface(b_port):
        raise ValueError("A、B 两端不能是同一设备的同一端口")
    if a_ip == b_ip:
        raise ValueError("A、B 两端不能是同一台设备")
    ka = _endpoint_key(a_ip, a_port)
    kb = _endpoint_key(b_ip, b_port)
    pair = tuple(sorted((ka, kb)))
    for row in db.query("SELECT * FROM manual_links WHERE network_name = ? AND enabled = 1", (network,)):
        ra = _endpoint_key(row["a_device_ip"], row["a_port"])
        rb = _endpoint_key(row["b_device_ip"], row["b_port"])
        if tuple(sorted((ra, rb))) == pair:
            raise ValueError("该端口之间已登记过补充链路，请勿重复添加")
        if ka in (ra, rb) or kb in (ra, rb):
            raise ValueError("所选端口已被其他补充链路占用，一个端口只能登记一条补充链路")
    link_type = str(payload.get("link_type") or "transit").strip().lower()
    if link_type not in ("transit", "manual"):
        raise ValueError("无效的链路类型")
    label = str(payload.get("label") or "").strip() or ("手工链路" if link_type == "manual" else "经传输链路")
    circuit_no = str(payload.get("circuit_no") or "").strip()
    transport_desc = str(payload.get("transport_desc") or "").strip()
    bandwidth = str(payload.get("bandwidth") or "").strip()
    remark = str(payload.get("remark") or "").strip()
    operator = (user or {}).get("username", "") or ""
    lid = db.execute(
        """INSERT INTO manual_links(network_name, a_device_ip, a_port, b_device_ip, b_port,
           circuit_no, transport_desc, label, link_type, bandwidth, remark, enabled, created_by)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,1,?)""",
        (network, a_ip, a_port, b_ip, b_port, circuit_no[:120], transport_desc[:200],
         label[:120], link_type, bandwidth[:60], remark[:500], operator),
    )
    row = db.query_one("SELECT * FROM manual_links WHERE id = ?", (lid,)) or {}
    for r in list_links(network):
        if r["id"] == lid:
            return r
    return row


def delete_link(network: str, link_id: int) -> dict[str, Any]:
    row = db.query_one("SELECT * FROM manual_links WHERE id = ? AND network_name = ?", (link_id, network))
    if not row:
        raise ValueError("补充链路不存在")
    db.execute("DELETE FROM manual_links WHERE id = ?", (link_id,))
    return row


def candidates(network: str) -> dict[str, Any]:
    """返回候选端点：纳管设备及其物理端口，并标注该端口 LLDP 对端信息（尤其未纳管传输设备）。"""
    assets = db.query(
        "SELECT device_ip, hostname, vendor, model FROM device_assets WHERE network_name = ? ORDER BY hostname, device_ip",
        (network,))
    iface_rows = db.query(
        "SELECT device_ip, name, phy_status, proto_status, speed, description FROM interface_table "
        "WHERE network_name = ?", (network,))
    lldp_rows = db.query(
        "SELECT device_ip, local_interface, remote_device_name, remote_interface, remote_ip "
        "FROM lldp_neighbors WHERE network_name = ?", (network,))

    host_to_ip = {normalize_device_name(a.get("hostname") or ""): a["device_ip"] for a in assets if a.get("hostname")}
    ip_set = {a["device_ip"] for a in assets}

    lldp_map: dict[tuple[str, str], dict[str, Any]] = {}
    for r in lldp_rows:
        key = (r["device_ip"], normalize_interface(r.get("local_interface") or ""))
        if not key[1]:
            continue
        rname = (r.get("remote_device_name") or "").strip()
        rip = (r.get("remote_ip") or "").strip()
        managed = bool(rip and rip in ip_set) or bool(host_to_ip.get(normalize_device_name(rname), "") in ip_set)
        info = {
            "device": rname or rip or "-",
            "interface": r.get("remote_interface") or "",
            "ip": rip,
            "managed": managed,
        }
        prev = lldp_map.get(key)
        if prev is None or (not prev.get("managed") and not prev.get("ip") and info.get("ip")):
            lldp_map[key] = info

    ports_by_dev: dict[str, dict[str, dict[str, Any]]] = {}
    for r in iface_rows:
        name = (r.get("name") or "").strip()
        if not name or is_logical_interface(name):
            continue
        canon = normalize_interface(name)
        bucket = ports_by_dev.setdefault(r["device_ip"], {})
        prev = bucket.get(canon)
        if prev is None or len(name) > len(prev["name"]):
            bucket[canon] = {
                "name": name if len(name) > len((prev or {}).get("name", "")) else prev["name"],
                "status": _port_status(r.get("phy_status") or "", r.get("proto_status") or ""),
                "speed": r.get("speed") or "",
                "description": r.get("description") or "",
                "neighbor": lldp_map.get((r["device_ip"], canon)),
            }
    # LLDP 中出现的本地端口若不在接口表里也补上
    for (dev_ip, canon), nb in lldp_map.items():
        if dev_ip not in ip_set:
            continue
        bucket = ports_by_dev.setdefault(dev_ip, {})
        if canon not in bucket:
            bucket[canon] = {
                "name": canon, "status": "unknown", "speed": "", "description": "", "neighbor": nb,
            }

    devices = []
    for a in assets:
        bucket = ports_by_dev.get(a["device_ip"], {})
        ports = sorted(bucket.values(), key=lambda p: (0 if (p.get("neighbor") and not p["neighbor"].get("managed")) else 1, p["name"]))
        devices.append({
            "ip": a["device_ip"], "hostname": a.get("hostname") or a["device_ip"],
            "vendor": a.get("vendor") or "", "model": a.get("model") or "",
            "ports": ports,
        })
    return {"network": network, "devices": devices}
