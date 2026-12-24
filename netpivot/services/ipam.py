"""IP 地址管理（IPAM）：网段、IP 台账、快照观测对账、冲突检测与审批联动。"""
from __future__ import annotations

import csv
import datetime
import io
import ipaddress
import json
import re
import threading
from functools import wraps
from typing import Any

from .. import db
from ..core.normalizer import format_mac, is_valid_ipv4, normalize_mac
from .ip_user import parse_table, sync_mapping_from_ledger

# 串行化 IP 分配/保留/释放等写操作，避免并发审批或管理员操作互相覆盖
ALLOC_LOCK = threading.RLock()


def serialized(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        with ALLOC_LOCK:
            return fn(*args, **kwargs)
    return wrapper

STATUS_FREE = "free"
STATUS_ALLOCATED = "allocated"
STATUS_RESERVED = "reserved"
STATUS_OBSERVED = "observed"
# 仅登记（导入/参考）：不代表物理占用，是否占用以设备快照观测为准
STATUS_REGISTERED = "registered"
# 网络侧把空闲 IP 绑定到占位 MAC 即表示禁用该 IP（派生状态，不落库）
STATUS_DISABLED = "disabled"
STATUS_LABELS = {
    STATUS_FREE: "空闲", STATUS_ALLOCATED: "已分配",
    STATUS_RESERVED: "保留", STATUS_OBSERVED: "已观测未登记",
    STATUS_REGISTERED: "已登记（参考）", STATUS_DISABLED: "已禁用",
}
SOURCE_LABELS = {
    "manual": "手工登记", "request": "网络申请", "snapshot": "快照对账",
    "import": "批量导入", "auto": "网段保留",
}
CONFLICT_META = {
    "mac_mismatch": ("MAC 与快照不一致", "error"),
    "multi_mac": ("IP 绑定多个 MAC", "error"),
    "gateway_in_use": ("网关地址被占用", "error"),
    "out_of_subnet": ("IP 不在网段内", "warning"),
    "unregistered": ("未登记占用", "warning"),
    "observed_on_free": ("空闲但仍在用", "warning"),
}
MAX_HOSTS = 4096
# 禁用占位 MAC：绑定到该 MAC 的 IP 视为已被网络侧禁用
DISABLED_MAC = "111111111111"
_BROADCAST_MAC = "ffffffffffff"


def is_disabled_mac(mac: str) -> bool:
    return normalize_mac(mac or "") == DISABLED_MAC


def is_disabled_binding(mac_address: str = "", observed_macs: list[str] | None = None,
                        observed_mac: str = "") -> bool:
    """判断 IP 是否被绑定到禁用占位 MAC。

    快照观测到 MAC 时以观测为准：全部为占位 MAC 才算禁用（同时存在真实 MAC 属于异常，另行告警）；
    没有观测数据时以台账登记 MAC 为准。
    """
    macs = [m for m in (observed_macs or []) if m]
    if not macs and observed_mac:
        macs = [normalize_mac(observed_mac)]
    if macs:
        return all(m == DISABLED_MAC for m in macs)
    return normalize_mac(mac_address or "") == DISABLED_MAC


def effective_status(row: dict[str, Any] | None, observed_macs: list[str] | None = None) -> str:
    """台账记录的对外状态：绑定禁用占位 MAC 时返回“已禁用”。"""
    status = (row or {}).get("status") or STATUS_FREE
    if is_disabled_binding((row or {}).get("mac_address") or "", observed_macs,
                           (row or {}).get("observed_mac") or ""):
        return STATUS_DISABLED
    return status


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _parse_cidr(cidr: str) -> ipaddress.IPv4Network:
    try:
        net = ipaddress.ip_network((cidr or "").strip(), strict=False)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("网段格式不正确，例如 192.168.1.0/24") from exc
    if net.version != 4:
        raise ValueError("仅支持 IPv4 网段")
    if net.prefixlen < 20:
        raise ValueError("网段范围过大，请填写 /20 及以上精度的子网")
    if net.prefixlen > 30:
        raise ValueError("子网掩码过大，请至少保留可用主机地址（最多 /30）")
    return net


def _parse_ranges(text: str, net: ipaddress.IPv4Network) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    if not text:
        return ranges
    for part in re.split(r"[,;\n]+", str(text)):
        s = part.strip()
        if not s:
            continue
        if "-" in s:
            a, b = [x.strip() for x in s.split("-", 1)]
            if not is_valid_ipv4(a) or not is_valid_ipv4(b):
                raise ValueError(f"保留地址范围格式不正确：{s}")
            ia = int(ipaddress.IPv4Address(a))
            ib = int(ipaddress.IPv4Address(b))
        else:
            if not is_valid_ipv4(s):
                raise ValueError(f"保留地址格式不正确：{s}")
            ia = ib = int(ipaddress.IPv4Address(s))
        if ia > ib:
            raise ValueError(f"保留地址范围起始大于结束：{s}")
        if ia < int(net.network_address) or ib > int(net.broadcast_address):
            raise ValueError(f"保留地址范围超出网段：{s}")
        ranges.append((ia, ib))
    return ranges


def _reserved_set(net: ipaddress.IPv4Network, gateway: str, ranges_text: str) -> set[str]:
    res: set[str] = set()
    if gateway and is_valid_ipv4(gateway):
        res.add(gateway.strip())
    lo = int(net.network_address) + 1
    hi = int(net.broadcast_address) - 1
    for ia, ib in _parse_ranges(ranges_text, net):
        for v in range(max(ia, lo), min(ib, hi) + 1):
            res.add(str(ipaddress.IPv4Address(v)))
    return res


def _validate_gateway(gateway: str, net: ipaddress.IPv4Network) -> str:
    gw = (gateway or "").strip()
    if not gw:
        return ""
    if not is_valid_ipv4(gw):
        raise ValueError("网关地址格式不正确")
    ip_obj = ipaddress.IPv4Address(gw)
    if ip_obj not in net or ip_obj in (net.network_address, net.broadcast_address):
        raise ValueError("网关地址必须位于该网段内，且不能是网络地址或广播地址")
    return gw


def _network_exists(name: str) -> bool:
    if not name:
        return False
    row = (
        db.query_one("SELECT 1 AS ok FROM networks WHERE name = ?", (name,))
        or db.query_one("SELECT 1 AS ok FROM device_assets WHERE network_name = ? LIMIT 1", (name,))
        or db.query_one("SELECT 1 AS ok FROM ip_subnets WHERE network_name = ? LIMIT 1", (name,))
    )
    return bool(row)


def _log(conn, row_id: int | None, network: str, ip: str, action: str, detail: str, operator: str) -> None:
    conn.execute(
        "INSERT INTO ip_history(ip_address_id, network_name, ip_address, action, detail, operator, created_at) VALUES (?,?,?,?,?,?,?)",
        (row_id, network, ip, action, detail, operator or "", _now()),
    )


# ================= 观测数据与对账 =================
def managed_device_ips(network: str | None = None) -> dict[str, set[str]]:
    """各网络「网络与设备列表」中已纳管设备的 IP 集合。

    用于忽略旧快照残留、但设备已不在网络设备列表中的解析数据（如同一台设备旧管理 IP 的快照）。
    """
    sql = """SELECT n.name AS network_name, d.ip AS ip
             FROM devices d
             JOIN network_devices nd ON nd.device_id = d.id
             JOIN networks n ON n.id = nd.network_id
             WHERE COALESCE(d.ip, '') <> ''"""
    params: list[Any] = []
    if network:
        sql += " AND n.name = ?"
        params.append(network)
    out: dict[str, set[str]] = {}
    for r in db.query(sql, params):
        out.setdefault(r["network_name"], set()).add((r.get("ip") or "").strip())
    return out


def _device_allowed(managed: dict[str, set[str]], network: str, device_ip: str) -> bool:
    """网络有已纳管设备时，只接受这些设备上报的快照数据；网络未配置设备时不做限制。"""
    allowed = managed.get(network)
    if not allowed:
        return True
    return (device_ip or "").strip() in allowed


def detected_gateways(network: str | None = None) -> dict[tuple[str, str], dict[str, Any]]:
    """从已纳管设备的直连路由与 ARP Interface 表项识别 VLAN 接口子网网关。

    返回 {(网络, 网关IP): {"device_ip", "interface", "vpn_instance", "mac", "cidr", "cidr_list"}}。
    """
    managed = managed_device_ips(network)
    net_sql = " WHERE network_name = ?" if network else ""
    params: tuple[Any, ...] = (network,) if network else ()
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for r in db.query("SELECT network_name, device_ip, dest_network, mask, proto, next_hop, interface FROM route_table" + net_sql,
                      params):
        if not _device_allowed(managed, r["network_name"], r.get("device_ip") or ""):
            continue
        if (r.get("proto") or "").strip().lower() != "direct":
            continue
        mask = str(r.get("mask") or "").strip()
        if not mask.isdigit() or int(mask) >= 32:
            continue
        gw = (r.get("next_hop") or "").strip()
        if not is_valid_ipv4(gw) or gw == "127.0.0.1":
            continue
        try:
            cidr = str(ipaddress.ip_network(f"{r.get('dest_network')}/{mask}", strict=False))
        except ValueError:
            continue
        info = out.setdefault((r["network_name"], gw), {
            "device_ip": (r.get("device_ip") or "").strip(), "interface": (r.get("interface") or "").strip(),
            "vpn_instance": "", "mac": "", "cidr": cidr, "cidr_list": [],
        })
        if cidr not in info["cidr_list"]:
            info["cidr_list"].append(cidr)
    # ARP Interface 表项补充 VLAN 接口名 / MAC / VPN 实例（直连路由缺失时也可识别）
    for r in db.query("SELECT network_name, device_ip, ip_address, mac_address, interface, vpn_instance, type FROM arp_table" + net_sql,
                      params):
        if not _device_allowed(managed, r["network_name"], r.get("device_ip") or ""):
            continue
        if (r.get("type") or "").strip().lower() != "interface":
            continue
        iface = (r.get("interface") or "").strip()
        low = iface.lower()
        if not (low.startswith("vlan") or "vlan-interface" in low or low.startswith("vl")):
            continue
        ip = (r.get("ip_address") or "").strip()
        if not is_valid_ipv4(ip):
            continue
        info = out.setdefault((r["network_name"], ip), {
            "device_ip": (r.get("device_ip") or "").strip(), "interface": iface,
            "vpn_instance": "", "mac": "", "cidr": "", "cidr_list": [],
        })
        if not info.get("interface"):
            info["interface"] = iface
        if not info.get("mac"):
            info["mac"] = normalize_mac(r.get("mac_address") or "")
        if not info.get("vpn_instance"):
            info["vpn_instance"] = (r.get("vpn_instance") or "").strip()
    return out


def auto_reserved_ips(network: str | None = None) -> dict[tuple[str, str], str]:
    """由 VLAN 接口子网（直连路由）推导的保留地址：网络地址与广播地址。"""
    managed = managed_device_ips(network)
    net_sql = " WHERE network_name = ?" if network else ""
    params: tuple[Any, ...] = (network,) if network else ()
    out: dict[tuple[str, str], str] = {}
    for r in db.query("SELECT network_name, device_ip, dest_network, mask, proto FROM route_table" + net_sql, params):
        if not _device_allowed(managed, r["network_name"], r.get("device_ip") or ""):
            continue
        if (r.get("proto") or "").strip().lower() != "direct":
            continue
        mask = str(r.get("mask") or "").strip()
        if not mask.isdigit() or int(mask) >= 31:
            continue
        try:
            sub = ipaddress.ip_network(f"{r.get('dest_network')}/{mask}", strict=False)
        except ValueError:
            continue
        net_name = r["network_name"]
        out.setdefault((net_name, str(sub.network_address)), f"VLAN接口子网 {sub} 网络地址（保留）")
        out.setdefault((net_name, str(sub.broadcast_address)), f"VLAN接口子网 {sub} 广播地址（保留）")
    return out


def observed_map(network: str | None = None) -> dict[tuple[str, str], dict[str, str]]:
    """从已解析快照数据（ARP / 设备资产 / LLDP）汇总观测到的 IP->MAC/主机名。"""
    net_sql = " WHERE network_name = ?" if network else ""
    params: tuple[Any, ...] = (network,) if network else ()
    obs: dict[tuple[str, str], dict[str, str]] = {}
    managed = managed_device_ips(network)
    try:
        attached_ips = {
            r["ip"] for r in db.query("SELECT ip FROM devices WHERE COALESCE(parent_ip, '') <> ''")
        }
    except Exception:  # noqa: BLE001
        attached_ips = set()

    def add(net: str, ip: str, mac: str = "", hostname: str = "") -> None:
        ip = (ip or "").strip()
        if not is_valid_ipv4(ip) or ip in ("0.0.0.0", "255.255.255.255"):
            return
        if ip in attached_ips:
            return
        item = obs.setdefault((net, ip), {"mac": "", "hostname": ""})
        if mac and mac not in ("ffffffffffff",) and not item["mac"]:
            item["mac"] = mac
        if hostname and not item["hostname"]:
            item["hostname"] = hostname

    for r in db.query("SELECT network_name, device_ip, ip_address, mac_address FROM arp_table" + net_sql, params):
        if not _device_allowed(managed, r["network_name"], r.get("device_ip") or ""):
            continue
        add(r["network_name"], r["ip_address"], normalize_mac(r.get("mac_address") or ""))
    for r in db.query("SELECT network_name, device_ip, hostname FROM device_assets" + net_sql, params):
        if not _device_allowed(managed, r["network_name"], r.get("device_ip") or ""):
            continue
        add(r["network_name"], r["device_ip"], "", (r.get("hostname") or "").strip())
    for r in db.query("SELECT network_name, remote_ip, remote_device_name FROM lldp_neighbors" + net_sql, params):
        add(r["network_name"], r["remote_ip"], "", (r.get("remote_device_name") or "").strip())
    return obs


def observed_bindings(network: str | None = None) -> dict[tuple[str, str], dict[str, list[str]]]:
    """从 ARP 表汇总每个 IP 观测到的全部 MAC 及其上报设备：{(网络, IP): {MAC: [设备 IP...]}}。

    用于判定“一个 IP 绑定多个 MAC”与“多个 IP 绑定同一 MAC”。
    """
    net_sql = " WHERE network_name = ?" if network else ""
    params: tuple[Any, ...] = (network,) if network else ()
    managed = managed_device_ips(network)
    try:
        attached_ips = {
            r["ip"] for r in db.query("SELECT ip FROM devices WHERE COALESCE(parent_ip, '') <> ''")
        }
    except Exception:  # noqa: BLE001
        attached_ips = set()
    bindings: dict[tuple[str, str], dict[str, list[str]]] = {}
    for r in db.query("SELECT network_name, device_ip, ip_address, mac_address FROM arp_table" + net_sql, params):
        if not _device_allowed(managed, r["network_name"], r.get("device_ip") or ""):
            continue
        ip = (r["ip_address"] or "").strip()
        if not is_valid_ipv4(ip) or ip in ("0.0.0.0", "255.255.255.255") or ip in attached_ips:
            continue
        mac = normalize_mac(r.get("mac_address") or "")
        if not mac or mac == _BROADCAST_MAC:
            continue
        devs = bindings.setdefault((r["network_name"], ip), {}).setdefault(mac, [])
        dev = (r.get("device_ip") or "").strip()
        if dev and dev not in devs:
            devs.append(dev)
    return bindings


def _enabled_infos(network: str | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM ip_subnets WHERE enabled = 1"
    params: list[Any] = []
    if network:
        sql += " AND network_name = ?"
        params.append(network)
    infos: list[dict[str, Any]] = []
    for row in db.query(sql, params):
        try:
            net = ipaddress.ip_network(row["cidr"], strict=False)
        except ValueError:
            continue
        infos.append({
            "row": row, "net": net,
            "reserved": _reserved_set(net, row.get("gateway") or "", row.get("reserved_ranges") or ""),
            "gateway": (row.get("gateway") or "").strip(),
        })
    return infos


def _find_info(network: str, ip: str, infos: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    try:
        ip_obj = ipaddress.IPv4Address(ip)
    except ValueError:
        return None
    for info in (infos if infos is not None else _enabled_infos(network)):
        if info["row"]["network_name"] != network:
            continue
        net = info["net"]
        if ip_obj in net and ip_obj not in (net.network_address, net.broadcast_address):
            return info
    return None


def reconcile(network: str | None = None, operator: str = "system") -> dict[str, Any]:
    """将快照观测结果对账进 IP 台账：仅跟踪落在已配置网段内的观测地址。"""
    infos = _enabled_infos(network)
    if not infos:
        return {"observed": 0, "added": 0, "updated": 0, "cleared": 0, "message": "尚未配置网段，无需对账"}
    obs = observed_map(network)
    # 网段未配置网关时：若快照观测到首个可用地址（通常为 .1），自动推断并保留为网关
    infer_missing_gateways(network, obs)
    matched: dict[tuple[str, str], dict[str, str]] = {}
    for (net_name, ip), item in obs.items():
        if _find_info(net_name, ip, infos):
            matched[(net_name, ip)] = item
    now = _now()
    added = updated = cleared = 0
    with db.session() as conn:
        rows = conn.execute(
            "SELECT * FROM ip_addresses" + (" WHERE network_name = ?" if network else ""),
            (network,) if network else (),
        ).fetchall()
        existing = {(r["network_name"], r["ip_address"]): dict(r) for r in rows}
        for (net_name, ip), item in matched.items():
            row = existing.get((net_name, ip))
            if row:
                if row.get("observed_mac") != item["mac"] or row.get("observed_hostname") != item["hostname"]:
                    conn.execute(
                        "UPDATE ip_addresses SET observed_mac=?, observed_hostname=?, observed_at=?, updated_at=? WHERE id=?",
                        (item["mac"], item["hostname"], now, now, row["id"]),
                    )
                    updated += 1
            else:
                info = _find_info(net_name, ip, infos)
                cur = conn.execute(
                    """INSERT INTO ip_addresses(network_name, subnet_id, ip_address, status, source,
                       observed_mac, observed_hostname, observed_at, created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (net_name, info["row"]["id"] if info else None, ip, STATUS_OBSERVED, "snapshot",
                     item["mac"], item["hostname"], now, now, now),
                )
                existing[(net_name, ip)] = {"id": cur.lastrowid, "network_name": net_name, "ip_address": ip,
                                            "status": STATUS_OBSERVED, "observed_mac": item["mac"],
                                            "observed_hostname": item["hostname"]}
                added += 1
        for (net_name, ip), row in existing.items():
            if (net_name, ip) in matched:
                continue
            if row.get("observed_mac") or row.get("observed_hostname"):
                new_status = STATUS_FREE if row.get("status") == STATUS_OBSERVED else row.get("status")
                conn.execute(
                    "UPDATE ip_addresses SET observed_mac='', observed_hostname='', observed_at='', status=?, updated_at=? WHERE id=?",
                    (new_status, now, row["id"]),
                )
                cleared += 1
    return {"observed": len(matched), "added": added, "updated": updated, "cleared": cleared}


# ================= 网段管理 =================
def _subnet_public(row: dict[str, Any], stats: dict[str, Any] | None = None) -> dict[str, Any]:
    data = {
        "id": row["id"], "network_name": row["network_name"], "name": row.get("name", "") or "",
        "cidr": row["cidr"], "vlan": row.get("vlan", "") or "", "gateway": row.get("gateway", "") or "",
        "purpose": row.get("purpose", "") or "", "reserved_ranges": row.get("reserved_ranges", "") or "",
        "description": row.get("description", "") or "", "enabled": bool(row["enabled"]),
        "created_at": row.get("created_at", ""), "updated_at": row.get("updated_at", ""),
    }
    if stats:
        data.update(stats)
    return data


def _subnet_stats(network: str | None = None) -> list[dict[str, Any]]:
    subnets = db.query(
        "SELECT * FROM ip_subnets" + (" WHERE network_name = ?" if network else "") + " ORDER BY network_name, id",
        (network,) if network else (),
    )
    ledger = db.query("SELECT * FROM ip_addresses" + (" WHERE network_name = ?" if network else ""),
                      (network,) if network else ())
    # 占用判定以设备快照观测为准：登记（导入参考）只有在快照中观测到才算占用
    obs_map = observed_map(network)
    bindings = observed_bindings(network)
    auto_gw = detected_gateways(network)
    auto_res = auto_reserved_ips(network)
    result: list[dict[str, Any]] = []
    for row in subnets:
        try:
            net = ipaddress.ip_network(row["cidr"], strict=False)
        except ValueError:
            continue
        usable = max(net.num_addresses - 2, 0)
        reserved_cfg = _reserved_set(net, row.get("gateway") or "", row.get("reserved_ranges") or "")
        gateway_set: set[str] = set()
        gateway_ip = (row.get("gateway") or "").strip()
        if gateway_ip and is_valid_ipv4(gateway_ip):
            try:
                gw_obj = ipaddress.IPv4Address(gateway_ip)
                if gw_obj in net and gw_obj not in (net.network_address, net.broadcast_address):
                    gateway_set.add(gateway_ip)
            except ValueError:
                pass
        # 自动识别 VLAN 接口子网网关与子网网络/广播保留地址（来自已纳管设备快照）
        for (net_k, gw_ip) in auto_gw:
            if net_k != row["network_name"] or not is_valid_ipv4(gw_ip):
                continue
            try:
                gw_obj = ipaddress.IPv4Address(gw_ip)
            except ValueError:
                continue
            if gw_obj in net and gw_obj not in (net.network_address, net.broadcast_address):
                gateway_set.add(gw_ip)
        auto_reserved: set[str] = set()
        for (net_k, r_ip) in auto_res:
            if net_k != row["network_name"] or not is_valid_ipv4(r_ip):
                continue
            try:
                r_obj = ipaddress.IPv4Address(r_ip)
            except ValueError:
                continue
            if r_obj in net and r_obj not in (net.network_address, net.broadcast_address):
                auto_reserved.add(r_ip)
        alloc: set[str] = set()
        reserved_led: set[str] = set()
        observed: set[str] = set()
        registered: set[str] = set()
        disabled: set[str] = set()
        ledger_ips: set[str] = set()
        for r in ledger:
            if r["network_name"] != row["network_name"]:
                continue
            ip = r["ip_address"]
            if not is_valid_ipv4(ip):
                continue
            ip_obj = ipaddress.IPv4Address(ip)
            if ip_obj not in net or ip_obj in (net.network_address, net.broadcast_address):
                continue
            ledger_ips.add(ip)
            obs_item = obs_map.get((r["network_name"], ip)) or {}
            snap_seen = bool(obs_item.get("mac") or obs_item.get("hostname")
                             or r.get("observed_mac") or r.get("observed_hostname"))
            st = r["status"]
            obs_macs = sorted(bindings.get((r["network_name"], ip)) or {})
            # 绑定禁用占位 MAC 的 IP 单独归类，不计入占用/观测（网关与保留地址优先）
            if st != STATUS_RESERVED and is_disabled_binding(
                    r.get("mac_address") or "", obs_macs, r.get("observed_mac") or ""):
                disabled.add(ip)
                continue
            if st == STATUS_ALLOCATED:
                alloc.add(ip)
            elif st == STATUS_RESERVED:
                if r.get("source") == "auto" and "网关" in (r.get("purpose") or ""):
                    gateway_set.add(ip)
                else:
                    reserved_led.add(ip)
            elif st == STATUS_OBSERVED:
                observed.add(ip)
            elif st == STATUS_REGISTERED:
                if snap_seen:
                    alloc.add(ip)          # 已登记且快照观测到 → 物理占用
                else:
                    registered.add(ip)     # 仅参考登记，未观测到 → 不计占用
            elif st == STATUS_FREE and snap_seen:
                observed.add(ip)
        # 快照观测到但台账尚无记录的 IP 也计为占用（兜底：即使尚未执行对账）
        for (net_k, ip), item in obs_map.items():
            if net_k != row["network_name"] or ip in ledger_ips:
                continue
            if not (item.get("mac") or item.get("hostname")) or not is_valid_ipv4(ip):
                continue
            ip_obj = ipaddress.IPv4Address(ip)
            if ip_obj in net and ip_obj not in (net.network_address, net.broadcast_address):
                obs_macs = sorted(bindings.get((net_k, ip)) or {})
                if is_disabled_binding("", obs_macs, item.get("mac") or ""):
                    disabled.add(ip)
                else:
                    observed.add(ip)
        reserved_cfg_only = (reserved_cfg | auto_reserved) - gateway_set
        reserved_union = reserved_cfg_only | reserved_led
        # 网关/保留地址优先归类，不重复计算为占用、观测或登记
        hold_union = gateway_set | reserved_union
        disabled_eff = disabled - hold_union
        alloc_eff = alloc - hold_union - disabled_eff
        allocated_cnt = len(alloc_eff)
        gateway_cnt = len(gateway_set)
        # 网络地址与广播地址本身不在 hosts 内，作为保留地址计入展示统计（不占用可用主机数）
        reserved_boundary = 2 if net.prefixlen <= 30 else 0
        reserved_cnt = len(reserved_union) + reserved_boundary
        disabled_cnt = len(disabled_eff)
        observed_cnt = len(observed - hold_union - alloc_eff - registered - disabled_eff)
        registered_cnt = len(registered - hold_union - alloc_eff - observed - disabled_eff)
        free = max(usable - allocated_cnt - gateway_cnt - len(reserved_union) - observed_cnt - registered_cnt
                   - disabled_cnt, 0)
        result.append(_subnet_public(row, {
            "usable_total": usable, "allocated": allocated_cnt, "reserved": reserved_cnt,
            "gateway": gateway_cnt, "observed": observed_cnt, "registered": registered_cnt,
            "disabled": disabled_cnt, "free": free,
            "utilization": round((allocated_cnt + observed_cnt) / max(usable, 1) * 100, 1),
            "_net": net, "_enabled": bool(row["enabled"]),
        }))
    return result


def list_subnets(network: str = "") -> list[dict[str, Any]]:
    conflicts = compute_conflicts(network or None)
    conflict_count: dict[int, int] = {}
    for c in conflicts:
        if c["type"] != "unregistered" and c.get("subnet_id"):
            conflict_count[c["subnet_id"]] = conflict_count.get(c["subnet_id"], 0) + 1
    items = _subnet_stats(network or None)
    for item in items:
        item.pop("_net", None)
        item["conflicts"] = conflict_count.get(item["id"], 0)
    return items


def create_subnet(payload: dict[str, Any], operator: str = "") -> dict[str, Any]:
    network = (payload.get("network_name") or "").strip()
    if not network:
        raise ValueError("请选择或填写网络")
    if not _network_exists(network):
        raise ValueError(f"网络「{network}」不存在，请先在网络与设备中创建")
    cidr = (payload.get("cidr") or "").strip()
    net = _parse_cidr(cidr)
    cidr = str(net)
    for info in _enabled_infos(network):
        if info["net"].overlaps(net):
            raise ValueError(f"网段与已有网段 {info['row']['cidr']} 重叠")
    gateway = _validate_gateway(payload.get("gateway") or "", net)
    _check_gateway_available(network, gateway)
    reserved_ranges = (payload.get("reserved_ranges") or "").strip()
    _parse_ranges(reserved_ranges, net)  # 校验
    now = _now()
    row_id = db.execute(
        """INSERT INTO ip_subnets(network_name, name, cidr, vlan, gateway, purpose, reserved_ranges,
           description, enabled, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (network, (payload.get("name") or "").strip(), cidr, (payload.get("vlan") or "").strip(), gateway,
         (payload.get("purpose") or "").strip(), reserved_ranges, (payload.get("description") or "").strip(),
         1 if payload.get("enabled", True) else 0, now, now),
    )
    row = db.query_one("SELECT * FROM ip_subnets WHERE id = ?", (row_id,))
    if gateway:
        _ensure_gateway_row(row, operator)
    return next(x for x in list_subnets(network) if x["id"] == row_id)


def _check_gateway_available(network: str, gateway: str, exclude_subnet_id: int | None = None) -> None:
    """校验网关地址是否被已分配/已保留的台账记录占用。"""
    gw = (gateway or "").strip()
    if not gw:
        return
    row = db.query_one("SELECT * FROM ip_addresses WHERE network_name = ? AND ip_address = ?", (network, gw))
    if not row:
        return
    if row["status"] == STATUS_ALLOCATED:
        raise ValueError(f"网关地址 {gw} 已被分配（使用人：{row.get('owner') or '-'}），请先释放或更换网关")
    if row["status"] == STATUS_REGISTERED:
        raise ValueError(f"网关地址 {gw} 已在台账中登记（使用人：{row.get('owner') or '-'}），请先清理登记或更换网关")
    if row["status"] == STATUS_RESERVED:
        auto_gw = row.get("note") == "自动保留的网关地址" and row.get("source") == "auto"
        if not auto_gw:
            raise ValueError(f"网关地址 {gw} 已被保留，请先释放或更换网关")
        if exclude_subnet_id and row.get("subnet_id") not in (None, exclude_subnet_id):
            raise ValueError(f"网关地址 {gw} 已被其他网段作为网关自动保留")


def _ensure_gateway_row(subnet: dict[str, Any], operator: str = "") -> None:
    gw = (subnet.get("gateway") or "").strip()
    if not gw:
        return
    network = subnet["network_name"]
    existing = db.query_one("SELECT * FROM ip_addresses WHERE network_name = ? AND ip_address = ?", (network, gw))
    now = _now()
    if not existing:
        with db.session() as conn:
            cur = conn.execute(
                """INSERT INTO ip_addresses(network_name, subnet_id, ip_address, status, source, purpose, note,
                   assigned_at, updated_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (network, subnet["id"], gw, STATUS_RESERVED, "auto", "网关地址", "自动保留的网关地址",
                 now, operator, now, now),
            )
            _log(conn, cur.lastrowid, network, gw, "reserve", f"自动保留网关地址（网段 {subnet['cidr']}）", operator or "system")
    elif existing["status"] in (STATUS_FREE, STATUS_OBSERVED):
        with db.session() as conn:
            conn.execute(
                "UPDATE ip_addresses SET status=?, subnet_id=?, source='auto', purpose='网关地址', note='自动保留的网关地址', updated_by=?, updated_at=? WHERE id=?",
                (STATUS_RESERVED, subnet["id"], operator, now, existing["id"]),
            )
            _log(conn, existing["id"], network, gw, "reserve", f"自动保留网关地址（网段 {subnet['cidr']}）", operator or "system")


def infer_missing_gateways(network: str | None = None,
                          obs: dict[tuple[str, str], dict[str, str]] | None = None) -> list[tuple[str, str, str]]:
    """对未配置网关的启用网段：若快照观测到该网段首个可用地址，则自动推断为网关并保留。"""
    obs = obs if obs is not None else observed_map(network)
    sql = "SELECT * FROM ip_subnets WHERE enabled = 1 AND COALESCE(gateway, '') = ''"
    params: list[Any] = []
    if network:
        sql += " AND network_name = ?"
        params.append(network)
    adopted: list[tuple[str, str, str]] = []
    for row in db.query(sql, params):
        try:
            net = ipaddress.ip_network(row["cidr"], strict=False)
            hosts = net.hosts()
            first = str(next(hosts))
        except (ValueError, StopIteration):
            continue
        if (row["network_name"], first) not in obs:
            continue
        existing = db.query_one(
            "SELECT * FROM ip_addresses WHERE network_name = ? AND ip_address = ?",
            (row["network_name"], first),
        )
        if existing and existing["status"] in (STATUS_ALLOCATED, STATUS_REGISTERED, STATUS_RESERVED):
            continue
        now = _now()
        try:
            db.execute("UPDATE ip_subnets SET gateway = ?, updated_at = ? WHERE id = ?", (first, now, row["id"]))
        except Exception:  # noqa: BLE001
            continue
        updated = db.query_one("SELECT * FROM ip_subnets WHERE id = ?", (row["id"],))
        if updated:
            _ensure_gateway_row(updated, "system")
            adopted.append((row["network_name"], row["cidr"], first))
    return adopted


def update_subnet(subnet_id: int, payload: dict[str, Any], operator: str = "") -> dict[str, Any]:
    row = db.query_one("SELECT * FROM ip_subnets WHERE id = ?", (subnet_id,))
    if not row:
        raise ValueError("网段不存在")
    if payload.get("cidr") and str(payload.get("cidr")).strip() != row["cidr"]:
        net_new = _parse_cidr(payload["cidr"])
        if str(net_new) != row["cidr"]:
            raise ValueError("网段 CIDR 创建后不可修改，如需调整请新建网段")
    net = ipaddress.ip_network(row["cidr"], strict=False)
    gateway = _validate_gateway(payload.get("gateway", row.get("gateway") or ""), net)
    _check_gateway_available(row["network_name"], gateway, exclude_subnet_id=subnet_id)
    reserved_ranges = (payload.get("reserved_ranges", row.get("reserved_ranges") or "") or "").strip()
    _parse_ranges(reserved_ranges, net)
    now = _now()
    enabled = 1 if payload.get("enabled", bool(row["enabled"])) else 0
    if enabled:
        for info in _enabled_infos(row["network_name"]):
            if info["row"]["id"] == subnet_id:
                continue
            if info["net"].overlaps(net):
                raise ValueError(f"启用失败：网段与已启用网段 {info['row']['cidr']} 重叠")
    with db.session() as conn:
        conn.execute(
            """UPDATE ip_subnets SET name=?, vlan=?, gateway=?, purpose=?, reserved_ranges=?, description=?,
               enabled=?, updated_at=? WHERE id=?""",
            ((payload.get("name", row.get("name") or "") or "").strip(),
             (payload.get("vlan", row.get("vlan") or "") or "").strip(), gateway,
             (payload.get("purpose", row.get("purpose") or "") or "").strip(), reserved_ranges,
             (payload.get("description", row.get("description") or "") or "").strip(), enabled, now, subnet_id),
        )
    old_gw = (row.get("gateway") or "").strip()
    if old_gw and old_gw != gateway:
        old_row = db.query_one("SELECT * FROM ip_addresses WHERE network_name = ? AND ip_address = ?", (row["network_name"], old_gw))
        if old_row and old_row["status"] == STATUS_RESERVED and old_row.get("note") == "自动保留的网关地址":
            new_status = STATUS_OBSERVED if (old_row.get("observed_mac") or old_row.get("observed_hostname")) else STATUS_FREE
            with db.session() as conn:
                conn.execute("UPDATE ip_addresses SET status=?, source='manual', purpose='', note='', updated_by=?, updated_at=? WHERE id=?",
                             (new_status, operator, now, old_row["id"]))
                _log(conn, old_row["id"], row["network_name"], old_gw, "release", "网关地址变更，释放原自动保留地址", operator)
    updated = db.query_one("SELECT * FROM ip_subnets WHERE id = ?", (subnet_id,))
    if enabled and gateway:
        _ensure_gateway_row(updated, operator)
    return next(x for x in list_subnets(row["network_name"]) if x["id"] == subnet_id)


def delete_subnet(subnet_id: int, operator: str = "") -> None:
    row = db.query_one("SELECT * FROM ip_subnets WHERE id = ?", (subnet_id,))
    if not row:
        raise ValueError("网段不存在")
    net = ipaddress.ip_network(row["cidr"], strict=False)
    ledger = db.query("SELECT * FROM ip_addresses WHERE network_name = ?", (row["network_name"],))
    busy = []
    for r in ledger:
        ip = r["ip_address"]
        if not is_valid_ipv4(ip) or ipaddress.IPv4Address(ip) not in net:
            continue
        auto_gw = r["status"] == STATUS_RESERVED and r.get("note") == "自动保留的网关地址"
        if r["status"] in (STATUS_ALLOCATED, STATUS_RESERVED) and not auto_gw:
            busy.append(ip)
    if busy:
        raise ValueError(f"该网段存在已分配或保留的 IP（{', '.join(busy[:5])}{'…' if len(busy) > 5 else ''}），请先释放后再删除")
    with db.session() as conn:
        conn.execute("UPDATE ip_addresses SET subnet_id = NULL WHERE subnet_id = ? AND ip_address NOT IN (SELECT ip_address FROM ip_addresses WHERE ip_address = ?)", (subnet_id, row.get("gateway") or ""))
        conn.execute("UPDATE ip_addresses SET subnet_id = NULL WHERE network_name = ? AND subnet_id = ?", (row["network_name"], subnet_id))
        if row.get("gateway"):
            conn.execute("DELETE FROM ip_addresses WHERE network_name = ? AND ip_address = ? AND status = ? AND note = '自动保留的网关地址'",
                         (row["network_name"], row["gateway"], STATUS_RESERVED))
        conn.execute("DELETE FROM ip_subnets WHERE id = ?", (subnet_id,))


# ================= 冲突检测 =================
def compute_conflicts(network: str | None = None) -> list[dict[str, Any]]:
    infos = _enabled_infos(network)
    rows = db.query("SELECT * FROM ip_addresses" + (" WHERE network_name = ?" if network else ""),
                    (network,) if network else ())
    bindings = observed_bindings(network)
    auto_gw = detected_gateways(network)
    auto_res = auto_reserved_ips(network)
    conflicts: list[dict[str, Any]] = []
    row_by_key = {(r["network_name"], r["ip_address"]): r for r in rows}
    def _meaningful_name(name: str) -> str:
        s = (name or "").strip()
        return "" if s.lower() in ("", "unknown", "-", "none", "null") else s

    dev_names: dict[tuple[str, str], str] = {}
    for r in db.query("SELECT network_name, device_ip, hostname FROM device_assets"
                      + (" WHERE network_name = ?" if network else ""), (network,) if network else ()):
        host = _meaningful_name(r.get("hostname") or "")
        if host:
            dev_names[(r["network_name"], (r.get("device_ip") or "").strip())] = host
    # 快照未包含版本/配置段时设备名可能是 Unknown，此时回退到设备列表中的名称
    for r in db.query(
            """SELECT n.name AS network_name, d.ip AS device_ip, d.name AS device_name
               FROM devices d JOIN network_devices nd ON nd.device_id = d.id
               JOIN networks n ON n.id = nd.network_id"""
            + (" WHERE n.name = ?" if network else ""), (network,) if network else ()):
        key = (r["network_name"], (r.get("device_ip") or "").strip())
        if key not in dev_names:
            name = _meaningful_name(r.get("device_name") or "")
            if name and name != key[1]:
                dev_names[key] = name

    def add(c_type: str, row: dict[str, Any], message: str, subnet_id: int | None = None) -> None:
        label, severity = CONFLICT_META[c_type]
        conflicts.append({
            "type": c_type, "label": label, "severity": severity,
            "network_name": row["network_name"], "ip_address": row["ip_address"],
            "row_id": row.get("id"), "subnet_id": subnet_id,
            "mac_address": row.get("mac_address") or "", "observed_mac": row.get("observed_mac") or "",
            "observed_hostname": row.get("observed_hostname") or "",
            "owner": row.get("owner") or "", "org": row.get("org") or "", "message": message,
        })

    def mac_detail(net_name: str, mac: str, devs: list[str]) -> str:
        labels = []
        for dev in devs[:3]:
            host = dev_names.get((net_name, dev), "")
            labels.append(f"{dev}[{host}]" if host else dev)
        return f"{format_mac(mac)}（{'、'.join(labels) or '未知设备'}）"

    def synthetic(net_name: str, ip: str, observed_mac: str = "") -> dict[str, Any]:
        return {"id": None, "network_name": net_name, "ip_address": ip, "mac_address": "",
                "observed_mac": observed_mac, "observed_hostname": "", "owner": "", "org": "",
                "subnet_id": None}

    def subnet_of(net_name: str, ip: str, row: dict[str, Any] | None = None) -> int | None:
        info = _find_info(net_name, ip, infos) if is_valid_ipv4(ip) else None
        return info["row"]["id"] if info else (row or {}).get("subnet_id")

    def multi_mac_message(net_name: str, macs: dict[str, list[str]]) -> str:
        return (f"该 IP 在快照中绑定到 {len(macs)} 个不同 MAC："
                + "；".join(mac_detail(net_name, m, macs[m]) for m in sorted(macs)))

    for r in rows:
        ip = r["ip_address"]
        net_name = r["network_name"]
        status = r["status"]
        info = _find_info(net_name, ip, infos) if is_valid_ipv4(ip) else None
        subnet_id = info["row"]["id"] if info else r.get("subnet_id")
        key = (net_name, ip)
        is_auto_gw = key in auto_gw
        is_auto_res = key in auto_res
        obs = bindings.get((net_name, ip)) or {}
        obs_macs = sorted(obs)
        if len(obs_macs) > 1:
            add("multi_mac", r, multi_mac_message(net_name, obs), subnet_id)
        disabled = is_disabled_binding(r.get("mac_address") or "", obs_macs, r.get("observed_mac") or "")
        if status in (STATUS_ALLOCATED, STATUS_REGISTERED, STATUS_RESERVED):
            if status == STATUS_ALLOCATED and ((info and info["gateway"] == ip) or is_auto_gw):
                add("gateway_in_use", r, "网关地址被登记为已分配", subnet_id)
            if r.get("mac_address") and r.get("observed_mac") and r["mac_address"] != r["observed_mac"]:
                ack = _parse_ack(r.get("conflict_ack"))
                sig = f"{normalize_mac(r['mac_address'])}|{normalize_mac(r['observed_mac'])}"
                if ack.get("mac_mismatch") != sig:
                    add("mac_mismatch", r, f"登记 MAC {format_mac(r['mac_address'])} 与快照观测 {format_mac(r['observed_mac'])} 不一致", subnet_id)
            has_subnets = any(i["row"]["network_name"] == net_name for i in infos)
            if has_subnets and not info:
                add("out_of_subnet", r, "IP 不属于任何已配置网段", subnet_id)
        elif status == STATUS_OBSERVED:
            # 禁用占位 MAC、VLAN 接口网关与子网保留地址均不提示未登记归属
            if not disabled and not is_auto_gw and not is_auto_res:
                obs_text = format_mac(r.get("observed_mac") or "") or (r.get("observed_hostname") or "-")
                add("unregistered", r, f"快照观测到在用（{obs_text}），尚未登记归属", subnet_id)
        elif status == STATUS_FREE and (r.get("observed_mac") or r.get("observed_hostname")):
            if not disabled and not is_auto_gw and not is_auto_res:
                add("observed_on_free", r, "台账状态为空闲，但快照仍观测到在用", subnet_id)

    # 台账尚无记录、但快照已观测到且落在已配置网段内的 IP
    for (net_name, ip), macs in bindings.items():
        if (net_name, ip) in row_by_key or not _find_info(net_name, ip, infos):
            continue
        obs_macs = sorted(macs)
        if len(obs_macs) > 1:
            add("multi_mac", synthetic(net_name, ip, obs_macs[0]), multi_mac_message(net_name, macs), subnet_of(net_name, ip))
    return conflicts


def _parse_ack(raw: Any) -> dict[str, str]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (TypeError, ValueError):
        return {}


def resolve_conflict(ip_id: int, action: str, operator: str = "") -> dict[str, Any]:
    """处理台账冲突：可按用户选择采纳快照观测值或保留登记值（忽略本次观测差异）。"""
    row = _get_row(ip_id)
    network, ip = row["network_name"], row["ip_address"]
    reg_mac = normalize_mac(row.get("mac_address") or "")
    obs_mac = normalize_mac(row.get("observed_mac") or "")
    now = _now()

    if action == "adopt_snapshot_mac":
        if not obs_mac:
            raise ValueError("该 IP 当前没有快照观测 MAC，无法采纳")
        if obs_mac == reg_mac:
            raise ValueError("登记 MAC 与快照观测 MAC 已一致")
        with db.session() as conn:
            conn.execute("UPDATE ip_addresses SET mac_address=?, conflict_ack='', updated_by=?, updated_at=? WHERE id=?",
                         (obs_mac, operator, now, ip_id))
            _log(conn, ip_id, network, ip, "bind",
                 f"冲突处理：采纳快照观测 MAC {format_mac(obs_mac)}（原登记 {format_mac(reg_mac) or '-'}）", operator)
            sync_mapping_from_ledger(
                conn, network, ip, mac_address=obs_mac, owner=row.get("owner") or "", org=row.get("org") or "",
                phone=row.get("phone") or "", note=row.get("note") or "", operator=operator, now=now,
            )
        return {"ok": True, "ip_address": ip, "message": f"已采纳快照观测 MAC {format_mac(obs_mac)}"}

    if action == "keep_ledger_mac":
        if not reg_mac or not obs_mac:
            raise ValueError("缺少登记 MAC 或快照观测 MAC，无需处理")
        ack = _parse_ack(row.get("conflict_ack"))
        ack["mac_mismatch"] = f"{reg_mac}|{obs_mac}"
        with db.session() as conn:
            conn.execute("UPDATE ip_addresses SET conflict_ack=?, updated_by=?, updated_at=? WHERE id=?",
                         (json.dumps(ack, ensure_ascii=False), operator, now, ip_id))
            _log(conn, ip_id, network, ip, "ack",
                 f"冲突处理：保留登记 MAC {format_mac(reg_mac)}，忽略快照观测 {format_mac(obs_mac)}（观测值变化后会重新提示）",
                 operator)
        return {"ok": True, "ip_address": ip, "message": f"已保留登记 MAC {format_mac(reg_mac)}，忽略本次快照观测差异"}

    raise ValueError("不支持的冲突处理动作")


def summary() -> dict[str, Any]:
    subs = [s for s in _subnet_stats() if s["_enabled"]]
    conflicts = compute_conflicts()
    errors = [c for c in conflicts if c["severity"] == "error"]
    warnings = [c for c in conflicts if c["severity"] == "warning" and c["type"] != "unregistered"]
    unregistered = sum(1 for c in conflicts if c["type"] == "unregistered")
    out_of_subnet = sum(1 for c in conflicts if c["type"] == "out_of_subnet")
    total = sum(s["usable_total"] for s in subs)
    allocated = sum(s["allocated"] for s in subs)
    reserved = sum(s["reserved"] for s in subs)
    gateway = sum(s.get("gateway", 0) for s in subs)
    observed = sum(s["observed"] for s in subs)
    registered = sum(s.get("registered", 0) for s in subs)
    disabled = sum(s.get("disabled", 0) for s in subs)
    free = sum(s["free"] for s in subs)
    return {
        "subnet_count": len(subs), "total_ips": total, "allocated": allocated, "reserved": reserved,
        "gateway": gateway, "observed": observed, "registered": registered, "disabled": disabled, "free": free,
        "utilization": round((allocated + observed) / max(total, 1) * 100, 1),
        "conflicts": len(errors) + len(warnings), "error_count": len(errors),
        "warning_count": len(warnings), "unregistered": unregistered,
        "out_of_subnet": out_of_subnet,
    }


# ================= IP 台账查询 =================
def _entry_from_row(row: dict[str, Any] | None, subnet: dict[str, Any] | None, network: str, ip: str) -> dict[str, Any]:
    mac = (row or {}).get("mac_address") or ""
    obs_mac = (row or {}).get("observed_mac") or ""
    status = (row or {}).get("status") or STATUS_FREE
    source = (row or {}).get("source") or ("manual" if row else "")
    entry = {
        "id": row["id"] if row else None, "network_name": network, "subnet_id": subnet["id"] if subnet else ((row or {}).get("subnet_id")),
        "subnet_name": (subnet or {}).get("name", ""), "subnet_cidr": (subnet or {}).get("cidr", ""),
        "subnet_gateway": (subnet or {}).get("gateway", "") or "",
        "ip_address": ip, "status": status, "status_label": STATUS_LABELS.get(status, status),
        "ledger_status": status, "observed_macs": [],
        "vlan_cidr": "", "vlan_interface": "", "vlan_id": "", "vlan_vrf": "",
        "vlan_gateway": "", "vlan_device": "",
        "mac_address": mac, "mac_display": format_mac(mac) if mac else "",
        "hostname": (row or {}).get("hostname") or "", "owner": (row or {}).get("owner") or "",
        "org": (row or {}).get("org") or "", "phone": (row or {}).get("phone") or "",
        "purpose": (row or {}).get("purpose") or "", "source": source,
        "source_label": SOURCE_LABELS.get(source, source), "request_id": (row or {}).get("request_id"),
        "note": (row or {}).get("note") or "",
        "observed_mac": obs_mac, "observed_mac_display": format_mac(obs_mac) if obs_mac else "",
        "observed_hostname": (row or {}).get("observed_hostname") or "",
        "observed_at": (row or {}).get("observed_at") or "",
        "assigned_at": (row or {}).get("assigned_at") or "", "released_at": (row or {}).get("released_at") or "",
        "updated_at": (row or {}).get("updated_at") or "", "updated_by": (row or {}).get("updated_by") or "",
        "conflict_types": [], "conflict_messages": [], "has_conflict": False,
    }
    entry.update(_expiry_fields((row or {}).get("expires_at") or ""))
    return entry


def _norm_expiry(value: str) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(text[:19] if fmt.endswith("%S") else text[:10], fmt).strftime(
                "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return text[:19]


def _emit_ip_event(action: str, entry: dict[str, Any], operator: str = "") -> None:
    """把 IP 生命周期动作推送到 Webhook（未订阅 IP 事件时自动跳过）。"""
    try:
        from . import webhook

        webhook.send_event("ip", {
            "action": action, "network": entry.get("network_name"), "ip": entry.get("ip_address"),
            "status": entry.get("status"), "owner": entry.get("owner"), "org": entry.get("org"),
            "expires_at": entry.get("expires_at"), "operator": operator,
        })
    except Exception:  # noqa: BLE001
        pass


def _expiry_fields(expires_at: str) -> dict[str, Any]:
    """把到期时间转换为剩余天数/是否临期/是否过期，便于台账与回收建议统一展示。"""
    text = (expires_at or "").strip()
    if not text:
        return {"expires_at": "", "expires_in_days": None, "expiring": False, "expired": False}
    try:
        dt = datetime.datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        try:
            dt = datetime.datetime.strptime(text[:10], "%Y-%m-%d")
        except ValueError:
            return {"expires_at": text, "expires_in_days": None, "expiring": False, "expired": False}
    delta = dt - datetime.datetime.now()
    days = int(delta.total_seconds() // 86400)
    return {
        "expires_at": text,
        "expires_in_days": days,
        "expiring": 0 <= days <= 30,
        "expired": delta.total_seconds() < 0,
    }


def _attach_observed(entry: dict[str, Any], obs: dict[tuple[str, str], dict[str, str]]) -> None:
    item = obs.get((entry["network_name"], entry["ip_address"]))
    if not item:
        return
    if not entry["observed_mac"] and item.get("mac"):
        entry["observed_mac"] = item["mac"]
        entry["observed_mac_display"] = format_mac(item["mac"])
    if not entry["observed_hostname"] and item.get("hostname"):
        entry["observed_hostname"] = item["hostname"]


def _apply_binding_state(entry: dict[str, Any], bindings: dict[tuple[str, str], dict[str, list[str]]]) -> None:
    """补充快照观测到的全部 MAC，并在绑定禁用占位 MAC 时把展示状态改为“已禁用”。"""
    obs = bindings.get((entry["network_name"], entry["ip_address"])) or {}
    macs = sorted(obs)
    entry["observed_macs"] = [format_mac(m) for m in macs]
    entry["ledger_status"] = entry["status"]
    if entry["status"] == STATUS_RESERVED:
        return
    if is_disabled_binding(entry.get("mac_address") or "", macs, entry.get("observed_mac") or ""):
        entry["status"] = STATUS_DISABLED
        entry["status_label"] = STATUS_LABELS[STATUS_DISABLED]


def _vlan_segments(auto_gw: dict[tuple[str, str], dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """把识别出的 VLAN 接口网关展开为子网段列表：{网络: [{net, cidr, gateway, interface, vlan_id, vpn_instance}]}。"""
    segs: dict[str, list[dict[str, Any]]] = {}
    for (net_name, gw_ip), info in auto_gw.items():
        cidrs = info.get("cidr_list") or ([info["cidr"]] if info.get("cidr") else [])
        iface = (info.get("interface") or "").strip()
        m = re.search(r"(\d+)", iface)
        vlan_id = m.group(1) if m else ""
        for cidr in cidrs:
            try:
                net_obj = ipaddress.ip_network(cidr, strict=False)
            except ValueError:
                continue
            if net_obj.prefixlen >= 32:
                continue
            segs.setdefault(net_name, []).append({
                "net": net_obj, "cidr": cidr, "gateway": gw_ip, "interface": iface,
                "vlan_id": vlan_id, "vpn_instance": (info.get("vpn_instance") or "").strip(),
                "device_ip": (info.get("device_ip") or "").strip(),
            })
    return segs


def _apply_vlan_segment_state(entry: dict[str, Any], segs: dict[str, list[dict[str, Any]]]) -> None:
    """标注 IP 所属的 VLAN 接口子网（子网范围、VLAN 接口/ID、VRF、网关）。"""
    ip = entry.get("ip_address") or ""
    if not is_valid_ipv4(ip):
        return
    try:
        ip_obj = ipaddress.IPv4Address(ip)
    except ValueError:
        return
    best = None
    for seg in segs.get(entry.get("network_name") or "", []):
        if ip_obj in seg["net"] and (best is None or seg["net"].prefixlen > best["net"].prefixlen):
            best = seg
    if not best:
        return
    entry["vlan_cidr"] = best["cidr"]
    entry["vlan_interface"] = best["interface"]
    entry["vlan_id"] = best["vlan_id"]
    entry["vlan_vrf"] = best["vpn_instance"]
    entry["vlan_gateway"] = best["gateway"]
    entry["vlan_device"] = best["device_ip"]


def _apply_auto_infra_state(entry: dict[str, Any], auto_gw: dict[tuple[str, str], dict[str, Any]],
                            auto_res: dict[tuple[str, str], str]) -> None:
    """把 VLAN 接口子网网关与子网网络/广播地址展示为保留/网关（已分配记录保持原样）。"""
    if entry.get("ledger_status") == STATUS_ALLOCATED:
        return
    key = (entry["network_name"], entry["ip_address"])
    gw = auto_gw.get(key)
    if gw:
        interface = (gw.get("interface") or "").strip()
        cidr = (gw.get("cidr") or "").strip()
        detail = "，".join(x for x in (interface, cidr) if x)
        entry["status"] = STATUS_RESERVED
        entry["status_label"] = STATUS_LABELS[STATUS_RESERVED]
        entry["ledger_status"] = STATUS_RESERVED
        entry["source"] = "auto"
        entry["source_label"] = SOURCE_LABELS["auto"]
        entry["purpose"] = f"VLAN接口网关（{detail}）" if detail else "VLAN接口网关"
        entry["is_gateway"] = True
        entry["gateway_interface"] = interface
        entry["gateway_device"] = gw.get("device_ip") or ""
        return
    reason = auto_res.get(key)
    if reason:
        entry["status"] = STATUS_RESERVED
        entry["status_label"] = STATUS_LABELS[STATUS_RESERVED]
        entry["ledger_status"] = STATUS_RESERVED
        entry["source"] = "auto"
        entry["source_label"] = SOURCE_LABELS["auto"]
        entry["purpose"] = reason


def list_ips(network: str = "", subnet_id: int | None = None, status: str = "", q: str = "",
             page: int = 1, page_size: int = 50) -> dict[str, Any]:
    page = max(int(page or 1), 1)
    page_size = min(max(int(page_size or 50), 1), 500)
    effective_network = network or ""
    if subnet_id:
        srow = db.query_one("SELECT * FROM ip_subnets WHERE id = ?", (subnet_id,))
        if not srow:
            raise ValueError("网段不存在")
        subnets = [srow]
        effective_network = srow["network_name"]
    else:
        subnets = db.query(
            "SELECT * FROM ip_subnets WHERE enabled = 1" + (" AND network_name = ?" if effective_network else "") + " ORDER BY network_name, id",
            (effective_network,) if effective_network else (),
        )
    obs = observed_map(effective_network or None)
    bindings = observed_bindings(effective_network or None)
    auto_gw = detected_gateways(effective_network or None)
    auto_res = auto_reserved_ips(effective_network or None)
    vlan_segs = _vlan_segments(auto_gw)
    ledger = db.query("SELECT * FROM ip_addresses" + (" WHERE network_name = ?" if effective_network else ""),
                      (effective_network,) if effective_network else ())
    ledger_map = {(r["network_name"], r["ip_address"]): r for r in ledger}
    conflict_rows = compute_conflicts(effective_network or None)
    conflict_map: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for c in conflict_rows:
        conflict_map.setdefault((c["network_name"], c["ip_address"]), []).append(c)
    entries: list[dict[str, Any]] = []
    selected_keys: set[tuple[str, str]] = set()
    for srow in subnets:
        try:
            net = ipaddress.ip_network(srow["cidr"], strict=False)
        except ValueError:
            continue
        reserved = _reserved_set(net, srow.get("gateway") or "", srow.get("reserved_ranges") or "")
        gateway = (srow.get("gateway") or "").strip()
        for ip_obj in net.hosts():
            ip = str(ip_obj)
            key = (srow["network_name"], ip)
            selected_keys.add(key)
            row = ledger_map.get(key)
            entry = _entry_from_row(row, srow, srow["network_name"], ip)
            _attach_observed(entry, obs)
            if entry["status"] == STATUS_FREE and ip in reserved:
                entry["status"] = STATUS_RESERVED
                entry["status_label"] = STATUS_LABELS[STATUS_RESERVED]
                entry["ledger_status"] = STATUS_RESERVED
                entry["source"] = "auto"
                entry["source_label"] = SOURCE_LABELS["auto"]
                entry["purpose"] = entry["purpose"] or ("网关地址" if ip == gateway else "网段保留地址")
                entry["_from_range"] = True
            entries.append(entry)
    if not subnet_id:
        for r in ledger:
            key = (r["network_name"], r["ip_address"])
            if key in selected_keys:
                continue
            if effective_network and r["network_name"] != effective_network:
                continue
            if r["status"] == STATUS_FREE and not (r.get("observed_mac") or r.get("observed_hostname")):
                continue
            subnet = None
            if r.get("subnet_id"):
                srow = db.query_one("SELECT * FROM ip_subnets WHERE id = ?", (r["subnet_id"],))
                subnet = srow
            entry = _entry_from_row(r, subnet, r["network_name"], r["ip_address"])
            _attach_observed(entry, obs)
            entries.append(entry)
    for e in entries:
        _apply_binding_state(e, bindings)
        _apply_auto_infra_state(e, auto_gw, auto_res)
        _apply_vlan_segment_state(e, vlan_segs)
        for c in conflict_map.get((e["network_name"], e["ip_address"]), []):
            e["conflict_types"].append(c["type"])
            e["conflict_messages"].append(c["message"])
        e["has_conflict"] = bool(e["conflict_types"])
    if status:
        if status == "conflict":
            entries = [e for e in entries if e["has_conflict"]]
        else:
            entries = [e for e in entries if e["status"] == status]
    keyword = (q or "").strip().lower()
    if keyword:
        def match(e: dict[str, Any]) -> bool:
            vals = [
                e["ip_address"], e["mac_address"], e["mac_display"], e["hostname"], e["owner"], e["org"],
                e["phone"], e["purpose"], e["note"], e["observed_mac"], e["observed_hostname"],
                e["subnet_name"], e["subnet_cidr"],
            ]
            return any(keyword in str(v or "").lower() for v in vals)
        entries = [e for e in entries if match(e)]

    def sort_key(e: dict[str, Any]):
        try:
            return (e["network_name"], int(ipaddress.IPv4Address(e["ip_address"])))
        except ValueError:
            return (e["network_name"], 0)

    entries.sort(key=sort_key)
    total = len(entries)
    start = (page - 1) * page_size
    items = entries[start:start + page_size]
    for it in items:
        it.pop("_from_range", None)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def expiring_ips(days: int = 30, network: str = "") -> dict[str, Any]:
    """列出临期/已过期的分配与保留地址，并给出续用或回收建议。"""
    days = max(0, min(int(days or 30), 365))
    limit = (datetime.datetime.now() + datetime.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    sql = "SELECT * FROM ip_addresses WHERE COALESCE(expires_at, '') <> '' AND expires_at <= ?"
    params: list[Any] = [limit]
    if network:
        sql += " AND network_name = ?"
        params.append(network)
    rows = db.query(sql + " ORDER BY expires_at", params)
    items: list[dict[str, Any]] = []
    counts = {"expired": 0, "expiring": 0}
    for r in rows:
        if r["status"] not in (STATUS_ALLOCATED, STATUS_RESERVED):
            continue
        info, _ = _find_covering(r["network_name"], r["ip_address"])
        entry = _entry_from_row(r, info["row"] if info else None, r["network_name"], r["ip_address"])
        if entry["expired"]:
            counts["expired"] += 1
            entry["suggestion"] = "已过期，建议确认后回收"
        else:
            counts["expiring"] += 1
            entry["suggestion"] = "即将到期，建议确认是否续用"
        items.append(entry)
    return {"items": items, "total": len(items), "days": days, **counts}


def get_ip_detail(ip_id: int) -> dict[str, Any]:
    row = db.query_one("SELECT * FROM ip_addresses WHERE id = ?", (ip_id,))
    if not row:
        raise ValueError("IP 记录不存在")
    subnet = db.query_one("SELECT * FROM ip_subnets WHERE id = ?", (row["subnet_id"],)) if row.get("subnet_id") else None
    entry = _entry_from_row(row, subnet, row["network_name"], row["ip_address"])
    _attach_observed(entry, observed_map(row["network_name"]))
    _apply_binding_state(entry, observed_bindings(row["network_name"]))
    auto_gw = detected_gateways(row["network_name"])
    _apply_auto_infra_state(entry, auto_gw, auto_reserved_ips(row["network_name"]))
    _apply_vlan_segment_state(entry, _vlan_segments(auto_gw))
    for c in compute_conflicts(row["network_name"]):
        if c["ip_address"] == row["ip_address"]:
            entry["conflict_types"].append(c["type"])
            entry["conflict_messages"].append(c["message"])
    entry["has_conflict"] = bool(entry["conflict_types"])
    history = db.query("SELECT * FROM ip_history WHERE ip_address_id = ? ORDER BY id DESC LIMIT 100", (ip_id,))
    request = None
    if row.get("request_id"):
        request = db.query_one(
            "SELECT id, requester_name, requester_username, request_type, network_name, subnet, quantity, ip_address, mac_address, purpose, status, review_note, created_at FROM network_requests WHERE id = ?",
            (row["request_id"],),
        )
    return {"ip": entry, "history": history, "request": request}


# ================= IP 生命周期操作 =================
def _get_row(ip_id: int) -> dict[str, Any]:
    row = db.query_one("SELECT * FROM ip_addresses WHERE id = ?", (ip_id,))
    if not row:
        raise ValueError("IP 记录不存在")
    return row


def _find_covering(network: str, ip: str) -> tuple[dict[str, Any] | None, bool]:
    """返回 (覆盖该 IP 的启用网段 info 或 None, 该网络是否存在启用网段)。"""
    infos = _enabled_infos(network)
    if not infos:
        return None, False
    return _find_info(network, ip, infos), True


def _validate_usable_ip(network: str, ip: str, action: str = "分配",
                        allow_out_of_subnet: bool = False) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    ip = (ip or "").strip()
    if not is_valid_ipv4(ip):
        raise ValueError("IP 地址格式不正确")
    info, has_subnets = _find_covering(network, ip)
    if has_subnets and not info:
        if allow_out_of_subnet:
            # 批量导入场景：不在已配置网段内的 IP 允许导入（不归属网段），仅做提醒
            return None, None
        raise ValueError("该 IP 不在已配置的网段内")
    if info and ip in info["reserved"]:
        kind = "网关地址" if ip == info["gateway"] else "网段保留地址"
        raise ValueError(f"该 IP 为{kind}，不能{action}")
    if network and (network, ip) in detected_gateways(network):
        raise ValueError(f"该 IP 为 VLAN 接口子网网关地址，不能{action}")
    if network and (network, ip) in auto_reserved_ips(network):
        raise ValueError(f"该 IP 为 VLAN 接口子网保留地址（网络/广播），不能{action}")
    return info, info["row"] if info else None


@serialized
def allocate_ip(network_name: str, ip_address: str, *, mac_address: str = "", hostname: str = "",
                owner: str = "", org: str = "", phone: str = "", purpose: str = "", note: str = "",
                source: str = "manual", request_id: int | None = None, operator: str = "",
                history_detail: str = "", allow_out_of_subnet: bool = False,
                assign_status: str = STATUS_ALLOCATED, expires_at: str = "") -> dict[str, Any]:
    network = (network_name or "").strip()
    ip = (ip_address or "").strip()
    if not _network_exists(network):
        raise ValueError("网络不存在")
    # 分配状态默认“已分配”；导入台账时仅登记为参考（registered），占用与否以快照为准
    if assign_status not in (STATUS_ALLOCATED, STATUS_REGISTERED):
        assign_status = STATUS_ALLOCATED
    _, subnet = _validate_usable_ip(network, ip, "登记" if assign_status == STATUS_REGISTERED else "分配",
                                    allow_out_of_subnet=allow_out_of_subnet)
    mac = normalize_mac(mac_address) if mac_address else ""
    if mac_address and not mac:
        raise ValueError("MAC 地址格式不正确")
    existing = db.query_one("SELECT * FROM ip_addresses WHERE network_name = ? AND ip_address = ?", (network, ip))
    if existing:
        if existing["status"] == STATUS_ALLOCATED:
            raise ValueError(f"该 IP 已被分配（使用人：{existing.get('owner') or '-'}）")
        if existing["status"] == STATUS_RESERVED:
            raise ValueError("该 IP 已被保留，请先释放后再分配")
    now = _now()
    expiry = _norm_expiry(expires_at)
    old_owner = (existing or {}).get("owner") or ""
    with db.session() as conn:
        if existing:
            cur = conn.execute(
                """UPDATE ip_addresses SET subnet_id=?, status=?, mac_address=?, hostname=?, owner=?, org=?, phone=?,
                   purpose=?, source=?, request_id=?, note=?, assigned_at=?, released_at='', expires_at=?,
                   updated_by=?, updated_at=?
                   WHERE id=? AND status NOT IN (?,?)""",
                (subnet["id"] if subnet else existing.get("subnet_id"), assign_status, mac, hostname.strip(),
                 owner.strip(), org.strip(), phone.strip(), purpose.strip(), source, request_id, note.strip(),
                 now, expiry, operator, now, existing["id"], STATUS_ALLOCATED, STATUS_RESERVED),
            )
            if cur.rowcount == 0:
                raise ValueError("该 IP 状态已变化，请刷新后重试")
            row_id = existing["id"]
        else:
            cur = conn.execute(
                """INSERT INTO ip_addresses(network_name, subnet_id, ip_address, status, mac_address, hostname, owner,
                   org, phone, purpose, source, request_id, note, assigned_at, expires_at, updated_by, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (network, subnet["id"] if subnet else None, ip, assign_status, mac, hostname.strip(),
                 owner.strip(), org.strip(), phone.strip(), purpose.strip(), source, request_id, note.strip(),
                 now, expiry, operator, now, now),
            )
            row_id = cur.lastrowid
        if history_detail:
            detail = history_detail
        elif assign_status == STATUS_REGISTERED:
            detail = f"登记参考：{owner.strip() or '未填写'}" + (f"（MAC {format_mac(mac)}）" if mac else "") + f"，来源：{SOURCE_LABELS.get(source, source)}"
        else:
            detail = f"分配给 {owner.strip() or '未填写'}" + (f"（MAC {format_mac(mac)}）" if mac else "") + f"，来源：{SOURCE_LABELS.get(source, source)}"
        _log(conn, row_id, network, ip, "register" if assign_status == STATUS_REGISTERED else "allocate", detail, operator)
        sync_mapping_from_ledger(
            conn, network, ip, mac_address=mac, owner=owner.strip(), org=org.strip(),
            phone=phone.strip(), note=note.strip(), operator=operator, now=now,
        )
    entry = _entry_from_row(_get_row(row_id), subnet, network, ip)
    _emit_ip_event("allocate" if assign_status == STATUS_ALLOCATED else "register", entry, operator)
    return entry


@serialized
def reserve_ip(network_name: str, ip_address: str, *, owner: str = "", org: str = "", purpose: str = "",
               note: str = "", operator: str = "", expires_at: str = "") -> dict[str, Any]:
    network = (network_name or "").strip()
    ip = (ip_address or "").strip()
    if not _network_exists(network):
        raise ValueError("网络不存在")
    _, subnet = _validate_usable_ip(network, ip, "保留")
    existing = db.query_one("SELECT * FROM ip_addresses WHERE network_name = ? AND ip_address = ?", (network, ip))
    if existing:
        if existing["status"] == STATUS_ALLOCATED:
            raise ValueError(f"该 IP 已被分配（使用人：{existing.get('owner') or '-'}）")
        if existing["status"] == STATUS_RESERVED:
            raise ValueError("该 IP 已是保留状态")
    now = _now()
    expiry = _norm_expiry(expires_at)
    with db.session() as conn:
        if existing:
            cur = conn.execute(
                """UPDATE ip_addresses SET subnet_id=?, status=?, mac_address='', hostname='', owner=?, org=?, phone='',
                   purpose=?, source='manual', request_id=NULL, note=?, assigned_at=?, expires_at=?, updated_by=?, updated_at=?
                   WHERE id=? AND status NOT IN (?,?)""",
                (subnet["id"] if subnet else existing.get("subnet_id"), STATUS_RESERVED, owner.strip(), org.strip(),
                 purpose.strip(), note.strip(), now, expiry, operator, now, existing["id"],
                 STATUS_ALLOCATED, STATUS_RESERVED),
            )
            if cur.rowcount == 0:
                raise ValueError("该 IP 状态已变化，请刷新后重试")
            row_id = existing["id"]
        else:
            cur = conn.execute(
                """INSERT INTO ip_addresses(network_name, subnet_id, ip_address, status, owner, org, purpose, source,
                   note, assigned_at, expires_at, updated_by, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (network, subnet["id"] if subnet else None, ip, STATUS_RESERVED, owner.strip(), org.strip(),
                 purpose.strip(), "manual", note.strip(), now, expiry, operator, now, now),
            )
            row_id = cur.lastrowid
        _log(conn, row_id, network, ip, "reserve", f"保留：{purpose.strip() or purpose or '未填写用途'}", operator)
        sync_mapping_from_ledger(
            conn, network, ip, mac_address="", owner=owner.strip(), org=org.strip(),
            phone="", note=note.strip(), operator=operator, now=now,
        )
    entry = _entry_from_row(_get_row(row_id), subnet, network, ip)
    _emit_ip_event("reserve", entry, operator)
    return entry


@serialized
def release_ip(ip_id: int, operator: str = "", detail: str = "") -> dict[str, Any]:
    row = _get_row(ip_id)
    if row["status"] == STATUS_FREE:
        raise ValueError("该 IP 已是空闲状态")
    gateway_auto = row["status"] == STATUS_RESERVED and row.get("note") == "自动保留的网关地址"
    if gateway_auto:
        raise ValueError("网关地址由网段自动保留，如需释放请先修改网段网关")
    info, _ = _find_covering(row["network_name"], row["ip_address"])
    has_obs = bool(row.get("observed_mac") or row.get("observed_hostname"))
    new_status = STATUS_OBSERVED if has_obs else STATUS_FREE
    now = _now()
    old_detail = (
        f"释放（原状态：{STATUS_LABELS.get(row['status'], row['status'])}；原使用人：{row.get('owner') or '-'}；"
        f"原 MAC：{format_mac(row['mac_address']) if row.get('mac_address') else '-'}）"
    )
    with db.session() as conn:
        conn.execute(
            """UPDATE ip_addresses SET status=?, mac_address='', hostname='', owner='', org='', phone='', purpose='',
               request_id=NULL, note='', assigned_at='', released_at=?, expires_at='', updated_by=?, updated_at=?
               WHERE id=?""",
            (new_status, now, operator, now, ip_id),
        )
        _log(conn, ip_id, row["network_name"], row["ip_address"], "release", detail or old_detail, operator)
        # 释放后清空对应关系表中的使用者信息，避免终端追踪仍显示旧使用人
        sync_mapping_from_ledger(conn, row["network_name"], row["ip_address"], operator=operator, now=now)
    entry = _entry_from_row(_get_row(ip_id), info["row"] if info else None, row["network_name"], row["ip_address"])
    _emit_ip_event("release", entry, operator)
    return entry


def _bind_row(row: dict[str, Any], mac_address: str, operator: str, detail: str = "") -> dict[str, Any]:
    mac = normalize_mac(mac_address)
    if not mac:
        raise ValueError("MAC 地址格式不正确")
    if row["status"] == STATUS_FREE:
        raise ValueError("该 IP 当前为空闲状态，请先分配或保留后再绑定 MAC")
    now = _now()
    with db.session() as conn:
        conn.execute("UPDATE ip_addresses SET mac_address=?, conflict_ack='', updated_by=?, updated_at=? WHERE id=?",
                     (mac, operator, now, row["id"]))
        _log(conn, row["id"], row["network_name"], row["ip_address"], "bind",
             detail or f"绑定 MAC {format_mac(mac)}", operator)
        sync_mapping_from_ledger(
            conn, row["network_name"], row["ip_address"], mac_address=mac,
            owner=row.get("owner") or "", org=row.get("org") or "", phone=row.get("phone") or "",
            note=row.get("note") or "", operator=operator, now=now,
        )
    info, _ = _find_covering(row["network_name"], row["ip_address"])
    return _entry_from_row(_get_row(row["id"]), info["row"] if info else None, row["network_name"], row["ip_address"])


@serialized
def bind_mac(ip_id: int, mac_address: str, operator: str = "") -> dict[str, Any]:
    return _bind_row(_get_row(ip_id), mac_address, operator)


@serialized
def unbind_mac(ip_id: int, operator: str = "") -> dict[str, Any]:
    row = _get_row(ip_id)
    if not row.get("mac_address"):
        raise ValueError("该 IP 未登记 MAC")
    old_mac = row["mac_address"]
    now = _now()
    with db.session() as conn:
        conn.execute("UPDATE ip_addresses SET mac_address='', conflict_ack='', updated_by=?, updated_at=? WHERE id=?",
                     (operator, now, ip_id))
        _log(conn, ip_id, row["network_name"], row["ip_address"], "unbind",
             f"解绑 MAC {format_mac(old_mac)}", operator)
        sync_mapping_from_ledger(
            conn, row["network_name"], row["ip_address"], mac_address="",
            owner=row.get("owner") or "", org=row.get("org") or "", phone=row.get("phone") or "",
            note=row.get("note") or "", operator=operator, now=now,
        )
    info, _ = _find_covering(row["network_name"], row["ip_address"])
    return _entry_from_row(_get_row(ip_id), info["row"] if info else None, row["network_name"], row["ip_address"])


def update_ip(ip_id: int, payload: dict[str, Any], operator: str = "") -> dict[str, Any]:
    row = _get_row(ip_id)
    if row["status"] == STATUS_FREE:
        raise ValueError("空闲 IP 无需编辑，请先分配或保留")
    fields = {
        "hostname": ("主机名", "hostname"), "owner": ("使用人", "owner"), "org": ("单位", "org"),
        "phone": ("电话", "phone"), "purpose": ("用途", "purpose"), "note": ("备注", "note"),
    }
    updates: dict[str, Any] = {}
    changes: list[str] = []
    for key, (label, col) in fields.items():
        if key in payload:
            val = (payload.get(key) or "").strip()
            if val != (row.get(col) or ""):
                updates[col] = val
                changes.append(f"{label}：{row.get(col) or '-'} → {val or '-'}")
    if "expires_at" in payload:
        expiry = _norm_expiry(payload.get("expires_at") or "")
        if expiry != (row.get("expires_at") or ""):
            updates["expires_at"] = expiry
            changes.append(f"到期时间：{row.get('expires_at') or '-'} → {expiry or '-'}")
    if "mac_address" in payload:
        raw = (payload.get("mac_address") or "").strip()
        mac = normalize_mac(raw) if raw else ""
        if raw and not mac:
            raise ValueError("MAC 地址格式不正确")
        if mac != (row.get("mac_address") or ""):
            updates["mac_address"] = mac
            updates["conflict_ack"] = ""
            changes.append(f"MAC：{format_mac(row['mac_address']) if row.get('mac_address') else '-'} → {format_mac(mac) if mac else '-'}")
    if not updates:
        info, _ = _find_covering(row["network_name"], row["ip_address"])
        return _entry_from_row(row, info["row"] if info else None, row["network_name"], row["ip_address"])
    now = _now()
    sets = ", ".join(f"{k}=?" for k in updates) + ", updated_by=?, updated_at=?"
    params = list(updates.values()) + [operator, now, ip_id]
    with db.session() as conn:
        conn.execute(f"UPDATE ip_addresses SET {sets} WHERE id = ?", params)
        _log(conn, ip_id, row["network_name"], row["ip_address"], "update", "修改台账：" + "；".join(changes), operator)
        merged = {k: updates.get(k, row.get(k) or "") for k in ("mac_address", "owner", "org", "phone", "note")}
        sync_mapping_from_ledger(
            conn, row["network_name"], row["ip_address"],
            mac_address=merged["mac_address"] or "", owner=merged["owner"] or "", org=merged["org"] or "",
            phone=merged["phone"] or "", note=merged["note"] or "", operator=operator, now=now,
        )
    info, _ = _find_covering(row["network_name"], row["ip_address"])
    return _entry_from_row(_get_row(ip_id), info["row"] if info else None, row["network_name"], row["ip_address"])


# ================= 与网络申请联动 =================
def ip_availability_for_request(network: str, ip: str) -> None:
    _, subnet = _validate_usable_ip(network, ip, "申请")
    row = db.query_one("SELECT * FROM ip_addresses WHERE network_name = ? AND ip_address = ?", (network, ip.strip()))
    if row:
        if row["status"] == STATUS_ALLOCATED:
            raise ValueError(f"该 IP 已被分配（使用人：{row.get('owner') or '-'}）")
        if row["status"] == STATUS_REGISTERED:
            raise ValueError(f"该 IP 已在台账中登记（使用人：{row.get('owner') or '-'}），请更换 IP 或先清理登记")
        if row["status"] == STATUS_RESERVED:
            raise ValueError("该 IP 已保留，不能申请")
        if row["status"] == STATUS_OBSERVED:
            raise ValueError("快照显示该 IP 正在使用，请更换空闲 IP")


@serialized
def bind_for_request(network: str, ip: str, mac: str, *, requester: dict[str, Any], request_id: int,
                     operator: str = "") -> dict[str, Any]:
    row = db.query_one("SELECT * FROM ip_addresses WHERE network_name = ? AND ip_address = ?", (network, ip.strip()))
    owner = requester.get("name") or requester.get("requester_name") or ""
    org = requester.get("org") or requester.get("requester_org") or ""
    phone = requester.get("phone") or requester.get("requester_phone") or ""
    purpose = f"网络申请 #{request_id}"
    if not row or row["status"] in (STATUS_FREE, STATUS_OBSERVED):
        hostname = (row or {}).get("hostname") or (row or {}).get("observed_hostname") or ""
        return allocate_ip(
            network, ip, mac_address=mac, hostname=hostname, owner=owner, org=org, phone=phone,
            purpose=purpose, source="request", request_id=request_id, operator=operator,
            history_detail=f"网络申请 #{request_id} 绑定 MAC {format_mac(normalize_mac(mac))}",
        )
    if row["status"] == STATUS_RESERVED:
        raise ValueError(f"IP {ip} 当前为保留状态，无法绑定")
    return _bind_row(row, mac, operator, detail=f"网络申请 #{request_id} 绑定 MAC {format_mac(normalize_mac(mac))}")


@serialized
def unbind_for_request(network: str, ip: str = "", mac: str = "", *, request_id: int = 0,
                       operator: str = "") -> dict[str, Any]:
    row = None
    if ip:
        row = db.query_one("SELECT * FROM ip_addresses WHERE network_name = ? AND ip_address = ?", (network, ip.strip()))
    elif mac:
        norm = normalize_mac(mac)
        if norm:
            row = db.query_one(
                "SELECT * FROM ip_addresses WHERE network_name = ? AND mac_address = ? AND status IN (?,?,?) ORDER BY id DESC LIMIT 1",
                (network, norm, STATUS_ALLOCATED, STATUS_RESERVED, STATUS_OBSERVED),
            )
    if not row:
        raise ValueError("IP 地址台账中不存在该记录，无法解绑")
    if not row.get("mac_address"):
        raise ValueError(f"IP {row['ip_address']} 未登记 MAC，无需解绑")
    old_mac = row["mac_address"]
    now = _now()
    with db.session() as conn:
        conn.execute("UPDATE ip_addresses SET mac_address='', updated_by=?, updated_at=? WHERE id=?",
                     (operator, now, row["id"]))
        _log(conn, row["id"], row["network_name"], row["ip_address"], "unbind",
             f"网络申请 #{request_id} 解绑 MAC {format_mac(old_mac)}", operator)
        sync_mapping_from_ledger(
            conn, row["network_name"], row["ip_address"], mac_address="",
            owner=row.get("owner") or "", org=row.get("org") or "", phone=row.get("phone") or "",
            note=row.get("note") or "", operator=operator, now=now,
        )
    info, _ = _find_covering(row["network_name"], row["ip_address"])
    return _entry_from_row(_get_row(row["id"]), info["row"] if info else None, row["network_name"], row["ip_address"])


# ================= 空闲推荐辅助 =================
def used_ips(network: str) -> set[str]:
    used: set[str] = set()
    for r in db.query("SELECT ip_address, status FROM ip_addresses WHERE network_name = ?", (network,)):
        if r["status"] != STATUS_FREE and is_valid_ipv4(r["ip_address"]):
            used.add(r["ip_address"])
    for (net, ip), _ in observed_map(network).items():
        if net == network:
            used.add(ip)
    return used


def reserved_ips_in(network: str, target_net: ipaddress.IPv4Network) -> set[str]:
    res: set[str] = set()
    for info in _enabled_infos(network):
        if info["row"]["network_name"] != network:
            continue
        if info["net"].overlaps(target_net):
            for ip in info["reserved"]:
                try:
                    if ipaddress.IPv4Address(ip) in target_net:
                        res.add(ip)
                except ValueError:
                    continue
    return res


def suggest_free_ips(network: str, subnet: str = "", count: int = 5) -> dict[str, Any]:
    if not network or not _network_exists(network):
        raise ValueError("网络不存在")
    count = max(1, min(int(count or 5), 20))
    used = used_ips(network)
    subnet = (subnet or "").strip()
    if not subnet:
        configured = [i for i in _enabled_infos(network) if i["row"]["network_name"] == network]
        if configured:
            subnet = configured[0]["row"]["cidr"]
        else:
            freq: dict[str, int] = {}
            for ip in used:
                if not is_valid_ipv4(ip):
                    continue
                parts = ip.split(".")
                net24 = f"{parts[0]}.{parts[1]}.{parts[2]}.0/24"
                freq[net24] = freq.get(net24, 0) + 1
            if not freq:
                raise ValueError("请填写要查询的网段，例如 192.168.1.0/24")
            subnet = max(freq.items(), key=lambda kv: kv[1])[0]
    try:
        net = ipaddress.ip_network(subnet, strict=False)
    except ValueError as exc:
        raise ValueError("网段格式不正确，例如 192.168.1.0/24") from exc
    if net.version != 4:
        raise ValueError("仅支持 IPv4 网段")
    if net.prefixlen < 20:
        raise ValueError("网段范围过大，请填写 /20 及以上精度的子网")
    excluded = used | reserved_ips_in(network, net)
    hosts = list(net.hosts())
    if len(hosts) > MAX_HOSTS:
        raise ValueError("网段主机数过多，请缩小网段")
    free: list[str] = []
    used_in_subnet = 0
    for h in hosts:
        ip = str(h)
        if ip in excluded:
            used_in_subnet += 1
            continue
        if len(free) < count:
            free.append(ip)
    return {
        "network": network, "subnet": str(net), "total_hosts": len(hosts),
        "used_count": used_in_subnet, "free_ips": free,
        "message": "" if free else "该网段未找到空闲 IP",
    }


# ================= C 段方块视图 =================
TILE_STATES = ("free", "allocated", "observed", "registered", "disabled", "reserved", "gateway", "conflict")
_CONFLICT_TILE_TYPES = {"mac_mismatch", "multi_mac", "gateway_in_use", "out_of_subnet", "observed_on_free"}


def _tile_state(entry: dict[str, Any]) -> str:
    """按真实状态归类方块：冲突优先；是否占用以设备快照观测为准，仅登记未观测的标为 registered。"""
    types = set(entry.get("conflict_types") or [])
    if types & _CONFLICT_TILE_TYPES:
        return "conflict"
    st = entry.get("status")
    if st == STATUS_DISABLED:
        return "disabled"
    observed = bool(entry.get("observed_mac") or entry.get("observed_hostname"))
    if st == STATUS_ALLOCATED:
        return "allocated"
    if st == STATUS_REGISTERED:
        # 登记（导入参考）只有快照观测到才视为已分配/占用
        return "allocated" if observed else "registered"
    if st == STATUS_OBSERVED:
        return "observed"
    if st == STATUS_RESERVED:
        is_gw = bool(
            entry.get("is_gateway")
            or (entry.get("subnet_gateway") and entry.get("ip_address") == entry.get("subnet_gateway"))
            or (entry.get("source") == "auto" and "网关" in (entry.get("purpose") or ""))
        )
        return "gateway" if is_gw else "reserved"
    if observed:
        return "observed"
    return "free"


def ip_grid(network: str = "", subnet_id: int | None = None) -> dict[str, Any]:
    """以 C 段（/24）为单位分组的 IP 方块视图数据。"""
    items: list[dict[str, Any]] = []
    page = 1
    while True:
        res = list_ips(network=network, subnet_id=subnet_id, status="", q="", page=page, page_size=500)
        batch = res.get("items") or []
        items.extend(batch)
        if not batch or len(items) >= int(res.get("total") or 0):
            break
        page += 1
    # 补齐配置网段的网络地址与广播地址（hosts() 默认排除，会导致 C 段方块缺角），按保留地址展示
    seen_keys = {(e["network_name"], e["ip_address"]) for e in items}
    subnet_sql = "SELECT * FROM ip_subnets WHERE enabled = 1"
    sub_params: list[Any] = []
    if subnet_id:
        subnet_sql += " AND id = ?"
        sub_params.append(subnet_id)
    elif network:
        subnet_sql += " AND network_name = ?"
        sub_params.append(network)
    for srow in db.query(subnet_sql, sub_params):
        try:
            net = ipaddress.ip_network(srow["cidr"], strict=False)
        except ValueError:
            continue
        if net.prefixlen > 30:
            continue
        for ip_obj, label in ((net.network_address, "网段网络地址（保留）"),
                              (net.broadcast_address, "网段广播地址（保留）")):
            ip = str(ip_obj)
            key = (srow["network_name"], ip)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            entry = _entry_from_row(None, srow, srow["network_name"], ip)
            entry["status"] = STATUS_RESERVED
            entry["status_label"] = STATUS_LABELS[STATUS_RESERVED]
            entry["ledger_status"] = STATUS_RESERVED
            entry["source"] = "auto"
            entry["source_label"] = SOURCE_LABELS["auto"]
            entry["purpose"] = label
            items.append(entry)
    groups_map: dict[tuple[str, str], dict[str, Any]] = {}
    for e in items:
        parts = str(e.get("ip_address") or "").split(".")
        if len(parts) != 4:
            continue
        try:
            octet = int(parts[3])
        except ValueError:
            continue
        # 不丢弃 .0/.255：当配置网段大于 /24（如 /21）时，中间 C 段的 .0/.255 是合法主机地址
        cseg = f"{parts[0]}.{parts[1]}.{parts[2]}.0/24"
        netname = e["network_name"]
        key = (netname, cseg)
        g = groups_map.get(key)
        if not g:
            g = {"network_name": netname, "c_segment": cseg, "ips": [],
                 "counts": {s: 0 for s in TILE_STATES}, "subnets": []}
            groups_map[key] = g
        is_gateway = bool(
            (e.get("subnet_gateway") and e.get("ip_address") == e.get("subnet_gateway"))
            or (e.get("source") == "auto" and "网关" in (e.get("purpose") or ""))
        )
        tile_state = _tile_state({**e, "is_gateway": is_gateway})
        tile = {**e, "octet": octet, "tile_state": tile_state, "is_gateway": is_gateway}
        g["ips"].append(tile)
        g["counts"][tile_state] = g["counts"].get(tile_state, 0) + 1
        sid = e.get("subnet_id")
        if sid and not any(x["id"] == sid for x in g["subnets"]):
            g["subnets"].append({"id": sid, "name": e.get("subnet_name") or "", "cidr": e.get("subnet_cidr") or ""})
    groups = list(groups_map.values())
    for g in groups:
        g["ips"].sort(key=lambda x: x["octet"])
        g["total"] = len(g["ips"])

    def _seg_key(g: dict[str, Any]):
        try:
            return (g["network_name"], int(ipaddress.IPv4Address(g["c_segment"].split("/")[0])))
        except ValueError:
            return (g["network_name"], 0)

    groups.sort(key=_seg_key)
    totals: dict[str, int] = {"groups": len(groups), "ips": sum(g["total"] for g in groups)}
    for s in TILE_STATES:
        totals[s] = sum(g["counts"].get(s, 0) for g in groups)
    return {"groups": groups, "totals": totals}


# ================= 导入导出 =================
def import_csv(subnet_id: int, csv_text: str, operator: str = "") -> dict[str, Any]:
    subnet = db.query_one("SELECT * FROM ip_subnets WHERE id = ?", (subnet_id,))
    if not subnet:
        raise ValueError("网段不存在")
    data_rows, header_map, has_header = parse_table(csv_text)
    if header_map is None:
        # 无表头固定列顺序：ip,mac,hostname,owner,org,purpose,note
        col_map = {"ip": 0, "mac": 1, "hostname": 2, "owner": 3, "org": 4, "purpose": 5, "note": 6}
    else:
        col_map = header_map
    if "ip" not in col_map:
        raise ValueError("表头缺少 IP 列（支持：IP地址、IP）")
    col_present = set(col_map.keys())
    network = subnet["network_name"]
    imported = updated = skipped = 0
    errors: list[str] = []
    warnings: list[str] = []
    mac_cleared = 0
    out_of_subnet = 0
    mapping_sync: dict[tuple[str, str], dict[str, str]] = {}
    now = _now()

    def record_warnings(idx: int, ip: str, ip_outside: bool, mac_warn: str) -> None:
        nonlocal mac_cleared, out_of_subnet
        if ip_outside:
            out_of_subnet += 1
            warnings.append(f"第 {idx} 行 {ip}：不在已配置的网段内，已导入（未归属网段）")
        if mac_warn:
            mac_cleared += 1
            warnings.append(mac_warn)

    for idx, r in enumerate(data_rows, start=2 if has_header else 1):
        def cell(key: str) -> str:
            n = col_map.get(key)
            if n is None or n >= len(r):
                return ""
            return (r[n] or "").strip()

        ip = cell("ip")
        if not ip:
            errors.append(f"第 {idx} 行：缺少 IP")
            continue
        if not is_valid_ipv4(ip):
            errors.append(f"第 {idx} 行 {ip}：IP 地址格式不正确")
            continue
        # MAC 地址格式不正确时置空后继续导入，仅做提醒
        raw_mac = cell("mac")
        mac_arg = raw_mac
        mac_warn = ""
        if raw_mac and not normalize_mac(raw_mac):
            mac_arg = ""
            mac_warn = f"第 {idx} 行 {ip}：MAC 地址格式不正确（{raw_mac}），已置空后继续导入"
        info, has_subnets = _find_covering(network, ip)
        ip_outside = bool(has_subnets and not info)
        existing = db.query_one(
            "SELECT * FROM ip_addresses WHERE network_name = ? AND ip_address = ?", (network, ip))
        if existing and existing.get("status") == STATUS_RESERVED:
            skipped += 1
            warnings.append(f"第 {idx} 行 {ip}：该 IP 已被保留（网关/保留地址），已跳过")
            continue
        if existing and existing.get("status") in (STATUS_ALLOCATED, STATUS_REGISTERED, STATUS_OBSERVED):
            # 重复导入：更新已有记录的非空字段，不重复新增、不判定失败。
            # 导入记录仅作为参考登记（registered）；手工已分配（allocated）保持原状态。
            updates: dict[str, Any] = {}
            for key, field in (("hostname", "hostname"), ("owner", "owner"), ("org", "org"),
                               ("phone", "phone"), ("purpose", "purpose"), ("note", "note")):
                if key in col_present:
                    val = cell(key)
                    if val:
                        updates[field] = val
            if raw_mac:
                updates["mac_address"] = mac_arg
            if existing.get("status") == STATUS_OBSERVED:
                updates["status"] = STATUS_REGISTERED
            if updates:
                sets = ", ".join(f"{f}=?" for f in updates) + ", source='import', updated_by=?, updated_at=?"
                with db.session() as conn:
                    conn.execute(
                        f"UPDATE ip_addresses SET {sets} WHERE id=?",
                        list(updates.values()) + [operator, now, existing["id"]],
                    )
                    _log(conn, existing["id"], network, ip, "update",
                         f"批量导入更新（使用人：{updates.get('owner') or existing.get('owner') or '-'}）",
                         operator)
            updated += 1
            record_warnings(idx, ip, ip_outside, mac_warn)
            merged = {
                k: updates.get(k, existing.get(k)) or ""
                for k in ("mac_address", "owner", "org", "phone", "note")
            }
            if merged.get("owner") or merged.get("org") or merged.get("phone"):
                mapping_sync[(network, ip)] = merged
            continue
        # 新记录（或空闲记录）：按“参考登记”写入，不直接视为已分配/占用
        try:
            entry = allocate_ip(
                network, ip, mac_address=mac_arg, hostname=cell("hostname"),
                owner=cell("owner"), org=cell("org"), phone=cell("phone"),
                purpose=cell("purpose") or "批量导入", note=cell("note"),
                source="import", operator=operator,
                history_detail=f"批量导入登记参考（网段 {subnet['cidr']}）",
                allow_out_of_subnet=True, assign_status=STATUS_REGISTERED,
            )
        except ValueError as exc:
            errors.append(f"第 {idx} 行 {ip}：{exc}")
            continue
        if existing:
            updated += 1
        else:
            imported += 1
        record_warnings(idx, ip, ip_outside, mac_warn)
        m = {
            "mac_address": entry.get("mac_address") or "", "owner": entry.get("owner") or "",
            "org": entry.get("org") or "", "phone": entry.get("phone") or "", "note": entry.get("note") or "",
        }
        if m["owner"] or m["org"] or m["phone"]:
            mapping_sync[(network, ip)] = m

    # 同步到 IP-使用者对应关系表，使对应关系表可统一展示、编辑与批量维护
    if mapping_sync:
        with db.session() as conn:
            for (net_k, ip_k), m in mapping_sync.items():
                conn.execute(
                    """INSERT INTO ip_user_mappings(network_name, ip_address, mac_address, owner, org, phone,
                       note, source, updated_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,'import',?,?,?)
                       ON CONFLICT(network_name, ip_address) DO UPDATE SET
                       mac_address = CASE WHEN excluded.mac_address <> '' THEN excluded.mac_address ELSE ip_user_mappings.mac_address END,
                       owner = CASE WHEN excluded.owner <> '' THEN excluded.owner ELSE ip_user_mappings.owner END,
                       org = CASE WHEN excluded.org <> '' THEN excluded.org ELSE ip_user_mappings.org END,
                       phone = CASE WHEN excluded.phone <> '' THEN excluded.phone ELSE ip_user_mappings.phone END,
                       note = CASE WHEN excluded.note <> '' THEN excluded.note ELSE ip_user_mappings.note END,
                       source = 'import', updated_by = excluded.updated_by, updated_at = excluded.updated_at""",
                    (net_k, ip_k, m.get("mac_address") or "", m.get("owner") or "", m.get("org") or "",
                     m.get("phone") or "", m.get("note") or "", operator or "", now, now),
                )
    return {
        "total": len(data_rows), "imported": imported, "updated": updated, "skipped": skipped,
        "failed": len(errors), "errors": errors[:100],
        "warnings": warnings[:100], "warning_count": len(warnings),
        "mac_cleared": mac_cleared, "out_of_subnet": out_of_subnet,
    }


def export_csv(network: str = "", subnet_id: int | None = None, status: str = "", q: str = "") -> str:
    data = list_ips(network=network, subnet_id=subnet_id, status=status, q=q, page=1, page_size=500)
    items = data["items"]
    # 超过 500 条时分页导出
    page = 2
    while len(items) < data["total"]:
        chunk = list_ips(network=network, subnet_id=subnet_id, status=status, q=q, page=page, page_size=500)
        if not chunk["items"]:
            break
        items.extend(chunk["items"])
        page += 1
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["网络", "网段", "IP", "状态", "冲突/异常", "登记MAC", "主机名", "使用人", "单位", "电话",
                     "用途", "来源", "关联申请", "观测MAC", "观测主机名", "备注", "更新时间"])
    for e in items:
        writer.writerow([
            e["network_name"], e["subnet_cidr"], e["ip_address"], e["status_label"],
            "；".join(e["conflict_messages"]), e["mac_display"], e["hostname"], e["owner"], e["org"], e["phone"],
            e["purpose"], e["source_label"], e["request_id"] or "", e["observed_mac_display"],
            e["observed_hostname"], e["note"], e["updated_at"],
        ])
    return "\ufeff" + out.getvalue()
