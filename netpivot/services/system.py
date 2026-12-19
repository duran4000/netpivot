"""系统维护：数据库备份/恢复与运行自检。"""
from __future__ import annotations

import datetime
import os
import platform
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from .. import config, db

PROCESS_START = time.time()
REQUIRED_TABLES = {"users", "settings", "credentials"}


def _ts() -> str:
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def _db_size() -> int:
    total = 0
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(config.DB_PATH) + suffix)
        if p.exists():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


def create_backup() -> dict[str, Any]:
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    name = f"backup_{_ts()}.db"
    dest = config.BACKUP_DIR / name
    src = sqlite3.connect(str(config.DB_PATH))
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return {"ok": True, "name": name, "path": str(dest), "size": dest.stat().st_size}


def restore_backup(blob: bytes) -> dict[str, Any]:
    if not blob or len(blob) < 100:
        raise ValueError("备份文件内容为空或无效")
    if len(blob) > 300 * 1024 * 1024:
        raise ValueError("备份文件过大（最大 300MB）")
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = config.BACKUP_DIR / f"upload_{_ts()}.db"
    tmp_path.write_bytes(blob)
    try:
        check = sqlite3.connect(str(tmp_path))
        try:
            res = check.execute("PRAGMA quick_check").fetchone()
            if not res or str(res[0]).lower() != "ok":
                raise ValueError("备份文件不是有效的 SQLite 数据库")
            tables = {r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            missing = REQUIRED_TABLES - tables
            if missing:
                raise ValueError(f"备份文件缺少必要数据表：{', '.join(sorted(missing))}")
        finally:
            check.close()
        # 覆盖前先自动备份当前数据库
        pre = create_backup()
        src = sqlite3.connect(str(tmp_path))
        dst = sqlite3.connect(str(config.DB_PATH))
        try:
            src.backup(dst)
            dst.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            dst.close()
            src.close()
        db.init_db()
        try:
            from . import crypto

            crypto.migrate_plaintext_secrets()
        except Exception:  # noqa: BLE001
            pass
        counts = {
            "users": db.query_one("SELECT COUNT(*) AS c FROM users")["c"],
            "devices": db.query_one("SELECT COUNT(*) AS c FROM devices")["c"],
            "networks": db.query_one("SELECT COUNT(*) AS c FROM networks")["c"],
            "assets": db.query_one("SELECT COUNT(*) AS c FROM device_assets")["c"],
        }
        return {"ok": True, "message": "备份已恢复并完成结构升级", "pre_backup": pre["name"], "counts": counts}
    finally:
        try:
            tmp_path.unlink()
        except OSError:
            pass


def _dir_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".write_test_{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def diagnostics() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    db_path = Path(config.DB_PATH)
    integrity = "unknown"
    try:
        conn = sqlite3.connect(str(db_path))
        try:
            r = conn.execute("PRAGMA quick_check").fetchone()
            integrity = str(r[0]) if r else "unknown"
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001
        integrity = f"error: {exc}"
    checks.append({
        "key": "database", "label": "数据库", "status": "ok" if integrity.lower() == "ok" else "fail",
        "detail": f"{db_path}（{_db_size() / 1024:.1f} KB），完整性：{integrity}",
    })
    data_ok = _dir_writable(config.DATA_DIR)
    checks.append({"key": "data_dir", "label": "数据目录", "status": "ok" if data_ok else "fail",
                   "detail": f"{config.DATA_DIR} {'可写' if data_ok else '不可写'}"})
    from ..core import sync

    snap_root = sync.get_snapshot_root()
    snap_ok = snap_root.exists() and _dir_writable(snap_root)
    net_dirs = sync.list_networks_on_disk(snap_root)
    checks.append({"key": "snapshot_root", "label": "快照目录", "status": "ok" if snap_ok else "fail",
                   "detail": f"{snap_root} · {len(net_dirs)} 个网络目录"})
    try:
        sch = db.query_one("SELECT COUNT(*) AS c FROM backup_tasks WHERE enabled = 1")["c"]
        checks.append({"key": "scheduler", "label": "定时调度", "status": "ok",
                       "detail": f"已启用定时采集任务 {sch} 个；巡检报告自动生成：{'开启' if db.get_setting('report_enabled', 'false') == 'true' else '关闭'}"})
    except Exception as exc:  # noqa: BLE001
        checks.append({"key": "scheduler", "label": "定时调度", "status": "fail", "detail": str(exc)})
    try:
        from .tasks import task_manager

        tasks = task_manager.list(100)
        running = sum(1 for t in tasks if t.get("status") == "running")
        failed = sum(1 for t in tasks if t.get("status") == "failed")
        checks.append({"key": "tasks", "label": "后台任务", "status": "warn" if failed else "ok",
                       "detail": f"近期任务 {len(tasks)} 个，运行中 {running}，失败 {failed}"})
    except Exception as exc:  # noqa: BLE001
        checks.append({"key": "tasks", "label": "后台任务", "status": "fail", "detail": str(exc)})
    # 外部集成配置
    try:
        from . import wecom

        cfg = wecom.get_config()
        ok = bool(cfg.get("company_id") and cfg.get("app_id") and cfg.get("app_secret") and cfg.get("enabled"))
        checks.append({"key": "wecom", "label": "企业微信推送", "status": "ok" if ok else "info",
                       "detail": "已配置并启用" if ok else ("已配置未启用" if cfg.get("company_id") and cfg.get("app_secret") else "未配置")})
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import sms

        cfg = sms.get_config()
        ok = bool(cfg.get("enabled") and cfg.get("api_url"))
        checks.append({"key": "sms", "label": "短信网关", "status": "ok" if ok else "info",
                       "detail": "已配置并启用" if ok else "未配置或未启用"})
    except Exception:  # noqa: BLE001
        pass
    try:
        llm = db.get_json_setting("llm_config", {}) or {}
        ok = bool(llm.get("api_base") and llm.get("api_key") and llm.get("model"))
        checks.append({"key": "llm", "label": "大模型", "status": "ok" if ok else "info",
                       "detail": f"{llm.get('model')} @ {llm.get('api_base')}" if ok else "未配置"})
    except Exception:  # noqa: BLE001
        pass
    usage = shutil.disk_usage(str(config.DATA_DIR))
    checks.append({
        "key": "disk", "label": "磁盘空间", "status": "ok" if usage.free > 1024 ** 3 else "warn",
        "detail": f"总 {usage.total / 1024 ** 3:.1f} GB，可用 {usage.free / 1024 ** 3:.1f} GB",
    })
    counts = {
        "users": db.query_one("SELECT COUNT(*) AS c FROM users")["c"],
        "devices": db.query_one("SELECT COUNT(*) AS c FROM devices")["c"],
        "networks": db.query_one("SELECT COUNT(*) AS c FROM networks")["c"],
        "assets": db.query_one("SELECT COUNT(*) AS c FROM device_assets")["c"],
        "events": db.query_one("SELECT COUNT(*) AS c FROM change_events")["c"],
        "alerts": db.query_one("SELECT COUNT(*) AS c FROM alerts WHERE status IN ('open','acked')")["c"],
    }
    return {
        "ok": True,
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "process": {
            "pid": os.getpid(), "uptime_seconds": int(time.time() - PROCESS_START),
            "python": sys.version.split()[0], "platform": platform.platform(),
            "app_version": "1.0.0",
        },
        "database": {"path": str(db_path), "size": _db_size(), "integrity": integrity},
        "counts": counts,
        "checks": checks,
        "latest": {
            "parsed_at": db.query_one("SELECT MAX(updated_at) AS t FROM device_assets")["t"] or "",
            "collected_at": db.query_one(
                "SELECT MAX(CASE WHEN end_time != '' THEN end_time ELSE start_time END) AS t FROM backup_logs"
            )["t"] or "",
        },
    }
