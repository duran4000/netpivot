"""网络使用申请接口：空闲 IP 申请、IP-MAC 绑定/解绑，以及管理员审批。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from .auth_api import get_current_user, require_perm
from ..services import audit, ipam, network_requests as svc

router = APIRouter(prefix="/api/requests")


@router.get("/networks")
def network_options(user: dict[str, Any] = Depends(require_perm("request.submit"))):
    return {"networks": svc.available_networks()}


@router.get("/grid")
def request_ip_grid(network: str = Query(...), user: dict[str, Any] = Depends(require_perm("request.submit"))):
    """为申请/审批弹窗提供精简版 C 段方块视图（仅暴露状态，不暴露台账隐私字段）。"""
    try:
        data = ipam.ip_grid(network=network)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    groups = []
    for g in data.get("groups", []):
        tiles = [{"ip": t.get("ip_address"), "octet": t.get("octet"), "tile_state": t.get("tile_state"),
                  "is_gateway": t.get("is_gateway"), "status": t.get("status")} for t in g.get("ips", [])]
        groups.append({
            "c_segment": g.get("c_segment"), "network_name": g.get("network_name"),
            "ips": tiles, "counts": g.get("counts", {}),
            "subnets": [{"id": s.get("id"), "name": s.get("name"), "cidr": s.get("cidr")} for s in g.get("subnets", [])],
            "total": g.get("total", len(tiles)),
        })
    return {"network": network, "groups": groups, "totals": data.get("totals", {})}


@router.get("/free-ips")
def free_ips(network: str = Query(...), subnet: str = Query(default=""), count: int = Query(default=5),
             user: dict[str, Any] = Depends(require_perm("request.submit"))):
    try:
        return svc.suggest_free_ips(network, subnet, count)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/mine")
def my_requests(status: str | None = Query(default=None), user: dict[str, Any] = Depends(get_current_user)):
    rows = svc.list_requests({**user, "role": user.get("role")}, status)
    return [r for r in rows if r["requester_id"] == user["id"]]


@router.get("")
def all_requests(status: str | None = Query(default=None),
                 user: dict[str, Any] = Depends(require_perm("request.review"))):
    return svc.list_requests(user, status)


@router.post("")
def create_request(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(require_perm("request.submit"))):
    try:
        return svc.submit(user, payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.patch("/{req_id}")
def review_request(req_id: int, payload: dict[str, Any] = Body(...),
                   user: dict[str, Any] = Depends(require_perm("request.review"))):
    try:
        res = svc.review_request(
            user, req_id, action=payload.get("action", ""), note=payload.get("note", ""),
            assigned_ip=payload.get("assigned_ip", ""),
        )
        request = res.get("request") or {}
        audit.log("审批网络申请", f"#{req_id} {request.get('status', '')}",
                  f"类型 {request.get('request_type_label', '')}，IP {request.get('ip_address', '')}", user)
        return res
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
