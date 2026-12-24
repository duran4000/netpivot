"""全局路径与运行时配置。"""
from __future__ import annotations

import os
from pathlib import Path

# 项目根目录（netpivot/ 项目目录）
BASE_DIR = Path(__file__).resolve().parent.parent

# 运行数据目录：可通过环境变量覆盖，默认在项目目录下的 data/
DATA_DIR = Path(os.environ.get("NETPIVOT_DATA_DIR", str(BASE_DIR / "data")))
DB_PATH = DATA_DIR / "netpivot.db"
SNAPSHOT_ROOT_DEFAULT = Path(os.environ.get("NETPIVOT_SNAPSHOT_ROOT", str(DATA_DIR / "snapshots")))
TOPO_DIR = DATA_DIR / "topo"
EXPORT_DIR = DATA_DIR / "exports"
REPORT_DIR = DATA_DIR / "reports"
BACKUP_DIR = DATA_DIR / "backups"

# 前端构建产物目录
WEB_DIR = Path(__file__).resolve().parent / "web"

# 配置文件（用于存放可被覆盖的默认配置）
DEFAULT_SNAPSHOT_ROOT = str(SNAPSHOT_ROOT_DEFAULT)

SETTINGS_DEFAULTS: dict[str, str] = {
    "snapshot_root": DEFAULT_SNAPSHOT_ROOT,
    "auto_enable_lldp": "false",
    "collect_max_workers": "16",
    "llm_config": "{}",
    "report_enabled": "false",
    "report_time": "08:00",
    "report_last_date": "",
    "alert_wecom_enabled": "false",
    "util_alert_threshold": "90",
    # 公网暴露安全防护默认值
    "sec_public_mode": "false",
    "sec_ip_allowlist": "100.64.0.0/28",
    "sec_allowlist_tailscale_migrated": "false",
    "sec_trusted_proxies": "",
    "sec_allowed_hosts": "",
    "sec_cors_origins": "",
    "sec_rate_limit_enabled": "true",
    "sec_rate_per_min": "600",
    "sec_login_rate_per_min": "60",
    "sec_login_fail_limit": "20",
    "sec_block_minutes": "30",
    "sec_max_body_mb": "8",
    "sec_hsts": "false",
    # 平台扩展：可观测性 / 通知 / 数据保留
    "webhook_enabled": "false",
    "webhook_url": "",
    "webhook_events": "alert",
    "syslog_enabled": "true",
    "syslog_port": "5514",
    "syslog_alert_keywords": "error,fail,down,conflict,loop",
    "probe_targets": "[]",
    "probe_enabled": "true",
    "probe_interval_minutes": "5",
    "probe_last_run": "",
    "snmp_targets": "[]",
    "snmp_interval_minutes": "10",
    "snmp_last_run": "",
    "retention_enabled": "false",
    "retention_snapshot_days": "90",
    "retention_log_days": "180",
    "retention_session_days": "180",
    "retention_audit_days": "365",
    "retention_metric_days": "30",
    "retention_backup_days": "30",
    "retention_last_run": "",
}


def ensure_dirs() -> None:
    for d in (DATA_DIR, SNAPSHOT_ROOT_DEFAULT, TOPO_DIR, EXPORT_DIR, REPORT_DIR, BACKUP_DIR):
        d.mkdir(parents=True, exist_ok=True)
