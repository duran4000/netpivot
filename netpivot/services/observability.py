"""可观测性：Syslog 接收/检索、主动探测、SNMP 轮询与端口指标趋势。"""
from __future__ import annotations

import datetime
import json
import logging
import re
import socket
import subprocess
import threading
import time
from typing import Any

from .. import db
from . import alerts as alerts_svc
from . import crypto
from . import snmp as snmp_client

logger = logging.getLogger("netpivot.observability")

# ================= Syslog =================
_SYSLOG_RE = re.compile(
    r"^<(\d{1,3})>(?:(?P<ts>[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}"
    r"|\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?))?\s*"
    r"(?P<rest>.*)$", re.S,
)
_TAG_RE = re.compile(r"^(?P<host>\S+)\s+(?P<app>[A-Za-z0-9_\-./]+?)(?:\[\d+\])?:\s*(?P<msg>.*)$", re.S)


def syslog_settings() -> dict[str, Any]:
    port_raw = db.get_setting("syslog_port", "5514") or "5514"
    try:
        port = max(1, min(int(port_raw), 65535))
    except ValueError:
        port = 5514
    keywords = [k.strip().lower() for k in (db.get_setting("syslog_alert_keywords", "") or "").split(",") if k.strip()]
    return {
        "enabled": (db.get_setting("syslog_enabled", "true") or "").lower() == "true",
        "port": port,
        "keywords": keywords,
    }


def parse_syslog_line(line: str) -> dict[str, Any]:
    """解析 RFC3164/5424 风格 Syslog 行，返回结构化字段。"""
    raw = (line or "").strip()
    pri = 13
    m = _SYSLOG_RE.match(raw)
    body = raw
    event_time = ""
    if m:
        try:
            pri = max(0, min(int(m.group(1)), 191))
        except ValueError:
            pri = 13
        event_time = (m.group("ts") or "").strip()
        body = (m.group("rest") or "").strip()
    else:
        m2 = re.match(r"^<(\d{1,3})>\s*(.*)$", raw)
        if m2:
            pri = max(0, min(int(m2.group(1)), 191))
            body = m2.group(2).strip()
    host = ""
    app_name = ""
    message = body
    tm = _TAG_RE.match(body)
    if tm:
        host = tm.group("host")
        app_name = tm.group("app")
        message = tm.group("msg")
    else:
        parts = body.split(None, 1)
        if len(parts) == 2:
            host, message = parts[0], parts[1]
        elif parts:
            message = parts[0]
    return {
        "facility": pri // 8,
        "severity": pri % 8,
        "host": host[:128],
        "app": app_name[:64],
        "message": message[:4000],
        "raw": raw[:4000],
        "event_time": event_time[:40],
    }


def ingest_syslog(line: str, source_ip: str = "") -> dict[str, Any]:
    item = parse_syslog_line(line)
    item["source_ip"] = source_ip or ""
    eid = db.execute(
        """INSERT INTO syslog_events(event_time, facility, severity, host, app, message, raw, source_ip)
           VALUES (?,?,?,?,?,?,?,?)""",
        (item["event_time"], item["facility"], item["severity"], item["host"], item["app"],
         item["message"], item["raw"], item["source_ip"]),
    )
    item["id"] = eid
    # 关键字告警（同一主机+关键字合并为一条，避免刷屏）
    try:
        cfg = syslog_settings()
        text_low = (item["message"] + " " + item["raw"]).lower()
        for kw in cfg["keywords"]:
            if kw and kw in text_low:
                alerts_svc.create(
                    "", "syslog_keyword", f"日志关键字告警：{kw}",
                    f"主机：{item['host'] or item['source_ip'] or '-'}\n应用：{item['app'] or '-'}\n{message_summary(item)}",
                    severity="warning", object_type="syslog",
                    object_id=f"{item['host'] or item['source_ip']}|{kw}",
                    fingerprint=f"syslog|{kw}|{item['host'] or item['source_ip']}",
                )
                break
    except Exception:  # noqa: BLE001
        logger.exception("Syslog 关键字告警处理失败")
    return item


def message_summary(item: dict[str, Any]) -> str:
    return (item.get("message") or "")[:500]


def list_syslog(q: str = "", host: str = "", severity_max: int | None = None, limit: int = 100) -> dict[str, Any]:
    where: list[str] = []
    params: list[Any] = []
    if q:
        where.append("(message LIKE ? OR raw LIKE ? OR app LIKE ?)")
        params.extend([f"%{q}%"] * 3)
    if host:
        where.append("host LIKE ?")
        params.append(f"%{host}%")
    if severity_max is not None:
        where.append("severity <= ?")
        params.append(int(severity_max))
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    total = db.query_one(f"SELECT COUNT(*) AS c FROM syslog_events{clause}", params)["c"]
    limit = max(1, min(int(limit or 100), 500))
    rows = db.query(f"SELECT * FROM syslog_events{clause} ORDER BY id DESC LIMIT ?", params + [limit])
    for r in rows:
        r["received_at"] = r.get("received_at") or ""
    return {"total": total, "items": rows}


class SyslogServer:
    """UDP Syslog 接收线程。"""

    def __init__(self) -> None:
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.port = 0
        self.error = ""

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self, host: str = "0.0.0.0", port: int = 5514) -> bool:
        if self.running:
            return True
        self._stop.clear()
        self.error = ""
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((host, int(port)))
            sock.settimeout(0.5)
        except OSError as exc:
            self.error = str(exc)
            try:
                if sock is not None:
                    sock.close()
            except OSError:
                pass
            logger.warning("Syslog 监听 %s:%s 失败: %s", host, port, exc)
            return False
        self._sock = sock
        self.port = int(port)
        self._thread = threading.Thread(target=self._loop, daemon=True, name="netpivot-syslog")
        self._thread.start()
        return True

    def _loop(self) -> None:
        while not self._stop.is_set():
            sock = self._sock
            if sock is None:
                break
            try:
                data, addr = sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                if self._stop.is_set():
                    break
                time.sleep(0.2)
                continue
            try:
                text = data.decode("utf-8", errors="replace")
                for line in [x for x in text.splitlines() if x.strip()][:20]:
                    ingest_syslog(line, addr[0] if addr else "")
            except Exception:  # noqa: BLE001
                logger.exception("Syslog 入库失败")

    def stop(self) -> None:
        self._stop.set()
        try:
            if self._sock is not None:
                self._sock.close()
        except OSError:
            pass
        self._sock = None
        if self._thread:
            self._thread.join(timeout=2)
        self._thread = None
        self.port = 0


syslog_server = SyslogServer()


# ================= 主动探测（Ping / TCP） =================
def probe_settings() -> dict[str, Any]:
    try:
        targets = json.loads(db.get_setting("probe_targets", "[]") or "[]")
    except Exception:  # noqa: BLE001
        targets = []
    if not isinstance(targets, list):
        targets = []
    try:
        interval = max(1, int(float(db.get_setting("probe_interval_minutes", "5") or 5)))
    except ValueError:
        interval = 5
    enabled = (db.get_setting("probe_enabled", "true") or "true").lower() != "false"
    return {"enabled": enabled, "targets": targets, "interval_minutes": interval,
            "last_run": db.get_setting("probe_last_run", "") or ""}


def normalize_probe_targets(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise ValueError("探测目标必须为数组")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw[:200]:
        if not isinstance(item, dict):
            continue
        target = str(item.get("target") or "").strip()
        if not target:
            continue
        method = str(item.get("method") or "ping").lower()
        if method not in ("ping", "tcp"):
            method = "ping"
        port = 0
        if method == "tcp":
            try:
                port = int(item.get("port") or 0)
            except (TypeError, ValueError):
                port = 0
            if port <= 0 or port > 65535:
                continue
        key = f"{method}:{target}:{port}"
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "name": str(item.get("name") or target).strip()[:64],
            "target": target[:128], "method": method, "port": port,
        })
    return out


def _ping(host: str, timeout: float = 2.0) -> tuple[bool, float, str]:
    import os

    cmd = (["ping", "-n", "1", "-w", str(int(timeout * 1000)), host] if os.name == "nt"
           else ["ping", "-c", "1", "-W", str(max(1, int(timeout))), host])
    started = time.time()
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout + 3, text=True)  # noqa: S603
        ok = proc.returncode == 0
        latency = round((time.time() - started) * 1000, 1)
        return ok, latency if ok else 0.0, "" if ok else (proc.stdout or proc.stderr or "不可达")[:160]
    except subprocess.TimeoutExpired:
        return False, 0.0, "ping 超时"
    except Exception as exc:  # noqa: BLE001
        return False, 0.0, f"ping 执行失败: {exc}"


def _tcp_probe(host: str, port: int, timeout: float = 2.0) -> tuple[bool, float, str]:
    started = time.time()
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True, round((time.time() - started) * 1000, 1), ""
    except OSError as exc:
        return False, 0.0, f"TCP {port} 连接失败: {exc}"


def probe_one(item: dict[str, Any], *, store: bool = True) -> dict[str, Any]:
    target = str(item.get("target") or "").strip()
    method = str(item.get("method") or "ping").lower()
    port = int(item.get("port") or 0)
    if method == "tcp":
        ok, latency, detail = _tcp_probe(target, port)
    else:
        ok, latency, detail = _ping(target)
    result = {
        "target": target, "name": str(item.get("name") or target), "method": method, "port": port,
        "ok": ok, "latency_ms": latency, "detail": detail,
    }
    if store and target:
        try:
            db.execute(
                """INSERT INTO probe_results(target, name, method, port, ok, latency_ms, detail)
                   VALUES (?,?,?,?,?,?,?)""",
                (target, result["name"], method, port, 1 if ok else 0, latency, detail[:300]),
            )
            if ok:
                alerts_svc.resolve(rule_key="probe_down", object_id=target)
            else:
                alerts_svc.create(
                    "", "probe_down", f"探测目标不可达：{result['name']}",
                    f"目标：{target}（{method}{':' + str(port) if method == 'tcp' else ''}）\n原因：{detail or '无响应'}",
                    severity="warning", object_type="probe", object_id=target,
                    fingerprint=f"probe|{target}",
                )
        except Exception:  # noqa: BLE001
            logger.exception("写入探测结果失败")
    return result


def run_probes(targets: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if targets is None:
        targets = probe_settings()["targets"]
    results = [probe_one(t) for t in targets]
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db.set_setting("probe_last_run", now)
    return {"checked_at": now, "results": results,
            "ok": sum(1 for r in results if r["ok"]), "failed": sum(1 for r in results if not r["ok"])}


def probe_overview(limit: int = 100) -> dict[str, Any]:
    cfg = probe_settings()
    latest: list[dict[str, Any]] = []
    for t in cfg["targets"]:
        row = db.query_one(
            "SELECT * FROM probe_results WHERE target = ? AND method = ? AND port = ? ORDER BY id DESC LIMIT 1",
            (t.get("target", ""), t.get("method", "ping"), int(t.get("port") or 0)),
        )
        item = dict(t)
        item["latest"] = dict(row) if row else None
        latest.append(item)
    history = db.query("SELECT * FROM probe_results ORDER BY id DESC LIMIT ?", (max(1, min(limit, 500)),))
    return {"enabled": cfg["enabled"], "targets": latest, "history": history,
            "interval_minutes": cfg["interval_minutes"], "last_run": cfg["last_run"]}


def maybe_run_probes() -> dict[str, Any] | None:
    cfg = probe_settings()
    if not cfg["enabled"] or not cfg["targets"]:
        return None
    last = cfg["last_run"]
    if last:
        try:
            last_dt = datetime.datetime.strptime(last[:19], "%Y-%m-%d %H:%M:%S")
            if (datetime.datetime.now() - last_dt).total_seconds() < cfg["interval_minutes"] * 60:
                return None
        except ValueError:
            pass
    return run_probes(cfg["targets"])


# ================= SNMP 轮询 =================
def snmp_settings(mask: bool = False) -> dict[str, Any]:
    try:
        targets = json.loads(db.get_setting("snmp_targets", "[]") or "[]")
    except Exception:  # noqa: BLE001
        targets = []
    if not isinstance(targets, list):
        targets = []
    normalized: list[dict[str, Any]] = []
    for item in targets:
        if not isinstance(item, dict):
            continue
        row = dict(item)
        plain = crypto.decrypt(str(row.get("community") or "")) or "public"
        row["community"] = "******" if mask else plain
        normalized.append(row)
    targets = normalized
    try:
        interval = max(1, int(float(db.get_setting("snmp_interval_minutes", "10") or 10)))
    except ValueError:
        interval = 10
    return {"targets": targets, "interval_minutes": interval,
            "last_run": db.get_setting("snmp_last_run", "") or ""}


def normalize_snmp_targets(raw: Any, existing: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise ValueError("SNMP 目标必须为数组")
    previous: dict[tuple[str, int], str] = {}
    for item in existing or []:
        if not isinstance(item, dict):
            continue
        host = str(item.get("host") or "").strip()
        try:
            port = int(item.get("port") or 161)
        except (TypeError, ValueError):
            port = 161
        previous[(host, port)] = str(item.get("community") or "")
    out: list[dict[str, Any]] = []
    for item in raw[:100]:
        if not isinstance(item, dict):
            continue
        host = str(item.get("host") or "").strip()
        if not host:
            continue
        try:
            port = max(1, min(int(item.get("port") or 161), 65535))
        except (TypeError, ValueError):
            port = 161
        oids: list[dict[str, str]] = []
        for o in item.get("oids") or []:
            if isinstance(o, dict) and str(o.get("oid") or "").strip():
                oids.append({"key": str(o.get("key") or o.get("oid")).strip()[:64],
                             "oid": str(o.get("oid")).strip()[:128]})
        if not oids:
            oids = [
                {"key": "sysDescr", "oid": "1.3.6.1.2.1.1.1.0"},
                {"key": "sysUpTime", "oid": "1.3.6.1.2.1.1.3.0"},
                {"key": "sysName", "oid": "1.3.6.1.2.1.1.5.0"},
            ]
        community = str(item.get("community") or "").strip()
        if not community or community == "******":
            community = previous.get((host, port)) or "public"
        elif crypto.is_encrypted(community):
            community = crypto.decrypt(community) or "public"
        out.append({
            "name": str(item.get("name") or host).strip()[:64],
            "host": host[:128], "port": port,
            "community": crypto.encrypt(community[:64]),
            "oids": oids,
        })
    return out


def poll_snmp_target(item: dict[str, Any]) -> dict[str, Any]:
    host = str(item.get("host") or "").strip()
    oids = [o["oid"] for o in item.get("oids") or [] if o.get("oid")]
    community = crypto.decrypt(str(item.get("community") or "")) or "public"
    res = snmp_client.get(host, community, oids,
                          port=int(item.get("port") or 161), timeout=2.0, retries=1)
    metrics: list[dict[str, Any]] = []
    if res["ok"]:
        for o in item.get("oids") or []:
            got = res["values"].get(o["oid"])
            if not got:
                continue
            kind, val = got.get("type"), got.get("value")
            numeric = isinstance(val, (int, float)) or (isinstance(val, str) and re.fullmatch(r"-?\d+(?:\.\d+)?", val))
            fval = float(val) if numeric else 0.0
            text_val = "" if numeric else str(val if val is not None else "")[:500]
            db.execute(
                "INSERT INTO snmp_samples(target, metric, value, text_value) VALUES (?,?,?,?)",
                (host, o["key"], fval, text_val),
            )
            metrics.append({"key": o["key"], "oid": o["oid"], "type": kind,
                            "value": fval if numeric else None, "text": text_val})
        alerts_svc.resolve(rule_key="snmp_down", object_id=host)
    else:
        alerts_svc.create(
            "", "snmp_down", f"SNMP 采集失败：{item.get('name') or host}",
            f"目标：{host}:{item.get('port') or 161}\n原因：{res.get('error') or '未知错误'}",
            severity="warning", object_type="device", object_id=host,
            fingerprint=f"snmp|{host}",
        )
    return {"target": host, "name": item.get("name") or host, "ok": res["ok"],
            "error": res.get("error", ""), "latency_ms": res.get("latency_ms", 0), "metrics": metrics}


def run_snmp(targets: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if targets is None:
        targets = snmp_settings()["targets"]
    results = [poll_snmp_target(t) for t in targets]
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db.set_setting("snmp_last_run", now)
    return {"checked_at": now, "results": results,
            "ok": sum(1 for r in results if r["ok"]), "failed": sum(1 for r in results if not r["ok"])}


def snmp_overview() -> dict[str, Any]:
    cfg = snmp_settings(mask=True)
    targets: list[dict[str, Any]] = []
    for t in cfg["targets"]:
        host = t.get("host", "")
        metrics: list[dict[str, Any]] = []
        for o in t.get("oids") or []:
            row = db.query_one(
                "SELECT * FROM snmp_samples WHERE target = ? AND metric = ? ORDER BY id DESC LIMIT 1",
                (host, o["key"]),
            )
            metrics.append({"key": o["key"], "oid": o["oid"],
                            "sample": dict(row) if row else None})
        item = dict(t)
        item["metrics"] = metrics
        targets.append(item)
    return {"targets": targets, "interval_minutes": cfg["interval_minutes"], "last_run": cfg["last_run"]}


def snmp_history(target: str, metric: str, limit: int = 60) -> list[dict[str, Any]]:
    return db.query(
        "SELECT * FROM snmp_samples WHERE target = ? AND metric = ? ORDER BY id DESC LIMIT ?",
        (target, metric, max(1, min(int(limit or 60), 500))),
    )[::-1]


def maybe_run_snmp() -> dict[str, Any] | None:
    cfg = snmp_settings()
    if not cfg["targets"]:
        return None
    last = cfg["last_run"]
    if last:
        try:
            last_dt = datetime.datetime.strptime(last[:19], "%Y-%m-%d %H:%M:%S")
            if (datetime.datetime.now() - last_dt).total_seconds() < cfg["interval_minutes"] * 60:
                return None
        except ValueError:
            pass
    return run_snmp(cfg["targets"])


# ================= 端口指标趋势（来自已解析接口表） =================
def record_port_metrics(network: str = "") -> int:
    """解析完成后把有流量/错包的端口指标追加到历史表，用于趋势图。"""
    where = ["(COALESCE(in_util,0) > 0 OR COALESCE(out_util,0) > 0 OR COALESCE(in_errors,0) > 0 OR COALESCE(out_errors,0) > 0)"]
    params: list[Any] = []
    if network:
        where.insert(0, "network_name = ?")
        params.append(network)
    sql = f"""INSERT INTO port_metric_samples(network_name, device_ip, interface, in_util, out_util,
                 in_errors, out_errors, phy_status)
              SELECT network_name, device_ip, name, COALESCE(in_util,0), COALESCE(out_util,0),
                     COALESCE(in_errors,0), COALESCE(out_errors,0), COALESCE(phy_status,'')
              FROM interface_table WHERE {' AND '.join(where)}"""
    try:
        with db.session() as conn:
            cur = conn.execute(sql, params)
            return int(cur.rowcount or 0)
    except Exception:  # noqa: BLE001
        logger.exception("记录端口指标失败")
        return 0


def port_trend(network: str, device_ip: str, interface: str, limit: int = 60) -> dict[str, Any]:
    rows = db.query(
        """SELECT * FROM port_metric_samples
           WHERE network_name = ? AND device_ip = ? AND interface = ?
           ORDER BY id DESC LIMIT ?""",
        (network, device_ip, interface, max(1, min(int(limit or 60), 500))),
    )[::-1]
    return {"network": network, "device_ip": device_ip, "interface": interface, "items": rows}


def top_ports(network: str = "", limit: int = 15) -> list[dict[str, Any]]:
    where = ""
    params: list[Any] = []
    if network:
        where = " WHERE network_name = ?"
        params.append(network)
    try:
        rows = db.query(
            f"""SELECT device_ip, name AS interface, in_util, out_util, in_errors, out_errors, phy_status
                FROM interface_table{where}
                ORDER BY MAX(COALESCE(in_util,0), COALESCE(out_util,0)) DESC LIMIT ?""",
            params + [max(1, min(int(limit or 15), 100))],
        )
        return rows
    except Exception:  # noqa: BLE001
        return []
