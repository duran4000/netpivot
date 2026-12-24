"""运维增强接口：健康驾驶舱、端口面板、排障向导、故障影响、变更中心、告警、审计、通知、巡检报告与系统维护。"""
from __future__ import annotations

import base64
import binascii
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response

from .auth_api import get_current_user
from .. import config, db
from ..core import topology as topo
from ..services import (
    alerts, audit, changes, diagnose, guard, health, impact, manual_links, migration, notify as notify_svc,
    onboarding, ports, reports, search as search_svc, system as system_svc,
)

router = APIRouter(prefix="/api")


def _operator(user: dict[str, Any]) -> str:
    return user.get("username", "") or ""


# ================= 健康驾驶舱 =================
@router.get("/health/overview")
def health_overview(network: str = Query(default=""), user: dict[str, Any] = Depends(get_current_user)):
    return health.compute(network or None)


@router.get("/health/export")
def health_export(network: str = Query(default=""), user: dict[str, Any] = Depends(get_current_user)):
    """导出健康驾驶舱数据为 CSV（utf-8-sig，Excel 可直接打开）。"""
    from datetime import date

    text = reports.health_csv(network)
    filename = f"netpivot-health-{date.today().isoformat()}.csv"
    return Response(content=text.encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


# ================= 全局搜索 =================
@router.get("/ops/search")
def global_search(q: str = Query(default=""), limit: int = Query(default=30),
                  user: dict[str, Any] = Depends(get_current_user)):
    return search_svc.search(q, limit)


# ================= 排障向导 =================
@router.get("/ops/diagnose")
def diagnose_target(q: str = Query(default=""), network: str = Query(default=""),
                    user: dict[str, Any] = Depends(get_current_user)):
    try:
        return diagnose.diagnose(q, network)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# ================= 端口面板 =================
@router.get("/ops/ports/wall")
def ports_wall(network: str = Query(default=""), user: dict[str, Any] = Depends(get_current_user)):
    return ports.wall(network)


@router.get("/ops/ports/panel")
def ports_panel(network: str = Query(default=""), device_ip: str = Query(...),
                user: dict[str, Any] = Depends(get_current_user)):
    res = ports.panel(network, device_ip)
    if not res:
        raise HTTPException(404, "未找到该设备的端口数据")
    return res


# ================= 故障影响模拟 =================
@router.get("/analysis/{network}/impact")
def impact_simulate(network: str, node: str = Query(default=""), edge: str = Query(default=""),
                    user: dict[str, Any] = Depends(get_current_user)):
    try:
        if node:
            return impact.simulate_node(network, node)
        if edge:
            return impact.simulate_edge(network, edge)
        graph = topo.build_graph(network)
        nodes = [{"id": n.get("id"), "label": n.get("label"), "ip": n.get("ip", ""),
                  "role": n.get("role", ""), "managed": bool(n.get("managed"))}
                 for n in graph.get("nodes", [])]
        return {"network": network, "ranking": impact.node_ranking(network, 12),
                "nodes": nodes, "edges": graph.get("edges", []), "stats": graph.get("stats", {})}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# ================= 变更与拓扑时间线 =================
@router.get("/changes/runs")
def change_runs(network: str = Query(default=""), limit: int = Query(default=20),
                user: dict[str, Any] = Depends(get_current_user)):
    return {"runs": changes.list_runs(network, limit)}


@router.get("/changes/runs/{run_id}")
def change_run_detail(run_id: int, user: dict[str, Any] = Depends(get_current_user)):
    res = changes.get_run(run_id)
    if not res:
        raise HTTPException(404, "解析运行记录不存在")
    return res


@router.get("/changes")
def change_list(network: str = Query(default=""), run_id: int | None = Query(default=None),
                category: str = Query(default=""), severity: str = Query(default=""),
                q: str = Query(default=""), page: int = Query(default=1),
                page_size: int = Query(default=50), user: dict[str, Any] = Depends(get_current_user)):
    return changes.list_changes(network, run_id, category, severity, q, page, page_size)


@router.get("/topology/{network}/timeline")
def topology_timeline(network: str, user: dict[str, Any] = Depends(get_current_user)):
    return {"network": network, "runs": changes.timeline_runs(network)}


@router.get("/topology/{network}/timeline/{run_id}")
def topology_timeline_graph(network: str, run_id: int, user: dict[str, Any] = Depends(get_current_user)):
    res = changes.timeline_graph(network, run_id)
    if not res:
        raise HTTPException(404, "该时间点没有拓扑快照")
    return res


# ================= 拓扑布局持久化 =================
@router.get("/topology/{network}/layout")
def get_topology_layout(network: str, user: dict[str, Any] = Depends(get_current_user)):
    row = db.query_one(
        "SELECT * FROM topology_layouts WHERE network_name = ? AND layout_name = 'default'", (network,)
    )
    positions: dict[str, Any] = {}
    if row:
        try:
            positions = json.loads(row.get("positions_json") or "{}")
        except Exception:  # noqa: BLE001
            positions = {}
    return {"network": network, "positions": positions,
            "updated_at": row.get("updated_at") if row else "", "updated_by": row.get("updated_by") if row else ""}


@router.put("/topology/{network}/layout")
def save_topology_layout(network: str, payload: dict[str, Any] = Body(...),
                         user: dict[str, Any] = Depends(get_current_user)):
    positions = payload.get("positions") or {}
    if not isinstance(positions, dict) or len(positions) > 2000:
        raise HTTPException(400, "布局数据格式不正确")
    db.execute(
        """INSERT INTO topology_layouts(network_name, layout_name, positions_json, updated_by, updated_at)
           VALUES (?, 'default', ?, ?, datetime('now','localtime'))
           ON CONFLICT(network_name, layout_name) DO UPDATE SET positions_json=excluded.positions_json,
           updated_by=excluded.updated_by, updated_at=excluded.updated_at""",
        (network, json.dumps(positions, ensure_ascii=False), _operator(user)),
    )
    audit.log("拓扑布局保存", network, f"保存 {len(positions)} 个节点坐标", user)
    return {"ok": True}


@router.delete("/topology/{network}/layout")
def delete_topology_layout(network: str, user: dict[str, Any] = Depends(get_current_user)):
    db.execute("DELETE FROM topology_layouts WHERE network_name = ? AND layout_name = 'default'", (network,))
    audit.log("拓扑布局重置", network, "清除手工布局，恢复自动布局", user)
    return {"ok": True}


# ============ X6 端口拓扑布局（独立 layout_name，不影响 Cytoscape 拓扑布局） ============
X6_LAYOUT_NAME = "x6-ports"


@router.get("/topology/{network}/x6-layout")
def get_x6_layout(network: str, user: dict[str, Any] = Depends(get_current_user)):
    row = db.query_one(
        "SELECT * FROM topology_layouts WHERE network_name = ? AND layout_name = ?",
        (network, X6_LAYOUT_NAME),
    )
    positions: dict[str, Any] = {}
    if row:
        try:
            positions = json.loads(row.get("positions_json") or "{}")
        except Exception:  # noqa: BLE001
            positions = {}
    return {"network": network, "positions": positions,
            "updated_at": row.get("updated_at") if row else "",
            "updated_by": row.get("updated_by") if row else ""}


@router.put("/topology/{network}/x6-layout")
def save_x6_layout(network: str, payload: dict[str, Any] = Body(...),
                   user: dict[str, Any] = Depends(get_current_user)):
    positions = payload.get("positions") or {}
    if not isinstance(positions, dict) or len(positions) > 2000:
        raise HTTPException(400, "布局数据格式不正确")
    db.execute(
        """INSERT INTO topology_layouts(network_name, layout_name, positions_json, updated_by, updated_at)
           VALUES (?, ?, ?, ?, datetime('now','localtime'))
           ON CONFLICT(network_name, layout_name) DO UPDATE SET positions_json=excluded.positions_json,
           updated_by=excluded.updated_by, updated_at=excluded.updated_at""",
        (network, X6_LAYOUT_NAME, json.dumps(positions, ensure_ascii=False), _operator(user)),
    )
    audit.log("端口拓扑布局保存", network, f"保存 {len(positions)} 个节点坐标", user)
    return {"ok": True}


@router.delete("/topology/{network}/x6-layout")
def delete_x6_layout(network: str, user: dict[str, Any] = Depends(get_current_user)):
    db.execute("DELETE FROM topology_layouts WHERE network_name = ? AND layout_name = ?",
               (network, X6_LAYOUT_NAME))
    audit.log("端口拓扑布局重置", network, "清除端口拓扑手工布局，恢复自动布局", user)
    return {"ok": True}


# ============ 人工补充链路（跨传输电路 / LLDP 不可见直连） ============
@router.get("/topology/{network}/manual-links")
def list_manual_links(network: str, user: dict[str, Any] = Depends(get_current_user)):
    return {"items": manual_links.list_links(network)}


@router.get("/topology/{network}/manual-link-candidates")
def manual_link_candidates(network: str, user: dict[str, Any] = Depends(get_current_user)):
    return manual_links.candidates(network)


@router.post("/topology/{network}/manual-links")
def create_manual_link(network: str, payload: dict[str, Any] = Body(...),
                       user: dict[str, Any] = Depends(get_current_user)):
    try:
        row = manual_links.create_link(network, payload or {}, user)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    desc = f"{row.get('a_device_ip')}:{row.get('a_port')} ⇄ {row.get('b_device_ip')}:{row.get('b_port')}"
    extra = " | ".join(x for x in (row.get("circuit_no"), row.get("transport_desc"), row.get("remark")) if x)
    audit.log("新增补充链路", network, desc + (f" | {extra}" if extra else ""), user)
    return row


@router.delete("/topology/{network}/manual-links/{link_id}")
def delete_manual_link(network: str, link_id: int,
                       user: dict[str, Any] = Depends(get_current_user)):
    try:
        row = manual_links.delete_link(network, link_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    audit.log("删除补充链路", network,
              f"#{link_id} {row.get('a_device_ip')}:{row.get('a_port')} ⇄ {row.get('b_device_ip')}:{row.get('b_port')}",
              user)
    return {"ok": True}


# ================= 告警中心 =================
@router.get("/alerts")
def alert_list(status: str = Query(default=""), network: str = Query(default=""),
               severity: str = Query(default=""), q: str = Query(default=""),
               page: int = Query(default=1), page_size: int = Query(default=50),
               user: dict[str, Any] = Depends(get_current_user)):
    res = alerts.list_alerts(status, network, severity, q, page, page_size)
    res["summary"] = alerts.summary(network)
    res["networks"] = alerts.networks()
    return res


@router.get("/alerts/summary")
def alert_summary(network: str = Query(default=""), user: dict[str, Any] = Depends(get_current_user)):
    return alerts.summary(network)


@router.get("/alerts/silences")
def alert_silences(user: dict[str, Any] = Depends(get_current_user)):
    return {"items": alerts.list_silences(),
            "rules": [{"value": k, "label": v} for k, v in alerts.RULE_LABELS.items()]}


@router.post("/alerts/silences")
def create_alert_silence(payload: dict[str, Any] = Body(...),
                         user: dict[str, Any] = Depends(get_current_user)):
    row = alerts.create_silence(payload or {}, user)
    audit.log("新增告警静默", row.get("network_name") or "全部网络",
              f"规则={row.get('rule_key') or '全部'} 对象={row.get('object_id') or '全部'} "
              f"至 {row.get('ends_at')}，原因：{row.get('reason') or '-'}", user)
    return row


@router.delete("/alerts/silences/{silence_id}")
def delete_alert_silence(silence_id: int, user: dict[str, Any] = Depends(get_current_user)):
    alerts.delete_silence(silence_id)
    audit.log("取消告警静默", f"#{silence_id}", "", user)
    return {"ok": True}


@router.post("/alerts/{alert_id}/ack")
def alert_ack(alert_id: int, user: dict[str, Any] = Depends(get_current_user)):
    try:
        row = alerts.ack(alert_id, user)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("确认告警", f"#{alert_id}", row.get("title", ""), user)
    return row


@router.post("/alerts/{alert_id}/close")
def alert_close(alert_id: int, user: dict[str, Any] = Depends(get_current_user)):
    try:
        row = alerts.close(alert_id, user)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("关闭告警", f"#{alert_id}", row.get("title", ""), user)
    return row


# ================= 站内通知 =================
@router.get("/notifications")
def my_notifications(limit: int = Query(default=30), user: dict[str, Any] = Depends(get_current_user)):
    return notify_svc.list_user_notifications(int(user.get("id") or 0), limit)


@router.post("/notifications/read")
def read_notification(payload: dict[str, Any] = Body(default={}), user: dict[str, Any] = Depends(get_current_user)):
    nid = payload.get("id")
    notify_svc.mark_read(int(user.get("id") or 0), int(nid) if nid else None)
    return {"ok": True}


@router.post("/notifications/read-all")
def read_all_notifications(user: dict[str, Any] = Depends(get_current_user)):
    notify_svc.mark_read(int(user.get("id") or 0), None)
    return {"ok": True}


# ================= 操作审计 =================
@router.get("/audit")
def audit_logs(action: str = Query(default=""), username: str = Query(default=""),
               q: str = Query(default=""), start: str = Query(default=""), end: str = Query(default=""),
               page: int = Query(default=1), page_size: int = Query(default=50),
               user: dict[str, Any] = Depends(get_current_user)):
    return audit.list_logs(action, username, q, start, end, page, page_size)


# ================= 巡检报告 =================
@router.get("/reports")
def report_list(user: dict[str, Any] = Depends(get_current_user)):
    return {"items": reports.list_reports()}


@router.post("/reports/generate")
def report_generate(payload: dict[str, Any] = Body(default={}), user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = reports.generate((payload.get("network") or "").strip(), payload.get("title") or "网络巡检报告")
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"报告生成失败: {exc}") from exc
    audit.log("生成巡检报告", res["name"], f"网络={res.get('network') or '全部'} 健康分={res['score']}", user)
    return res


@router.get("/reports/{name}")
def report_get(name: str, user: dict[str, Any] = Depends(get_current_user)):
    try:
        content = reports.read_report(name)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"name": name, "html": content}


# ================= 运维通知/巡检设置 =================
@router.get("/settings/ops")
def get_ops_settings(user: dict[str, Any] = Depends(get_current_user)):
    return {
        "report_enabled": db.get_setting("report_enabled", "false").lower() == "true",
        "report_time": db.get_setting("report_time", "08:00") or "08:00",
        "alert_wecom_enabled": db.get_setting("alert_wecom_enabled", "false").lower() == "true",
        "util_alert_threshold": float(db.get_setting("util_alert_threshold", "90") or 90),
    }


@router.put("/settings/ops")
def save_ops_settings(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    if "report_enabled" in payload:
        db.set_setting("report_enabled", "true" if payload["report_enabled"] else "false")
    if "report_time" in payload:
        val = str(payload["report_time"] or "08:00").strip()
        db.set_setting("report_time", val)
    if "alert_wecom_enabled" in payload:
        db.set_setting("alert_wecom_enabled", "true" if payload["alert_wecom_enabled"] else "false")
    if "util_alert_threshold" in payload:
        try:
            th = max(50.0, min(100.0, float(payload["util_alert_threshold"])))
        except (TypeError, ValueError):
            th = 90.0
        db.set_setting("util_alert_threshold", str(th))
    audit.log("修改运维设置", "运维通知与巡检",
              f"巡检自动生成={payload.get('report_enabled')} 时间={payload.get('report_time')} 企微告警={payload.get('alert_wecom_enabled')}", user)
    return get_ops_settings()


# ================= 新手管理员引导 =================
@router.get("/onboarding")
def onboarding_status(user: dict[str, Any] = Depends(get_current_user)):
    return onboarding.status()


@router.post("/onboarding/demo")
def onboarding_seed_demo(user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = onboarding.seed_demo(user.get("username", "system"))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"演示数据生成失败: {exc}") from exc
    audit.log("加载演示数据", res.get("network", "DEMO"), res.get("message", ""), user)
    return res


# ================= 公网安全加固 =================
SECURITY_KEYS = (
    "sec_public_mode", "sec_ip_allowlist", "sec_trusted_proxies", "sec_allowed_hosts", "sec_cors_origins",
    "sec_rate_limit_enabled", "sec_rate_per_min", "sec_login_rate_per_min", "sec_login_fail_limit",
    "sec_block_minutes", "sec_max_body_mb", "sec_hsts",
)
SECURITY_BOOL_KEYS = {"sec_public_mode", "sec_rate_limit_enabled", "sec_hsts"}
SECURITY_INT_RANGES = {
    "sec_rate_per_min": (10, 100000), "sec_login_rate_per_min": (5, 10000), "sec_login_fail_limit": (3, 1000),
    "sec_block_minutes": (1, 1440), "sec_max_body_mb": (1, 100),
}


def _security_status(request: Request) -> dict[str, Any]:
    ip = guard.client_ip(request)
    https = request.url.scheme == "https" or (
        request.headers.get("x-forwarded-proto", "").lower() == "https"
        and guard.is_trusted_proxy(request.client.host if request.client else "")
    )
    return guard.status(https, ip)


@router.get("/settings/security")
def get_security_settings(request: Request, user: dict[str, Any] = Depends(get_current_user)):
    return _security_status(request)


@router.put("/settings/security")
def save_security_settings(request: Request, payload: dict[str, Any] = Body(...),
                           user: dict[str, Any] = Depends(get_current_user)):
    changed: list[str] = []
    for key in SECURITY_KEYS:
        if key not in payload:
            continue
        val = payload[key]
        if key in SECURITY_BOOL_KEYS:
            db.set_setting(key, "true" if bool(val) else "false")
        elif key in SECURITY_INT_RANGES:
            try:
                num = int(float(val))
            except (TypeError, ValueError):
                raise HTTPException(400, f"参数 {key} 必须为数字") from None
            lo, hi = SECURITY_INT_RANGES[key]
            db.set_setting(key, str(max(lo, min(hi, num))))
        else:
            text = str(val or "").strip()
            if len(text) > 2000:
                raise HTTPException(400, f"参数 {key} 过长")
            db.set_setting(key, text)
        changed.append(key)
    audit.log("修改安全设置", "公网安全加固", "变更项：" + ",".join(k.replace("sec_", "") for k in changed), user)
    return _security_status(request)


@router.post("/security/unblock")
def security_unblock(request: Request, payload: dict[str, Any] = Body(...),
                     user: dict[str, Any] = Depends(get_current_user)):
    ip = str(payload.get("ip") or "").strip()
    if not ip:
        raise HTTPException(400, "缺少 IP")
    guard.unblock(ip)
    audit.log("解除 IP 封禁", ip, "管理员手动解除限流封禁", user)
    return _security_status(request)


@router.get("/security/events")
def security_events(limit: int = Query(default=50), user: dict[str, Any] = Depends(get_current_user)):
    return audit.list_logs(action="安全事件", page=1, page_size=max(1, min(limit, 200)))


# ================= 系统维护：备份 / 恢复 / 自检 =================
@router.get("/system/diagnostics")
def system_diagnostics(user: dict[str, Any] = Depends(get_current_user)):
    return system_svc.diagnostics()


@router.get("/system/backup")
def system_backup(user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = system_svc.create_backup()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"备份失败: {exc}") from exc
    audit.log("下载数据库备份", res["name"], f"大小 {res['size']} 字节", user)
    return FileResponse(res["path"], filename=res["name"], media_type="application/octet-stream")


@router.get("/system/migration/export")
def migration_export(include_files: bool = Query(default=True), user: dict[str, Any] = Depends(get_current_user)):
    """导出整机迁移包（数据库 + 主密钥 + 快照等文件），用于换机部署。"""
    try:
        res = migration.export_package(include_files)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"导出迁移包失败: {exc}") from exc
    files = res["manifest"].get("files") or {}
    audit.log("导出整机迁移包", res["name"],
              f"大小 {res['size']} 字节，含目录 {', '.join(f'{k}:{v}' for k, v in files.items()) or '无'}", user)
    return FileResponse(res["path"], filename=res["name"], media_type="application/zip")


@router.post("/system/migration/import")
def migration_import(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    """导入整机迁移包：自动备份当前库后恢复数据库、主密钥与快照文件。"""
    raw = str(payload.get("data_base64") or "")
    if "," in raw and raw.startswith("data:"):
        raw = raw.split(",", 1)[1]
    if not raw:
        raise HTTPException(400, "请选择迁移包文件")
    try:
        blob = base64.b64decode(raw)
    except binascii.Error as exc:
        raise HTTPException(400, "迁移包文件无效") from exc
    try:
        res = migration.import_package(blob)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("导入整机迁移包", res.get("manifest", {}).get("source_data_dir", ""),
              f"恢复前自动备份 {res.get('pre_backup')}，主密钥{'已还原' if res.get('master_key_restored') else '未变更'}，"
              f"文件 {res.get('files')}", user)
    return res


@router.get("/system/backups")
def system_backups(user: dict[str, Any] = Depends(get_current_user)):
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    for p in sorted(config.BACKUP_DIR.glob("*.db"), key=lambda x: x.stat().st_mtime, reverse=True)[:30]:
        st = p.stat()
        items.append({"name": p.name, "size": st.st_size, "mtime": st.st_mtime})
    return {"items": items}


@router.post("/system/restore")
def system_restore(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    blob: bytes | None = None
    name = str(payload.get("name") or "").strip()
    try:
        if payload.get("data_base64"):
            raw = str(payload["data_base64"])
            if "," in raw and raw.startswith("data:"):
                raw = raw.split(",", 1)[1]
            blob = base64.b64decode(raw)
        elif name:
            safe = Path(name).name
            path = config.BACKUP_DIR / safe
            if not safe.endswith(".db") or not path.exists():
                raise ValueError("指定的服务器备份文件不存在")
            blob = path.read_bytes()
        else:
            raise ValueError("请选择备份文件或服务器上的备份")
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(400, f"备份文件无效: {exc}") from exc
    try:
        res = system_svc.restore_backup(blob)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("恢复数据库备份", name or "上传文件", f"恢复前自动备份 {res.get('pre_backup')}，恢复后 {res.get('counts')}", user)
    return res
