"""网络巡检报告：汇总健康分、风险、IPAM、端口与变更，生成自包含 HTML 并支持定时生成。"""
from __future__ import annotations

import datetime
import html
import re
from pathlib import Path
from typing import Any

from .. import config, db
from . import alerts as alert_svc
from . import health, ipam, ports

_STATUS_TEXT = {"good": "良好", "warn": "关注", "bad": "风险"}
_STATUS_COLOR = {"good": "#16a34a", "warn": "#d97706", "bad": "#dc2626"}


def _esc(v: Any) -> str:
    return html.escape("" if v is None else str(v))


def _level_of(score: float) -> str:
    return "good" if score >= 85 else "warn" if score >= 65 else "bad"


def generate(network: str = "", title_prefix: str = "网络巡检报告") -> dict[str, Any]:
    config.REPORT_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.now()
    ts = now.strftime("%Y%m%d_%H%M%S")
    h = health.compute(network or None, include_trends=True)
    summary = ipam.summary()
    nets = health._scope_networks(network or None)
    net_rows = []
    for net in nets:
        nh = health.compute(net, include_trends=False)
        raw = nh["raw"]
        net_rows.append({
            "network": net, "score": nh["score"], "level": nh["level"], "level_label": nh["level_label"],
            "devices": raw["devices"], "lldp": raw["lldp"], "arp": raw["arp"], "mac": raw["mac"],
            "ports_up": raw["ports_up"], "ports_down": raw["ports_down"],
            "ip_util": raw["ip"]["utilization"], "ip_conflicts": raw["ip"]["conflicts"],
            "unregistered": raw["ip"]["unregistered"], "last_parsed": raw["last_parsed"],
        })
    problem_ports = ports.problem_ports(network or "", 15)
    open_alerts = db.query(
        "SELECT * FROM alerts WHERE status IN ('open','acked')"
        + (" AND network_name = ?" if network else "")
        + " ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END, id DESC LIMIT 15",
        (network,) if network else (),
    )
    recent_changes = db.query(
        "SELECT * FROM change_events"
        + (" WHERE network_name = ?" if network else "")
        + " ORDER BY CASE severity WHEN 'warning' THEN 0 ELSE 1 END, id DESC LIMIT 15",
        (network,) if network else (),
    )
    score = h["score"]
    level = h["level"]
    color = _STATUS_COLOR.get(level, "#2563eb")
    dim_html = "".join(
        f"""<div class="dim">
              <div class="dim-head"><span>{_esc(d['label'])}</span><b style="color:{_STATUS_COLOR[d['status']]}">{_esc(d['value'])}</b></div>
              <div class="bar"><i style="width:{max(0, min(100, d['score']))}%;background:{_STATUS_COLOR[d['status']]}"></i></div>
              <div class="dim-detail">{_esc(d['detail'])}</div>
            </div>"""
        for d in h["dimensions"]
    )
    net_html = "".join(
        f"""<tr>
              <td><b>{_esc(n['network'])}</b></td>
              <td><span class="pill" style="background:{_STATUS_COLOR[n['level']]}">{n['score']} · {_esc(n['level_label'])}</span></td>
              <td>{n['devices']}</td><td>{n['lldp']}</td><td>{n['ports_up']} / {n['ports_down']}</td>
              <td>{n['ip_util']}%</td><td>{n['ip_conflicts']}</td><td>{n['unregistered']}</td>
              <td>{_esc(n['last_parsed'] or '-')}</td>
            </tr>"""
        for n in net_rows
    ) or '<tr><td colspan="9" class="muted">暂无网络数据</td></tr>'
    alert_html = "".join(
        f"""<tr>
              <td><span class="sev {_esc(a.get('severity'))}">{_esc(a.get('severity'))}</span></td>
              <td>{_esc(a.get('network_name') or '-')}</td>
              <td><b>{_esc(a.get('title'))}</b><div class="muted">{_esc((a.get('detail') or '')[:160])}</div></td>
              <td>{_esc(a.get('last_seen') or '')}</td>
            </tr>"""
        for a in open_alerts
    ) or '<tr><td colspan="4" class="muted">暂无未关闭告警</td></tr>'
    port_html = "".join(
        f"""<tr>
              <td><span class="sev {_esc(p['severity'])}">{'严重' if p['severity'] == 'critical' else '关注'}</span></td>
              <td>{_esc(p['network'])}</td>
              <td>{_esc(p['hostname'])}<div class="muted mono">{_esc(p['device_ip'])}</div></td>
              <td class="mono">{_esc(p['port'])}<div class="muted">{_esc(p['description'])}</div></td>
              <td>{_esc('；'.join(p['reasons']))}</td>
              <td>{_esc((p.get('neighbor') or {}).get('device') or '-')}</td>
            </tr>"""
        for p in problem_ports
    ) or '<tr><td colspan="6" class="muted">未发现高负载、错包或 STP 阻塞端口</td></tr>'
    change_html = "".join(
        f"""<tr>
              <td><span class="sev {'critical' if c.get('severity') == 'warning' else 'info'}">{_esc(c.get('severity'))}</span></td>
              <td>{_esc(c.get('network_name') or '-')}</td>
              <td>{_esc(c.get('device_ip') or '-')}</td>
              <td><b>{_esc(c.get('title'))}</b><div class="muted">{_esc((c.get('detail') or '')[:160])}</div></td>
              <td>{_esc(c.get('created_at') or '')}</td>
            </tr>"""
        for c in recent_changes
    ) or '<tr><td colspan="5" class="muted">暂无变更记录</td></tr>'
    scope_label = network or "全部网络"
    title = f"{title_prefix} · {scope_label}"
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{_esc(title)}</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;padding:28px;background:#f1f5f9;color:#1f2937;font-family:"Microsoft YaHei",-apple-system,"Segoe UI",sans-serif;font-size:13px}}
.wrap{{max-width:1080px;margin:0 auto}} .card{{background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:18px 20px;margin-bottom:16px}}
h1{{font-size:22px;margin:0 0 4px}} h2{{font-size:15px;margin:0 0 12px;color:#111827}} .muted{{color:#6b7280;font-size:12px}} .mono{{font-family:Consolas,monospace}}
.hero{{display:flex;align-items:center;gap:22px;flex-wrap:wrap}}
.ring{{width:108px;height:108px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:conic-gradient({color} {score * 3.6}deg,#e5e7eb 0);flex-shrink:0}}
.ring-inner{{width:82px;height:82px;border-radius:50%;background:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center}}
.ring-inner b{{font-size:26px;line-height:1.1;color:{color}}} .ring-inner span{{font-size:11px;color:#6b7280}}
.hero-meta{{flex:1;min-width:240px}} .hero-meta .tag{{display:inline-block;padding:2px 10px;border-radius:99px;background:{color};color:#fff;font-size:12px;margin-left:6px}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-top:14px}}
.kpi{{background:#f8fafc;border:1px solid #e5e7eb;border-radius:9px;padding:10px 12px}} .kpi b{{display:block;font-size:20px;color:#111827}} .kpi span{{font-size:11.5px;color:#6b7280}}
.dims{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}}
.dim{{border:1px solid #e5e7eb;border-radius:9px;padding:10px 12px;background:#fbfcfe}}
.dim-head{{display:flex;justify-content:space-between;font-size:12.5px;margin-bottom:6px;color:#374151}}
.bar{{height:6px;background:#e5e7eb;border-radius:99px;overflow:hidden}} .bar i{{display:block;height:100%;border-radius:99px}}
.dim-detail{{font-size:11.5px;color:#6b7280;margin-top:6px}}
table{{width:100%;border-collapse:collapse}} th{{text-align:left;font-size:11.5px;color:#6b7280;font-weight:600;padding:7px 8px;border-bottom:1px solid #e5e7eb;background:#f8fafc}}
td{{padding:8px;border-bottom:1px solid #f1f5f9;vertical-align:top}} tr:last-child td{{border-bottom:none}}
.pill{{color:#fff;padding:2px 8px;border-radius:99px;font-size:11.5px;white-space:nowrap}}
.sev{{display:inline-block;padding:1px 7px;border-radius:6px;font-size:11px;white-space:nowrap}}
.sev.critical{{background:#fee2e2;color:#b91c1c}} .sev.warning{{background:#fef3c7;color:#b45309}} .sev.info{{background:#e0f2fe;color:#0369a1}}
.foot{{text-align:center;color:#9ca3af;font-size:11.5px;margin-top:18px}}
@media print{{body{{background:#fff;padding:0}} .card{{break-inside:avoid;border-color:#ddd}}}}
</style></head><body><div class="wrap">
  <div class="card hero">
    <div class="ring"><div class="ring-inner"><b>{score}</b><span>健康分</span></div></div>
    <div class="hero-meta">
      <h1>{_esc(title)}<span class="tag">{_esc(h['level_label'])}</span></h1>
      <div class="muted">生成时间：{now.strftime('%Y-%m-%d %H:%M:%S')} · 统计范围：{_esc(scope_label)} · NetPivot 自动巡检</div>
      <div class="kpis">
        <div class="kpi"><b>{h['raw']['devices']}</b><span>已解析设备</span></div>
        <div class="kpi"><b>{h['raw']['lldp']}</b><span>LLDP 邻居</span></div>
        <div class="kpi"><b>{summary['total_ips']}</b><span>受管 IP 总数</span></div>
        <div class="kpi"><b>{summary['utilization']}%</b><span>IP 使用率</span></div>
        <div class="kpi"><b>{h['raw']['alerts'].get('active', 0)}</b><span>未关闭告警</span></div>
        <div class="kpi"><b>{len(problem_ports)}</b><span>异常端口</span></div>
      </div>
    </div>
  </div>
  <div class="card"><h2>健康分构成</h2><div class="dims">{dim_html}</div></div>
  <div class="card"><h2>各网络概览</h2><table>
    <thead><tr><th>网络</th><th>健康分</th><th>设备</th><th>LLDP</th><th>端口 UP/DOWN</th><th>IP 使用率</th><th>冲突/异常</th><th>未登记</th><th>最近解析</th></tr></thead>
    <tbody>{net_html}</tbody></table></div>
  <div class="card"><h2>未关闭告警（{len(open_alerts)}）</h2><table>
    <thead><tr><th>级别</th><th>网络</th><th>告警</th><th>最近发生</th></tr></thead><tbody>{alert_html}</tbody></table></div>
  <div class="card"><h2>异常端口（高负载 / 错包 / STP 阻塞）</h2><table>
    <thead><tr><th>级别</th><th>网络</th><th>设备</th><th>端口</th><th>原因</th><th>LLDP 对端</th></tr></thead><tbody>{port_html}</tbody></table></div>
  <div class="card"><h2>近期变更与漂移</h2><table>
    <thead><tr><th>级别</th><th>网络</th><th>设备</th><th>变更</th><th>时间</th></tr></thead><tbody>{change_html}</tbody></table></div>
  <div class="foot">NetPivot · 网络拓扑与运维管理平台 · 报告文件：{_esc('')}</div>
</div></body></html>"""
    safe_net = re.sub(r'[\\/:*?"<>|\s]+', "_", network or "all") or "all"
    name = f"report_{safe_net}_{ts}.html"
    path = config.REPORT_DIR / name
    path.write_text(doc, encoding="utf-8")
    result = {"ok": True, "name": name, "path": str(path), "html": doc,
              "created_at": now.strftime("%Y-%m-%d %H:%M:%S"),
              "network": network or "", "score": score, "level": level}
    try:
        from . import webhook

        webhook.send_event("report", {"name": name, "network": network or "", "score": score,
                                      "level": level, "created_at": result["created_at"]})
    except Exception:  # noqa: BLE001
        pass
    return result


def health_csv(network: str = "") -> str:
    """把健康驾驶舱的维度评分与关键指标导出为 CSV，便于在 Excel 中留存与对比。"""
    import csv
    import io

    from . import health as health_svc

    data = health_svc.compute(network or None, include_trends=False)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["网络", network or "全部"])
    writer.writerow(["健康分", data.get("score"), data.get("level_label")])
    writer.writerow(["生成时间", data.get("updated_at")])
    writer.writerow([])
    writer.writerow(["维度", "指标", "得分", "状态", "说明"])
    for d in data.get("dimensions") or []:
        writer.writerow([d.get("label"), d.get("value"), d.get("score"), d.get("status"), d.get("detail")])
    writer.writerow([])
    writer.writerow(["原始指标", "值"])
    for key, value in (data.get("raw") or {}).items():
        if isinstance(value, dict):
            for sub_key, sub_value in value.items():
                if isinstance(sub_value, (dict, list)):
                    continue
                writer.writerow([f"{key}.{sub_key}", sub_value])
        elif not isinstance(value, list):
            writer.writerow([key, value])
    return buf.getvalue()


def list_reports(limit: int = 50) -> list[dict[str, Any]]:
    config.REPORT_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(config.REPORT_DIR.glob("*.html"), key=lambda p: p.stat().st_mtime, reverse=True)[: max(1, limit)]
    items = []
    for p in files:
        st = p.stat()
        created = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        items.append({"name": p.name, "size": st.st_size, "mtime": st.st_mtime, "created_at": created})
    return items


def read_report(name: str) -> str:
    safe = Path(name).name
    path = config.REPORT_DIR / safe
    if not safe.endswith(".html") or not path.exists() or not path.is_file():
        raise ValueError("报告不存在")
    return path.read_text(encoding="utf-8")


def maybe_run_scheduled() -> dict[str, Any] | None:
    """由调度器周期调用：到点且今日未生成时自动生成全量巡检报告并通知管理员。"""
    if db.get_setting("report_enabled", "false").lower() != "true":
        return None
    now = datetime.datetime.now()
    today = now.strftime("%Y-%m-%d")
    if db.get_setting("report_last_date", "") == today:
        return None
    target = (db.get_setting("report_time", "08:00") or "08:00").strip()
    try:
        hh, mm = [int(x) for x in target.split(":", 1)]
    except ValueError:
        hh, mm = 8, 0
    if (now.hour, now.minute) < (hh, mm):
        return None
    db.set_setting("report_last_date", today)
    try:
        res = generate("", "每日网络巡检报告")
    except Exception:  # noqa: BLE001
        return None
    try:
        from . import notify

        admins = db.query("SELECT id FROM users WHERE role = 'admin' AND enabled = 1")
        for a in admins:
            notify.create_user_notification(a["id"], "每日巡检报告已生成",
                                            f"报告 {res['name']} 已生成，健康分 {res['score']}，可在系统维护中查看。")
        if db.get_setting("alert_wecom_enabled", "false").lower() == "true":
            from . import notifier, wecom

            if notifier.wecom_configured():
                wecom.send_text(f"【NetPivot】每日巡检报告已生成：{res['name']}，整体健康分 {res['score']}（{res['level']}）。")
    except Exception:  # noqa: BLE001
        pass
    return res
