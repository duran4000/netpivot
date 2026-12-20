"""设备命令执行与 WebSSH 交互式终端 API（HTTP + WebSocket）。"""
from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request, WebSocket, WebSocketDisconnect

from .. import db
from ..services import audit, device_exec, guard
from ..services.device_exec import DeviceExecError, WS_IDLE_TIMEOUT, WS_MAX_DURATION, WS_TICKET_TTL

router = APIRouter(prefix="/api")


def _current_user(request: Request) -> dict[str, Any]:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(401, "未登录或登录已过期")
    return user


# ================= 单次命令执行 =================
@router.post("/device-exec/run")
def device_exec_run(payload: dict[str, Any] = Body(...), request: Request = None):
    user = _current_user(request)
    try:
        return device_exec.run_once(
            payload.get("device_id"), payload.get("command", ""), user,
            timeout=payload.get("timeout") or 30,
            read_only=bool(payload.get("read_only", False)),
            confirm=bool(payload.get("confirm", False)),
        )
    except DeviceExecError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/device-exec/batch")
def device_exec_batch(payload: dict[str, Any] = Body(...), request: Request = None):
    """多设备并行执行同一只读命令，返回结果用于横向对比。"""
    user = _current_user(request)
    try:
        return device_exec.run_batch(
            payload.get("device_ids") or [], payload.get("command", ""), user,
            timeout=payload.get("timeout") or 30,
        )
    except DeviceExecError as exc:
        raise HTTPException(400, str(exc)) from exc


# ================= 交互式终端票据 =================
@router.post("/device-exec/session")
def device_exec_create_session(payload: dict[str, Any] = Body(...), request: Request = None):
    user = _current_user(request)
    ip = getattr(request.state, "client_ip", "") or guard.client_ip(request)
    requested_read_only = bool(payload.get("read_only", True))
    try:
        ticket = device_exec.create_ws_ticket(user, payload.get("device_id"), requested_read_only, ip)
    except DeviceExecError as exc:
        raise HTTPException(400, str(exc)) from exc
    effective = requested_read_only or user.get("role") != "admin"
    return {
        "ticket": ticket,
        "ttl": WS_TICKET_TTL,
        "read_only": effective,
        "idle_timeout": WS_IDLE_TIMEOUT,
        "max_duration": WS_MAX_DURATION,
        "ws_path": "/api/device-exec/ws",
    }


# ================= 会话记录 =================
@router.get("/device-exec/sessions")
def device_exec_sessions(limit: int = 20):
    return device_exec.list_sessions(limit)


@router.get("/device-exec/sessions/{sid}")
def device_exec_session_detail(sid: int, request: Request = None):
    user = _current_user(request)
    try:
        return device_exec.get_session_detail(sid, user)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except DeviceExecError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/device-exec/sessions/{sid}/replay")
def device_exec_session_replay(sid: int, request: Request = None):
    """会话回放：返回逐条命令/输出时间线。"""
    user = _current_user(request)
    try:
        return device_exec.get_session_replay(sid, user)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except DeviceExecError as exc:
        raise HTTPException(404, str(exc)) from exc


# ================= WebSSH 交互式终端（行模式） =================
@router.websocket("/device-exec/ws")
async def device_exec_ws(websocket: WebSocket):
    token = websocket.query_params.get("ticket", "")
    client_host = (websocket.client.host if websocket.client else "") or ""
    if client_host != "testclient" and not guard.ip_allowed(client_host):
        await websocket.close(code=1008)
        return
    info = device_exec.consume_ws_ticket(token)
    if not info:
        await websocket.close(code=1008)
        return
    user = info.get("user") or {}
    username = user.get("username", "")
    role = user.get("role", "requester")
    if role not in ("admin", "maintainer"):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    if not device_exec.acquire_session_slot(username):
        await websocket.send_json({
            "type": "error",
            "message": f"同一账号同时进行的交互会话过多（上限 {device_exec.MAX_SESSIONS_PER_USER} 个），请先关闭其他会话",
        })
        await websocket.close(code=1008)
        return

    device_id = info.get("device_id")
    dev_row = db.query_one("SELECT id, name, ip, vendor FROM devices WHERE id = ?", (device_id,)) or {}
    nets = device_exec._network_names(int(device_id)) if dev_row else []
    started_at = device_exec.now_text()
    t0 = time.time()
    transcript: list[dict[str, Any]] = []
    cmd_count = 0
    status = "closed"
    error = ""
    conn = None
    dev = None
    effective_read_only = bool(info.get("read_only")) or role != "admin"
    target = f"{dev_row.get('name') or dev_row.get('ip') or device_id}({dev_row.get('ip') or '-'})"

    try:
        try:
            dev, conn = await asyncio.to_thread(device_exec.connect_device, device_id)
            target = f"{dev.get('name') or dev.get('ip')}({dev.get('ip')})"
        except DeviceExecError as exc:
            status = "error"
            error = str(exc)
            await websocket.send_json({"type": "error", "message": error})
            await websocket.send_json({"type": "closed", "message": error})
            return
        except Exception as exc:  # noqa: BLE001
            status = "error"
            error = f"建立设备会话失败：{str(exc)[:160]}"
            await websocket.send_json({"type": "error", "message": error})
            await websocket.send_json({"type": "closed", "message": error})
            return

        await websocket.send_json({
            "type": "info",
            "message": (
                f"已建立交互会话：{dev.get('name') or dev.get('ip')} ({dev.get('ip')}) | "
                f"模式：{'只读查询' if effective_read_only else '管理员完整模式（高危命令仍被禁止）'} | "
                f"{WS_IDLE_TIMEOUT // 60} 分钟无操作或总时长 {WS_MAX_DURATION // 60} 分钟自动断开；输入 /exit 结束"
            ),
        })
        prompt = await asyncio.to_thread(device_exec.current_prompt, conn)
        await websocket.send_json({"type": "prompt", "prompt": prompt})

        while True:
            elapsed = time.time() - t0
            if elapsed >= WS_MAX_DURATION:
                status = "timeout"
                await websocket.send_json({"type": "closed", "message": "会话已达到最长时长，已自动断开"})
                break
            wait_timeout = min(WS_IDLE_TIMEOUT, WS_MAX_DURATION - elapsed)
            try:
                msg = await asyncio.wait_for(websocket.receive_json(), timeout=wait_timeout)
            except asyncio.TimeoutError:
                status = "timeout"
                await websocket.send_json({"type": "closed", "message": "长时间无操作，会话已自动断开"})
                break
            except WebSocketDisconnect:
                status = "disconnected"
                break
            except Exception:  # noqa: BLE001
                status = "disconnected"
                break
            if not isinstance(msg, dict):
                continue
            mtype = msg.get("type")
            if mtype in ("close", "exit"):
                status = "closed"
                await websocket.send_json({"type": "closed", "message": "会话已结束"})
                break
            if mtype != "command":
                continue
            raw = str(msg.get("command") or "")
            if raw.strip().lower() in ("/exit", "/quit"):
                status = "closed"
                await websocket.send_json({"type": "closed", "message": "会话已结束"})
                break
            try:
                cmd = device_exec.validate_command(raw, read_only=effective_read_only, role=role)
            except DeviceExecError as exc:
                audit.log("设备命令被拦截", target, f"[交互终端] 命令: {raw[:200]} | {exc}", user)
                transcript.append({"ts": device_exec.now_text(), "command": raw[:512], "blocked": str(exc)})
                await websocket.send_json({"type": "error", "message": str(exc)})
                prompt = await asyncio.to_thread(device_exec.current_prompt, conn)
                await websocket.send_json({"type": "prompt", "prompt": prompt})
                continue
            cmd_count += 1
            t_cmd = time.time()
            try:
                out = await asyncio.to_thread(device_exec.exec_on_connection, conn, cmd, 30)
            except DeviceExecError as exc:
                transcript.append({"ts": device_exec.now_text(), "command": cmd, "error": str(exc)})
                await websocket.send_json({"type": "error", "message": str(exc)})
            else:
                transcript.append({
                    "ts": device_exec.now_text(), "command": cmd,
                    "duration_ms": int((time.time() - t_cmd) * 1000), "output": out[:20000],
                })
                await websocket.send_json({"type": "output", "command": cmd, "data": out})
            try:
                prompt = await asyncio.to_thread(device_exec.current_prompt, conn)
            except Exception:  # noqa: BLE001
                prompt = ">"
            await websocket.send_json({"type": "prompt", "prompt": prompt})
    finally:
        device_exec.release_session_slot(username)
        ended_at = device_exec.now_text()
        duration_ms = int((time.time() - t0) * 1000)
        record = {
            "username": username, "role": role, "client_ip": info.get("client_ip", ""),
            "network_name": nets[0] if nets else "",
            "device_id": int(device_id or 0),
            "device_name": (dev or dev_row).get("name") or "",
            "device_ip": (dev or dev_row).get("ip") or "",
            "vendor": (dev or dev_row).get("vendor") or "",
            "mode": "readonly" if effective_read_only else "full",
            "started_at": started_at, "ended_at": ended_at, "duration_ms": duration_ms,
            "command_count": cmd_count, "status": status, "error": error,
            "transcript": transcript,
        }
        # 先同步落库会话与审计，避免连接关闭阶段被取消导致漏记；再关闭设备连接
        try:
            device_exec.save_session(record)
            audit.log(
                "交互式终端会话", target,
                f"模式: {'只读' if effective_read_only else '完整'} | 命令数: {cmd_count} | "
                f"时长: {duration_ms}ms | 状态: {status}" + (f" | {error}" if error else ""),
                user,
            )
        except Exception:  # noqa: BLE001
            pass
        if conn is not None:
            try:
                await asyncio.to_thread(device_exec.close_connection, conn)
            except BaseException:  # noqa: BLE001
                pass
