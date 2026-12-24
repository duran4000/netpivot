"""IP 地址管理（IPAM）接口。GET 需 data.view，变更需 data.manage（由中间件统一校验）。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import Response

from .auth_api import get_current_user
from .. import db
from ..services import arp_binding, audit, ip_user, ipam

router = APIRouter(prefix="/api/ipam")


def _operator(user: dict[str, Any]) -> str:
    return user.get("username", "") or ""


@router.get("/summary")
def get_summary(user: dict[str, Any] = Depends(get_current_user)):
    return ipam.summary()


@router.get("/networks")
def network_options(user: dict[str, Any] = Depends(get_current_user)):
    rows = db.query("SELECT DISTINCT network_name AS n FROM device_assets UNION SELECT DISTINCT name AS n FROM networks UNION SELECT DISTINCT network_name AS n FROM ip_subnets")
    names = {r["n"] for r in rows if r.get("n")}
    return {"networks": db.sort_network_names(names)}


# ================= 网段 =================
@router.get("/subnets")
def list_subnets(network: str = Query(default=""), user: dict[str, Any] = Depends(get_current_user)):
    return {"subnets": ipam.list_subnets(network)}


@router.post("/subnets")
def create_subnet(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = ipam.create_subnet(payload, operator=_operator(user))
        audit.log("新增网段", f"{res.get('network_name')}/{res.get('cidr')}", res.get("name", ""), user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.put("/subnets/{subnet_id}")
def update_subnet(subnet_id: int, payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = ipam.update_subnet(subnet_id, payload, operator=_operator(user))
        audit.log("修改网段", f"#{subnet_id} {res.get('cidr', '')}", res.get("name", ""), user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.delete("/subnets/{subnet_id}")
def delete_subnet(subnet_id: int, user: dict[str, Any] = Depends(get_current_user)):
    try:
        ipam.delete_subnet(subnet_id, operator=_operator(user))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("删除网段", f"#{subnet_id}", "", user)
    return {"ok": True}


# ================= 对账与冲突 =================
@router.post("/reconcile")
def reconcile(payload: dict[str, Any] = Body(default={}), user: dict[str, Any] = Depends(get_current_user)):
    network = (payload.get("network") or "").strip() or None
    res = ipam.reconcile(network, operator=_operator(user))
    audit.log("IP 台账对账", network or "全部网络",
              f"观测 {res.get('observed')}，新增 {res.get('added')}，更新 {res.get('updated')}，清理 {res.get('cleared')}", user)
    return {"ok": True, "result": res, "summary": ipam.summary()}


@router.get("/conflicts")
def conflicts(network: str = Query(default=""), user: dict[str, Any] = Depends(get_current_user)):
    items = ipam.compute_conflicts(network or None)
    return {"items": items, "total": len(items)}


@router.post("/conflicts/resolve")
def resolve_conflict(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    """按用户选择处理冲突：采纳快照/登记 MAC、保留/解除重复 MAC 绑定等。"""
    try:
        res = ipam.resolve_conflict(int(payload.get("ip_id") or 0), str(payload.get("action") or ""),
                                    operator=_operator(user))
        audit.log("处理 IP 冲突", res.get("ip_address", f"#{payload.get('ip_id')}"),
                  f"{payload.get('action')}：{res.get('message', '')}", user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# ================= 动态 ARP 绑定 =================
@router.get("/arp-dynamic")
def arp_dynamic(network: str = Query(default=""), user: dict[str, Any] = Depends(get_current_user)):
    return arp_binding.list_dynamic(network)


@router.post("/arp-dynamic/bind")
def arp_dynamic_bind(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        return arp_binding.bind_dynamic(payload.get("ids") or [], user)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# ================= IP 台账 =================
@router.get("/grid")
def ip_grid(network: str = Query(default=""), subnet_id: int | None = Query(default=None),
            user: dict[str, Any] = Depends(get_current_user)):
    try:
        return ipam.ip_grid(network=network, subnet_id=subnet_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/ips")
def list_ips(network: str = Query(default=""), subnet_id: int | None = Query(default=None),
             status: str = Query(default=""), q: str = Query(default=""),
             page: int = Query(default=1), page_size: int = Query(default=50),
             user: dict[str, Any] = Depends(get_current_user)):
    try:
        return ipam.list_ips(network=network, subnet_id=subnet_id, status=status, q=q, page=page, page_size=page_size)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/ips/expiring")
def expiring_ips(days: int = Query(default=30), network: str = Query(default=""),
                 user: dict[str, Any] = Depends(get_current_user)):
    return ipam.expiring_ips(days, network)


@router.post("/ips/allocate")
def allocate_ip(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = ipam.allocate_ip(
            payload.get("network_name", ""), payload.get("ip_address", ""),
            mac_address=payload.get("mac_address", ""), hostname=payload.get("hostname", ""),
            owner=payload.get("owner", ""), org=payload.get("org", ""), phone=payload.get("phone", ""),
            purpose=payload.get("purpose", ""), note=payload.get("note", ""),
            source="manual", operator=_operator(user), expires_at=payload.get("expires_at", ""),
        )
        audit.log("分配 IP", payload.get("ip_address", ""), f"使用人 {payload.get('owner', '')}，用途 {payload.get('purpose', '')}", user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/ips/reserve")
def reserve_ip(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = ipam.reserve_ip(
            payload.get("network_name", ""), payload.get("ip_address", ""),
            owner=payload.get("owner", ""), org=payload.get("org", ""),
            purpose=payload.get("purpose", ""), note=payload.get("note", ""), operator=_operator(user),
            expires_at=payload.get("expires_at", ""),
        )
        audit.log("保留 IP", payload.get("ip_address", ""), payload.get("purpose", ""), user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/ips/import")
def import_ips(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = ipam.import_csv(int(payload.get("subnet_id") or 0), payload.get("csv", ""), operator=_operator(user))
        audit.log(
            "批量导入 IP 台账", f"网段 #{payload.get('subnet_id', '')}",
            f"新增 {res.get('imported', 0)}，更新 {res.get('updated', 0)}，跳过 {res.get('skipped', 0)}，"
            f"失败 {res.get('failed', 0)}，提醒 {res.get('warning_count', 0)}",
            user,
        )
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/export")
def export_ips(network: str = Query(default=""), subnet_id: int | None = Query(default=None),
               status: str = Query(default=""), q: str = Query(default="")):
    text = ipam.export_csv(network=network, subnet_id=subnet_id, status=status, q=q)
    from datetime import date
    filename = f"netpivot-ipam-{date.today().isoformat()}.csv"
    return Response(content=text.encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/ips/{ip_id}")
def ip_detail(ip_id: int, user: dict[str, Any] = Depends(get_current_user)):
    try:
        return ipam.get_ip_detail(ip_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.put("/ips/{ip_id}")
def update_ip(ip_id: int, payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = ipam.update_ip(ip_id, payload, operator=_operator(user))
        audit.log("编辑 IP 台账", res.get("ip_address", f"#{ip_id}"), "字段：" + ",".join(payload.keys()), user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/ips/{ip_id}/release")
def release_ip(ip_id: int, user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = ipam.release_ip(ip_id, operator=_operator(user))
        audit.log("释放 IP", res.get("ip_address", f"#{ip_id}"), "", user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/ips/{ip_id}/bind")
def bind_mac(ip_id: int, payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = ipam.bind_mac(ip_id, payload.get("mac_address", ""), operator=_operator(user))
        audit.log("绑定 IP-MAC", res.get("ip_address", f"#{ip_id}"), f"MAC {payload.get('mac_address', '')}", user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/ips/{ip_id}/unbind")
def unbind_mac(ip_id: int, user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = ipam.unbind_mac(ip_id, operator=_operator(user))
        audit.log("解绑 IP-MAC", res.get("ip_address", f"#{ip_id}"), "", user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# ================= IP-使用者对应关系表 =================
@router.get("/user-mappings")
def list_user_mappings(network: str = Query(default=""), q: str = Query(default=""),
                       page: int = Query(default=1), page_size: int = Query(default=50),
                       user: dict[str, Any] = Depends(get_current_user)):
    return ip_user.list_mappings(network=network, q=q, page=page, page_size=page_size)


@router.post("/user-mappings")
def save_user_mapping(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = ip_user.save_mapping(payload, operator=_operator(user))
        audit.log("保存 IP-使用者对应", res.get("ip_address", ""),
                  f"使用人 {res.get('owner', '')}，单位 {res.get('org', '')}", user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.put("/user-mappings/{mapping_id}")
def update_user_mapping(mapping_id: int, payload: dict[str, Any] = Body(...),
                        user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = ip_user.save_mapping(payload, operator=_operator(user), mapping_id=mapping_id)
        audit.log("修改 IP-使用者对应", res.get("ip_address", f"#{mapping_id}"),
                  f"使用人 {res.get('owner', '')}，单位 {res.get('org', '')}", user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.delete("/user-mappings/{mapping_id}")
def delete_user_mapping(mapping_id: int, user: dict[str, Any] = Depends(get_current_user)):
    try:
        ip_user.delete_mapping(mapping_id, operator=_operator(user))
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    audit.log("删除 IP-使用者对应", f"#{mapping_id}", "", user)
    return {"ok": True}


@router.post("/user-mappings/sync-from-ledger")
def sync_user_mappings_from_ledger(payload: dict[str, Any] = Body(default={}),
                                   user: dict[str, Any] = Depends(get_current_user)):
    network = str(payload.get("network") or "").strip()
    res = ip_user.sync_from_ledger(network, operator=_operator(user))
    audit.log("从 IP 台账同步使用者对应关系", network or "全部网络",
              f"新增 {res.get('inserted', 0)}，补全 {res.get('updated', 0)}", user)
    return res


@router.post("/user-mappings/batch")
def batch_user_mappings(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    action = str(payload.get("action") or "").strip().lower()
    ids: list[int] = []
    for raw in payload.get("ids") or []:
        try:
            val = int(raw)
        except (TypeError, ValueError):
            continue
        if val not in ids:
            ids.append(val)
    if not ids and payload.get("all_filtered"):
        # 全选全部匹配：按当前网络与关键字筛选结果解析全部 id
        ids = ip_user.mapping_ids(
            str(payload.get("network") or "").strip(),
            str(payload.get("q") or "").strip(),
        )
    if not ids:
        raise HTTPException(400, "请选择至少一条对应关系记录")
    try:
        if action == "delete":
            affected = ip_user.batch_delete_mappings(ids, operator=_operator(user))
            act_name, detail = "批量删除 IP-使用者对应", f"{affected} 条"
        elif action == "update":
            fields = payload.get("fields") if isinstance(payload.get("fields"), dict) else {}
            affected = ip_user.batch_update_mappings(ids, fields, operator=_operator(user))
            act_name, detail = "批量修改 IP-使用者对应", f"{affected} 条，字段：" + ",".join(fields.keys())
        else:
            raise ValueError("不支持的操作类型")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log(act_name, f"{len(ids)} 条", detail, user)
    return {"ok": True, "affected": affected}


@router.post("/user-mappings/import")
def import_user_mappings(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = ip_user.import_csv(
            str(payload.get("csv") or ""),
            default_network=str(payload.get("network") or "").strip(),
            operator=_operator(user),
        )
        audit.log("导入 IP-使用者对应关系", f"共 {res.get('total', 0)} 行",
                  f"新增 {res.get('created', 0)}，更新 {res.get('updated', 0)}，失败 {res.get('failed', 0)}", user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/user-mappings/export")
def export_user_mappings(network: str = Query(default=""), q: str = Query(default="")):
    text = ip_user.export_csv(network=network, q=q)
    from datetime import date
    filename = f"netpivot-ip-users-{date.today().isoformat()}.csv"
    return Response(content=text.encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
