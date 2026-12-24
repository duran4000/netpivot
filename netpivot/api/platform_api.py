"""平台扩展 API：配置治理、可观测性、终端画像、工单、资产运维、自动发现、数据保留与指标导出。"""
from __future__ import annotations

import datetime
import json
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response
from fastapi.responses import PlainTextResponse

from .auth_api import get_current_user
from .. import db
from ..services import (
    api_tokens, asset_ops, audit, config_governance, discovery, observability, retention,
    terminals, tickets, topology_tools, webhook,
)
from ..services.tasks import task_manager

router = APIRouter(prefix="/api")


def _op(user: dict[str, Any]) -> str:
    return (user or {}).get("username", "") or ""


# ================= 配置治理 =================
@router.get("/config/rules")
def config_rules(user: dict[str, Any] = Depends(get_current_user)):
    return {"rules": config_governance.list_rules()}


@router.get("/config/compliance")
def config_compliance(network: str = Query(default=""), q: str = Query(default=""),
                      user: dict[str, Any] = Depends(get_current_user)):
    return config_governance.evaluate(network, q)


@router.get("/config/search")
def config_search(q: str = Query(default=""), network: str = Query(default=""),
                  limit: int = Query(default=100), user: dict[str, Any] = Depends(get_current_user)):
    return config_governance.search_configs(q, network, limit)


@router.get("/config/versions")
def config_versions(network: str = Query(...), device_ip: str = Query(...),
                    user: dict[str, Any] = Depends(get_current_user)):
    try:
        return config_governance.list_config_versions(network, device_ip)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/config/diff")
def config_diff(network: str = Query(...), device_ip: str = Query(...),
                a: str = Query(...), b: str = Query(...),
                user: dict[str, Any] = Depends(get_current_user)):
    try:
        return config_governance.config_diff(network, device_ip, a, b)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# ================= 可观测性：Syslog / 主动探测 / SNMP / 端口趋势 =================
@router.get("/observability/overview")
def observability_overview(user: dict[str, Any] = Depends(get_current_user)):
    sys_cfg = observability.syslog_settings()
    return {
        "syslog": {**sys_cfg, "running": observability.syslog_server.running,
                   "listen_port": observability.syslog_server.port,
                   "error": observability.syslog_server.error},
        "probes": observability.probe_settings(),
        "snmp": observability.snmp_settings(mask=True),
    }


@router.get("/observability/syslog")
def syslog_list(q: str = Query(default=""), host: str = Query(default=""),
                severity_max: int | None = Query(default=None), limit: int = Query(default=100),
                user: dict[str, Any] = Depends(get_current_user)):
    return observability.list_syslog(q, host, severity_max, limit)


@router.get("/observability/syslog/settings")
def syslog_settings(user: dict[str, Any] = Depends(get_current_user)):
    cfg = observability.syslog_settings()
    return {**cfg, "running": observability.syslog_server.running,
            "listen_port": observability.syslog_server.port, "error": observability.syslog_server.error}


@router.put("/observability/syslog/settings")
def save_syslog_settings(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    if "enabled" in payload:
        db.set_setting("syslog_enabled", "true" if payload["enabled"] else "false")
    if "port" in payload:
        try:
            port = int(payload["port"])
        except (TypeError, ValueError):
            raise HTTPException(400, "Syslog 端口必须为数字") from None
        if port < 1 or port > 65535:
            raise HTTPException(400, "Syslog 端口范围为 1-65535")
        db.set_setting("syslog_port", str(port))
    if "keywords" in payload:
        kws = payload["keywords"]
        if isinstance(kws, list):
            kws = ",".join(str(x).strip() for x in kws if str(x).strip())
        db.set_setting("syslog_alert_keywords", str(kws or "")[:1000])
    cfg = observability.syslog_settings()
    observability.syslog_server.stop()
    if cfg["enabled"]:
        observability.syslog_server.start(port=cfg["port"])
    audit.log("修改 Syslog 设置", "可观测性",
              f"启用={cfg['enabled']} 端口={cfg['port']} 关键字={','.join(cfg['keywords'])}", user)
    return {**cfg, "running": observability.syslog_server.running,
            "listen_port": observability.syslog_server.port, "error": observability.syslog_server.error}


@router.post("/observability/syslog/ingest")
def syslog_ingest(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    line = str(payload.get("line") or "").strip()
    if not line:
        raise HTTPException(400, "缺少 syslog 内容")
    return observability.ingest_syslog(line, str(payload.get("source_ip") or ""))


@router.post("/observability/syslog/clear")
def syslog_clear(user: dict[str, Any] = Depends(get_current_user)):
    with db.session() as conn:
        count = conn.execute("DELETE FROM syslog_events").rowcount
    audit.log("清空 Syslog 事件", "可观测性", f"删除 {count} 条", user)
    return {"ok": True, "deleted": count}


@router.get("/observability/probes")
def probes_overview(limit: int = Query(default=100), user: dict[str, Any] = Depends(get_current_user)):
    return observability.probe_overview(limit)


@router.put("/observability/probes")
def save_probes(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        targets = observability.normalize_probe_targets(payload.get("targets") or [])
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.set_setting("probe_targets", json.dumps(targets, ensure_ascii=False))
    if "enabled" in payload:
        db.set_setting("probe_enabled", "true" if payload["enabled"] else "false")
    if "interval_minutes" in payload:
        try:
            minutes = max(1, min(int(float(payload["interval_minutes"])), 1440))
        except (TypeError, ValueError):
            raise HTTPException(400, "探测间隔必须为数字") from None
        db.set_setting("probe_interval_minutes", str(minutes))
    audit.log("修改主动探测目标", "可观测性", f"{len(targets)} 个目标", user)
    return observability.probe_overview()


@router.post("/observability/probes/run")
def run_probes_now(payload: dict[str, Any] = Body(default={}), user: dict[str, Any] = Depends(get_current_user)):
    targets = None
    if isinstance(payload, dict) and payload.get("targets"):
        try:
            targets = observability.normalize_probe_targets(payload.get("targets"))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    if targets is None:
        targets = observability.probe_settings()["targets"]
    if not targets:
        raise HTTPException(400, "请先添加探测目标并保存配置")
    return observability.run_probes(targets)


@router.get("/observability/snmp")
def snmp_overview(user: dict[str, Any] = Depends(get_current_user)):
    return observability.snmp_overview()


@router.put("/observability/snmp")
def save_snmp(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        existing = observability.snmp_settings()["targets"]
        targets = observability.normalize_snmp_targets(payload.get("targets") or [], existing=existing)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.set_setting("snmp_targets", json.dumps(targets, ensure_ascii=False))
    if "interval_minutes" in payload:
        try:
            minutes = max(1, min(int(float(payload["interval_minutes"])), 1440))
        except (TypeError, ValueError):
            raise HTTPException(400, "SNMP 采集间隔必须为数字") from None
        db.set_setting("snmp_interval_minutes", str(minutes))
    audit.log("修改 SNMP 采集目标", "可观测性", f"{len(targets)} 个目标", user)
    return observability.snmp_overview()


@router.post("/observability/snmp/poll")
def snmp_poll_now(payload: dict[str, Any] = Body(default={}), user: dict[str, Any] = Depends(get_current_user)):
    targets = None
    if isinstance(payload, dict) and payload.get("targets"):
        try:
            targets = observability.normalize_snmp_targets(payload.get("targets"))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    return observability.run_snmp(targets)


@router.get("/observability/snmp/history")
def snmp_history(target: str = Query(...), metric: str = Query(...), limit: int = Query(default=60),
                 user: dict[str, Any] = Depends(get_current_user)):
    return {"target": target, "metric": metric,
            "items": observability.snmp_history(target, metric, limit)}


@router.get("/observability/ports/trend")
def port_trend(network: str = Query(...), device_ip: str = Query(...), interface: str = Query(...),
               limit: int = Query(default=60), user: dict[str, Any] = Depends(get_current_user)):
    return observability.port_trend(network, device_ip, interface, limit)


@router.get("/observability/ports/top")
def top_ports(network: str = Query(default=""), limit: int = Query(default=15),
              user: dict[str, Any] = Depends(get_current_user)):
    return {"items": observability.top_ports(network, limit)}


@router.get("/observability/webhook")
def get_webhook(user: dict[str, Any] = Depends(get_current_user)):
    return webhook.config()


@router.put("/observability/webhook")
def save_webhook(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    if "enabled" in payload:
        db.set_setting("webhook_enabled", "true" if payload["enabled"] else "false")
    if "url" in payload:
        url = str(payload.get("url") or "").strip()
        if url and not url.startswith(("http://", "https://")):
            raise HTTPException(400, "Webhook 地址必须以 http:// 或 https:// 开头")
        db.set_setting("webhook_url", url[:500])
    if "events" in payload:
        raw = payload.get("events")
        items = raw if isinstance(raw, list) else str(raw or "").split(",")
        events = [e for e in (str(x).strip() for x in items) if e in webhook.EVENT_LABELS]
        db.set_setting("webhook_events", ",".join(events) or "alert")
    audit.log("修改 Webhook 设置", "通知事件", str(webhook.config()), user)
    return webhook.config()


@router.post("/observability/webhook/test")
def test_webhook(payload: dict[str, Any] = Body(default={}), user: dict[str, Any] = Depends(get_current_user)):
    cfg = webhook.config()
    url = str((payload or {}).get("url") or cfg["url"] or "").strip()
    if not url:
        raise HTTPException(400, "请先填写 Webhook 地址")
    ok, msg = webhook.post_json(url, {
        "event": "test", "title": "NetPivot Webhook 测试",
        "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "operator": _op(user),
    })
    return {"ok": ok, "message": msg}


# ================= 终端画像 =================
@router.get("/terminals")
def terminals_list(network: str = Query(default=""), q: str = Query(default=""),
                   only_anomaly: bool = Query(default=False), page: int = Query(default=1),
                   page_size: int = Query(default=100), user: dict[str, Any] = Depends(get_current_user)):
    return terminals.terminal_ledger(network, q, only_anomaly, page, page_size)


# ================= 工单中心 =================
@router.get("/tickets")
def tickets_list(status: str = Query(default=""), network: str = Query(default=""),
                 priority: str = Query(default=""), q: str = Query(default=""),
                 page: int = Query(default=1), page_size: int = Query(default=50),
                 user: dict[str, Any] = Depends(get_current_user)):
    return tickets.list_tickets(status, network, priority, q, page=page, page_size=page_size)


@router.post("/tickets")
def ticket_create(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        row = tickets.create_ticket(
            payload.get("title", ""), payload.get("content", ""),
            ticket_type=payload.get("ticket_type") or "manual",
            priority=payload.get("priority") or "normal",
            network_name=payload.get("network_name") or "",
            assignee=payload.get("assignee") or "",
            created_by=_op(user),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("创建工单", f"#{row['id']}", row.get("title", ""), user)
    return row


@router.patch("/tickets/{tid}")
def ticket_update(tid: int, payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        row = tickets.update_ticket(tid, payload or {}, user)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("更新工单", f"#{tid}", f"状态={row.get('status')} 处理人={row.get('assignee') or '-'}", user)
    return row


@router.post("/tickets/from-alert/{alert_id}")
def ticket_from_alert(alert_id: int, user: dict[str, Any] = Depends(get_current_user)):
    try:
        row = tickets.from_alert(alert_id, user)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("告警转工单", f"告警 #{alert_id} -> 工单 #{row['id']}", row.get("title", ""), user)
    return row


# ================= 数据保留策略 =================
def _retention_settings() -> dict[str, Any]:
    out: dict[str, Any] = {
        "enabled": (db.get_setting("retention_enabled", "false") or "").lower() == "true",
        "last_run": db.get_setting("retention_last_run", "") or "",
    }
    for key, default in retention.RETENTION_KEYS.items():
        raw = db.get_setting(key, str(default)) or str(default)
        try:
            out[key] = int(float(raw))
        except ValueError:
            out[key] = default
    return out


@router.get("/system/retention")
def get_retention(user: dict[str, Any] = Depends(get_current_user)):
    return _retention_settings()


@router.put("/system/retention")
def save_retention(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    if "enabled" in payload:
        db.set_setting("retention_enabled", "true" if payload["enabled"] else "false")
    for key in retention.RETENTION_KEYS:
        if key in payload:
            try:
                days = int(float(payload[key]))
            except (TypeError, ValueError):
                raise HTTPException(400, f"{key} 必须为数字") from None
            db.set_setting(key, str(max(0, min(days, 3650))))
    audit.log("修改数据保留策略", "系统维护", json.dumps(_retention_settings(), ensure_ascii=False), user)
    return _retention_settings()


@router.post("/system/retention/preview")
def retention_preview(user: dict[str, Any] = Depends(get_current_user)):
    return retention.preview()


@router.post("/system/retention/clean")
def retention_clean(payload: dict[str, Any] = Body(default={}), user: dict[str, Any] = Depends(get_current_user)):
    dry_run = bool((payload or {}).get("dry_run", False))
    result = retention.cleanup(dry_run=dry_run)
    if not dry_run:
        audit.log("执行数据清理", "系统维护",
                  f"快照 {result['snapshots']} 个，备份 {result['backups']} 个，表行 {sum(result['tables'].values())} 行", user)
    return result


# ================= 资产运维：生命周期 / CSV 导入导出 =================
@router.get("/assets/lifecycle")
def asset_lifecycle(network: str = Query(default=""), user: dict[str, Any] = Depends(get_current_user)):
    return asset_ops.list_lifecycle(network)


@router.put("/assets/lifecycle")
def asset_lifecycle_save(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        row = asset_ops.save_lifecycle(payload.get("network_name", ""), payload.get("device_ip", ""), payload or {}, user)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("更新资产生命周期", f"{row['network_name']} / {row['device_ip']}",
              f"位置={row.get('location') or '-'} 责任人={row.get('owner') or '-'}", user)
    return row


@router.get("/assets/devices/export")
def devices_export(network: str = Query(default=""), user: dict[str, Any] = Depends(get_current_user)):
    csv_text = asset_ops.export_devices_csv(network)
    return Response(content=csv_text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=netpivot-devices.csv"})


@router.post("/assets/devices/import")
def devices_import(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    text = str(payload.get("csv") or "")
    try:
        stats = asset_ops.import_devices_csv(text, str(payload.get("network") or "").strip())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("导入设备 CSV", f"新增 {stats['created']} 更新 {stats['updated']}",
              f"关联网络 {stats['linked']}，错误 {len(stats['errors'])}", user)
    return stats


# ================= 自动发现 =================
@router.post("/discovery/scan")
def discovery_scan(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        res = discovery.discover(
            network=str(payload.get("network") or ""),
            cidr=str(payload.get("cidr") or ""),
            subnet_id=payload.get("subnet_id"),
            ports=payload.get("ports"),
            timeout=float(payload.get("timeout") or 1.0),
            max_hosts=int(payload.get("max_hosts") or 4096),
            cidrs=payload.get("cidrs"),
            subnet_ids=payload.get("subnet_ids"),
            ports_mode=str(payload.get("ports_mode") or ""),
            workers=int(payload.get("workers") or discovery.DEFAULT_WORKERS),
            retries=int(payload.get("retries") if payload.get("retries") is not None else 1),
            ping=bool(payload.get("ping")),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("自动发现扫描", res["cidr"], f"存活 {res['found']}，未纳管 {res['unknown']}", user)
    return res


@router.post("/discovery/scan/start")
def discovery_scan_start(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    """异步扫描：立即返回任务信息，扫描进度与结果通过 /discovery/scan/progress 查询。"""
    try:
        job = discovery.start_scan_job(
            network=str(payload.get("network") or ""),
            cidr=str(payload.get("cidr") or ""),
            subnet_id=payload.get("subnet_id"),
            ports=payload.get("ports"),
            timeout=float(payload.get("timeout") or 1.0),
            max_hosts=int(payload.get("max_hosts") or 4096),
            cidrs=payload.get("cidrs"),
            subnet_ids=payload.get("subnet_ids"),
            ports_mode=str(payload.get("ports_mode") or ""),
            workers=int(payload.get("workers") or discovery.DEFAULT_WORKERS),
            retries=int(payload.get("retries") if payload.get("retries") is not None else 1),
            ping=bool(payload.get("ping")),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.log("自动发现扫描", job.get("cidrs") and ", ".join(job["cidrs"]) or "",
              f"任务 {job['job_id']}，{job['total']} 个地址 × {job['port_count']} 个端口"
              f"（{job.get('ports_mode')}），Ping={'是' if job.get('ping') else '否'}", user)
    return job


@router.get("/discovery/scan/progress")
def discovery_scan_progress(job_id: str = Query(...), user: dict[str, Any] = Depends(get_current_user)):
    job = discovery.get_scan_job(job_id)
    if not job:
        raise HTTPException(404, "扫描任务不存在或已过期")
    return job


@router.post("/discovery/scan/cancel")
def discovery_scan_cancel(payload: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(get_current_user)):
    job = discovery.cancel_scan_job(str(payload.get("job_id") or ""))
    if not job:
        raise HTTPException(404, "扫描任务不存在或已过期")
    if job.get("state") == "running":
        audit.log("停止自动发现扫描", job.get("cidrs") and ", ".join(job["cidrs"]) or "",
                  f"任务 {job['job_id']}，已探测 {job['scanned']}/{job['total']}", user)
    return job


@router.get("/discovery/scans")
def discovery_scans(limit: int = Query(default=20), user: dict[str, Any] = Depends(get_current_user)):
    return {"items": discovery.list_scans(limit)}


@router.get("/discovery/last")
def discovery_last(user: dict[str, Any] = Depends(get_current_user)):
    return discovery.last_scan() or {}


# ================= 拓扑深化：VLAN 图层 / 任意快照对比 =================
@router.get("/topology/{network}/layers/vlan")
def topology_vlan_layer(network: str, vlan_id: int = Query(...), user: dict[str, Any] = Depends(get_current_user)):
    try:
        return topology_tools.vlan_layer(network, vlan_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/topology/{network}/snapshots")
def topology_snapshots(network: str, limit: int = Query(default=30), user: dict[str, Any] = Depends(get_current_user)):
    return {"network": network, "runs": topology_tools.topology_runs(network, limit)}


@router.get("/topology/{network}/compare")
def topology_compare(network: str, from_run: int = Query(...), to_run: int = Query(...),
                     user: dict[str, Any] = Depends(get_current_user)):
    try:
        return topology_tools.compare_runs(network, from_run, to_run)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# ================= Prometheus 指标导出 =================
@router.get("/metrics")
def metrics(user: dict[str, Any] = Depends(get_current_user)):
    def count(sql: str, params: tuple = ()) -> int:
        try:
            row = db.query_one(sql, params)
            return int(row["c"] if row else 0)
        except Exception:  # noqa: BLE001
            return 0

    tasks = task_manager.list(100)
    running = sum(1 for t in tasks if t.get("status") == "running")
    failed = sum(1 for t in tasks if t.get("status") == "failed")
    alerts_active = count("SELECT COUNT(*) AS c FROM alerts WHERE status IN ('open','acked')")
    alerts_critical = count("SELECT COUNT(*) AS c FROM alerts WHERE status IN ('open','acked') AND severity = 'critical'")
    tickets_active = count("SELECT COUNT(*) AS c FROM tickets WHERE status IN ('open','in_progress')")
    ip_conflicts = count("SELECT COUNT(*) AS c FROM ip_addresses WHERE status = 'conflict'")
    lines = [
        "# HELP netpivot_devices_total 纳管设备总数",
        "# TYPE netpivot_devices_total gauge",
        f"netpivot_devices_total {count('SELECT COUNT(*) AS c FROM devices')}",
        f"netpivot_assets_total {count('SELECT COUNT(*) AS c FROM device_assets')}",
        f"netpivot_lldp_links_total {count('SELECT COUNT(*) AS c FROM lldp_neighbors')}",
        f"netpivot_alerts_active {alerts_active}",
        f"netpivot_alerts_critical {alerts_critical}",
        f"netpivot_tickets_active {tickets_active}",
        f"netpivot_syslog_events_total {count('SELECT COUNT(*) AS c FROM syslog_events')}",
        f"netpivot_tasks_running {running}",
        f"netpivot_tasks_failed {failed}",
        f"netpivot_ip_total {count('SELECT COUNT(*) AS c FROM ip_addresses')}",
        f"netpivot_ip_conflicts {ip_conflicts}",
    ]
    return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4; charset=utf-8")
