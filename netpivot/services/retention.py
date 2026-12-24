"""数据保留策略：按配置自动清理过期快照、日志、会话与备份文件。"""
from __future__ import annotations

import datetime
import shutil
from pathlib import Path
from typing import Any

from .. import config, db
from ..core.sync import get_snapshot_root

# 设置键 -> 默认天数
RETENTION_KEYS = {
    "retention_snapshot_days": 90,
    "retention_log_days": 180,
    "retention_session_days": 180,
    "retention_audit_days": 365,
    "retention_metric_days": 30,
    "retention_backup_days": 30,
}

# 表清理规则：表名 -> (时间列表达式, 天数设置键)
TABLE_RULES: list[tuple[str, str, str]] = [
    ("backup_logs", "CASE WHEN end_time != '' THEN end_time ELSE start_time END", "retention_log_days"),
    ("device_exec_sessions", "started_at", "retention_session_days"),
    ("audit_logs", "ts", "retention_audit_days"),
    ("syslog_events", "received_at", "retention_log_days"),
    ("probe_results", "checked_at", "retention_metric_days"),
    ("port_metric_samples", "created_at", "retention_metric_days"),
    ("snmp_samples", "created_at", "retention_metric_days"),
    ("alerts", "closed_at", "retention_log_days"),
]


def _days(key: str) -> int:
    raw = db.get_setting(key, str(RETENTION_KEYS.get(key, 0))) or ""
    try:
        return max(0, int(float(raw)))
    except ValueError:
        return RETENTION_KEYS.get(key, 0)


def _cutoff(days: int, now: datetime.datetime) -> str:
    return (now - datetime.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")


def _snapshot_dirs(cutoff_ts: float) -> list[Path]:
    root = get_snapshot_root()
    if not root.is_dir():
        return []
    stale: list[Path] = []
    try:
        root_resolved = root.resolve()
    except OSError:
        return []
    for net_dir in root.iterdir():
        if not net_dir.is_dir():
            continue
        for batch in net_dir.iterdir():
            if not batch.is_dir():
                continue
            try:
                if batch.resolve().parent != net_dir.resolve():
                    continue
                # 以目录内最新文件时间为准，避免目录 mtime 受复制影响
                mtimes = [f.stat().st_mtime for f in batch.iterdir() if f.is_file()] or [batch.stat().st_mtime]
                if max(mtimes) < cutoff_ts:
                    stale.append(batch)
            except OSError:
                continue
    return stale


def _snapshot_edit_files(cutoff_ts: float) -> list[Path]:
    root = config.BACKUP_DIR / "snapshot_edits"
    if not root.is_dir():
        return []
    out: list[Path] = []
    try:
        root_resolved = root.resolve()
    except OSError:
        return []
    for p in root.rglob("*"):
        try:
            if not p.is_file():
                continue
            resolved = p.resolve()
            if root_resolved not in resolved.parents:
                continue
            if p.stat().st_mtime < cutoff_ts:
                out.append(p)
        except OSError:
            continue
    return out


def preview(now: datetime.datetime | None = None) -> dict[str, Any]:
    now = now or datetime.datetime.now()
    out: dict[str, Any] = {"now": now.strftime("%Y-%m-%d %H:%M:%S"), "tables": {}, "snapshots": 0,
                          "backups": 0, "snapshot_edits": 0}
    for table, col, key in TABLE_RULES:
        days = _days(key)
        if days <= 0:
            out["tables"][table] = 0
            continue
        try:
            out["tables"][table] = db.query_one(
                f"SELECT COUNT(*) AS c FROM {table} WHERE {col} != '' AND {col} < ?", (_cutoff(days, now),))["c"]
        except Exception:  # noqa: BLE001
            out["tables"][table] = 0
    snap_days = _days("retention_snapshot_days")
    if snap_days > 0:
        out["snapshots"] = len(_snapshot_dirs(now.timestamp() - snap_days * 86400))
    bak_days = _days("retention_backup_days")
    if bak_days > 0 and config.BACKUP_DIR.is_dir():
        cutoff = now.timestamp() - bak_days * 86400
        out["backups"] = sum(1 for p in config.BACKUP_DIR.glob("*.db") if p.is_file() and p.stat().st_mtime < cutoff)
        out["snapshot_edits"] = len(_snapshot_edit_files(cutoff))
    return out


def cleanup(now: datetime.datetime | None = None, dry_run: bool = False) -> dict[str, Any]:
    """执行一次清理；dry_run=True 仅统计不删除。"""
    now = now or datetime.datetime.now()
    result: dict[str, Any] = {"dry_run": dry_run, "tables": {}, "snapshots": 0, "backups": 0,
                              "snapshot_edits": 0, "errors": []}
    for table, col, key in TABLE_RULES:
        days = _days(key)
        if days <= 0:
            result["tables"][table] = 0
            continue
        cutoff = _cutoff(days, now)
        try:
            if dry_run:
                deleted = db.query_one(
                    f"SELECT COUNT(*) AS c FROM {table} WHERE {col} != '' AND {col} < ?", (cutoff,))["c"]
            else:
                with db.session() as conn:
                    deleted = conn.execute(f"DELETE FROM {table} WHERE {col} != '' AND {col} < ?", (cutoff,)).rowcount
            result["tables"][table] = int(deleted or 0)
        except Exception as exc:  # noqa: BLE001
            result["errors"].append(f"{table}: {exc}")
            result["tables"][table] = 0
    snap_days = _days("retention_snapshot_days")
    if snap_days > 0:
        stale = _snapshot_dirs(now.timestamp() - snap_days * 86400)
        result["snapshots"] = len(stale)
        if not dry_run:
            root = get_snapshot_root().resolve()
            removed = 0
            for batch in stale:
                try:
                    resolved = batch.resolve()
                    if resolved == root or root not in resolved.parents:
                        continue
                    shutil.rmtree(resolved)
                    removed += 1
                except OSError as exc:
                    result["errors"].append(f"snapshot {batch.name}: {exc}")
            result["snapshots"] = removed
    bak_days = _days("retention_backup_days")
    if bak_days > 0 and config.BACKUP_DIR.is_dir():
        cutoff_ts = now.timestamp() - bak_days * 86400
        files = [p for p in config.BACKUP_DIR.glob("*.db") if p.is_file() and p.stat().st_mtime < cutoff_ts]
        result["backups"] = len(files)
        if not dry_run:
            removed = 0
            for p in files:
                try:
                    p.unlink()
                    removed += 1
                except OSError as exc:
                    result["errors"].append(f"backup {p.name}: {exc}")
            result["backups"] = removed
        edits = _snapshot_edit_files(cutoff_ts)
        result["snapshot_edits"] = len(edits)
        if not dry_run:
            removed = 0
            for p in edits:
                try:
                    p.unlink()
                    removed += 1
                except OSError as exc:
                    result["errors"].append(f"snapshot_edit {p.name}: {exc}")
            # 清理变空的日期/子目录，保留 snapshot_edits 根目录
            edit_root = config.BACKUP_DIR / "snapshot_edits"
            try:
                for d in sorted((p for p in edit_root.rglob("*") if p.is_dir()), key=lambda x: len(x.parts), reverse=True):
                    if d != edit_root and not any(d.iterdir()):
                        d.rmdir()
            except OSError:
                pass
            result["snapshot_edits"] = removed
    return result


def maybe_run_scheduled() -> dict[str, Any] | None:
    """由调度器周期调用：启用后每天执行一次清理。"""
    if (db.get_setting("retention_enabled", "false") or "").lower() != "true":
        return None
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    if db.get_setting("retention_last_run", "") == today:
        return None
    db.set_setting("retention_last_run", today)
    return cleanup()
