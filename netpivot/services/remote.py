"""远程服务器（SFTP 上传与连接测试）。"""
from __future__ import annotations

import shlex
from pathlib import Path
from typing import Any

from .. import db
from . import crypto


def get_config() -> dict[str, Any]:
    row = db.query_one("SELECT * FROM remote_server WHERE id = 1") or {}
    return {
        "enabled": bool(row.get("enabled", 0)),
        "host": row.get("host", "") or "",
        "ssh_port": int(row.get("ssh_port") or 22),
        "username": row.get("username", "") or "",
        "password": crypto.decrypt(row.get("password", "") or ""),
        "private_key_path": row.get("private_key_path", "") or "",
        "remote_topo_dir": row.get("remote_topo_dir", "") or "/root/wecom/topo",
    }


def save_config(data: dict[str, Any]) -> None:
    password = (data.get("password") or "").strip()
    if not password:
        existing = db.query_one("SELECT password FROM remote_server WHERE id = 1") or {}
        password = crypto.decrypt(existing.get("password", "") or "")
    with db.session() as conn:
        conn.execute(
            """INSERT INTO remote_server(id, name, host, ssh_port, username, password, private_key_path, remote_topo_dir, enabled)
               VALUES (1, 'default', ?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET host=excluded.host, ssh_port=excluded.ssh_port,
               username=excluded.username, password=excluded.password, private_key_path=excluded.private_key_path,
               remote_topo_dir=excluded.remote_topo_dir, enabled=excluded.enabled""",
            (data.get("host", ""), int(data.get("ssh_port") or 22), data.get("username", ""),
             crypto.encrypt(password), data.get("private_key_path", ""),
             data.get("remote_topo_dir", "/root/wecom/topo"), 1 if data.get("enabled") else 0),
        )


def _connect(cfg: dict[str, Any]):
    import paramiko  # 延迟导入，允许未安装时启动主程序

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    kwargs = {
        "hostname": cfg["host"], "port": int(cfg["ssh_port"] or 22),
        "username": cfg["username"], "timeout": 10,
    }
    key_path = cfg.get("private_key_path") or ""
    if key_path and Path(key_path).exists():
        kwargs["key_filename"] = key_path
    else:
        kwargs["password"] = cfg.get("password") or ""
    client.connect(**kwargs)
    return client


def test_connection(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or get_config()
    if not cfg.get("host") or not cfg.get("username"):
        return {"ok": False, "message": "请填写主机地址与用户名"}
    if not cfg.get("password") and not (cfg.get("private_key_path") and Path(cfg["private_key_path"]).exists()):
        return {"ok": False, "message": "请填写密码或提供有效的私钥文件"}
    try:
        client = _connect(cfg)
        try:
            _, stdout, stderr = client.exec_command("echo connection-ok", timeout=10)
            out = stdout.read().decode("utf-8", errors="ignore").strip()
            return {"ok": out == "connection-ok", "message": f"连接成功: {out}"}
        finally:
            client.close()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": f"连接失败: {exc}"}


def upload_files(local_paths: list[str], cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    cfg = cfg or get_config()
    results: list[dict[str, Any]] = []
    if not cfg.get("host") or not cfg.get("username"):
        return [{"path": p, "ok": False, "message": "远程服务器未配置"} for p in local_paths]
    client = None
    try:
        client = _connect(cfg)
        sftp = client.open_sftp()
        remote_dir = cfg.get("remote_topo_dir") or "/root/wecom/topo"
        client.exec_command(f"mkdir -p {shlex.quote(remote_dir)} && chmod 755 {shlex.quote(remote_dir)}", timeout=10)
        for p in local_paths:
            lp = Path(p)
            if not lp.exists():
                results.append({"path": p, "ok": False, "message": "本地文件不存在"})
                continue
            remote_path = f"{remote_dir.rstrip('/')}/{lp.name}"
            try:
                sftp.put(str(lp), remote_path)
                results.append({"path": p, "ok": True, "message": f"已上传到 {remote_path}"})
            except Exception as exc:  # noqa: BLE001
                results.append({"path": p, "ok": False, "message": str(exc)})
        sftp.close()
    except Exception as exc:  # noqa: BLE001
        return [{"path": p, "ok": False, "message": f"SSH 连接失败: {exc}"} for p in local_paths]
    finally:
        if client:
            try:
                client.close()
            except Exception:
                pass
    return results


def upload_topology(network: str) -> list[dict[str, Any]]:
    from .. import config
    files: list[str] = []
    for d in (config.EXPORT_DIR, config.TOPO_DIR):
        if not d.exists():
            continue
        for p in sorted(d.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
            if not p.is_file():
                continue
            if p.stem == network or p.stem.startswith(network + "_") or p.stem.startswith(network + "-"):
                files.append(str(p))
    # 最多上传每个网络名称的最近 4 个文件
    return upload_files(files[:4])
