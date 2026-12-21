"""IP 与使用者对应关系表：批量导入、维护、检索、导出，供终端追踪定位使用者。"""
from __future__ import annotations

import csv
import datetime
import io
import ipaddress
from typing import Any

from .. import db
from ..core.normalizer import format_mac, is_valid_ipv4, normalize_mac

SOURCE_LABELS = {"manual": "手工登记", "import": "批量导入"}

# CSV 表头别名（统一转小写、去空格后匹配）
_HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "ip": ("ip", "ip_address", "ipaddress", "ip地址", "ip 地址", "地址", "ipv4", "ipv4地址"),
    "mac": ("mac", "mac_address", "macaddress", "mac地址", "mac 地址", "物理地址"),
    "owner": ("owner", "name", "user", "username", "使用人", "使用人姓名", "姓名", "用户名", "用户", "人员", "使用者"),
    "org": ("org", "unit", "company", "department", "dept", "单位", "使用人单位", "所属单位", "部门", "所属部门", "组织"),
    "phone": ("phone", "mobile", "tel", "telephone", "电话", "手机", "联系电话", "手机号"),
    "network": ("network", "net", "网络", "所属网络", "网络名称"),
    "note": ("note", "remark", "comment", "description", "备注", "说明", "描述"),
}


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _clean(value: Any, max_len: int = 200) -> str:
    return str(value or "").strip()[:max_len]


def _validate_ip(ip: str) -> str:
    value = (ip or "").strip()
    if not is_valid_ipv4(value) or value in ("0.0.0.0", "255.255.255.255"):
        raise ValueError("IP 地址格式不正确")
    return value


def _public(row: dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    mac = item.get("mac_address") or ""
    item["mac_display"] = format_mac(mac) if mac else ""
    item["source_label"] = SOURCE_LABELS.get(item.get("source") or "", item.get("source") or "")
    return item


def _match_keyword(row: dict[str, Any], keyword: str) -> bool:
    vals = [
        row.get("network_name"), row.get("ip_address"), row.get("mac_address"), row.get("owner"),
        row.get("org"), row.get("phone"), row.get("note"), format_mac(row.get("mac_address") or ""),
    ]
    return any(keyword in str(v or "").lower() for v in vals)


def list_mappings(network: str = "", q: str = "", page: int = 1, page_size: int = 50) -> dict[str, Any]:
    page = max(int(page or 1), 1)
    page_size = min(max(int(page_size or 50), 1), 500)
    rows = db.query("SELECT * FROM ip_user_mappings ORDER BY network_name, ip_address")
    net = (network or "").strip()
    if net:
        # 指定网络时同时返回该网络专属映射与全局映射（network_name 为空）
        rows = [r for r in rows if (r.get("network_name") or "") in (net, "")]
    keyword = (q or "").strip().lower()
    if keyword:
        rows = [r for r in rows if _match_keyword(r, keyword)]

    def _sort_key(r: dict[str, Any]):
        try:
            return (r.get("network_name") or "", int(ipaddress.IPv4Address(r["ip_address"])))
        except ValueError:
            return (r.get("network_name") or "", 0)

    rows.sort(key=_sort_key)
    total = len(rows)
    start = (page - 1) * page_size
    items = [_public(r) for r in rows[start:start + page_size]]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def save_mapping(payload: dict[str, Any], operator: str = "", mapping_id: int | None = None) -> dict[str, Any]:
    network = _clean(payload.get("network_name"))[:100]
    ip = _validate_ip(payload.get("ip_address") or "")
    raw_mac = _clean(payload.get("mac_address"))
    mac = normalize_mac(raw_mac) if raw_mac else ""
    if raw_mac and not mac:
        raise ValueError("MAC 地址格式不正确")
    owner = _clean(payload.get("owner"))
    org = _clean(payload.get("org"))
    phone = _clean(payload.get("phone"))
    note = _clean(payload.get("note"), 500)
    now = _now()
    with db.session() as conn:
        if mapping_id:
            existing = conn.execute("SELECT * FROM ip_user_mappings WHERE id = ?", (mapping_id,)).fetchone()
            if not existing:
                raise ValueError("对应关系记录不存在")
            dup = conn.execute(
                "SELECT id FROM ip_user_mappings WHERE network_name = ? AND ip_address = ? AND id <> ?",
                (network, ip, mapping_id),
            ).fetchone()
            if dup:
                raise ValueError(f"IP {ip} 在相同网络下已存在对应关系")
            conn.execute(
                """UPDATE ip_user_mappings SET network_name=?, ip_address=?, mac_address=?, owner=?, org=?,
                   phone=?, note=?, updated_by=?, updated_at=? WHERE id=?""",
                (network, ip, mac, owner, org, phone, note, operator or "", now, mapping_id),
            )
            row_id = mapping_id
        else:
            existing = conn.execute(
                "SELECT id FROM ip_user_mappings WHERE network_name = ? AND ip_address = ?", (network, ip),
            ).fetchone()
            if existing:
                conn.execute(
                    """UPDATE ip_user_mappings SET mac_address=?, owner=?, org=?, phone=?, note=?,
                       source=?, updated_by=?, updated_at=? WHERE id=?""",
                    (mac, owner, org, phone, note, "manual", operator or "", now, existing["id"]),
                )
                row_id = existing["id"]
            else:
                cur = conn.execute(
                    """INSERT INTO ip_user_mappings(network_name, ip_address, mac_address, owner, org, phone,
                       note, source, updated_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (network, ip, mac, owner, org, phone, note, "manual", operator or "", now, now),
                )
                row_id = cur.lastrowid
    row = db.query_one("SELECT * FROM ip_user_mappings WHERE id = ?", (row_id,))
    return _public(row)


def delete_mapping(mapping_id: int) -> None:
    row = db.query_one("SELECT id FROM ip_user_mappings WHERE id = ?", (mapping_id,))
    if not row:
        raise ValueError("对应关系记录不存在")
    db.execute("DELETE FROM ip_user_mappings WHERE id = ?", (mapping_id,))


def _header_key(cell: str) -> str:
    text = (cell or "").strip().lower().replace("　", "")
    for key, aliases in _HEADER_ALIASES.items():
        if text in aliases:
            return key
    return ""


def import_csv(csv_text: str, default_network: str = "", operator: str = "") -> dict[str, Any]:
    """导入 IP-使用者对应关系表。

    支持带表头（列名兼容中英文，如 IP/MAC/使用人/单位）或固定列顺序
    （ip,mac,owner,org,phone,network,note）。同一（网络, IP）已存在时更新非空字段。
    """
    text = (csv_text or "").lstrip("\ufeff").strip()
    if not text:
        raise ValueError("CSV 内容为空")
    if "\ufffd" in text:
        raise ValueError("CSV 内容包含乱码（编码不匹配，常见于 Excel 导出的 GBK/ANSI 文件）。请使用文件选择重新导入（自动识别 UTF-8 / GBK），或另存为 UTF-8 编码后重试")
    reader = csv.reader(io.StringIO(text))
    rows = [r for r in reader if any((c or "").strip() for c in r)]
    if not rows:
        raise ValueError("CSV 内容为空")

    col_map: dict[str, int] = {}
    first = rows[0]
    header_hits = {idx: _header_key(cell) for idx, cell in enumerate(first)}
    if any(header_hits.values()):
        for idx, key in header_hits.items():
            if key and key not in col_map:
                col_map[key] = idx
        data_rows = list(enumerate(rows[1:], start=2))
    else:
        first_cell = (first[0] if first else "").strip()
        if is_valid_ipv4(first_cell):
            # 无表头且首行就是数据，按固定列顺序解析
            defaults = ["ip", "mac", "owner", "org", "phone", "network", "note"]
            col_map = {key: i for i, key in enumerate(defaults)}
            data_rows = list(enumerate(rows, start=1))
        else:
            raise ValueError("CSV 缺少可识别的表头，请至少包含 IP 列（支持：IP、MAC、使用人、单位）")
    if "ip" not in col_map:
        raise ValueError("CSV 表头缺少 IP 列（支持：IP、MAC、使用人、单位）")

    stats: dict[str, Any] = {"total": len(data_rows), "created": 0, "updated": 0, "failed": 0, "errors": []}
    if len(data_rows) > 20000:
        raise ValueError("单次导入不超过 20000 行")
    default_net = _clean(default_network)[:100]
    now = _now()
    with db.session() as conn:
        for line_no, row in data_rows:
            def cell(key: str) -> str:
                idx = col_map.get(key)
                if idx is None or idx >= len(row):
                    return ""
                return (row[idx] or "").strip()

            ip = cell("ip")
            try:
                ip = _validate_ip(ip)
            except ValueError:
                stats["errors"].append(f"第 {line_no} 行：IP 地址格式不正确（{ip or '空'}）")
                continue
            raw_mac = cell("mac")
            mac = normalize_mac(raw_mac) if raw_mac else ""
            if raw_mac and not mac:
                stats["errors"].append(f"第 {line_no} 行 {ip}：MAC 地址格式不正确（{raw_mac}）")
                continue
            network = _clean(cell("network"))[:100] or default_net
            owner = _clean(cell("owner"))
            org = _clean(cell("org"))
            phone = _clean(cell("phone"))
            note = _clean(cell("note"), 500)
            if not (owner or org or mac or note or phone):
                stats["errors"].append(f"第 {line_no} 行 {ip}：缺少使用人 / 单位 / MAC 等信息")
                continue
            existing = conn.execute(
                "SELECT * FROM ip_user_mappings WHERE network_name = ? AND ip_address = ?", (network, ip),
            ).fetchone()
            if existing:
                # 更新非空字段，避免 CSV 未提供某列时清空已有登记
                params = {
                    "mac_address": mac if mac else existing["mac_address"],
                    "owner": owner or existing["owner"],
                    "org": org or existing["org"],
                    "phone": phone or existing["phone"],
                    "note": note or existing["note"],
                }
                conn.execute(
                    """UPDATE ip_user_mappings SET mac_address=?, owner=?, org=?, phone=?, note=?,
                       source='import', updated_by=?, updated_at=? WHERE id=?""",
                    (params["mac_address"], params["owner"], params["org"], params["phone"], params["note"],
                     operator or "", now, existing["id"]),
                )
                stats["updated"] += 1
            else:
                conn.execute(
                    """INSERT INTO ip_user_mappings(network_name, ip_address, mac_address, owner, org, phone,
                       note, source, updated_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (network, ip, mac, owner, org, phone, note, "import", operator or "", now, now),
                )
                stats["created"] += 1
    stats["failed"] = len(stats["errors"])
    stats["errors"] = stats["errors"][:100]
    return stats


def export_csv(network: str = "", q: str = "") -> str:
    rows = db.query("SELECT * FROM ip_user_mappings ORDER BY network_name, ip_address")
    net = (network or "").strip()
    if net:
        rows = [r for r in rows if (r.get("network_name") or "") in (net, "")]
    keyword = (q or "").strip().lower()
    if keyword:
        rows = [r for r in rows if _match_keyword(r, keyword)]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["网络", "IP", "MAC", "使用人", "单位", "联系电话", "备注", "来源", "更新时间"])
    for r in rows:
        writer.writerow([
            r.get("network_name") or "", r.get("ip_address") or "",
            format_mac(r.get("mac_address") or "") if r.get("mac_address") else "",
            r.get("owner") or "", r.get("org") or "", r.get("phone") or "", r.get("note") or "",
            SOURCE_LABELS.get(r.get("source") or "", r.get("source") or ""), r.get("updated_at") or "",
        ])
    return "\ufeff" + buf.getvalue()
