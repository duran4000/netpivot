"""IP-MAC 绑定生效设备检查：解析指定设备 ARP 表时，动态 ARP 表项（未静态绑定）产生告警。"""
from __future__ import annotations

import re
from typing import Any

from .. import db
from ..core import vendor as V
from ..core.normalizer import format_mac, is_valid_ipv4, normalize_mac
from . import alerts as alerts_svc
from . import audit

RULE_KEY = "arp_binding_dynamic"


def _fingerprint(network_name: str, device_ip: str) -> str:
    return f"{network_name}|{RULE_KEY}|{device_ip}"


def dynamic_entries(network_name: str, device_ip: str) -> list[dict[str, Any]]:
    """返回指定设备 ARP 表中的动态表项（type 含 Dynamic，排除无效地址与广播 MAC）。"""
    rows = db.query(
        "SELECT ip_address, mac_address, vlan, interface, type, vpn_instance FROM arp_table "
        "WHERE network_name = ? AND device_ip = ? ORDER BY id", (network_name, device_ip))
    out: list[dict[str, Any]] = []
    for r in rows:
        typ = (r.get("type") or "").strip().lower()
        if "dynamic" not in typ:
            continue
        ip = (r.get("ip_address") or "").strip()
        mac = normalize_mac(r.get("mac_address") or "")
        if not is_valid_ipv4(ip) or not mac or mac == "ffffffffffff":
            continue
        out.append({**r, "ip_address": ip, "mac_address": mac})
    return out


def resolve_device(network_name: str, device_ip: str) -> None:
    if network_name and device_ip:
        alerts_svc.resolve(fingerprint=_fingerprint(network_name, device_ip))


def evaluate_device(network_name: str, device_ip: str) -> dict[str, Any]:
    """检查设备的动态 ARP 表项：仅对“IP-MAC 绑定生效设备”生效，存在动态表项即告警，否则恢复告警。"""
    net = network_name or ""
    ip = (device_ip or "").strip()
    if not net or not ip:
        return {"checked": False, "dynamic": 0}
    fp = _fingerprint(net, ip)
    dev = db.query_one(
        """SELECT d.id, d.name, d.arp_bind_enforce FROM devices d
           JOIN network_devices nd ON nd.device_id = d.id
           JOIN networks n ON n.id = nd.network_id
           WHERE n.name = ? AND d.ip = ? LIMIT 1""", (net, ip))
    if not dev or not int(dev.get("arp_bind_enforce") or 0):
        alerts_svc.resolve(fingerprint=fp)
        return {"checked": False, "dynamic": 0}
    dyn = dynamic_entries(net, ip)
    if not dyn:
        alerts_svc.resolve(fingerprint=fp)
        return {"checked": True, "dynamic": 0}
    name = (dev.get("name") or ip).strip() or ip
    lines: list[str] = []
    for r in dyn[:20]:
        extra = []
        if r.get("vpn_instance"):
            extra.append(f"VPN {r['vpn_instance']}")
        if r.get("vlan"):
            extra.append(f"VLAN {r['vlan']}")
        if r.get("interface"):
            extra.append(str(r["interface"]))
        lines.append(f"- {r['ip_address']} → {r['mac_address']}" + (f"（{'，'.join(extra)}）" if extra else ""))
    if len(dyn) > 20:
        lines.append(f"- ... 其余 {len(dyn) - 20} 条")
    alerts_svc.create(
        net, RULE_KEY, f"IP-MAC 绑定生效设备存在动态 ARP：{name}（{ip}）",
        f"设备 {name}（{ip}）的 ARP 表中存在 {len(dyn)} 条动态表项（未配置静态绑定）：\n" + "\n".join(lines),
        severity="warning", object_type="device", object_id=ip, fingerprint=fp,
    )
    return {"checked": True, "dynamic": len(dyn)}


# ================= 动态 ARP 项绑定为静态 =================
def static_arp_command(vendor: str, ip_address: str, mac_address: str, vpn_instance: str = "") -> str:
    """生成静态 ARP 绑定命令（按厂商语法）。"""
    ip = (ip_address or "").strip()
    mac = normalize_mac(mac_address or "")
    if not is_valid_ipv4(ip) or not mac:
        raise ValueError("IP 或 MAC 格式不正确")
    vpn = (vpn_instance or "").strip()
    if vpn and not re.match(r"^[A-Za-z0-9_.\-]+$", vpn):
        raise ValueError(f"VPN 实例名称不合法：{vpn}")
    vk = V.normalize_vendor(vendor or "huawei")
    if vk in ("huawei", "h3c", "zte"):
        cmd = f"arp static {ip} {format_mac(mac)}"
        return cmd + (f" vpn-instance {vpn}" if vpn else "")
    if vk == "cisco":
        dotted = f"{mac[0:4]}.{mac[4:8]}.{mac[8:12]}"
        return f"arp {ip} {dotted} arpa"
    raise ValueError(f"暂不支持为厂商 {vk or '未知'} 生成静态 ARP 绑定命令")


def _enforce_device(network_name: str, device_ip: str) -> dict[str, Any] | None:
    return db.query_one(
        """SELECT d.id, d.name, d.ip, d.vendor,
                  COALESCE(da.model, '') AS model, COALESCE(da.hostname, '') AS asset_hostname
           FROM devices d
           JOIN network_devices nd ON nd.device_id = d.id
           JOIN networks n ON n.id = nd.network_id
           LEFT JOIN device_assets da ON da.network_name = n.name AND da.device_ip = d.ip
           WHERE n.name = ? AND d.ip = ? AND COALESCE(d.arp_bind_enforce, 0) = 1 LIMIT 1""",
        (network_name, device_ip))


def list_dynamic(network_name: str = "") -> dict[str, Any]:
    """列出 IP-MAC 绑定生效设备上的动态 ARP 表项（用于单个/批量绑定为静态）。"""
    net = (network_name or "").strip()
    devices = db.query(
        """SELECT n.name AS network_name, d.id AS device_id, d.ip AS device_ip, d.name AS device_name,
                  d.vendor, COALESCE(da.model, '') AS model, COALESCE(da.hostname, '') AS asset_hostname
           FROM devices d
           JOIN network_devices nd ON nd.device_id = d.id
           JOIN networks n ON n.id = nd.network_id
           LEFT JOIN device_assets da ON da.network_name = n.name AND da.device_ip = d.ip
           WHERE COALESCE(d.arp_bind_enforce, 0) = 1"""
        + (" AND n.name = ?" if net else "") + " ORDER BY n.name, d.ip",
        (net,) if net else ())
    dev_map = {(r["network_name"], (r["device_ip"] or "").strip()): r for r in devices}
    items: list[dict[str, Any]] = []
    if dev_map:
        sql = ("SELECT id, network_name, device_ip, ip_address, mac_address, vlan, interface, type, vpn_instance "
               "FROM arp_table" + (" WHERE network_name = ?" if net else "") + " ORDER BY id")
        for r in db.query(sql, (net,) if net else ()):
            key = (r["network_name"], (r.get("device_ip") or "").strip())
            dev = dev_map.get(key)
            if not dev:
                continue
            if "dynamic" not in (r.get("type") or "").strip().lower():
                continue
            ip = (r.get("ip_address") or "").strip()
            mac = normalize_mac(r.get("mac_address") or "")
            if not is_valid_ipv4(ip) or not mac or mac == "ffffffffffff":
                continue
            try:
                command = static_arp_command(dev.get("vendor") or "huawei", ip, mac, r.get("vpn_instance") or "")
            except ValueError:
                command = ""
            items.append({
                "id": r["id"], "network_name": r["network_name"], "device_ip": key[1],
                "device_name": (dev.get("device_name") or dev.get("asset_hostname") or key[1]).strip() or key[1],
                "vendor": dev.get("vendor") or "", "model": dev.get("model") or "",
                "ip_address": ip, "mac_address": mac, "mac_display": format_mac(mac),
                "vlan": r.get("vlan") or "", "interface": r.get("interface") or "",
                "vpn_instance": r.get("vpn_instance") or "", "type": r.get("type") or "",
                "command": command,
            })
    items.sort(key=lambda x: (x["network_name"], x["device_ip"],
                              tuple(int(p) for p in x["ip_address"].split("."))))
    counts: dict[tuple[str, str], int] = {}
    for it in items:
        k = (it["network_name"], it["device_ip"])
        counts[k] = counts.get(k, 0) + 1
    dev_list = [{
        "network_name": key[0], "device_ip": key[1],
        "device_name": (dev.get("device_name") or dev.get("asset_hostname") or key[1]).strip() or key[1],
        "vendor": dev.get("vendor") or "", "dynamic_count": counts.get(key, 0),
    } for key, dev in dev_map.items()]
    return {"items": items, "total": len(items), "devices": dev_list}


def _open_connection(network_name: str, device_ip: str, device: dict[str, Any]):
    """连接设备并关闭分页，返回 (conn, vendor_key)。独立函数便于测试替换。"""
    from netmiko import ConnectHandler
    from . import collector

    devs = collector.get_collection_devices(network_name)
    info = next((d for d in devs if (d.get("ip") or "").strip() == device_ip), None)
    if not info:
        raise RuntimeError("设备不存在或不属于该网络")
    username = (info.get("username") or "").strip()
    password = info.get("password") or ""
    if not username:
        raise RuntimeError("设备未配置可用登录凭证")
    protocol = (info.get("protocol") or "telnet").lower()
    vendor_key = V.normalize_vendor(info.get("vendor") or device.get("vendor") or "huawei")
    device_type = V.netmiko_device_type(vendor_key, protocol)
    if info.get("description") and "[generic]" in str(info["description"]).lower():
        device_type = "generic_telnet" if protocol == "telnet" else "generic"
    params: dict[str, Any] = {
        "device_type": device_type, "ip": device_ip, "username": username, "password": password,
        "port": 22 if protocol == "ssh" else 23, "global_delay_factor": 2, "fast_cli": False,
        "banner_timeout": 25, "conn_timeout": 15, "auth_timeout": 20,
    }
    if info.get("secret"):
        params["secret"] = info["secret"]
    conn = ConnectHandler(**params)
    try:
        if info.get("secret"):
            try:
                conn.enable()
            except Exception:  # noqa: BLE001
                pass
        no_paging = V.NO_PAGING_COMMANDS.get(vendor_key)
        if no_paging:
            try:
                conn.send_command_timing(no_paging, read_timeout=10)
            except Exception:  # noqa: BLE001
                pass
    except Exception:
        try:
            conn.disconnect()
        except Exception:  # noqa: BLE001
            pass
        raise
    return conn, vendor_key


def _config_error(output: str) -> str:
    for line in (output or "").splitlines():
        s = line.strip()
        if not s:
            continue
        low = s.lower()
        if (low.startswith(("error:", "unrecognized", "incomplete command", "wrong parameter",
                            "invalid parameter", "unknown command", "% "))
                or "unrecognized command" in low or "error:" in low):
            return s[:200]
    return ""


def _apply_on_device(network_name: str, device_ip: str, device: dict[str, Any],
                     commands: list[str]) -> str:
    conn, vendor_key = _open_connection(network_name, device_ip, device)
    try:
        cmds = list(commands)
        model = (device.get("model") or "").upper()
        # 华为 CloudEngine（VRP8）需要 commit 生效；其他版本无 commit 命令
        if vendor_key == "huawei" and (model.startswith("CE") or "CLOUDENGINE" in model):
            cmds.append("commit")
        output = conn.send_config_set(cmds, read_timeout=60, cmd_verify=False)
    finally:
        try:
            conn.disconnect()
        except Exception:  # noqa: BLE001
            pass
    return output or ""


def bind_dynamic(ids: list[Any], user: dict[str, Any]) -> dict[str, Any]:
    """把选中的动态 ARP 表项在对应设备上绑定为静态 ARP（仅管理员，实际下发到设备）。"""
    if (user or {}).get("role") != "admin":
        raise PermissionError("仅管理员可执行动态 ARP 绑定")
    want: list[int] = []
    for raw in ids or []:
        try:
            val = int(raw)
        except (TypeError, ValueError):
            continue
        if val not in want:
            want.append(val)
    if not want:
        raise ValueError("请选择要绑定的动态 ARP 项")
    if len(want) > 200:
        raise ValueError("单次最多绑定 200 条动态 ARP 项")
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for rid in want:
        row = db.query_one("SELECT * FROM arp_table WHERE id = ?", (rid,))
        if not row:
            raise ValueError(f"ARP 记录 #{rid} 不存在")
        if "dynamic" not in (row.get("type") or "").strip().lower():
            raise ValueError(f"ARP 记录 #{rid}（{row.get('ip_address')}）不是动态表项")
        key = ((row.get("network_name") or ""), (row.get("device_ip") or "").strip())
        groups.setdefault(key, []).append(row)
    results: list[dict[str, Any]] = []
    applied_rows = 0
    for (net_name, device_ip), rows in groups.items():
        device = None
        commands: list[str] = []
        try:
            device = _enforce_device(net_name, device_ip)
            if not device:
                raise RuntimeError("该设备不是 IP-MAC 绑定生效设备或已不在该网络")
            for r in rows:
                commands.append(static_arp_command(
                    device.get("vendor") or "huawei", r.get("ip_address") or "",
                    r.get("mac_address") or "", r.get("vpn_instance") or ""))
            output = _apply_on_device(net_name, device_ip, device, commands)
            err = _config_error(output)
            if err:
                raise RuntimeError(f"设备返回错误：{err}")
            with db.session() as conn:
                for r in rows:
                    conn.execute(
                        "UPDATE arp_table SET type = 'Static' WHERE id = ? AND lower(type) LIKE '%dynamic%'",
                        (r["id"],))
            applied_rows += len(rows)
            try:
                evaluate_device(net_name, device_ip)
            except Exception:  # noqa: BLE001
                pass
            audit.log("绑定动态 ARP", f"{device.get('name') or device_ip}（{device_ip}）",
                      f"网络 {net_name}，绑定 {len(rows)} 条", user)
            results.append({
                "network_name": net_name, "device_ip": device_ip,
                "device_name": device.get("name") or device_ip, "ok": True,
                "applied": len(rows), "commands": commands, "output": output[-4000:], "error": "",
            })
        except Exception as exc:  # noqa: BLE001
            results.append({
                "network_name": net_name, "device_ip": device_ip,
                "device_name": (device or {}).get("name") or device_ip, "ok": False,
                "applied": 0, "commands": commands, "output": "", "error": str(exc),
            })
    failed = sum(1 for r in results if not r["ok"])
    ok_all = failed == 0
    if ok_all:
        message = f"已绑定 {applied_rows} 条动态 ARP 为静态绑定"
    elif applied_rows:
        message = f"部分成功：已绑定 {applied_rows} 条，失败 {failed} 台设备，可复制命令手工执行"
    else:
        message = f"绑定失败（{failed} 台设备）：{results[0]['error'] if results else '未知错误'}"
    return {"ok": ok_all, "applied": applied_rows, "failed": failed,
            "results": results, "message": message}
