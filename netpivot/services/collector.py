"""设备快照采集器：基于 netmiko 的并发采集。"""
from __future__ import annotations

import datetime
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

from .. import config, db
from ..core import vendor as V
from ..core.sync import get_snapshot_root
from .tasks import task_manager

AUTH_FAILURE_PATTERNS = [
    "authentication failed", "logged fail", "login failed", "access denied",
    "permission denied", "invalid password", "wrong password", "login incorrect",
    "user name or password error", "too many authentication failures",
]


def get_collection_devices(network_name: str) -> list[dict[str, Any]]:
    rows = db.query(
        """SELECT d.ip, d.vendor, COALESCE(c.protocol, def_c.protocol) AS protocol,
                  COALESCE(c.username, def_c.username) AS username,
                  COALESCE(c.password, def_c.password) AS password,
                  COALESCE(c.secret, def_c.secret) AS secret,
                  COALESCE(c.name, def_c.name, '') AS credential_name,
                  d.name, d.description
           FROM devices d
           JOIN network_devices nd ON d.id = nd.device_id
           JOIN networks n ON nd.network_id = n.id
           LEFT JOIN credentials c ON d.credential_id = c.id
           LEFT JOIN credentials def_c ON def_c.name = 'default'
           WHERE n.name = ? AND (d.is_locked IS NULL OR d.is_locked = 0)
             AND COALESCE(d.parent_ip, '') = ''
           ORDER BY d.ip""",
        (network_name,),
    )
    from . import crypto

    for row in rows:
        row["password"] = crypto.decrypt(row.get("password") or "")
        row["secret"] = crypto.decrypt(row.get("secret") or "")
    return rows


def list_collectable_devices(network_name: str) -> dict[str, Any]:
    """列出某网络下的可采集设备及采集状态（用于新建任务/立即采集时选择设备与补采）。"""
    rows = db.query(
        """SELECT d.id, d.ip, d.name, d.vendor, d.device_type, d.description,
                  COALESCE(d.is_locked, 0) AS is_locked,
                  COALESCE(c.username, def_c.username) AS eff_username,
                  c.name AS credential_name
           FROM devices d
           JOIN network_devices nd ON d.id = nd.device_id
           JOIN networks n ON nd.network_id = n.id
           LEFT JOIN credentials c ON d.credential_id = c.id
           LEFT JOIN credentials def_c ON def_c.name = 'default'
           WHERE n.name = ? AND COALESCE(d.parent_ip, '') = ''
           ORDER BY d.ip""",
        (network_name,),
    )
    assets = {
        r["device_ip"]: r
        for r in db.query(
            "SELECT device_ip, hostname, updated_at FROM device_assets WHERE network_name = ?",
            (network_name,),
        )
    }
    snap_ips: set[str] = set()
    try:
        root = get_snapshot_root() / network_name
        if root.exists():
            for f in root.glob("*/*.txt"):
                snap_ips.add(f.stem)
    except Exception:  # noqa: BLE001
        pass
    devices: list[dict[str, Any]] = []
    for r in rows:
        ip = r["ip"]
        asset = assets.get(ip) or {}
        has_asset = ip in assets
        has_snapshot = ip in snap_ips
        devices.append({
            "id": r["id"], "ip": ip, "name": r.get("name") or asset.get("hostname") or ip,
            "vendor": r.get("vendor") or "", "device_type": r.get("device_type") or "",
            "description": r.get("description") or "",
            "is_locked": bool(r.get("is_locked")),
            "has_credentials": bool((r.get("eff_username") or "").strip()),
            "credential_name": r.get("credential_name") or "",
            "has_asset": has_asset, "has_snapshot": has_snapshot,
            "collected": has_asset or has_snapshot,
            "updated_at": asset.get("updated_at") or "",
        })
    return {
        "network": network_name,
        "devices": devices,
        "total": len(devices),
        "collected": sum(1 for d in devices if d["collected"]),
        "pending": sum(1 for d in devices if not d["collected"]),
    }


def parse_device_ips(raw: Any) -> list[str]:
    """解析设备 IP 列表（支持 list 或 JSON/逗号分隔字符串）；空表示全部设备。"""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple, set)):
        seq = list(raw)
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
            seq = parsed if isinstance(parsed, list) else [text]
        except Exception:  # noqa: BLE001
            seq = [x.strip() for x in re.split(r"[\s,;]+", text) if x.strip()]
    else:
        seq = [raw]
    out: list[str] = []
    seen: set[str] = set()
    for x in seq:
        ip = str(x or "").strip()
        if ip and ip not in seen:
            seen.add(ip)
            out.append(ip)
    return out


def normalize_device_ips(network_name: str, raw: Any) -> list[str]:
    """把所选设备规范化为该网络内合法设备 IP 列表；空表示采集全部设备。"""
    ips = parse_device_ips(raw)
    if not ips:
        return []
    allowed = {
        r["ip"]
        for r in db.query(
            """SELECT d.ip FROM devices d
               JOIN network_devices nd ON d.id = nd.device_id
               JOIN networks n ON nd.network_id = n.id
               WHERE n.name = ? AND COALESCE(d.parent_ip, '') = ''""",
            (network_name,),
        )
    }
    valid = [ip for ip in ips if ip in allowed]
    if not valid:
        raise ValueError("所选设备不在目标网络中")
    return valid


def _auth_failed(text: str) -> str | None:
    low = (text or "").lower()
    for pat in AUTH_FAILURE_PATTERNS:
        if pat in low:
            return pat
    return None


PAGER_PATTERNS = ("press any key", "---- more", "--more--", "more:")


def _looks_like_prompt(line: str, prompt: str) -> bool:
    """判断一行是否为设备提示符（如 <HUAWEI> / [HUAWEI] / TL-SW#）。"""
    if not prompt or not line:
        return False
    last = line.strip()
    if last == prompt or last.endswith(prompt):
        return True
    for suffix in ("#", ">", "$"):
        if last.endswith(prompt + suffix):
            return True
    return prompt in last and last.endswith(("#", ">", "$")) and len(last) <= len(prompt) + 24


def _strip_prompt_and_command(text: str, cmd: str, prompt: str) -> str:
    raw = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = raw.split("\n")
    # 去掉首行命令回显与末尾提示符行
    if lines and cmd.strip() and cmd.strip() in lines[0]:
        lines = lines[1:]
    cleaned: list[str] = []
    for ln in lines:
        low = ln.lower()
        if "press any key to continue" in low:
            continue
        cleaned.append(ln)
    while cleaned and not cleaned[-1].strip():
        cleaned.pop()
    if cleaned and _looks_like_prompt(cleaned[-1], prompt):
        cleaned.pop()
    return "\n".join(cleaned).strip()


def _send_with_paging_manual(conn, cmd: str, prompt: str, read_timeout: int = 60) -> str:
    """逐段读取输出并自动应答分页提示（TP-Link 'Press any key to continue' / '---- More ----'）。"""
    buf = ""
    deadline = time.time() + read_timeout
    idle_since = time.time()
    newline = "\r\n" if getattr(conn, "protocol", "") == "telnet" else "\n"
    conn.write_channel(cmd + newline)
    last_pager_response = 0.0
    while time.time() < deadline:
        try:
            chunk = conn.read_channel()
        except Exception:  # noqa: BLE001
            break
        if chunk:
            buf += chunk
            idle_since = time.time()
            low_chunk = chunk[-300:].lower()
            if any(p in low_chunk for p in PAGER_PATTERNS) and time.time() - last_pager_response > 0.1:
                # 发送空格翻页（部分设备也接受回车，但空格最通用且不会中断输出）
                conn.write_channel(" ")
                last_pager_response = time.time()
                time.sleep(0.12)
                continue
            lines = [ln.strip() for ln in buf.replace("\r\n", "\n").replace("\r", "\n").split("\n") if ln.strip()]
            last = lines[-1] if lines else ""
            if _looks_like_prompt(last, prompt):
                break
        else:
            # 无新数据：若已空闲且末行是提示符则结束，避免设备不出提示符时干等
            if buf and time.time() - idle_since > 1.2:
                lines = [ln.strip() for ln in buf.replace("\r\n", "\n").replace("\r", "\n").split("\n") if ln.strip()]
                last = lines[-1] if lines else ""
                if _looks_like_prompt(last, prompt):
                    break
            time.sleep(0.08)
    return _strip_prompt_and_command(buf, cmd, prompt)


def _send_with_paging(conn, cmd: str, read_timeout: int = 60, manual_only: bool = False) -> str:
    """发送命令，处理分页提示（---- More ---- / Press any key）。"""
    prompt = ""
    try:
        prompt = (getattr(conn, "base_prompt", "") or conn.find_prompt(strip_prompt=True) or "").strip()
    except Exception:  # noqa: BLE001
        prompt = ""
        if manual_only:
            raise
    if manual_only or (getattr(conn, "protocol", "") == "telnet" and getattr(conn, "device_type", "").startswith("tplink")):
        # TP-Link 等设备不支持关闭分页，直接走逐段读取 + 自动翻页，避免 send_command 卡在分页提示直到超时
        return _send_with_paging_manual(conn, cmd, prompt, read_timeout=read_timeout)
    try:
        return conn.send_command(cmd, read_timeout=read_timeout, strip_prompt=True, strip_command=True)
    except Exception:
        pass
    # 手工分页回退
    conn.read_channel()
    return _send_with_paging_manual(conn, cmd, prompt, read_timeout=read_timeout)


def _collect_one(dev: dict[str, Any], out_dir: Path, abstract_commands: list[str],
                 auto_enable_lldp: bool, log: Callable[[str, str], None],
                 on_stage: Callable[[str, float, str], None] | None = None) -> tuple[bool, str, str]:
    """采集单台设备。返回 (成功, ip, 消息)。"""
    ip = dev["ip"]

    def report_stage(frac: float, text: str = "") -> None:
        if on_stage:
            try:
                on_stage(ip, frac, text)
            except Exception:  # noqa: BLE001
                pass

    try:
        from netmiko import ConnectHandler
    except ImportError:
        return False, ip, "缺少 netmiko 依赖，请执行 pip install netmiko"
    username = (dev.get("username") or "").strip()
    password = dev.get("password") or ""
    secret = dev.get("secret") or ""
    protocol = (dev.get("protocol") or "telnet").lower()
    if not username:
        return False, ip, "未配置可用凭证（设备凭证与 default 凭证均为空）"
    vendor_key = V.normalize_vendor(dev.get("vendor") or "huawei")
    device_type = V.netmiko_device_type(vendor_key, protocol)
    if dev.get("description") and "[generic]" in dev["description"].lower():
        device_type = "generic_telnet" if protocol == "telnet" else "generic"
    vendor_cmds = V.VENDOR_COMMANDS.get(vendor_key, V.VENDOR_COMMANDS["huawei"])
    device_params: dict[str, Any] = {
        "device_type": device_type, "ip": ip, "username": username, "password": password,
        "port": 22 if protocol == "ssh" else 23, "global_delay_factor": 2, "fast_cli": False,
        "banner_timeout": 25, "conn_timeout": 15, "auth_timeout": 20,
        "session_log": str(out_dir / f"{ip}_session.log"),
    }
    if secret:
        device_params["secret"] = secret

    conn = None
    full_output = ""
    notes: list[str] = []
    port = 22 if protocol == "ssh" else 23
    safe_target = f"{protocol.upper()}:{ip}:{port}，用户 {username}，device_type={device_type}"
    try:
        report_stage(0.3, "connecting")
        log("info", f"[{ip}] 开始连接（{safe_target}，凭证 {dev.get('credential_name') or 'default'}）")
        try:
            conn = ConnectHandler(**device_params)
        except Exception as exc:  # noqa: BLE001
            msg = f"连接失败（{safe_target}）: {exc}"
            log("error", f"[{ip}] {msg}")
            return False, ip, msg
        report_stage(0.42, "connected")
        # 认证失败检查
        try:
            time.sleep(0.5)
            banner = conn.read_channel()
            fail = _auth_failed(banner)
            if fail:
                return False, ip, f"认证失败（{fail}）"
        except Exception:
            pass
        # 提权
        if secret:
            try:
                conn.enable()
            except Exception as exc:  # noqa: BLE001
                notes.append(f"enable 失败: {exc}")
                log("warning", f"[{ip}] enable 提权失败: {exc}")
        # 关闭分页
        no_paging = V.NO_PAGING_COMMANDS.get(vendor_key)
        if no_paging:
            try:
                conn.send_command_timing(no_paging, read_timeout=10)
            except Exception:
                try:
                    conn.send_command(no_paging, read_timeout=10)
                except Exception:
                    pass
        # 可选：自动开启 LLDP（会修改设备配置，默认关闭）
        if auto_enable_lldp and vendor_key in ("huawei", "h3c"):
            try:
                out = conn.send_command_timing("display lldp status", read_timeout=10)
                if "Error" in out or "Unrecognized" in out:
                    notes.append("设备不支持 LLDP 状态查询")
                elif "enabled" not in out.lower() or ("disabled" in out.lower()):
                    conn.send_command_timing("system-view", read_timeout=10)
                    conn.send_command_timing("lldp enable", read_timeout=10)
                    conn.send_command_timing("quit", read_timeout=10)
                    notes.append("已自动开启 LLDP")
            except Exception as exc:  # noqa: BLE001
                notes.append(f"检查 LLDP 失败: {exc}")

        # 不同抽象命令可能映射到同一条厂商命令（如 TP-Link 的 LLDP 简表/详表、接口描述/详情），去重避免重复执行
        cmd_list: list[str] = []
        seen_cmds: set[str] = set()
        for key in abstract_commands:
            cmd = vendor_cmds.get(key)
            if cmd and cmd not in seen_cmds:
                seen_cmds.add(cmd)
                cmd_list.append(cmd)
        total_cmds = max(1, len(cmd_list))
        manual_paging = vendor_key == "tplink"
        for idx, cmd in enumerate(cmd_list):
            try:
                prompt = conn.find_prompt()
            except Exception:
                prompt = ""
            report_stage(0.42 + 0.55 * (idx / total_cmds), f"cmd:{idx + 1}/{total_cmds}:{cmd}")
            try:
                output = _send_with_paging(conn, cmd, read_timeout=60, manual_only=manual_paging)
            except Exception as exc:  # noqa: BLE001
                # 重连重试一次
                log("warning", f"[{ip}] 命令 '{cmd}' 执行异常: {exc}，尝试重连重试")
                try:
                    conn.disconnect()
                except Exception:
                    pass
                time.sleep(2)
                try:
                    conn = ConnectHandler(**device_params)
                    if secret:
                        try:
                            conn.enable()
                        except Exception:
                            pass
                    if no_paging:
                        try:
                            conn.send_command_timing(no_paging, read_timeout=10)
                        except Exception:
                            pass
                    try:
                        prompt = conn.find_prompt()
                    except Exception:
                        prompt = ""
                except Exception as exc3:  # noqa: BLE001
                    reason = f"命令 '{cmd}' 执行异常（{exc}），重连失败: {exc3}"
                    notes.append(reason)
                    log("error", f"[{ip}] {reason}")
                    if full_output:
                        full_output += "\n"
                    full_output += f"{prompt}{cmd}\n!!! {reason}，后续命令中止 !!!\n"
                    break
                try:
                    output = _send_with_paging(conn, cmd, read_timeout=60, manual_only=manual_paging)
                except Exception as exc2:  # noqa: BLE001
                    output = f"!!! 命令 '{cmd}' 执行失败: {exc2} !!!"
                    notes.append(f"命令 '{cmd}' 执行失败（重试后仍失败）: {exc2}")
                    log("error", f"[{ip}] 命令 '{cmd}' 重试后仍失败: {exc2}")
            fail = _auth_failed(output)
            if fail:
                msg = f"执行 '{cmd}' 时检测到认证失败（{fail}）"
                log("error", f"[{ip}] {msg}")
                return False, ip, msg
            if full_output:
                full_output += "\n"
            full_output += f"{prompt}{cmd}\n{output}\n"
            report_stage(0.42 + 0.55 * ((idx + 1) / total_cmds), f"done:{idx + 1}/{total_cmds}:{cmd}")
        report_stage(0.98, "writing")
        msg = "；".join(notes) if notes else "采集成功"
        if notes:
            log("warning", f"[{ip}] 采集完成但存在异常: {msg}")
        return True, ip, msg
    except Exception as exc:  # noqa: BLE001
        msg = f"采集失败（{safe_target}）: {exc}"
        log("error", f"[{ip}] {msg}")
        return False, ip, msg
    finally:
        try:
            if conn:
                conn.disconnect()
        except Exception:
            pass
        try:
            if full_output:
                out_dir.mkdir(parents=True, exist_ok=True)
                target = out_dir / f"{ip}.txt"
                target.write_text(full_output, encoding="utf-8")
                log("info", f"[{ip}] 快照已写入 {target.name}（{len(full_output)} 字符）")
            else:
                log("warning", f"[{ip}] 未生成快照文件（未获取到任何命令输出）")
        except Exception as exc:  # noqa: BLE001
            log("error", f"[{ip}] 写入快照失败: {exc}")


def run_collection(task_id: str, network_name: str, profile_key: str = "full_snapshot",
                   device_ips: list[str] | None = None, max_workers: int | None = None,
                   backup_task_id: int = 0) -> dict[str, Any]:
    """执行一次采集，日志/进度写入 task_manager。未指定并发时读取系统设置（默认 16）。"""
    if max_workers is None:
        try:
            max_workers = int(float(str(db.get_setting("collect_max_workers", "16")).strip()))
        except (TypeError, ValueError):
            max_workers = 16
    max_workers = max(1, min(128, int(max_workers)))
    log = lambda lvl, msg: task_manager.log(task_id, msg, lvl)  # noqa: E731
    profile = V.COMMAND_PROFILES.get(profile_key)
    if not profile:
        raise ValueError(f"未知的命令模板: {profile_key}")
    devices = get_collection_devices(network_name)
    if device_ips:
        devices = [d for d in devices if d["ip"] in device_ips]
    if not devices:
        msg = "未找到可采集设备（请检查网络、设备锁定状态、凭证以及所选设备是否已锁定）"
        log("error", msg)
        return {"success": False, "message": msg}

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = get_snapshot_root() / network_name / f"{ts}_{profile_key}"
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "collect.log"
    log_lock = threading.Lock()

    def persist_log(level: str, msg: str) -> None:
        """所有采集日志同时落盘到快照目录 collect.log，任务被清理或服务重启后仍可追溯。"""
        try:
            line = f"{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} [{level.upper()}] {msg}\n"
            with log_lock, open(log_path, "a", encoding="utf-8") as f:
                f.write(line)
        except Exception:  # noqa: BLE001
            pass

    base_log = lambda lvl, msg: task_manager.log(task_id, msg, lvl)  # noqa: E731

    def log(lvl: str, msg: str) -> None:  # noqa: F811
        base_log(lvl, msg)
        persist_log(lvl, msg)

    auto_lldp = db.get_setting("auto_enable_lldp", "false").lower() == "true"
    total = len(devices)
    workers = max(1, min(max_workers, total))
    log("info", f"开始采集网络【{network_name}】共 {total} 台设备，模板: {profile['name']}（并发 {workers}）")
    log("info", f"快照输出目录: {out_dir}")
    log("info", f"完整采集日志: {log_path}（自动开启 LLDP: {'是' if auto_lldp else '否'}）")
    task_manager.progress(task_id, 2)

    start_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    success = failed = partial = 0
    details: list[str] = []
    durations: dict[str, float] = {}

    progress_lock = threading.Lock()
    stages: dict[str, float] = {d.get("ip", "?"): 0.0 for d in devices}
    counters = {"started": 0, "done": 0}
    collect_started_at = time.time()

    def _calc_progress() -> int:
        # 各设备按阶段占比累计（连接 25%→42%，逐条命令推进，写入 98%），全部完成后置 100%
        with progress_lock:
            value = sum(stages.values()) / total * 100
        return max(1, min(99, int(value)))

    def _on_stage(ip: str, frac: float, text: str) -> None:
        with progress_lock:
            prev = stages.get(ip, 0.0)
            stages[ip] = max(prev, frac)
        task_manager.progress(task_id, _calc_progress())
        if text == "connected":
            log("info", f"[{ip}] 已连接设备，开始执行采集命令")
        elif text.startswith("done:"):
            _, nums, cmd = text.split(":", 2)
            log("info", f"[{ip}] 完成 {nums} {cmd}")

    def _worker(d: dict[str, Any]) -> tuple[bool, str, str]:
        ip = d.get("ip", "?")
        with progress_lock:
            counters["started"] += 1
            stages[ip] = 0.25
        task_manager.progress(task_id, _calc_progress())
        log("info", f"正在采集 {ip} …（厂商 {d.get('vendor') or 'huawei'}，协议 {(d.get('protocol') or 'telnet').upper()}，"
                    f"名称 {d.get('name') or '-'}，凭证 {d.get('credential_name') or 'default'}）")
        t0 = time.time()
        try:
            return _collect_one(d, out_dir, profile["commands"], auto_lldp, log, on_stage=_on_stage)
        finally:
            with progress_lock:
                durations[ip] = round(time.time() - t0, 1)

    stop_heartbeat = threading.Event()

    def _heartbeat():
        while not stop_heartbeat.wait(10):
            with progress_lock:
                done_now = counters["done"]
            if done_now >= total:
                break
            elapsed = int(time.time() - collect_started_at)
            log("info", f"采集进行中：已完成 {done_now}/{total} 台，已耗时 {elapsed}s")

    hb = threading.Thread(target=_heartbeat, daemon=True, name=f"collect-hb-{task_id}")
    hb.start()
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_worker, d): d for d in devices}
            done = 0
            for fut in as_completed(futures):
                d = futures[fut]
                done += 1
                try:
                    ok, ip, msg = fut.result()
                except Exception as exc:  # noqa: BLE001
                    ok, ip, msg = False, d.get("ip", "?"), str(exc)
                dur = durations.get(ip, 0)
                if ok:
                    success += 1
                    if msg and msg != "采集成功":
                        partial += 1
                        log("warning", f"[{done}/{total}] {ip} 采集完成（存在异常/部分失败，耗时 {dur}s）: {msg}")
                        details.append(f"[完成·部分异常] {ip}（耗时 {dur}s）: {msg}")
                    else:
                        log("success", f"[{done}/{total}] {ip} 采集成功（耗时 {dur}s）")
                        details.append(f"[成功] {ip}（耗时 {dur}s）")
                else:
                    failed += 1
                    session_name = f"{ip}_session.log"
                    extra = f" | 会话日志: {session_name}" if (out_dir / session_name).exists() else " | 无会话日志"
                    log("error", f"[{done}/{total}] {ip} 采集失败（耗时 {dur}s）: {msg}{extra}")
                    details.append(f"[失败] {ip}（耗时 {dur}s）: {msg}{extra}")
                with progress_lock:
                    counters["done"] = done
                    stages[d.get("ip", "?")] = 1.0
                task_manager.progress(task_id, _calc_progress())
    finally:
        stop_heartbeat.set()
        hb.join(timeout=1)
    task_manager.progress(task_id, 100)
    end_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    status = "success" if failed == 0 else ("partial" if success > 0 else "failed")
    detail_text = "\n".join([
        f"快照目录: {out_dir}",
        f"完整日志: {log_path}",
        *details,
    ])
    try:
        with db.session() as conn:
            conn.execute(
                "INSERT INTO backup_logs(task_id, network_name, start_time, end_time, status, details) VALUES (?,?,?,?,?,?)",
                (int(backup_task_id or 0), network_name, start_time, end_time, status, detail_text),
            )
    except Exception as exc:  # noqa: BLE001
        log("error", f"写入采集历史失败: {exc}")
    msg = f"采集完成：成功 {success}，失败 {failed}"
    if partial:
        msg = f"采集完成：成功 {success}（其中部分异常 {partial}），失败 {failed}"
    log("info", msg)
    log("info", f"完整采集日志已保存: {log_path}")
    try:
        from . import alerts

        if failed > 0:
            fail_lines = [d for d in details if d.startswith("[失败]")][:10]
            alerts.create(network_name, "collection_failed",
                          f"{network_name} 采集失败 {failed} 台设备",
                          f"本次采集成功 {success}，失败 {failed}\n完整日志: {log_path}\n" + "\n".join(fail_lines),
                          severity="warning" if success > 0 else "critical",
                          object_type="network", object_id=network_name,
                          fingerprint=f"{network_name}|collection_failed")
        else:
            alerts.resolve(network_name, "collection_failed")
    except Exception:  # noqa: BLE001
        pass
    return {"success": failed == 0 or success > 0, "message": msg,
            "result": {"success": success, "failed": failed, "partial": partial,
                       "dir": str(out_dir), "log_file": str(log_path), "status": status}}


def plan_commands(vendor: str, protocol: str, profile_key: str) -> list[dict[str, str]]:
    """返回某厂商在指定模板下的命令清单（仅用于界面展示，与采集执行保持同样的去重规则）。"""
    vk = V.normalize_vendor(vendor)
    prof = V.COMMAND_PROFILES.get(profile_key, {})
    cmds = V.VENDOR_COMMANDS.get(vk, {})
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for key in prof.get("commands", []):
        cmd = cmds.get(key) or ""
        if not cmd or cmd in seen:
            continue
        seen.add(cmd)
        out.append({"key": key, "command": cmd})
    return out
