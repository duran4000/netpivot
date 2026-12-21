"""资产运维：设备台账 CSV 导入导出、资产生命周期字段与到期提醒。"""
from __future__ import annotations

import csv
import datetime
import io
import ipaddress
import re
from typing import Any

from .. import db
from ..core import vendor as V
from . import alerts as alerts_svc

_CSV_HEADER_MAP = {
    "device_uid": "device_uid", "uid": "device_uid", "设备标识": "device_uid", "设备唯一标识": "device_uid",
    "ip": "ip", "ip地址": "ip", "address": "ip",
    "name": "name", "名称": "name", "主机名": "name", "hostname": "name",
    "alias": "alias", "别名": "alias", "中文名": "alias", "中文名称": "alias", "友好名称": "alias",
    "vendor": "vendor", "厂商": "vendor",
    "device_type": "device_type", "类型": "device_type", "设备类型": "device_type",
    "description": "description", "描述": "description", "备注": "description",
    "network": "network", "网络": "network", "所属网络": "network",
    "is_locked": "is_locked", "锁定": "is_locked", "是否锁定": "is_locked",
    "parent_ip": "parent_ip", "主ip": "parent_ip", "主 ip": "parent_ip", "主设备": "parent_ip",
    "主设备ip": "parent_ip", "主设备 ip": "parent_ip", "所属主设备": "parent_ip", "附属主ip": "parent_ip",
}


def export_devices_csv(network: str = "") -> str:
    sql = """SELECT n.name AS network, d.name, d.alias, d.ip, d.device_uid, d.vendor, d.device_type, d.description, d.is_locked, d.parent_ip
             FROM devices d
             LEFT JOIN network_devices nd ON nd.device_id = d.id
             LEFT JOIN networks n ON n.id = nd.network_id"""
    params: list[Any] = []
    if network:
        sql += " WHERE n.name = ?"
        params.append(network)
    sql += " ORDER BY n.name, d.ip"
    rows = db.query(sql, params)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["network", "device_uid", "name", "alias", "ip", "vendor", "device_type", "description", "is_locked", "parent_ip"])
    for r in rows:
        writer.writerow([r.get("network") or "", r.get("device_uid") or "", r.get("name") or "", r.get("alias") or "",
                         r.get("ip") or "",
                         r.get("vendor") or "", r.get("device_type") or "", r.get("description") or "",
                         1 if r.get("is_locked") else 0, r.get("parent_ip") or ""])
    return "\ufeff" + buf.getvalue()


def import_devices_csv(text: str, default_network: str = "") -> dict[str, Any]:
    """导入设备 CSV（列：ip 必填；name/vendor/device_type/description/network/is_locked 可选）。"""
    raw = (text or "").lstrip("\ufeff")
    if not raw.strip():
        raise ValueError("CSV 内容为空")
    reader = csv.DictReader(io.StringIO(raw))
    if not reader.fieldnames:
        raise ValueError("CSV 缺少表头")
    stats: dict[str, Any] = {"created": 0, "updated": 0, "linked": 0, "networks_created": 0, "errors": []}
    rows = list(reader)
    if len(rows) > 5000:
        raise ValueError("单次导入不超过 5000 行")
    col_map: dict[str, str] = {}
    for f in reader.fieldnames:
        key = _CSV_HEADER_MAP.get((f or "").strip().lower())
        if key:
            col_map[f] = key
    if "ip" not in col_map.values():
        raise ValueError("CSV 表头缺少 ip 列")

    def parse_locked(v: Any) -> int:
        return 1 if str(v or "").strip().lower() in ("1", "true", "yes", "是", "y") else 0

    with db.session() as conn:
        for line_no, row in enumerate(rows, 2):
            data: dict[str, str] = {}
            for col, key in col_map.items():
                val = str(row.get(col) or "").strip()
                if val:
                    data[key] = val
            ip = data.get("ip", "")
            try:
                ipaddress.ip_address(ip)
            except ValueError:
                stats["errors"].append({"line": line_no, "ip": ip, "error": "IP 地址格式不正确"})
                continue
            vendor = V.normalize_vendor(data.get("vendor") or "huawei")
            dtype = data.get("device_type") or "access"
            if dtype not in V.DEVICE_TYPES:
                dtype = "access"
            net_name = data.get("network") or (default_network or "")
            csv_uid = data.get("device_uid") or ""
            if csv_uid and not re.fullmatch(r"[A-Za-z0-9_-]{3,40}", csv_uid):
                stats["errors"].append({"line": line_no, "ip": ip, "error": "device_uid 格式不正确"})
                continue
            parent_ip = (data.get("parent_ip") or "").strip()
            if parent_ip:
                try:
                    ipaddress.ip_address(parent_ip)
                except ValueError:
                    stats["errors"].append({"line": line_no, "ip": ip, "error": f"主 IP {parent_ip} 格式不正确"})
                    continue
                if parent_ip == ip:
                    stats["errors"].append({"line": line_no, "ip": ip, "error": "主 IP 不能与设备自身 IP 相同"})
                    continue
            # 身份匹配优先按不可变 device_uid，其次按 IP；这样 IP / sysname 变化仍更新同一设备
            existing = None
            if csv_uid:
                existing = conn.execute("SELECT id FROM devices WHERE device_uid = ?", (csv_uid,)).fetchone()
            if not existing:
                existing = conn.execute("SELECT id FROM devices WHERE ip = ?", (ip,)).fetchone()
            if existing:
                did = existing["id"]
                updates: list[str] = []
                vals: list[Any] = []
                cur_ip = conn.execute("SELECT ip FROM devices WHERE id = ?", (did,)).fetchone()["ip"]
                if ip != cur_ip:
                    conflict = conn.execute("SELECT id FROM devices WHERE ip = ? AND id <> ?", (ip, did)).fetchone()
                    if conflict:
                        stats["errors"].append({"line": line_no, "ip": ip, "error": "IP 已被其他设备占用"})
                        continue
                    updates.append("ip = ?")
                    vals.append(ip)
                if data.get("name"):
                    updates.append("name = ?")
                    vals.append(data["name"])
                if "alias" in data:
                    updates.append("alias = ?")
                    vals.append(data["alias"][:100])
                if data.get("vendor"):
                    updates.append("vendor = ?")
                    vals.append(vendor)
                if data.get("device_type"):
                    updates.append("device_type = ?")
                    vals.append(dtype)
                if data.get("description"):
                    updates.append("description = ?")
                    vals.append(data["description"])
                if "is_locked" in data:
                    updates.append("is_locked = ?")
                    vals.append(parse_locked(data["is_locked"]))
                if "parent_ip" in data:
                    updates.append("parent_ip = ?")
                    vals.append(parent_ip)
                if updates:
                    conn.execute(f"UPDATE devices SET {', '.join(updates)} WHERE id = ?", vals + [did])
                stats["updated"] += 1
            else:
                uid = csv_uid or db.new_device_uid()
                cur = conn.execute(
                    """INSERT INTO devices(name, alias, ip, device_uid, vendor, credential_id, description, is_locked, device_type, parent_ip)
                       VALUES (?,?,?,?,?,NULL,?,?,?,?)""",
                    (data.get("name") or ip, (data.get("alias") or "")[:100], ip, uid, vendor,
                     data.get("description") or "", parse_locked(data.get("is_locked")), dtype, parent_ip),
                )
                did = cur.lastrowid
                stats["created"] += 1
            if net_name:
                net_row = conn.execute("SELECT id FROM networks WHERE name = ?", (net_name,)).fetchone()
                if net_row:
                    nid = net_row["id"]
                else:
                    cur = conn.execute("INSERT INTO networks(name, description) VALUES (?,?)",
                                       (net_name, "CSV 导入自动创建"))
                    nid = cur.lastrowid
                    stats["networks_created"] += 1
                cur = conn.execute(
                    "INSERT OR IGNORE INTO network_devices(network_id, device_id) VALUES (?,?)", (nid, did))
                if cur.rowcount > 0:
                    stats["linked"] += 1
            else:
                # 未指定网络时归入 default 默认网络，避免所属网络为空
                has = conn.execute("SELECT 1 FROM network_devices WHERE device_id = ? LIMIT 1", (did,)).fetchone()
                if not has:
                    db.attach_default_network(conn, did)
                    stats["linked"] += 1
    return stats


# ================= 资产生命周期 =================
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_date(val: str) -> datetime.date | None:
    s = (val or "").strip()
    if not s:
        return None
    if not _DATE_RE.match(s):
        return None
    try:
        return datetime.datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def list_lifecycle(network: str = "", warning_days: int = 30) -> dict[str, Any]:
    sql = """SELECT a.network_name, a.device_ip, a.hostname, a.vendor, a.model, a.serial_number,
                    l.location, l.owner, l.purchase_date, l.warranty_until, l.eol_date, l.note, l.updated_by, l.updated_at
             FROM device_assets a
             LEFT JOIN asset_lifecycle l
               ON l.network_name = a.network_name AND l.device_ip = a.device_ip"""
    params: list[Any] = []
    if network:
        sql += " WHERE a.network_name = ?"
        params.append(network)
    sql += " ORDER BY a.network_name, a.device_ip"
    today = datetime.date.today()
    items: list[dict[str, Any]] = []
    for r in db.query(sql, params):
        item = dict(r)
        flags: list[dict[str, str]] = []
        for field, label, key in (("warranty_until", "保修", "warranty"), ("eol_date", "EOL", "eol")):
            d = _parse_date(item.get(field) or "")
            if not d:
                continue
            days = (d - today).days
            item[f"{key}_left_days"] = days
            if days < 0:
                flags.append({"key": key, "label": f"{label} 已过期 {-days} 天", "severity": "danger"})
            elif days <= warning_days:
                flags.append({"key": key, "label": f"{label} 将在 {days} 天后到期", "severity": "warning"})
        item["flags"] = flags
        items.append(item)
    return {
        "items": items,
        "total": len(items),
        "expiring": sum(1 for x in items if x["flags"]),
        "missing": sum(1 for x in items if not any(x.get(k) for k in ("location", "owner", "warranty_until", "eol_date"))),
    }


def save_lifecycle(network_name: str, device_ip: str, payload: dict[str, Any], user: dict[str, Any]) -> dict[str, Any]:
    net = (network_name or "").strip()
    ip = (device_ip or "").strip()
    if not net or not ip:
        raise ValueError("缺少网络或设备 IP")
    vals = {}
    for field in ("location", "owner", "note"):
        vals[field] = str(payload.get(field) or "").strip()[:200]
    for field in ("purchase_date", "warranty_until", "eol_date"):
        s = str(payload.get(field) or "").strip()
        if s and not _parse_date(s):
            raise ValueError(f"{field} 日期格式应为 YYYY-MM-DD")
        vals[field] = s
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db.execute(
        """INSERT INTO asset_lifecycle(network_name, device_ip, location, owner, purchase_date,
               warranty_until, eol_date, note, updated_by, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(network_name, device_ip) DO UPDATE SET
               location=excluded.location, owner=excluded.owner, purchase_date=excluded.purchase_date,
               warranty_until=excluded.warranty_until, eol_date=excluded.eol_date, note=excluded.note,
               updated_by=excluded.updated_by, updated_at=excluded.updated_at""",
        (net, ip, vals["location"], vals["owner"], vals["purchase_date"],
         vals["warranty_until"], vals["eol_date"], vals["note"], (user or {}).get("username", ""), now),
    )
    return {"network_name": net, "device_ip": ip, **vals, "updated_at": now}


def check_lifecycle_alerts(warning_days: int = 30) -> dict[str, int]:
    """为即将到期/已过期的保修与 EOL 生成告警，并自动恢复已消除的告警。"""
    data = list_lifecycle("", warning_days=warning_days)
    active_fps: set[str] = set()
    created = 0
    for item in data["items"]:
        for flag in item.get("flags") or []:
            if flag["key"] not in ("warranty", "eol"):
                continue
            fp = f"asset|{flag['key']}|{item['network_name']}|{item['device_ip']}"
            active_fps.add(fp)
            alerts_svc.create(
                item["network_name"], f"asset_{flag['key']}",
                f"{item.get('hostname') or item['device_ip']} {flag['label']}",
                f"设备：{item.get('hostname') or '-'}（{item['device_ip']}）\n型号：{item.get('model') or '-'} "
                f"序列号：{item.get('serial_number') or '-'}\n{flag['label']}",
                severity="warning" if flag["severity"] == "warning" else "critical",
                object_type="device", object_id=item["device_ip"], fingerprint=fp,
            )
            created += 1
    resolved = 0
    existing = db.query("SELECT id, fingerprint, rule_key FROM alerts WHERE status IN ('open','acked') AND rule_key IN ('asset_warranty','asset_eol')")
    for a in existing:
        if a["fingerprint"] not in active_fps:
            resolved += alerts_svc.resolve(fingerprint=a["fingerprint"])
    return {"flagged": created, "resolved": resolved}
