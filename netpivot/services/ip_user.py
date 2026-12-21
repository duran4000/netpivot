"""IP 与使用者对应关系表：批量导入、维护、检索、导出，供终端追踪定位使用者。"""
from __future__ import annotations

import csv
import datetime
import io
import ipaddress
import re
from typing import Any

from .. import db
from ..core.normalizer import format_mac, is_valid_ipv4, normalize_mac

SOURCE_LABELS = {"manual": "手工登记", "import": "批量导入", "ledger": "台账同步"}

# CSV/TSV 表头别名（统一转小写、去空格后匹配；兼容 Excel 导出的表头）
_HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "ip": ("ip", "ip_address", "ipaddress", "ip地址", "地址", "ipv4", "ipv4地址"),
    "mac": ("mac", "mac_address", "macaddress", "mac地址", "物理地址", "网卡地址", "mac物理地址"),
    "hostname": ("hostname", "host", "host name", "设备名称", "设备名", "主机名", "计算机名", "计算机名称",
                 "终端名称", "终端名", "名称"),
    "owner": ("owner", "name", "user", "username", "使用人", "使用人姓名", "姓名", "用户名", "用户", "人员",
              "使用者", "责任人", "领用人"),
    "org": ("org", "unit", "company", "department", "dept", "单位", "使用人单位", "所属单位", "部门",
            "所属部门", "组织", "公司", "处室"),
    "phone": ("phone", "mobile", "tel", "telephone", "电话", "手机", "联系电话", "手机号", "电话号码"),
    "network": ("network", "net", "网络", "所属网络", "网络名称"),
    "purpose": ("purpose", "用途", "使用用途"),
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


def _sync_ledger(conn, network: str, ip: str, fields: dict[str, str], now: str) -> None:
    """同步 IP 使用者信息到 IP 台账（仅同网络、非空闲记录），保持对应关系表与台账一致。"""
    if not network or not ip or not fields:
        return
    allowed = {"owner", "org", "phone", "note", "mac_address", "hostname"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return
    sets = ", ".join(f"{k}=?" for k in updates) + ", updated_at=?"
    try:
        conn.execute(
            f"UPDATE ip_addresses SET {sets} WHERE network_name = ? AND ip_address = ? AND status <> 'free'",
            list(updates.values()) + [now, network, ip],
        )
    except Exception:  # noqa: BLE001
        pass


def sync_from_ledger(network: str = "", operator: str = "system") -> dict[str, Any]:
    """把 IP 台账中已登记的使用人信息补齐到对应关系表。

    仅插入缺失记录、为空字段补值，不覆盖对应关系表中已人工维护的内容（幂等）。
    """
    sql = ("SELECT network_name, ip_address, mac_address, owner, org, phone, note, status FROM ip_addresses "
           "WHERE status <> 'free' AND (COALESCE(owner, '') <> '' OR COALESCE(org, '') <> '' OR COALESCE(phone, '') <> '')")
    params: list[Any] = []
    if network:
        sql += " AND network_name = ?"
        params.append(network)
    rows = db.query(sql, params)
    now = _now()
    inserted = updated = 0
    with db.session() as conn:
        for r in rows:
            net_k = r.get("network_name") or ""
            ip = r.get("ip_address") or ""
            if not ip:
                continue
            existing = conn.execute(
                "SELECT * FROM ip_user_mappings WHERE network_name = ? AND ip_address = ?", (net_k, ip),
            ).fetchone()
            if not existing:
                conn.execute(
                    """INSERT INTO ip_user_mappings(network_name, ip_address, mac_address, owner, org, phone,
                       note, source, updated_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (net_k, ip, r.get("mac_address") or "", r.get("owner") or "", r.get("org") or "",
                     r.get("phone") or "", r.get("note") or "", "ledger", operator or "", now, now),
                )
                inserted += 1
            else:
                fills = {f: (r.get(f) or "") for f in ("mac_address", "owner", "org", "phone", "note")
                         if not (existing[f] or "") and (r.get(f) or "")}
                if fills:
                    sets = ", ".join(f"{k}=?" for k in fills) + ", updated_at=?"
                    conn.execute(
                        f"UPDATE ip_user_mappings SET {sets} WHERE id=?",
                        list(fills.values()) + [now, existing["id"]],
                    )
                    updated += 1
    return {"scanned": len(rows), "inserted": inserted, "updated": updated}


def sync_mapping_from_ledger(conn, network: str, ip: str, *, mac_address: str = "", owner: str = "",
                             org: str = "", phone: str = "", note: str = "", operator: str = "",
                             now: str | None = None) -> None:
    """IP 台账分配/修改/释放后同步对应关系表。

    有使用人/单位/电话信息时新增或更新对应关系；全部为空时删除该 IP 的旧对应关系，避免残留。
    """
    if not network or not ip:
        return
    now = now or _now()
    existing = conn.execute(
        "SELECT id, note FROM ip_user_mappings WHERE network_name = ? AND ip_address = ?", (network, ip),
    ).fetchone()
    if not (owner or org or phone):
        if existing:
            conn.execute("DELETE FROM ip_user_mappings WHERE id = ?", (existing["id"],))
        return
    if existing:
        conn.execute(
            """UPDATE ip_user_mappings SET mac_address=?, owner=?, org=?, phone=?, note=?, source='ledger',
               updated_by=?, updated_at=? WHERE id=?""",
            (mac_address or "", owner or "", org or "", phone or "",
             note if note else (existing["note"] or ""), operator or "", now, existing["id"]),
        )
    else:
        try:
            conn.execute(
                """INSERT INTO ip_user_mappings(network_name, ip_address, mac_address, owner, org, phone,
                   note, source, updated_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,'ledger',?,?,?)""",
                (network, ip, mac_address or "", owner or "", org or "", phone or "", note or "",
                 operator or "", now, now),
            )
        except Exception:  # noqa: BLE001  并发下记录已存在时回退为更新
            conn.execute(
                """UPDATE ip_user_mappings SET mac_address=?, owner=?, org=?, phone=?, note=?, updated_at=?
                   WHERE network_name = ? AND ip_address = ?""",
                (mac_address or "", owner or "", org or "", phone or "", note or "", now, network, ip),
            )


def _clear_ledger_usage(conn, network: str, ip: str, operator: str, now: str) -> None:
    """删除对应关系时清空台账中的使用者/设备信息（不释放 IP，网关自动保留行不受影响）。"""
    if not network or not ip:
        return
    row = conn.execute(
        "SELECT * FROM ip_addresses WHERE network_name = ? AND ip_address = ?", (network, ip),
    ).fetchone()
    if not row:
        return
    if row["status"] == "reserved" and row["source"] == "auto":
        return
    had_usage = any((row[k] or "") for k in ("mac_address", "hostname", "owner", "org", "phone", "note", "purpose"))
    new_status = row["status"]
    if new_status == "registered":
        # 参考登记记录删除后不再保留“仅登记”状态：有快照观测则转为已观测未登记，否则回到空闲
        if row["observed_mac"] or row["observed_hostname"]:
            new_status = "observed"
        else:
            new_status = "free"
    conn.execute(
        """UPDATE ip_addresses SET status=?, mac_address='', hostname='', owner='', org='', phone='', note='',
           purpose='', updated_at=? WHERE id=?""",
        (new_status, now, row["id"]),
    )
    if had_usage:
        conn.execute(
            "INSERT INTO ip_history(ip_address_id, network_name, ip_address, action, detail, operator, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (row["id"], network, ip, "update", "删除IP-使用者对应关系，同步清空台账中的 MAC/主机名/使用人/单位/电话等参考信息",
             operator or "", now),
        )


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


def mapping_ids(network: str = "", q: str = "") -> list[int]:
    """返回当前筛选条件下的全部对应关系 id（用于“全选全部匹配”批量操作）。"""
    rows = db.query("SELECT * FROM ip_user_mappings")
    net = (network or "").strip()
    if net:
        rows = [r for r in rows if (r.get("network_name") or "") in (net, "")]
    keyword = (q or "").strip().lower()
    if keyword:
        rows = [r for r in rows if _match_keyword(r, keyword)]
    return [int(r["id"]) for r in rows if r.get("id") is not None]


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
        _sync_ledger(conn, network, ip, {
            "owner": owner, "org": org, "phone": phone, "note": note, "mac_address": mac,
        }, now)
    row = db.query_one("SELECT * FROM ip_user_mappings WHERE id = ?", (row_id,))
    return _public(row)


def delete_mapping(mapping_id: int, operator: str = "") -> None:
    row = db.query_one("SELECT id, network_name, ip_address FROM ip_user_mappings WHERE id = ?", (mapping_id,))
    if not row:
        raise ValueError("对应关系记录不存在")
    now = _now()
    with db.session() as conn:
        conn.execute("DELETE FROM ip_user_mappings WHERE id = ?", (mapping_id,))
        _clear_ledger_usage(conn, row.get("network_name") or "", row.get("ip_address") or "", operator, now)


def batch_update_mappings(ids: list[int], fields: dict[str, str], operator: str = "") -> int:
    """批量修改对应关系（支持 owner / org / phone / note），并同步到 IP 台账。"""
    if not ids:
        return 0
    allowed = ("owner", "org", "phone", "note")
    clean = {k: str(fields.get(k) or "").strip()[:200] for k in allowed if k in (fields or {})}
    if not clean:
        raise ValueError("请提供需要修改的字段（如所属单位 org）")
    now = _now()
    ph = ",".join("?" * len(ids))
    with db.session() as conn:
        rows = conn.execute(
            f"SELECT id, network_name, ip_address FROM ip_user_mappings WHERE id IN ({ph})", ids,
        ).fetchall()
        if not rows:
            return 0
        sets = ", ".join(f"{k}=?" for k in clean) + ", updated_by=?, updated_at=?"
        conn.execute(
            f"UPDATE ip_user_mappings SET {sets} WHERE id IN ({ph})",
            list(clean.values()) + [operator or "", now] + list(ids),
        )
        for r in rows:
            _sync_ledger(conn, r["network_name"] or "", r["ip_address"] or "", clean, now)
        return len(rows)


def batch_delete_mappings(ids: list[int], operator: str = "") -> int:
    """批量删除对应关系，并清空同步台账中的使用者/设备信息。"""
    if not ids:
        return 0
    now = _now()
    ph = ",".join("?" * len(ids))
    with db.session() as conn:
        rows = conn.execute(
            f"SELECT id, network_name, ip_address FROM ip_user_mappings WHERE id IN ({ph})", ids,
        ).fetchall()
        if not rows:
            return 0
        conn.execute(f"DELETE FROM ip_user_mappings WHERE id IN ({ph})", ids)
        for r in rows:
            _clear_ledger_usage(conn, r["network_name"] or "", r["ip_address"] or "", operator, now)
        return len(rows)


def _header_key(cell: str) -> str:
    text = re.sub(r"\s+", "", (cell or "").replace("\ufeff", "")).lower()
    if not text:
        return ""
    for key, aliases in _HEADER_ALIASES.items():
        if text in aliases:
            return key
    # 兼容带后缀说明的表头，如「IP地址（必填）」「使用人姓名*」
    if text.startswith("ip") and ("地址" in text or "address" in text):
        return "ip"
    if text.startswith("mac"):
        return "mac"
    if "ip地址" in text:
        return "ip"
    if "mac地址" in text or "物理地址" in text:
        return "mac"
    if "使用人" in text or "使用者" in text or "领用人" in text:
        return "owner"
    if "部门" in text or "单位" in text or "处室" in text:
        return "org"
    if "电话" in text or "手机" in text:
        return "phone"
    if "设备名称" in text or "主机名" in text or "计算机名" in text:
        return "hostname"
    if "备注" in text or "说明" in text:
        return "note"
    if "用途" in text:
        return "purpose"
    return ""


def detect_delimiter(text: str) -> str:
    """根据首个非空行自动识别分隔符：制表符（Excel 复制/TSV）、逗号、分号、中文逗号。"""
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        if "\t" in line:
            return "\t"
        if "," in line:
            return ","
        if ";" in line:
            return ";"
        if "，" in line:
            return "，"
        break
    return ","


def parse_table(text: str) -> tuple[list[list[str]], dict[str, int] | None, bool]:
    """解析导入文本，返回 (数据行, 表头列映射或 None, 是否含表头)。

    支持逗号 / 制表符分隔与中英文表头别名，未知列自动忽略；无表头时要求首列为 IP。
    """
    cleaned = (text or "").lstrip("\ufeff").strip()
    if not cleaned:
        raise ValueError("表格内容为空")
    if "\ufffd" in cleaned:
        raise ValueError("内容包含乱码（编码不匹配，常见于 Excel 导出的 GBK/ANSI 文件）。请使用文件选择重新导入（自动识别 UTF-8 / GBK），或另存为 UTF-8 编码后重试")
    delimiter = detect_delimiter(cleaned)
    reader = csv.reader(io.StringIO(cleaned), delimiter=delimiter)
    rows = [r for r in reader if any((c or "").strip() for c in r)]
    if not rows:
        raise ValueError("表格内容为空")
    first = rows[0]
    recognized: dict[str, int] = {}
    for idx, cell in enumerate(first):
        key = _header_key(cell)
        if key and key not in recognized:
            recognized[key] = idx
    if recognized:
        if "ip" not in recognized:
            raise ValueError("未在表头中找到 IP 列，请确保表头包含「IP地址」或「IP」列（列之间支持逗号或制表符分隔）")
        return rows[1:], recognized, True
    first_cell = (first[0] if first else "").strip()
    if is_valid_ipv4(first_cell):
        return rows, None, False
    sample = "、".join((c or "").strip() for c in first[:6] if (c or "").strip()) or "空"
    raise ValueError(f"无法识别表头（首行：{sample}）。请确保表头包含「IP地址」列，列之间使用逗号或制表符（Tab）分隔")


def import_csv(csv_text: str, default_network: str = "", operator: str = "") -> dict[str, Any]:
    """导入 IP-使用者对应关系表。

    支持带表头（列名兼容中英文，如 IP/MAC/使用人/所属部门/联系电话）或固定列顺序
    （ip,mac,owner,org,phone,network,note）；自动识别逗号 / 制表符分隔。
    同一（网络, IP）已存在时更新非空字段。
    """
    data_rows, header_map, has_header = parse_table(csv_text)
    if header_map is None:
        defaults = ["ip", "mac", "owner", "org", "phone", "network", "note"]
        col_map = {key: i for i, key in enumerate(defaults)}
    else:
        col_map = header_map
    if "ip" not in col_map:
        raise ValueError("表头缺少 IP 列（支持：IP地址、IP）")
    rows_with_no = list(enumerate(data_rows, start=2 if has_header else 1))

    stats: dict[str, Any] = {"total": len(rows_with_no), "created": 0, "updated": 0, "failed": 0,
                             "errors": [], "warnings": []}
    if len(rows_with_no) > 20000:
        raise ValueError("单次导入不超过 20000 行")
    default_net = _clean(default_network)[:100]
    now = _now()
    with db.session() as conn:
        for line_no, row in rows_with_no:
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
                # MAC 地址格式不正确时置空后继续导入，仅做提醒
                mac = ""
                stats["warnings"].append(f"第 {line_no} 行 {ip}：MAC 地址格式不正确（{raw_mac}），已置空后继续导入")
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
                sync_fields = {
                    "owner": params["owner"], "org": params["org"],
                    "phone": params["phone"], "note": params["note"],
                }
                if mac:
                    sync_fields["mac_address"] = mac
                _sync_ledger(conn, network, ip, sync_fields, now)
                stats["updated"] += 1
            else:
                conn.execute(
                    """INSERT INTO ip_user_mappings(network_name, ip_address, mac_address, owner, org, phone,
                       note, source, updated_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (network, ip, mac, owner, org, phone, note, "import", operator or "", now, now),
                )
                sync_fields = {"owner": owner, "org": org, "phone": phone, "note": note}
                if mac:
                    sync_fields["mac_address"] = mac
                _sync_ledger(conn, network, ip, sync_fields, now)
                stats["created"] += 1
    stats["failed"] = len(stats["errors"])
    stats["errors"] = stats["errors"][:100]
    stats["warning_count"] = len(stats["warnings"])
    stats["warnings"] = stats["warnings"][:100]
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
