"""全局搜索：跨设备资产、IP 台账、端口、告警与变更的快速定位。"""
from __future__ import annotations

from typing import Any

from .. import db
from ..core.normalizer import format_mac, normalize_mac
from .ipam import DISABLED_MAC


def search(q: str, limit: int = 30) -> dict[str, Any]:
    text = (q or "").strip()
    if not text:
        return {"query": "", "items": [], "total": 0}
    like = f"%{text}%"
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add(item: dict[str, Any]) -> None:
        key = (item["type"], item.get("key") or item.get("label") or "")
        if key in seen:
            return
        seen.add(key)
        items.append(item)

    # 1) 已解析设备资产
    for r in db.query(
        "SELECT * FROM device_assets WHERE hostname LIKE ? OR device_ip LIKE ? OR model LIKE ? ORDER BY network_name, device_ip LIMIT 8",
        (like, like, like),
    ):
        add({
            "type": "device", "key": f"{r['network_name']}|{r['device_ip']}",
            "label": r.get("hostname") or r["device_ip"],
            "sub": f"{r['network_name']} · {r['device_ip']} · {r.get('vendor') or ''} {r.get('model') or ''}".strip(),
            "network": r["network_name"], "ip": r["device_ip"],
            "route": {"path": "/diagnose", "query": {"q": r["device_ip"], "network": r["network_name"]}},
            "actions": [
                {"label": "排障诊断", "route": {"path": "/diagnose", "query": {"q": r["device_ip"], "network": r["network_name"]}}},
                {"label": "端口面板", "route": {"path": "/ports", "query": {"network": r["network_name"], "device": r["device_ip"]}}},
                {"label": "查看拓扑", "route": {"path": "/topology", "query": {"network": r["network_name"], "focus": r["device_ip"]}}},
            ],
        })

    # 2) 设备台账（尚未解析或名称匹配）
    for r in db.query(
        "SELECT * FROM devices WHERE name LIKE ? OR ip LIKE ? OR description LIKE ? ORDER BY ip LIMIT 6", (like, like, like)
    ):
        add({
            "type": "device", "key": f"dev|{r['ip']}",
            "label": r.get("name") or r["ip"],
            "sub": f"设备台账 · {r['ip']} · {r.get('vendor') or ''} {r.get('description') or ''}".strip(),
            "ip": r["ip"],
            "route": {"path": "/devices", "query": {"q": r["ip"]}},
        })

    # 3) IP 地址台账
    for r in db.query(
        """SELECT * FROM ip_addresses WHERE ip_address LIKE ? OR mac_address LIKE ? OR observed_mac LIKE ?
           OR hostname LIKE ? OR observed_hostname LIKE ? OR owner LIKE ? OR purpose LIKE ?
           ORDER BY network_name, ip_address LIMIT 10""",
        (like, like, like, like, like, like, like),
    ):
        owner = r.get("owner") or ""
        mac = r.get("observed_mac") or r.get("mac_address") or ""
        status = r.get("status") or ""
        if normalize_mac(mac) == DISABLED_MAC:
            status = "disabled"
        sub_parts = [r.get("network_name") or "", r.get("hostname") or r.get("observed_hostname") or "", owner]
        if mac:
            sub_parts.append(format_mac(mac))
        add({
            "type": "ip", "key": f"{r['network_name']}|{r['ip_address']}",
            "label": r["ip_address"],
            "sub": " · ".join(x for x in sub_parts if x),
            "tag": {"free": "空闲", "allocated": "已分配", "reserved": "保留", "observed": "未登记", "disabled": "已禁用"}.get(status, status),
            "network": r["network_name"],
            "route": {"path": "/ipam", "query": {"q": r["ip_address"], "network": r["network_name"]}},
            "actions": [
                {"label": "IP 台账", "route": {"path": "/ipam", "query": {"q": r["ip_address"], "network": r["network_name"]}}},
                {"label": "终端追踪", "route": {"path": "/terminal", "query": {"q": r["ip_address"], "network": r["network_name"]}}},
                {"label": "排障诊断", "route": {"path": "/diagnose", "query": {"q": r["ip_address"], "network": r["network_name"]}}},
            ],
        })

    # 4) 接口描述 / 端口
    for r in db.query(
        """SELECT i.*, a.hostname FROM interface_table i LEFT JOIN device_assets a
           ON a.network_name = i.network_name AND a.device_ip = i.device_ip
           WHERE i.name LIKE ? OR i.description LIKE ? ORDER BY i.network_name, i.device_ip LIMIT 6""",
        (like, like),
    ):
        add({
            "type": "port", "key": f"{r['network_name']}|{r['device_ip']}|{r['name']}",
            "label": f"{r.get('hostname') or r['device_ip']} · {r['name']}",
            "sub": f"{r['network_name']} · {r.get('description') or '无描述'} · {r.get('phy_status') or '-'}",
            "network": r["network_name"], "ip": r["device_ip"],
            "route": {"path": "/ports", "query": {"network": r["network_name"], "device": r["device_ip"], "port": r["name"]}},
        })

    # 5) 告警
    for r in db.query(
        "SELECT * FROM alerts WHERE (title LIKE ? OR detail LIKE ?) AND status IN ('open','acked') ORDER BY id DESC LIMIT 4",
        (like, like),
    ):
        add({
            "type": "alert", "key": f"alert|{r['id']}",
            "label": r.get("title") or "",
            "sub": f"{r.get('network_name') or '-'} · {r.get('severity')} · {r.get('last_seen') or ''}",
            "route": {"path": "/alerts", "query": {"q": text}},
        })

    # 6) 变更事件
    for r in db.query(
        "SELECT * FROM change_events WHERE title LIKE ? OR detail LIKE ? OR device_ip LIKE ? ORDER BY id DESC LIMIT 4",
        (like, like, like),
    ):
        add({
            "type": "change", "key": f"change|{r['id']}",
            "label": r.get("title") or "",
            "sub": f"{r.get('network_name') or '-'} · {r.get('device_ip') or ''} · {r.get('detail') or ''}"[:120],
            "route": {"path": "/changes", "query": {"q": text, "network": r.get("network_name") or ""}},
        })

    # 7) 工单
    ticket_status = {"open": "待处理", "in_progress": "处理中", "resolved": "已解决", "closed": "已关闭"}
    for r in db.query(
        """SELECT * FROM tickets WHERE title LIKE ? OR content LIKE ? OR assignee LIKE ? OR CAST(id AS TEXT) = ?
           ORDER BY id DESC LIMIT 4""",
        (like, like, like, text),
    ):
        sub_parts = [f"#{r['id']}", ticket_status.get(r.get("status") or "", r.get("status") or "")]
        if r.get("network_name"):
            sub_parts.append(r["network_name"])
        if r.get("assignee"):
            sub_parts.append(f"处理人 {r['assignee']}")
        add({
            "type": "ticket", "key": f"ticket|{r['id']}",
            "label": r.get("title") or f"工单 #{r['id']}",
            "sub": " · ".join(x for x in sub_parts if x),
            "tag": ticket_status.get(r.get("status") or "", r.get("status") or ""),
            "route": {"path": "/tickets", "query": {"q": text}},
        })

    limit = max(1, min(int(limit or 30), 100))
    return {"query": text, "items": items[:limit], "total": min(len(items), limit)}
