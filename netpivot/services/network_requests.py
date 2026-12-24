"""网络使用申请：分配空闲 IP、绑定/解绑 IP-MAC，以及空闲 IP 推荐。"""
from __future__ import annotations

import datetime
import ipaddress
import re
from typing import Any

from .. import db
from ..core.normalizer import is_valid_ipv4, normalize_mac
from ..permissions import ROLE_ADMIN
from . import ipam

REQUEST_TYPES = {
    "allocate_ip": "申请分配空闲 IP",
    "bind_ip_mac": "申请绑定 IP-MAC",
    "unbind_ip_mac": "申请解绑 IP-MAC",
}
MAX_SUBNET_HOSTS = 4096


def _public(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"], "requester_id": row["requester_id"],
        "requester_username": row.get("requester_username", "") or "",
        "requester_name": row.get("requester_name", "") or "",
        "requester_phone": row.get("requester_phone", "") or "",
        "requester_org": row.get("requester_org", "") or "",
        "request_type": row.get("request_type", ""),
        "request_type_label": REQUEST_TYPES.get(row.get("request_type", ""), row.get("request_type", "")),
        "network_name": row.get("network_name", "") or "",
        "subnet": row.get("subnet", "") or "",
        "quantity": int(row.get("quantity") or 1),
        "ip_address": row.get("ip_address", "") or "",
        "mac_address": row.get("mac_address", "") or "",
        "purpose": row.get("purpose", "") or "",
        "status": row.get("status", "pending"),
        "review_note": row.get("review_note", "") or "",
        "reviewed_by": row.get("reviewed_by", "") or "",
        "reviewed_at": row.get("reviewed_at", "") or "",
        "created_at": row.get("created_at", "") or "",
    }


def available_networks() -> list[str]:
    """可供申请选择网络名称（配置网络与已解析网络并集）。"""
    rows = db.query(
        "SELECT DISTINCT network_name AS n FROM device_assets UNION SELECT DISTINCT name AS n FROM networks"
    )
    return db.sort_network_names({r["n"] for r in rows if r.get("n")})


def network_exists(name: str) -> bool:
    if not name:
        return False
    row = db.query_one(
        "SELECT 1 AS ok FROM device_assets WHERE network_name = ? LIMIT 1", (name,)
    ) or db.query_one("SELECT 1 AS ok FROM networks WHERE name = ? LIMIT 1", (name,))
    return bool(row)


def list_requests(user: dict[str, Any], status: str | None = None) -> list[dict[str, Any]]:
    is_admin = (user.get("role") == ROLE_ADMIN)
    sql = "SELECT * FROM network_requests"
    where: list[str] = []
    params: list[Any] = []
    if not is_admin:
        where.append("requester_id = ?")
        params.append(user["id"])
    if status:
        where.append("status = ?")
        params.append(status)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY CASE status WHEN 'pending' THEN 0 ELSE 1 END, id DESC"
    return [_public(r) for r in db.query(sql, params)]


def submit(user: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    rtype = (payload.get("request_type") or "").strip()
    if rtype not in REQUEST_TYPES:
        raise ValueError("无效的申请类型")
    network = (payload.get("network_name") or "").strip()
    if not network:
        raise ValueError("请选择网络")
    if not network_exists(network):
        raise ValueError(f"网络「{network}」不存在")
    purpose = (payload.get("purpose") or "").strip()
    if not purpose:
        raise ValueError("请填写申请用途")
    if len(purpose) > 500:
        raise ValueError("申请用途不能超过 500 字")
    subnet = (payload.get("subnet") or "").strip()
    ip_address = (payload.get("ip_address") or "").strip()
    mac_address = (payload.get("mac_address") or "").strip()
    quantity = int(payload.get("quantity") or 1)
    if quantity < 1 or quantity > 10:
        raise ValueError("申请数量需在 1-10 之间")
    if rtype == "allocate_ip":
        if subnet:
            try:
                net = ipaddress.ip_network(subnet, strict=False)
            except ValueError as exc:
                raise ValueError("网段格式不正确，例如 192.168.1.0/24") from exc
            if net.version != 4:
                raise ValueError("仅支持 IPv4 网段")
            if net.prefixlen < 20:
                raise ValueError("网段范围过大，请填写 /20 及以上精度的子网")
        if ip_address and not is_valid_ipv4(ip_address):
            raise ValueError("期望 IP 地址格式不正确")
        if ip_address:
            ipam.ip_availability_for_request(network, ip_address)
    elif rtype == "bind_ip_mac":
        if not is_valid_ipv4(ip_address):
            raise ValueError("请填写有效的 IPv4 地址")
        if not normalize_mac(mac_address):
            raise ValueError("MAC 地址格式不正确（例如 00e0-fc09-bcf9 或 00:11:22:33:44:55）")
        quantity = 1
    else:  # unbind_ip_mac
        if not ip_address and not mac_address:
            raise ValueError("请至少填写要解绑的 IP 或 MAC")
        if ip_address and not is_valid_ipv4(ip_address):
            raise ValueError("IP 地址格式不正确")
        if mac_address and not normalize_mac(mac_address):
            raise ValueError("MAC 地址格式不正确")
        quantity = 1

    rid = db.execute(
        """INSERT INTO network_requests(requester_id, requester_username, requester_name, requester_phone,
           requester_org, request_type, network_name, subnet, quantity, ip_address, mac_address, purpose, status)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'pending')""",
        (user["id"], user.get("username", ""), user.get("name", ""), user.get("phone", ""),
         user.get("org", ""), rtype, network, subnet, quantity, ip_address, mac_address, purpose),
    )
    row = db.query_one("SELECT * FROM network_requests WHERE id = ?", (rid,))
    return {"ok": True, "request": _public(row)}


def used_ips(network: str) -> set[str]:
    return ipam.used_ips(network)


def suggest_free_ips(network: str, subnet: str = "", count: int = 5) -> dict[str, Any]:
    if not network or not network_exists(network):
        raise ValueError("网络不存在")
    return ipam.suggest_free_ips(network, subnet, count)


@ipam.serialized
def review_request(reviewer: dict[str, Any], req_id: int, action: str, note: str = "",
                   assigned_ip: str = "") -> dict[str, Any]:
    row = db.query_one("SELECT * FROM network_requests WHERE id = ?", (req_id,))
    if not row:
        raise ValueError("申请不存在")
    if row["status"] != "pending":
        raise ValueError("该申请已处理，不能重复审批")
    act = (action or "").lower()
    if act not in ("approve", "reject"):
        raise ValueError("无效的审批操作")
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    status = "approved" if act == "approve" else "rejected"
    ip_value = row.get("ip_address", "") or ""
    reviewer_name = reviewer.get("username", "")
    if act == "approve":
        req_type = row.get("request_type")
        if req_type == "allocate_ip":
            quantity = max(int(row.get("quantity") or 1), 1)
            if assigned_ip:
                if not is_valid_ipv4(assigned_ip):
                    raise ValueError("分配的 IP 地址格式不正确")
                ips = [assigned_ip.strip()]
            elif row.get("ip_address") and "," in str(row.get("ip_address")):
                ips = [x.strip() for x in str(row["ip_address"]).split(",") if x.strip()]
            elif row.get("ip_address"):
                ips = [str(row["ip_address"]).strip()]
            else:
                res = ipam.suggest_free_ips(row["network_name"], row.get("subnet") or "", quantity)
                ips = res.get("free_ips") or []
                if not ips:
                    raise ValueError("目标网段内未找到可用空闲 IP，请调整网段或手动指定 IP")
                if len(ips) < quantity:
                    raise ValueError(f"目标网段内仅剩 {len(ips)} 个空闲 IP，不足申请数量 {quantity}")
            allocated: list[str] = []
            for one_ip in ips:
                res = ipam.allocate_ip(
                    row["network_name"], one_ip,
                    owner=row.get("requester_name", ""), org=row.get("requester_org", ""),
                    phone=row.get("requester_phone", ""),
                    purpose=row.get("purpose", "") or f"网络申请 #{req_id}",
                    source="request", request_id=req_id, operator=reviewer_name,
                    history_detail=f"网络申请 #{req_id} 审批通过并分配",
                )
                allocated.append(res["ip_address"])
            ip_value = ", ".join(allocated)
        elif req_type == "bind_ip_mac":
            if not is_valid_ipv4(row.get("ip_address", "")):
                raise ValueError("申请中的 IP 地址无效")
            ipam.bind_for_request(
                row["network_name"], row.get("ip_address", ""), row.get("mac_address", ""),
                requester={"name": row.get("requester_name", ""), "org": row.get("requester_org", ""),
                           "phone": row.get("requester_phone", "")},
                request_id=req_id, operator=reviewer_name,
            )
        elif req_type == "unbind_ip_mac":
            ipam.unbind_for_request(
                row["network_name"], row.get("ip_address", ""), row.get("mac_address", ""),
                request_id=req_id, operator=reviewer_name,
            )
    with db.session() as conn:
        cur = conn.execute(
            """UPDATE network_requests SET status = ?, ip_address = ?, review_note = ?,
               reviewed_by = ?, reviewed_at = ? WHERE id = ? AND status = 'pending'""",
            (status, ip_value, (note or "").strip()[:500], reviewer_name, now, req_id),
        )
        if cur.rowcount == 0:
            raise ValueError("该申请已处理，不能重复审批")
    updated = db.query_one("SELECT * FROM network_requests WHERE id = ?", (req_id,))
    notify_result: dict[str, Any] = {}
    try:
        from . import notify

        notify_result = notify.notify_request_result(updated, status, (note or "").strip())
    except Exception as exc:  # noqa: BLE001
        notify_result = {"ok": False, "channel": "", "message": f"通知发送失败: {exc}"}
    return {"ok": True, "request": _public(updated), "notify": notify_result}
