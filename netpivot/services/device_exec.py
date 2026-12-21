"""设备命令执行与交互式终端：安全策略、凭证解析、命令执行与会话录制。

安全约束：
- 仅允许操作设备台账（devices）中已登记的设备，禁止任意 IP 连接
- 维护人员 / 只读模式：仅允许查询类命令（display/show/ping/tracert 等）
- 所有角色统一禁止高危命令（重启、重置、删除、保存、撤销、关机等）
- 每次命令执行、命令拦截与交互会话均写入审计日志；交互会话全文录制入库
"""
from __future__ import annotations

import datetime
import re
import secrets
import threading
import time
from typing import Any

from .. import db
from ..core import vendor as V
from . import audit, crypto

# ============ 安全策略 ============
READ_ONLY_ROLES = {"maintainer"}

# 所有角色统一禁止的高危命令（正则匹配整条命令，忽略大小写）
DANGEROUS_COMMANDS: list[tuple[str, str]] = [
    (r"^\s*(reboot|reload|reset|shutdown|poweroff|power\s+off|restart)\b", "重启/关机/重置类命令"),
    (r"^\s*(erase|format|factory-reset|factory\s+default|restore\s+factory)\b", "恢复出厂/擦除类命令"),
    (r"^\s*(delete|remove|rm|rmdir|unlink)\b", "删除文件/配置类命令"),
    (r"^\s*(save|write)\b", "保存配置类命令"),
    (r"^\s*undo\b", "撤销配置类命令"),
    (r"^\s*(local-user|user-interface|aaa|snmp-agent\s+community)\b", "本地用户/认证/SNMP 团契修改类命令"),
    (r"(^|\s)shutdown\s*$", "关闭接口/设备类命令"),
]

# 维护人员 / 只读模式允许的查询类命令白名单（兼容华为/H3C/思科常见命令缩写，如 disp/dis、sho/sh）
READONLY_ALLOW: list[str] = [
    r"^(display|displ|displa|disp|dis)\b",
    r"^(show|sho|sh)\b",
    r"^(screen-length|screen|scr)\b",
    r"^(terminal\s+(length|width))\b",
    r"^(ping|pin|pi)\b",
    r"^(traceroute|tracert|trac|tra)\b",
    r"^(dir|pwd|more|help|\?)\b",
    r"^(version|vers|ver)\b",
    r"^hostname\s*$",
    r"^(uname|whoami|ifconfig|netstat|ls|ll)\b",
    r"^arp\s+-a\s*$",
    r"^route(?:\s+-n|\s+print)?\s*$",
    r"^ip\s+(addr(?:ess)?|a|route|r)(?:\s+show)?\s*$",
    r"^cat\s+\S+",
    r"^\?$",
]

MAX_COMMAND_LEN = 512
MAX_OUTPUT_CHARS = 100_000
MAX_TRANSCRIPT_CHARS = 200_000
WS_TICKET_TTL = 60
MAX_SESSIONS_PER_USER = 3
WS_IDLE_TIMEOUT = 600       # 10 分钟无操作自动断开
WS_MAX_DURATION = 3600      # 单会话最长 1 小时

# 可能修改设备配置的命令特征（管理员执行时需前端二次确认；只读模式仍受白名单限制）
CONFIG_COMMAND_PATTERNS: list[str] = [
    r"^\s*(system-view|sys|configure|conf|config)\b",
    r"^\s*(interface|int)\s+\S+",
    r"^\s*(vlan|undo\s+vlan)\b",
    r"^\s*(acl|acl-adv|rule)\b",
    r"^\s*(ip\s+route|ipv6\s+route|route-static)\b",
    r"^\s*(stp|spanning-tree)\s+(?!show|display)",
    r"^\s*(ntp|ntp-service|snmp-agent|snmp-server|info-center|logging)\s+(?!show|display)",
    r"^\s*(lldp\s+(enable|disable|admin-status))",
    r"^\s*(port|description|name|speed|duplex)\b",
    r"^\s*(undo|no)\s+\S+",
    r"^\s*(set|delete|clear|reset|save|write)\b",
    r"^\s*(create|add)\s+\S+",
]


class DeviceExecError(Exception):
    """设备命令执行相关业务错误（消息可直接展示给用户）。"""


def is_config_command(command: str) -> bool:
    """粗略判断命令是否可能修改设备配置（用于管理员执行前的二次确认）。"""
    cmd = (command or "").strip()
    if not cmd:
        return False
    low = cmd.lower()
    if re.match(r"^(display|displ|displa|disp|dis|show|sho|sh|ping|pin|pi|traceroute|tracert|dir|pwd|more|help|cat|whoami|uname|ifconfig|netstat|arp|route|ip\s+(addr|a|route|r)|version|ver)\b", low):
        return False
    return any(re.search(pat, cmd, re.I) for pat in CONFIG_COMMAND_PATTERNS)


def validate_command(command: str, *, read_only: bool = False, role: str = "admin") -> str:
    """校验命令安全策略，返回规范化后的命令；不合规时抛出 DeviceExecError。"""
    cmd = (command or "").strip()
    if not cmd:
        raise DeviceExecError("请输入要执行的命令")
    if len(cmd) > MAX_COMMAND_LEN:
        raise DeviceExecError(f"命令过长（上限 {MAX_COMMAND_LEN} 字符）")
    if any(ch in cmd for ch in ("\r", "\n", "\x00")):
        raise DeviceExecError("命令不能包含换行或控制字符")
    if ";" in cmd:
        raise DeviceExecError("安全策略禁止在单条命令中使用分号拼接")
    low = cmd.lower()
    for pat, label in DANGEROUS_COMMANDS:
        if re.search(pat, low, re.I):
            raise DeviceExecError(f"安全策略禁止执行{label}：{cmd}")
    only_read = bool(read_only) or role in READ_ONLY_ROLES or role != "admin"
    if only_read:
        if not any(re.search(pat, cmd, re.I) for pat in READONLY_ALLOW):
            raise DeviceExecError(
                "只读模式/维护人员仅允许执行查询类命令（支持常见缩写：disp/dis/display、sho/sh/show、ping、tracert、dir 等）")
    return cmd


def _truncate_output(text: str) -> str:
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    return text[:MAX_OUTPUT_CHARS] + f"\n...[输出过长，已截断至 {MAX_OUTPUT_CHARS} 字符]"


# ============ 设备与连接 ============
def _network_names(device_id: int) -> list[str]:
    try:
        rows = db.query(
            """SELECT n.name FROM networks n JOIN network_devices nd ON nd.network_id = n.id
               WHERE nd.device_id = ? ORDER BY n.name""", (device_id,))
        return [r["name"] for r in rows]
    except Exception:  # noqa: BLE001
        return []


def get_device_for_exec(device_id: Any) -> dict[str, Any]:
    """读取设备台账与生效凭证（设备凭证优先，否则回退 default 凭证），解密后返回。"""
    try:
        did = int(device_id)
    except (TypeError, ValueError) as exc:
        raise DeviceExecError("无效的设备编号") from exc
    row = db.query_one(
        """SELECT d.*,
                  COALESCE(c.protocol, dc.protocol) AS eff_protocol,
                  COALESCE(c.username, dc.username) AS eff_username,
                  COALESCE(c.password, dc.password) AS eff_password,
                  COALESCE(c.secret, dc.secret) AS eff_secret,
                  c.name AS credential_name
           FROM devices d
           LEFT JOIN credentials c ON d.credential_id = c.id
           LEFT JOIN credentials dc ON dc.name = 'default'
           WHERE d.id = ?""", (did,))
    if not row:
        raise DeviceExecError("设备不存在")
    if row.get("is_locked"):
        raise DeviceExecError("该设备已锁定（跳过采集），请先在设备管理中解除锁定")
    if (row.get("parent_ip") or "").strip():
        raise DeviceExecError(f"该设备是附属 IP（主 IP {row['parent_ip']}），不参与采集与命令执行，请对主 IP 设备操作")
    row["eff_password"] = crypto.decrypt(row.get("eff_password") or "")
    row["eff_secret"] = crypto.decrypt(row.get("eff_secret") or "")
    row["eff_username"] = (row.get("eff_username") or "").strip()
    if not row["eff_username"]:
        raise DeviceExecError("该设备未配置可用登录凭证（设备凭证与 default 凭证均为空），请先在「网络与设备」中配置")
    nets = _network_names(did)
    row["network_names"] = nets
    row["network_name"] = nets[0] if nets else ""
    return row


def _device_params(dev: dict[str, Any]) -> dict[str, Any]:
    protocol = (dev.get("eff_protocol") or "telnet").lower()
    vendor_key = V.normalize_vendor(dev.get("vendor") or "huawei")
    device_type = V.netmiko_device_type(vendor_key, protocol)
    if dev.get("description") and "[generic]" in str(dev["description"]).lower():
        device_type = "generic_telnet" if protocol == "telnet" else "generic"
    params: dict[str, Any] = {
        "device_type": device_type,
        "ip": dev["ip"],
        "username": dev["eff_username"],
        "password": dev.get("eff_password") or "",
        "port": 22 if protocol == "ssh" else 23,
        "global_delay_factor": 1,
        "fast_cli": False,
        "banner_timeout": 20,
        "conn_timeout": 15,
        "auth_timeout": 15,
    }
    if dev.get("eff_secret"):
        params["secret"] = dev["eff_secret"]
    return params


def _friendly_connect_error(exc: Exception) -> str:
    raw = str(exc) or exc.__class__.__name__
    low = raw.lower()
    if "authentication" in low or "password" in low or "login" in low or "access denied" in low:
        return "设备认证失败，请检查设备凭证（用户名/密码/协议）"
    if "timed out" in low or "timeout" in low:
        return "连接设备超时，请检查网络可达性、协议端口（22/23）与设备配置"
    if "refused" in low:
        return "设备拒绝连接，请确认 SSH/Telnet 服务已开启及端口正确"
    if "no route" in low or "unreachable" in low:
        return "无法到达设备地址，请检查路由与设备 IP"
    return f"连接设备失败：{raw[:160]}"


def _connect_device_raw(dev: dict[str, Any]):
    try:
        from netmiko import ConnectHandler
    except ImportError as exc:
        raise DeviceExecError("缺少 netmiko 依赖，请执行 pip install netmiko") from exc
    conn = None
    try:
        conn = ConnectHandler(**_device_params(dev))
        # 部分设备 ConnectHandler 不抛异常但返回认证失败提示，补充检查
        try:
            time.sleep(0.3)
            banner = (conn.read_channel() or "").lower()
            from .collector import AUTH_FAILURE_PATTERNS
            if any(p in banner for p in AUTH_FAILURE_PATTERNS):
                raise DeviceExecError("设备认证失败，请检查设备凭证（用户名/密码/协议）")
        except DeviceExecError:
            raise
        except Exception:
            pass
        return conn
    except DeviceExecError:
        try:
            if conn is not None:
                conn.disconnect()
        except Exception:  # noqa: BLE001
            pass
        raise
    except Exception as exc:  # noqa: BLE001
        try:
            if conn is not None:
                conn.disconnect()
        except Exception:  # noqa: BLE001
            pass
        raise DeviceExecError(_friendly_connect_error(exc)) from exc


def connect_device(device_id: Any) -> tuple[dict[str, Any], Any]:
    dev = get_device_for_exec(device_id)
    return dev, _connect_device_raw(dev)


def close_connection(conn: Any) -> None:
    try:
        if conn is not None:
            conn.disconnect()
    except Exception:  # noqa: BLE001
        pass


def exec_on_connection(conn: Any, command: str, timeout: int = 30) -> str:
    """在已建立的 netmiko 连接上执行单条命令（自动处理分页/交互提示）。"""
    try:
        out = conn.send_command(command, read_timeout=timeout, strip_prompt=True, strip_command=True)
    except Exception:  # noqa: BLE001
        try:
            out = conn.send_command_timing(
                command, read_timeout=min(max(timeout, 5), 120), strip_prompt=True, strip_command=True)
        except Exception as exc:  # noqa: BLE001
            raise DeviceExecError(f"命令执行失败：{str(exc)[:200]}") from exc
    return _truncate_output(str(out or "").strip("\r\n"))


def current_prompt(conn: Any) -> str:
    try:
        p = conn.find_prompt() or ""
        return str(p).strip() or ">"
    except Exception:  # noqa: BLE001
        return ">"


# ============ 单次命令执行 ============
def _target_label(device_id: Any) -> str:
    dev_hint = db.query_one("SELECT name, ip FROM devices WHERE id = ?", (device_id,)) or {}
    return f"{dev_hint.get('name') or dev_hint.get('ip') or device_id}({dev_hint.get('ip') or '-'})"


def run_once(device_id: Any, command: str, user: dict[str, Any], *, timeout: int = 30,
             read_only: bool = False, confirm: bool = False) -> dict[str, Any]:
    username = (user or {}).get("username", "")
    role = (user or {}).get("role", "requester")
    if role not in ("admin", "maintainer"):
        raise DeviceExecError("当前角色无设备命令执行权限")
    timeout = max(5, min(int(timeout or 30), 120))
    target = _target_label(device_id)
    try:
        cmd = validate_command(command, read_only=read_only, role=role)
        # 管理员完整模式下，可能修改配置的命令需要显式二次确认
        if role == "admin" and not read_only and not confirm and is_config_command(cmd):
            raise DeviceExecError("该命令可能修改设备配置，请确认后再次执行（二次确认）")
    except DeviceExecError as exc:
        audit.log("设备命令被拦截", target, f"命令: {str(command or '')[:200]} | {exc}", user)
        raise
    started = time.time()
    try:
        dev, conn = connect_device(device_id)
    except DeviceExecError as exc:
        audit.log("执行设备命令失败", target, f"命令: {cmd} | {exc}", user)
        raise
    try:
        output = exec_on_connection(conn, cmd, timeout=timeout)
    except DeviceExecError as exc:
        audit.log("执行设备命令失败", target, f"命令: {cmd} | {exc}", user)
        raise
    except Exception as exc:  # noqa: BLE001
        msg = f"命令执行异常：{str(exc)[:160]}"
        audit.log("执行设备命令失败", target, f"命令: {cmd} | {msg}", user)
        raise DeviceExecError(msg) from exc
    finally:
        close_connection(conn)
    duration_ms = int((time.time() - started) * 1000)
    audit.log("执行设备命令", target, f"命令: {cmd} | 成功 | {duration_ms}ms", user)
    return {
        "ok": True,
        "device": {
            "id": dev.get("id"), "name": dev.get("name"), "ip": dev.get("ip"),
            "vendor": dev.get("vendor"), "networks": dev.get("network_names") or [],
        },
        "command": cmd,
        "output": output,
        "duration_ms": duration_ms,
        "read_only": bool(read_only or role != "admin"),
    }


def run_batch(device_ids: list[Any], command: str, user: dict[str, Any], *, timeout: int = 30) -> dict[str, Any]:
    """多设备并行执行同一条只读查询命令，返回逐台结果用于汇总对比。"""
    from concurrent.futures import ThreadPoolExecutor

    role = (user or {}).get("role", "requester")
    if role not in ("admin", "maintainer"):
        raise DeviceExecError("当前角色无设备命令执行权限")
    ids: list[int] = []
    for raw in device_ids or []:
        try:
            did = int(raw)
        except (TypeError, ValueError):
            continue
        if did not in ids:
            ids.append(did)
    if not ids:
        raise DeviceExecError("请至少选择一台设备")
    if len(ids) > 60:
        raise DeviceExecError("单次批量执行最多选择 60 台设备")
    timeout = max(5, min(int(timeout or 30), 120))
    # 批量执行固定使用只读策略校验命令（不允许批量下发配置变更）
    cmd = validate_command(command, read_only=True, role="maintainer")
    started = time.time()

    def _one(did: int) -> dict[str, Any]:
        hint = db.query_one("SELECT id, name, ip, vendor FROM devices WHERE id = ?", (did,)) or {}
        try:
            res = run_once(did, cmd, user, timeout=timeout, read_only=True)
            return {"device_id": did, "name": hint.get("name") or hint.get("ip") or "",
                    "ip": hint.get("ip") or "", "vendor": hint.get("vendor") or "",
                    "ok": True, "output": res.get("output", ""),
                    "duration_ms": res.get("duration_ms", 0), "error": ""}
        except Exception as exc:  # noqa: BLE001
            return {"device_id": did, "name": hint.get("name") or hint.get("ip") or "",
                    "ip": hint.get("ip") or "", "vendor": hint.get("vendor") or "",
                    "ok": False, "output": "", "duration_ms": 0, "error": str(exc)[:300]}

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, min(8, len(ids)))) as pool:
        futs = [pool.submit(_one, did) for did in ids]
        for fut in futs:
            try:
                results.append(fut.result())
            except Exception as exc:  # noqa: BLE001
                results.append({"device_id": 0, "name": "", "ip": "", "vendor": "", "ok": False,
                                "output": "", "duration_ms": 0, "error": str(exc)[:300]})
    results.sort(key=lambda r: (r.get("ip") or "", r.get("device_id") or 0))
    ok = sum(1 for r in results if r["ok"])
    audit.log("批量执行设备命令", f"{len(results)} 台设备",
              f"命令: {cmd} | 成功 {ok}，失败 {len(results) - ok}", user)
    return {"command": cmd, "total": len(results), "success": ok, "failed": len(results) - ok,
            "duration_ms": int((time.time() - started) * 1000), "results": results}


# ============ 交互式终端票据与会话 ============
_TICKETS: dict[str, dict[str, Any]] = {}
_TICKETS_LOCK = threading.Lock()
_ACTIVE_SESSIONS: dict[str, int] = {}
_ACTIVE_LOCK = threading.Lock()


def create_ws_ticket(user: dict[str, Any], device_id: Any, read_only: bool, client_ip: str) -> str:
    role = (user or {}).get("role", "requester")
    if role not in ("admin", "maintainer"):
        raise DeviceExecError("当前角色无交互终端权限")
    try:
        did = int(device_id)
    except (TypeError, ValueError) as exc:
        raise DeviceExecError("无效的设备编号") from exc
    if not db.query_one("SELECT id FROM devices WHERE id = ?", (did,)):
        raise DeviceExecError("设备不存在")
    now = time.time()
    with _TICKETS_LOCK:
        for k in [k for k, v in _TICKETS.items() if v.get("expires", 0) < now]:
            _TICKETS.pop(k, None)
        token = secrets.token_urlsafe(32)
        _TICKETS[token] = {
            "user": {"username": user.get("username", ""), "role": role},
            "device_id": did,
            "read_only": True if role != "admin" else bool(read_only),
            "client_ip": client_ip or "",
            "expires": now + WS_TICKET_TTL,
        }
    return token


def consume_ws_ticket(token: str) -> dict[str, Any] | None:
    if not token:
        return None
    with _TICKETS_LOCK:
        info = _TICKETS.pop(token, None)
    if not info:
        return None
    if info.get("expires", 0) < time.time():
        return None
    return info


def acquire_session_slot(username: str) -> bool:
    with _ACTIVE_LOCK:
        current = _ACTIVE_SESSIONS.get(username, 0)
        if current >= MAX_SESSIONS_PER_USER:
            return False
        _ACTIVE_SESSIONS[username] = current + 1
        return True


def release_session_slot(username: str) -> None:
    with _ACTIVE_LOCK:
        current = _ACTIVE_SESSIONS.get(username, 0) - 1
        if current <= 0:
            _ACTIVE_SESSIONS.pop(username, None)
        else:
            _ACTIVE_SESSIONS[username] = current


def save_session(record: dict[str, Any]) -> None:
    try:
        transcript = record.get("transcript") or []
        text = ""
        try:
            import json

            text = json.dumps(transcript, ensure_ascii=False)
            if len(text) > MAX_TRANSCRIPT_CHARS:
                text = text[:MAX_TRANSCRIPT_CHARS] + "...[会话记录过长，已截断]"
        except Exception:  # noqa: BLE001
            text = ""
        db.execute(
            """INSERT INTO device_exec_sessions
               (username, role, client_ip, network_name, device_id, device_name, device_ip, vendor,
                mode, started_at, ended_at, duration_ms, command_count, status, error, transcript)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                record.get("username", ""), record.get("role", ""), record.get("client_ip", ""),
                record.get("network_name", ""), int(record.get("device_id") or 0),
                record.get("device_name", ""), record.get("device_ip", ""), record.get("vendor", ""),
                record.get("mode", "readonly"), record.get("started_at", ""), record.get("ended_at", ""),
                int(record.get("duration_ms") or 0), int(record.get("command_count") or 0),
                record.get("status", "closed"), record.get("error", ""), text,
            ),
        )
    except Exception:  # noqa: BLE001
        pass


def list_sessions(limit: int = 20) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit or 20), 100))
    rows = db.query(
        """SELECT id, username, role, client_ip, network_name, device_id, device_name, device_ip,
                  vendor, mode, started_at, ended_at, duration_ms, command_count, status, error
           FROM device_exec_sessions ORDER BY id DESC LIMIT ?""", (limit,))
    return rows


def format_session_text(row: dict[str, Any]) -> str:
    """把会话记录格式化为可复制的纯文本日志。"""
    import json

    lines: list[str] = []
    lines.append("# NetPivot 设备操作会话日志")
    lines.append(
        f"会话ID: {row.get('id')} | 用户: {row.get('username', '')} ({row.get('role', '')}) "
        f"| 来源IP: {row.get('client_ip') or '-'}"
    )
    lines.append(
        f"设备: {row.get('device_name') or row.get('device_ip') or '-'} ({row.get('device_ip') or '-'}) "
        f"| 厂商: {row.get('vendor') or '-'} | 网络: {row.get('network_name') or '-'}"
    )
    mode = "只读" if row.get("mode") == "readonly" else "完整"
    lines.append(
        f"模式: {mode} | 开始: {row.get('started_at', '')} | 结束: {row.get('ended_at', '')} "
        f"| 时长: {(row.get('duration_ms') or 0) / 1000:.1f}s | 命令数: {row.get('command_count') or 0} "
        f"| 状态: {row.get('status') or '-'}"
    )
    if row.get("error"):
        lines.append(f"错误: {row.get('error')}")
    lines.append("--- 会话记录 ---")
    try:
        items = json.loads(row.get("transcript") or "[]")
    except Exception:  # noqa: BLE001
        items = []
    if not isinstance(items, list):
        items = []
    if not items:
        lines.append("(无命令执行记录)")
    for it in items:
        if not isinstance(it, dict):
            continue
        ts = it.get("ts", "")
        cmd = it.get("command", "")
        lines.append(f"[{ts}] $ {cmd}")
        if it.get("blocked"):
            lines.append(f"[被安全策略拦截] {it['blocked']}")
        elif it.get("error"):
            lines.append(f"[执行失败] {it['error']}")
        else:
            out = it.get("output") or ""
            if out:
                lines.append(str(out))
    return "\n".join(lines)


def get_session_detail(session_id: Any, user: dict[str, Any]) -> dict[str, Any]:
    """读取单次交互会话日志；仅管理员或会话所属用户可查看。"""
    try:
        sid = int(session_id)
    except (TypeError, ValueError) as exc:
        raise DeviceExecError("无效的会话编号") from exc
    row = db.query_one("SELECT * FROM device_exec_sessions WHERE id = ?", (sid,))
    if not row:
        raise DeviceExecError("会话记录不存在")
    role = (user or {}).get("role", "")
    username = (user or {}).get("username", "")
    if role != "admin" and row.get("username") != username:
        raise PermissionError("仅管理员或会话所属用户可以查看该会话日志")
    return {
        "id": row.get("id"), "username": row.get("username"), "role": row.get("role"),
        "client_ip": row.get("client_ip"), "network_name": row.get("network_name"),
        "device_id": row.get("device_id"), "device_name": row.get("device_name"),
        "device_ip": row.get("device_ip"), "vendor": row.get("vendor"), "mode": row.get("mode"),
        "started_at": row.get("started_at"), "ended_at": row.get("ended_at"),
        "duration_ms": row.get("duration_ms"), "command_count": row.get("command_count"),
        "status": row.get("status"), "error": row.get("error"),
        "text": format_session_text(row),
    }


def get_session_replay(session_id: Any, user: dict[str, Any]) -> dict[str, Any]:
    """读取会话回放数据：按时间顺序返回命令/输出/拦截/错误条目。"""
    import json

    try:
        sid = int(session_id)
    except (TypeError, ValueError) as exc:
        raise DeviceExecError("无效的会话编号") from exc
    row = db.query_one("SELECT * FROM device_exec_sessions WHERE id = ?", (sid,))
    if not row:
        raise DeviceExecError("会话记录不存在")
    role = (user or {}).get("role", "")
    username = (user or {}).get("username", "")
    if role != "admin" and row.get("username") != username:
        raise PermissionError("仅管理员或会话所属用户可以查看该会话回放")
    try:
        items = json.loads(row.get("transcript") or "[]")
    except Exception:  # noqa: BLE001
        items = []
    if not isinstance(items, list):
        items = []
    entries: list[dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        entries.append({
            "ts": it.get("ts", ""),
            "command": it.get("command", ""),
            "output": it.get("output") or "",
            "blocked": it.get("blocked") or "",
            "error": it.get("error") or "",
            "ok": not bool(it.get("blocked") or it.get("error")),
        })
    return {
        "id": row.get("id"), "username": row.get("username"), "role": row.get("role"),
        "device_name": row.get("device_name"), "device_ip": row.get("device_ip"),
        "vendor": row.get("vendor"), "mode": row.get("mode"),
        "started_at": row.get("started_at"), "ended_at": row.get("ended_at"),
        "duration_ms": row.get("duration_ms"), "command_count": row.get("command_count"),
        "status": row.get("status"), "error": row.get("error"),
        "items": entries, "truncated": len(entries) == 0 and bool(row.get("transcript")),
    }


def now_text() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
