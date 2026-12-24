"""网络自动发现：按网段扫描存活主机并比对台账，提示未纳管设备。"""
from __future__ import annotations

import datetime
import ipaddress
import json
import os
import re
import socket
import subprocess
import threading
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from typing import Any

from .. import db
from .terminals import oui_vendor

DEFAULT_PORTS = (22, 23)
MAX_CUSTOM_PORTS = 1024
LARGE_PORT_SCAN_HOST_LIMIT = 64
RETRY_MAX_CONCURRENCY = 16  # 补扫时的最大并发，避免高并发被网络设备限速导致漏报
DEFAULT_WORKERS = 16


def parse_ports(raw: Any) -> list[int]:
    """解析端口（逗号/空格分隔，支持范围如 8000-8010）；为空时使用默认端口 22,23。"""
    if raw is None or raw == "":
        return list(DEFAULT_PORTS)
    if isinstance(raw, str):
        seq = [x.strip() for x in re.split(r"[,\s;，；]+", raw) if x.strip()]
    elif isinstance(raw, (list, tuple, set)):
        seq = list(raw)
    else:
        seq = []
    out: list[int] = []
    for x in seq:
        text = str(x).strip()
        if not text:
            continue
        if "-" in text:
            parts = text.split("-", 1)
            try:
                start, end = int(parts[0]), int(parts[1])
            except ValueError:
                continue
            if start > end:
                start, end = end, start
            for p in range(max(1, start), min(65535, end) + 1):
                if p not in out:
                    out.append(p)
        else:
            try:
                p = int(text)
            except ValueError:
                continue
            if 1 <= p <= 65535 and p not in out:
                out.append(p)
        if len(out) > MAX_CUSTOM_PORTS:
            raise ValueError(f"端口数量过多（自定义端口上限 {MAX_CUSTOM_PORTS} 个），请缩小范围或改用全端口扫描")
    return out or list(DEFAULT_PORTS)


def resolve_ports(ports_mode: str = "", ports: Any = None) -> list[int]:
    """按端口模式解析端口列表：full=1-65535 全端口；preset/custom 走 parse_ports。"""
    if (ports_mode or "").strip().lower() == "full":
        return list(range(1, 65536))
    return parse_ports(ports)


def expand_hosts(cidr: str, max_hosts: int = 4096) -> list[str]:
    net = ipaddress.ip_network((cidr or "").strip(), strict=False)
    if net.version != 4:
        raise ValueError("当前仅支持 IPv4 网段")
    hosts = list(net.hosts()) if net.prefixlen < 31 else [net.network_address]
    if len(hosts) > max_hosts:
        raise ValueError(f"网段过大（{len(hosts)} 个地址，上限 {max_hosts}），请缩小 CIDR 范围")
    return [str(h) for h in hosts]


def parse_cidrs(raw: Any) -> list[str]:
    """解析单个或多个 CIDR（支持逗号/分号/空白/换行分隔，或字符串列表），返回规范化去重后的网段列表。"""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple, set)):
        out: list[str] = []
        for x in raw:
            for c in parse_cidrs(x):
                if c not in out:
                    out.append(c)
        return out
    out = []
    for piece in re.split(r"[,，;；\s]+", str(raw)):
        piece = piece.strip()
        if not piece:
            continue
        net = ipaddress.ip_network(piece, strict=False)
        if net.version != 4:
            raise ValueError("当前仅支持 IPv4 网段")
        cidr = str(net)
        if cidr not in out:
            out.append(cidr)
    return out


def _probe_port(ip: str, port: int, timeout: float) -> int | None:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return port
    except OSError:
        return None


def _ping_alive(ip: str, timeout: float) -> bool:
    """用系统 ping 命令做一次 ICMP 探测（跨平台；失败/超时视为不可达）。"""
    wait_ms = int(max(0.2, min(float(timeout), 5.0)) * 1000)
    if os.name == "nt":
        cmd = ["ping", "-n", "1", "-w", str(wait_ms), ip]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        cmd = ["ping", "-c", "1", "-W", str(max(1, int(wait_ms / 1000))), ip]
        flags = 0
    try:
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             timeout=max(1.0, float(timeout)) + 3, creationflags=flags)
        return res.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def _ip_sort_key(item: dict[str, Any]) -> tuple[int, ...]:
    return tuple(int(p) for p in item["ip"].split("."))


def scan_hosts(hosts: list[str], ports: list[int] | None = None, timeout: float = 1.0,
               workers: int = DEFAULT_WORKERS, on_progress: Any = None, should_cancel: Any = None,
               retries: int = 1, ping: bool = False, on_probes: Any = None,
               on_stage: Any = None) -> list[dict[str, Any]]:
    """并发探测主机存活情况：按 (主机, 端口) 任务并发建连，可选 Ping 与未命中补扫。

    on_progress(scanned_hosts, found_hosts)：主机维度进度；
    on_probes(done_probes, total_probes)：端口连接尝试维度进度；
    on_stage(name)：当前阶段名称（扫描端口 / 补扫 / Ping 探测）。
    """
    use_ports = parse_ports(ports)
    timeout = max(0.1, min(float(timeout or 1.0), 10.0))
    workers = max(1, min(int(workers or DEFAULT_WORKERS), 1024))
    retries = max(0, min(int(retries), 3))
    hosts = list(dict.fromkeys(hosts))
    open_map: dict[str, list[int]] = {h: [] for h in hosts}
    left: dict[str, int] = {h: len(use_ports) for h in hosts}
    done_hosts: set[str] = set()
    ping_alive: set[str] = set()
    probes_total = len(hosts) * len(use_ports)
    probes_done = 0
    cancelled = False

    def emit_progress() -> None:
        if not on_progress:
            return
        try:
            found = sum(1 for h in hosts if open_map[h] or h in ping_alive)
            on_progress(len(done_hosts), found)
        except Exception:  # noqa: BLE001
            pass

    def emit_probes() -> None:
        if on_probes:
            try:
                on_probes(probes_done, probes_total)
            except Exception:  # noqa: BLE001
                pass

    def emit_stage(name: str) -> None:
        if on_stage:
            try:
                on_stage(name)
            except Exception:  # noqa: BLE001
                pass

    def is_cancelled() -> bool:
        return bool(should_cancel and should_cancel())

    def run_pass(target_hosts: list[str], tmo: float, count_progress: bool,
                 max_conc: int | None = None) -> None:
        nonlocal probes_done, cancelled
        if not target_hosts or cancelled:
            return
        conc = max(1, min(int(max_conc or workers), 1024))
        it = ((ip, p) for ip in target_hosts for p in use_ports)
        pending: dict[Any, tuple[str, int]] = {}
        exhausted = False
        if count_progress:
            for h in target_hosts:
                left[h] = len(use_ports)

        def refill(pool: ThreadPoolExecutor) -> None:
            nonlocal exhausted
            limit = max(conc * 4, 64)
            while len(pending) < limit and not exhausted:
                try:
                    ip, p = next(it)
                except StopIteration:
                    exhausted = True
                    break
                pending[pool.submit(_probe_port, ip, p, tmo)] = (ip, p)

        emit_stage("扫描端口" if count_progress else "补扫")
        with ThreadPoolExecutor(max_workers=conc) as pool:
            refill(pool)
            while pending:
                if is_cancelled():
                    for f in list(pending):
                        f.cancel()
                    pending.clear()
                    cancelled = True
                    return
                done, _ = wait(list(pending.keys()), return_when=FIRST_COMPLETED, timeout=0.5)
                if not done:
                    continue
                for fut in done:
                    ip, _p = pending.pop(fut)
                    try:
                        hit = fut.result()
                    except Exception:  # noqa: BLE001
                        hit = None
                    if hit:
                        open_map[ip].append(hit)
                    if count_progress:
                        left[ip] -= 1
                        probes_done += 1
                        if left[ip] <= 0 and ip not in done_hosts:
                            done_hosts.add(ip)
                            emit_progress()
                if count_progress:
                    emit_probes()
                refill(pool)
            if count_progress:
                emit_probes()

    run_pass(hosts, timeout, True)
    for _ in range(retries):
        if cancelled:
            break
        missed = [h for h in hosts if not open_map[h]]
        if not missed:
            break
        # 补扫用更低的并发：高并发下网络设备/网关会限速或丢弃新连接，导致整段漏报
        run_pass(missed, min(10.0, timeout * 1.5), False, max_conc=RETRY_MAX_CONCURRENCY)
        emit_progress()

    if ping and not cancelled:
        ping_targets = [h for h in hosts if not open_map[h]]
        if ping_targets:
            emit_stage("Ping 探测")
            ping_timeout = min(2.0, max(0.5, timeout))
            with ThreadPoolExecutor(max_workers=max(1, min(workers, 128))) as pool:
                futs = {pool.submit(_ping_alive, h, ping_timeout): h for h in ping_targets}
                for fut in as_completed(futs):
                    if is_cancelled():
                        for f in futs:
                            f.cancel()
                        cancelled = True
                        break
                    h = futs[fut]
                    try:
                        if fut.result():
                            ping_alive.add(h)
                    except Exception:  # noqa: BLE001
                        pass
            emit_progress()

    alive: list[dict[str, Any]] = []
    for ip in hosts:
        if open_map[ip] or ip in ping_alive:
            item: dict[str, Any] = {"ip": ip, "ports": sorted(open_map[ip])}
            if ip in ping_alive and not open_map[ip]:
                item["ping"] = True
            alive.append(item)
    alive.sort(key=_ip_sort_key)
    return alive


def scan_cidr(cidr: str, ports: list[int] | None = None, timeout: float = 1.0,
              max_hosts: int = 4096, workers: int = DEFAULT_WORKERS) -> list[dict[str, Any]]:
    """并发探测单个网段内存活主机及开放端口。"""
    hosts = expand_hosts(cidr, max_hosts=max_hosts)
    return scan_hosts(hosts, ports=ports, timeout=timeout, workers=workers)


def _enrich_mac(network: str, ip: str) -> tuple[str, str]:
    w = " AND network_name = ?" if network else ""
    params: list[Any] = [ip] + ([network] if network else [])
    row = db.query_one(f"SELECT mac_address, interface, device_ip FROM arp_table WHERE ip_address = ?{w} LIMIT 1", params)
    if not row:
        return "", ""
    mac = row.get("mac_address") or ""
    return mac, oui_vendor(mac)


def resolve_targets(network: str = "", cidr: Any = "", subnet_id: int | None = None,
                    cidrs: Any = None, subnet_ids: Any = None,
                    max_hosts: int = 4096) -> tuple[list[str], list[str]]:
    """解析要扫描的网段与去重后的主机列表（超出上限时抛 ValueError）。"""
    # 显式传入的网段（支持多个）：cidrs 列表 + cidr 字符串（可用逗号/空格/换行分隔多个）
    targets = parse_cidrs(cidrs)
    for c in parse_cidrs(cidr):
        if c not in targets:
            targets.append(c)

    # 未显式指定时，按子网 ID 或所选网络下全部启用的 IPAM 子网补齐
    if not targets:
        ids: list[int] = []
        if subnet_ids:
            seq = subnet_ids if isinstance(subnet_ids, (list, tuple, set)) else [subnet_ids]
            for x in seq:
                try:
                    ids.append(int(x))
                except (TypeError, ValueError):
                    continue
        if subnet_id:
            try:
                ids.append(int(subnet_id))
            except (TypeError, ValueError):
                pass
        for sid in ids:
            row = db.query_one("SELECT cidr FROM ip_subnets WHERE id = ?", (sid,))
            if row:
                for c in parse_cidrs(row["cidr"]):
                    if c not in targets:
                        targets.append(c)
        if not targets and network:
            rows = db.query("SELECT cidr FROM ip_subnets WHERE network_name = ? AND enabled = 1 ORDER BY id", (network,))
            targets = parse_cidrs([r["cidr"] for r in rows])

    if not targets:
        raise ValueError("请填写要扫描的 CIDR 网段，或在目标网络下配置 IPAM 子网")

    # 统计总地址数（跨网段去重）并限制上限，避免误填大网段拖慢或压垮网络
    all_hosts: list[str] = []
    seen_host: set[str] = set()
    for t in targets:
        for h in expand_hosts(t, max_hosts=max_hosts):
            if h not in seen_host:
                seen_host.add(h)
                all_hosts.append(h)
    if len(all_hosts) > max_hosts:
        raise ValueError(f"网段地址总数（{len(all_hosts)} 个）超过上限 {max_hosts}，请缩小 CIDR 范围或减少网段数")
    return targets, all_hosts


def _build_result(network: str, targets: list[str], alive: list[dict[str, Any]]) -> dict[str, Any]:
    """把探测到的存活主机与设备台账比对，生成结果并写入扫描历史。"""
    target_cidr = ", ".join(targets)
    known_rows = db.query("SELECT ip, COALESCE(parent_ip, '') AS parent_ip FROM devices")
    known = {r["ip"] for r in known_rows}
    attached_map = {r["ip"]: r["parent_ip"] for r in known_rows if (r.get("parent_ip") or "").strip()}
    items: list[dict[str, Any]] = []
    unknown = 0
    for a in alive:
        ip = a["ip"]
        mac, vendor = _enrich_mac(network, ip)
        managed = ip in known
        if not managed:
            unknown += 1
        item = {
            "ip": ip, "ports": a["ports"], "managed": managed,
            "mac": mac, "vendor": vendor,
            "guess": "网络设备" if (22 in a["ports"] or 23 in a["ports"] or 161 in a["ports"]) else "",
        }
        if ip in attached_map:
            item["attached_to"] = attached_map[ip]
        if a.get("ping"):
            item["ping"] = True
        items.append(item)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        db.execute(
            """INSERT INTO discovery_scans(network_name, cidr, found, unknown_count, result_json)
               VALUES (?,?,?,?,?)""",
            (network or "", target_cidr, len(items), unknown, json.dumps(items, ensure_ascii=False)),
        )
    except Exception:  # noqa: BLE001
        pass
    # 各网段命中数量，便于确认每个网段都有扫描结果
    per_cidr: dict[str, int] = {}
    for t in targets:
        try:
            net = ipaddress.ip_network(t, strict=False)
        except ValueError:
            per_cidr[t] = 0
            continue
        per_cidr[t] = sum(1 for a in alive if ipaddress.ip_address(a["ip"]) in net)
    return {"network": network or "", "cidr": target_cidr, "cidrs": targets, "per_cidr": per_cidr,
            "scanned_at": now, "found": len(items), "unknown": unknown, "items": items}


def prepare_scan(network: str = "", cidr: Any = "", subnet_id: int | None = None,
                 cidrs: Any = None, subnet_ids: Any = None, max_hosts: int = 4096,
                 ports_mode: str = "", ports: Any = None, timeout: float = 1.0,
                 workers: int = DEFAULT_WORKERS, retries: int = 1, ping: bool = False) -> dict[str, Any]:
    """解析并校验扫描参数：目标网段、主机清单、端口列表及探测参数。"""
    targets, hosts = resolve_targets(network=network, cidr=cidr, subnet_id=subnet_id,
                                     cidrs=cidrs, subnet_ids=subnet_ids, max_hosts=max_hosts)
    mode = (ports_mode or "").strip().lower()
    port_list = resolve_ports(mode, ports)
    # 大范围端口扫描非常耗时，限制主机数量避免长时间占用
    if (mode == "full" or len(port_list) > 256) and len(hosts) > LARGE_PORT_SCAN_HOST_LIMIT:
        raise ValueError(
            f"大范围端口扫描（全端口或超过 256 个端口）最多支持 {LARGE_PORT_SCAN_HOST_LIMIT} 个地址，"
            f"当前 {len(hosts)} 个，请缩小网段范围")
    if mode == "full":
        retries = 0  # 全端口扫描不做补扫，否则耗时会翻倍
    return {
        "targets": targets,
        "hosts": hosts,
        "ports": port_list,
        "ports_mode": mode or "preset",
        "timeout": max(0.1, min(float(timeout or 1.0), 10.0)),
        "workers": max(1, min(int(workers or DEFAULT_WORKERS), 1024)),
        "retries": max(0, min(int(retries), 3)),
        "ping": bool(ping),
    }


def discover(network: str = "", cidr: Any = "", subnet_id: int | None = None,
             ports: Any = None, timeout: float = 1.0, max_hosts: int = 4096,
             cidrs: Any = None, subnet_ids: Any = None, ports_mode: str = "",
             workers: int = DEFAULT_WORKERS, retries: int = 1, ping: bool = False) -> dict[str, Any]:
    """同步扫描（一次性返回结果）。"""
    plan = prepare_scan(network=network, cidr=cidr, subnet_id=subnet_id, cidrs=cidrs,
                        subnet_ids=subnet_ids, max_hosts=max_hosts, ports_mode=ports_mode,
                        ports=ports, timeout=timeout, workers=workers, retries=retries, ping=ping)
    alive = scan_hosts(plan["hosts"], ports=plan["ports"], timeout=plan["timeout"],
                       workers=plan["workers"], retries=plan["retries"], ping=plan["ping"])
    return _build_result(network, plan["targets"], alive)


# ================= 异步扫描任务（进度 + 可中止） =================
_JOBS: dict[str, dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()
_MAX_JOBS = 20


def _public_job(job: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in job.items() if k not in ("cancel", "hosts", "ports", "timeout")}
    return out


def _prune_jobs() -> None:
    if len(_JOBS) <= _MAX_JOBS:
        return
    done = [j for j in _JOBS.values() if j.get("state") != "running"]
    done.sort(key=lambda j: j.get("created_seq", 0))
    for j in done[:max(0, len(_JOBS) - _MAX_JOBS)]:
        _JOBS.pop(j.get("job_id", ""), None)


def start_scan_job(network: str = "", cidr: Any = "", subnet_id: int | None = None,
                   ports: Any = None, timeout: float = 1.0, max_hosts: int = 4096,
                   cidrs: Any = None, subnet_ids: Any = None, ports_mode: str = "",
                   workers: int = DEFAULT_WORKERS, retries: int = 1, ping: bool = False) -> dict[str, Any]:
    """创建并启动异步扫描任务，立即返回任务信息（参数错误时抛 ValueError）。"""
    plan = prepare_scan(network=network, cidr=cidr, subnet_id=subnet_id, cidrs=cidrs,
                        subnet_ids=subnet_ids, max_hosts=max_hosts, ports_mode=ports_mode,
                        ports=ports, timeout=timeout, workers=workers, retries=retries, ping=ping)
    hosts = plan["hosts"]
    job_id = uuid.uuid4().hex[:12]
    job: dict[str, Any] = {
        "job_id": job_id,
        "network": network or "",
        "cidrs": plan["targets"],
        "state": "running",
        "stage": "准备扫描",
        "total": len(hosts),
        "scanned": 0,
        "found": 0,
        "probes_done": 0,
        "probes_total": len(hosts) * len(plan["ports"]),
        "ports_mode": plan["ports_mode"],
        "port_count": len(plan["ports"]),
        "ping": plan["ping"],
        "workers": plan["workers"],
        "retries": plan["retries"],
        "message": "",
        "result": None,
        "started_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "finished_at": "",
        "cancel": False,
        "hosts": hosts,
        "ports": plan["ports"],
        "timeout": plan["timeout"],
    }
    with _JOBS_LOCK:
        _prune_jobs()
        job["created_seq"] = len(_JOBS) + 1
        _JOBS[job_id] = job
    threading.Thread(target=_run_scan_job, args=(job_id,), daemon=True).start()
    return _public_job(job)


def _run_scan_job(job_id: str) -> None:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if not job:
        return

    def on_progress(scanned: int, found: int) -> None:
        with _JOBS_LOCK:
            if job_id in _JOBS:
                _JOBS[job_id]["scanned"] = scanned
                _JOBS[job_id]["found"] = found

    def on_probes(done: int, total: int) -> None:
        with _JOBS_LOCK:
            if job_id in _JOBS:
                _JOBS[job_id]["probes_done"] = done
                _JOBS[job_id]["probes_total"] = total

    def on_stage(name: str) -> None:
        with _JOBS_LOCK:
            if job_id in _JOBS:
                _JOBS[job_id]["stage"] = name

    def should_cancel() -> bool:
        return bool(job.get("cancel"))

    try:
        alive = scan_hosts(job["hosts"], ports=job["ports"], timeout=job["timeout"],
                           workers=job["workers"], retries=job["retries"], ping=job["ping"],
                           on_progress=on_progress, on_probes=on_probes, on_stage=on_stage,
                           should_cancel=should_cancel)
        if job.get("cancel"):
            with _JOBS_LOCK:
                job["state"] = "cancelled"
                job["message"] = "扫描已停止"
        else:
            with _JOBS_LOCK:
                job["stage"] = "整理结果"
            result = _build_result(job["network"], job["cidrs"], alive)
            with _JOBS_LOCK:
                job["state"] = "done"
                job["stage"] = "完成"
                job["result"] = result
                job["found"] = result["found"]
                job["scanned"] = len(job["hosts"])
                job["probes_done"] = job["probes_total"]
    except Exception as exc:  # noqa: BLE001
        with _JOBS_LOCK:
            job["state"] = "error"
            job["message"] = str(exc)
    finally:
        with _JOBS_LOCK:
            job["finished_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            job.pop("hosts", None)


def get_scan_job(job_id: str) -> dict[str, Any] | None:
    with _JOBS_LOCK:
        job = _JOBS.get(str(job_id or ""))
        return _public_job(job) if job else None


def cancel_scan_job(job_id: str) -> dict[str, Any] | None:
    with _JOBS_LOCK:
        job = _JOBS.get(str(job_id or ""))
        if not job:
            return None
        if job.get("state") == "running":
            job["cancel"] = True
            job["message"] = "正在停止…"
        return _public_job(job)


def list_scans(limit: int = 20) -> list[dict[str, Any]]:
    rows = db.query(
        """SELECT id, network_name, cidr, created_at, found, unknown_count
           FROM discovery_scans ORDER BY id DESC LIMIT ?""", (max(1, min(int(limit or 20), 100)),))
    return rows


def last_scan() -> dict[str, Any] | None:
    row = db.query_one("SELECT * FROM discovery_scans ORDER BY id DESC LIMIT 1")
    if not row:
        return None
    out = dict(row)
    try:
        out["items"] = json.loads(out.pop("result_json", "") or "[]")
    except Exception:  # noqa: BLE001
        out["items"] = []
    return out
