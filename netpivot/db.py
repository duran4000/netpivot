"""SQLite 数据库访问层：连接、建表、通用查询辅助。"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterable, Iterator

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS credentials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    protocol TEXT DEFAULT 'telnet',
    username TEXT DEFAULT '',
    password TEXT DEFAULT '',
    secret TEXT DEFAULT '',
    description TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS networks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    description TEXT DEFAULT '',
    root_ip TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT DEFAULT '',
    alias TEXT DEFAULT '',
    ip TEXT UNIQUE NOT NULL,
    device_uid TEXT DEFAULT '',
    vendor TEXT DEFAULT 'huawei',
    credential_id INTEGER REFERENCES credentials(id) ON DELETE SET NULL,
    description TEXT DEFAULT '',
    is_locked INTEGER DEFAULT 0,
    device_type TEXT DEFAULT 'access',
    parent_ip TEXT DEFAULT '',
    arp_bind_enforce INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS network_devices (
    network_id INTEGER NOT NULL REFERENCES networks(id) ON DELETE CASCADE,
    device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    PRIMARY KEY (network_id, device_id)
);

-- 设备硬件指纹：序列号 / LLDP 机箱 ID / 管理 MAC，用于 IP 与 sysname 变化后识别同一台设备
CREATE TABLE IF NOT EXISTS device_fingerprints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    value TEXT NOT NULL,
    source TEXT DEFAULT '',
    network_name TEXT DEFAULT '',
    first_seen TEXT DEFAULT (datetime('now', 'localtime')),
    last_seen TEXT DEFAULT (datetime('now', 'localtime')),
    UNIQUE(device_id, kind, value)
);
CREATE INDEX IF NOT EXISTS idx_device_fp_value ON device_fingerprints(kind, value);

CREATE TABLE IF NOT EXISTS backup_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_id INTEGER NOT NULL REFERENCES networks(id) ON DELETE CASCADE,
    network_name TEXT DEFAULT '',
    backup_type TEXT DEFAULT 'manual',
    schedule_time TEXT DEFAULT '',
    interval_minutes INTEGER DEFAULT 0,
    last_run TEXT DEFAULT '',
    enabled INTEGER DEFAULT 1,
    command_profile TEXT DEFAULT 'full_config',
    device_ips TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS backup_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER,
    network_name TEXT DEFAULT '',
    start_time TEXT DEFAULT '',
    end_time TEXT DEFAULT '',
    status TEXT DEFAULT '',
    details TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS wecom_config (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    company_id TEXT DEFAULT '',
    app_id TEXT DEFAULT '',
    app_secret TEXT DEFAULT '',
    enabled INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS remote_server (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT DEFAULT 'default',
    host TEXT DEFAULT '',
    ssh_port INTEGER DEFAULT 22,
    username TEXT DEFAULT '',
    password TEXT DEFAULT '',
    private_key_path TEXT DEFAULT '',
    remote_topo_dir TEXT DEFAULT '/root/wecom/topo',
    enabled INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'maintainer',
    enabled INTEGER NOT NULL DEFAULT 1,
    name TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    org TEXT DEFAULT '',
    wecom_account TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    last_login TEXT
);

CREATE TABLE IF NOT EXISTS user_sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    expires_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_user ON user_sessions(user_id);

CREATE TABLE IF NOT EXISTS registration_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    org TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'maintainer',
    wecom_account TEXT DEFAULT '',
    reason TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    review_note TEXT DEFAULT '',
    reviewed_by TEXT DEFAULT '',
    reviewed_at TEXT DEFAULT '',
    delivery_channel TEXT DEFAULT '',
    delivery_status TEXT DEFAULT '',
    delivery_detail TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS network_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    requester_id INTEGER NOT NULL,
    requester_username TEXT DEFAULT '',
    requester_name TEXT DEFAULT '',
    requester_phone TEXT DEFAULT '',
    requester_org TEXT DEFAULT '',
    request_type TEXT NOT NULL,
    network_name TEXT DEFAULT '',
    subnet TEXT DEFAULT '',
    quantity INTEGER DEFAULT 1,
    ip_address TEXT DEFAULT '',
    mac_address TEXT DEFAULT '',
    purpose TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    review_note TEXT DEFAULT '',
    reviewed_by TEXT DEFAULT '',
    reviewed_at TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_regreq_status ON registration_requests(status);
CREATE INDEX IF NOT EXISTS idx_netreq_requester ON network_requests(requester_id);
CREATE INDEX IF NOT EXISTS idx_netreq_status ON network_requests(status);

-- ================= IP 地址管理（IPAM） =================
CREATE TABLE IF NOT EXISTS ip_subnets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT NOT NULL,
    name TEXT DEFAULT '',
    cidr TEXT NOT NULL,
    vlan TEXT DEFAULT '',
    gateway TEXT DEFAULT '',
    purpose TEXT DEFAULT '',
    reserved_ranges TEXT DEFAULT '',
    description TEXT DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT DEFAULT (datetime('now', 'localtime')),
    UNIQUE (network_name, cidr)
);

CREATE TABLE IF NOT EXISTS ip_addresses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT NOT NULL,
    subnet_id INTEGER,
    ip_address TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'free',
    mac_address TEXT DEFAULT '',
    hostname TEXT DEFAULT '',
    owner TEXT DEFAULT '',
    org TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    purpose TEXT DEFAULT '',
    source TEXT DEFAULT 'manual',
    request_id INTEGER,
    note TEXT DEFAULT '',
    observed_mac TEXT DEFAULT '',
    observed_hostname TEXT DEFAULT '',
    observed_at TEXT DEFAULT '',
    assigned_at TEXT DEFAULT '',
    released_at TEXT DEFAULT '',
    updated_by TEXT DEFAULT '',
    conflict_ack TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT DEFAULT (datetime('now', 'localtime')),
    UNIQUE (network_name, ip_address)
);

CREATE TABLE IF NOT EXISTS ip_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ip_address_id INTEGER,
    network_name TEXT NOT NULL,
    ip_address TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT DEFAULT '',
    operator TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_ip_subnets_network ON ip_subnets(network_name);
CREATE INDEX IF NOT EXISTS idx_ip_addresses_subnet ON ip_addresses(subnet_id);
CREATE INDEX IF NOT EXISTS idx_ip_addresses_network ON ip_addresses(network_name);
CREATE INDEX IF NOT EXISTS idx_ip_history_ip ON ip_history(ip_address_id);

-- IP 与使用者对应关系表：用于终端追踪时按 IP/MAC/姓名/单位定位使用者
CREATE TABLE IF NOT EXISTS ip_user_mappings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT DEFAULT '',
    ip_address TEXT NOT NULL,
    mac_address TEXT DEFAULT '',
    owner TEXT DEFAULT '',
    org TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    note TEXT DEFAULT '',
    source TEXT DEFAULT 'manual',
    updated_by TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT DEFAULT (datetime('now', 'localtime')),
    UNIQUE (network_name, ip_address)
);

CREATE INDEX IF NOT EXISTS idx_ip_user_ip ON ip_user_mappings(ip_address);
CREATE INDEX IF NOT EXISTS idx_ip_user_owner ON ip_user_mappings(owner);

-- ===== 快照解析数据（按网络隔离） =====
CREATE TABLE IF NOT EXISTS device_assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT NOT NULL,
    device_ip TEXT NOT NULL,
    hostname TEXT DEFAULT '',
    vendor TEXT DEFAULT '',
    model TEXT DEFAULT '',
    serial_number TEXT DEFAULT '',
    software_version TEXT DEFAULT '',
    uptime TEXT DEFAULT '',
    source_file TEXT DEFAULT '',
    updated_at TEXT DEFAULT (datetime('now', 'localtime')),
    UNIQUE (network_name, device_ip)
);

CREATE TABLE IF NOT EXISTS lldp_neighbors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT NOT NULL,
    device_ip TEXT NOT NULL,
    local_interface TEXT DEFAULT '',
    remote_device_name TEXT DEFAULT '',
    remote_interface TEXT DEFAULT '',
    remote_ip TEXT DEFAULT '',
    remote_chassis TEXT DEFAULT '',
    remote_vendor_hint TEXT DEFAULT '',
    remote_model_hint TEXT DEFAULT '',
    updated_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS arp_table (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT NOT NULL,
    device_ip TEXT NOT NULL,
    ip_address TEXT DEFAULT '',
    mac_address TEXT DEFAULT '',
    vlan TEXT DEFAULT '',
    interface TEXT DEFAULT '',
    type TEXT DEFAULT '',
    vpn_instance TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS mac_table (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT NOT NULL,
    device_ip TEXT NOT NULL,
    mac_address TEXT DEFAULT '',
    vlan TEXT DEFAULT '',
    interface TEXT DEFAULT '',
    type TEXT DEFAULT '',
    status TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS route_table (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT NOT NULL,
    device_ip TEXT NOT NULL,
    dest_network TEXT DEFAULT '',
    mask TEXT DEFAULT '',
    proto TEXT DEFAULT '',
    pre INTEGER DEFAULT 0,
    cost INTEGER DEFAULT 0,
    next_hop TEXT DEFAULT '',
    interface TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS interface_table (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT NOT NULL,
    device_ip TEXT NOT NULL,
    name TEXT DEFAULT '',
    phy_status TEXT DEFAULT '',
    proto_status TEXT DEFAULT '',
    speed TEXT DEFAULT '',
    duplex TEXT DEFAULT '',
    description TEXT DEFAULT '',
    mode TEXT DEFAULT '',
    vlan TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS stp_table (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT NOT NULL,
    device_ip TEXT NOT NULL,
    interface TEXT DEFAULT '',
    role TEXT DEFAULT '',
    state TEXT DEFAULT '',
    protection TEXT DEFAULT '',
    vlan TEXT DEFAULT ''
);

-- ================= 运维增强：审计 / 告警 / 变更 / 指标 / 布局 / 通知 =================
CREATE TABLE IF NOT EXISTS device_exec_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT DEFAULT '',
    role TEXT DEFAULT '',
    client_ip TEXT DEFAULT '',
    network_name TEXT DEFAULT '',
    device_id INTEGER DEFAULT 0,
    device_name TEXT DEFAULT '',
    device_ip TEXT DEFAULT '',
    vendor TEXT DEFAULT '',
    mode TEXT DEFAULT 'readonly',
    started_at TEXT DEFAULT (datetime('now', 'localtime')),
    ended_at TEXT DEFAULT '',
    duration_ms INTEGER DEFAULT 0,
    command_count INTEGER DEFAULT 0,
    status TEXT DEFAULT 'closed',
    error TEXT DEFAULT '',
    transcript TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_exec_sessions_started ON device_exec_sessions(started_at);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT DEFAULT (datetime('now', 'localtime')),
    username TEXT DEFAULT '',
    role TEXT DEFAULT '',
    action TEXT DEFAULT '',
    target TEXT DEFAULT '',
    detail TEXT DEFAULT '',
    ip TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_logs(ts);
CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_logs(action);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT NOT NULL,
    network_name TEXT DEFAULT '',
    rule_key TEXT DEFAULT '',
    severity TEXT DEFAULT 'warning',
    title TEXT DEFAULT '',
    detail TEXT DEFAULT '',
    object_type TEXT DEFAULT '',
    object_id TEXT DEFAULT '',
    status TEXT DEFAULT 'open',
    first_seen TEXT DEFAULT (datetime('now', 'localtime')),
    last_seen TEXT DEFAULT (datetime('now', 'localtime')),
    acked_by TEXT DEFAULT '',
    acked_at TEXT DEFAULT '',
    closed_by TEXT DEFAULT '',
    closed_at TEXT DEFAULT '',
    count INTEGER DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_alerts_status ON alerts(status);
CREATE INDEX IF NOT EXISTS idx_alerts_fp ON alerts(fingerprint, status);

-- 告警维护窗口：在指定时间范围内按网络/规则/对象静默告警通知（告警仍照常记录）
CREATE TABLE IF NOT EXISTS alert_silences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT DEFAULT '',
    rule_key TEXT DEFAULT '',
    object_type TEXT DEFAULT '',
    object_id TEXT DEFAULT '',
    severity TEXT DEFAULT '',
    reason TEXT DEFAULT '',
    starts_at TEXT DEFAULT '',
    ends_at TEXT DEFAULT '',
    created_by TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    enabled INTEGER DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_silences_window ON alert_silences(enabled, ends_at);

CREATE TABLE IF NOT EXISTS parse_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT DEFAULT '',
    started_at TEXT DEFAULT '',
    finished_at TEXT DEFAULT '',
    batch TEXT DEFAULT '',
    devices INTEGER DEFAULT 0,
    success INTEGER DEFAULT 0,
    failed INTEGER DEFAULT 0,
    topology_json TEXT DEFAULT '',
    summary_json TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_parse_runs_net ON parse_runs(network_name, id);

CREATE TABLE IF NOT EXISTS change_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER DEFAULT 0,
    network_name TEXT DEFAULT '',
    category TEXT DEFAULT '',
    severity TEXT DEFAULT 'info',
    title TEXT DEFAULT '',
    detail TEXT DEFAULT '',
    device_ip TEXT DEFAULT '',
    object_key TEXT DEFAULT '',
    old_value TEXT DEFAULT '',
    new_value TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_changes_run ON change_events(run_id);
CREATE INDEX IF NOT EXISTS idx_changes_net ON change_events(network_name, created_at);

CREATE TABLE IF NOT EXISTS metric_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT DEFAULT '',
    run_id INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    devices INTEGER DEFAULT 0,
    lldp INTEGER DEFAULT 0,
    arp INTEGER DEFAULT 0,
    mac INTEGER DEFAULT 0,
    ports_up INTEGER DEFAULT 0,
    ports_down INTEGER DEFAULT 0,
    high_util_ports INTEGER DEFAULT 0,
    error_ports INTEGER DEFAULT 0,
    ip_total INTEGER DEFAULT 0,
    ip_allocated INTEGER DEFAULT 0,
    ip_observed INTEGER DEFAULT 0,
    ip_conflicts INTEGER DEFAULT 0,
    utilization REAL DEFAULT 0,
    health_score INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_metrics_net ON metric_samples(network_name, id);

CREATE TABLE IF NOT EXISTS topology_layouts (
    network_name TEXT NOT NULL,
    layout_name TEXT DEFAULT 'default',
    positions_json TEXT DEFAULT '{}',
    updated_by TEXT DEFAULT '',
    updated_at TEXT DEFAULT (datetime('now', 'localtime')),
    PRIMARY KEY (network_name, layout_name)
);

-- 人工补充链路：用于登记 LLDP 无法自动发现的跨传输电路/透明传输直连（如 A—传输 C/D—B）
CREATE TABLE IF NOT EXISTS manual_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT NOT NULL,
    a_device_ip TEXT NOT NULL,
    a_port TEXT NOT NULL,
    b_device_ip TEXT NOT NULL,
    b_port TEXT NOT NULL,
    circuit_no TEXT DEFAULT '',
    transport_desc TEXT DEFAULT '',
    label TEXT DEFAULT '',
    link_type TEXT DEFAULT 'transit',
    bandwidth TEXT DEFAULT '',
    remark TEXT DEFAULT '',
    enabled INTEGER DEFAULT 1,
    created_by TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS device_configs (
    network_name TEXT NOT NULL,
    device_ip TEXT NOT NULL,
    config_text TEXT DEFAULT '',
    run_id INTEGER DEFAULT 0,
    updated_at TEXT DEFAULT (datetime('now', 'localtime')),
    PRIMARY KEY (network_name, device_ip)
);

CREATE TABLE IF NOT EXISTS user_notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER DEFAULT 0,
    title TEXT DEFAULT '',
    content TEXT DEFAULT '',
    level TEXT DEFAULT 'info',
    read INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_user_notif ON user_notifications(user_id, read);

CREATE INDEX IF NOT EXISTS idx_assets_net ON device_assets(network_name);
CREATE INDEX IF NOT EXISTS idx_assets_host ON device_assets(hostname);
CREATE INDEX IF NOT EXISTS idx_lldp_net_dev ON lldp_neighbors(network_name, device_ip);
CREATE INDEX IF NOT EXISTS idx_lldp_remote ON lldp_neighbors(remote_device_name);
CREATE INDEX IF NOT EXISTS idx_arp_net_dev ON arp_table(network_name, device_ip);
CREATE INDEX IF NOT EXISTS idx_arp_ip ON arp_table(ip_address);
CREATE INDEX IF NOT EXISTS idx_mac_net_dev ON mac_table(network_name, device_ip);
CREATE INDEX IF NOT EXISTS idx_mac_addr ON mac_table(mac_address);
CREATE INDEX IF NOT EXISTS idx_route_net_dev ON route_table(network_name, device_ip);
CREATE INDEX IF NOT EXISTS idx_iface_net_dev ON interface_table(network_name, device_ip);
CREATE INDEX IF NOT EXISTS idx_stp_net_dev ON stp_table(network_name, device_ip);
CREATE INDEX IF NOT EXISTS idx_manual_links_net ON manual_links(network_name);

-- ================= 平台扩展：可观测性 / 工单 / 资产生命周期 / API 令牌 =================
CREATE TABLE IF NOT EXISTS syslog_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    received_at TEXT DEFAULT (datetime('now', 'localtime')),
    event_time TEXT DEFAULT '',
    facility INTEGER DEFAULT 0,
    severity INTEGER DEFAULT 6,
    host TEXT DEFAULT '',
    app TEXT DEFAULT '',
    message TEXT DEFAULT '',
    raw TEXT DEFAULT '',
    source_ip TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_syslog_time ON syslog_events(received_at);
CREATE INDEX IF NOT EXISTS idx_syslog_host ON syslog_events(host);

CREATE TABLE IF NOT EXISTS probe_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target TEXT NOT NULL,
    name TEXT DEFAULT '',
    method TEXT DEFAULT 'ping',
    port INTEGER DEFAULT 0,
    ok INTEGER DEFAULT 0,
    latency_ms REAL DEFAULT 0,
    detail TEXT DEFAULT '',
    checked_at TEXT DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_probe_target ON probe_results(target, id);

CREATE TABLE IF NOT EXISTS port_metric_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT DEFAULT '',
    device_ip TEXT DEFAULT '',
    interface TEXT DEFAULT '',
    in_util REAL DEFAULT 0,
    out_util REAL DEFAULT 0,
    in_errors INTEGER DEFAULT 0,
    out_errors INTEGER DEFAULT 0,
    phy_status TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_port_metrics ON port_metric_samples(network_name, device_ip, interface, id);

CREATE TABLE IF NOT EXISTS snmp_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target TEXT NOT NULL,
    metric TEXT NOT NULL,
    value REAL DEFAULT 0,
    text_value TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_snmp_samples ON snmp_samples(target, metric, id);

CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    content TEXT DEFAULT '',
    ticket_type TEXT DEFAULT 'manual',
    priority TEXT DEFAULT 'normal',
    status TEXT DEFAULT 'open',
    network_name TEXT DEFAULT '',
    source_type TEXT DEFAULT '',
    source_id TEXT DEFAULT '',
    assignee TEXT DEFAULT '',
    created_by TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT DEFAULT (datetime('now', 'localtime')),
    resolved_by TEXT DEFAULT '',
    resolved_at TEXT DEFAULT '',
    resolution TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status);

CREATE TABLE IF NOT EXISTS asset_lifecycle (
    network_name TEXT NOT NULL,
    device_ip TEXT NOT NULL,
    location TEXT DEFAULT '',
    owner TEXT DEFAULT '',
    purchase_date TEXT DEFAULT '',
    warranty_until TEXT DEFAULT '',
    eol_date TEXT DEFAULT '',
    note TEXT DEFAULT '',
    updated_by TEXT DEFAULT '',
    updated_at TEXT DEFAULT (datetime('now', 'localtime')),
    PRIMARY KEY (network_name, device_ip)
);

CREATE TABLE IF NOT EXISTS api_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    token_hash TEXT UNIQUE NOT NULL,
    role TEXT DEFAULT 'maintainer',
    enabled INTEGER DEFAULT 1,
    created_by TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    last_used TEXT DEFAULT '',
    expires_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS discovery_scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network_name TEXT DEFAULT '',
    cidr TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime')),
    found INTEGER DEFAULT 0,
    unknown_count INTEGER DEFAULT 0,
    result_json TEXT DEFAULT ''
);
"""


def connect() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(config.DB_PATH), timeout=20, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def session() -> Iterator[sqlite3.Connection]:
    """提供自动提交/回滚的连接上下文。"""
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


DEFAULT_NETWORK = "default"
DEFAULT_NETWORK_DESC = "默认网络（未指定归属的网络设备）"


def new_device_uid() -> str:
    """生成设备唯一标识（内部不可变主键，IP / sysname 变化不影响设备身份）。"""
    import uuid

    return "NP-" + uuid.uuid4().hex[:12].upper()


def ensure_default_network(conn: sqlite3.Connection) -> int:
    """确保存在默认网络 default，并把没有任何网络归属的设备挂到该网络下。"""
    row = conn.execute("SELECT id FROM networks WHERE name = ?", (DEFAULT_NETWORK,)).fetchone()
    if row:
        nid = row["id"]
    else:
        cur = conn.execute(
            "INSERT INTO networks(name, description) VALUES (?, ?)",
            (DEFAULT_NETWORK, DEFAULT_NETWORK_DESC),
        )
        nid = cur.lastrowid
    conn.execute(
        """INSERT OR IGNORE INTO network_devices(network_id, device_id)
           SELECT ?, d.id FROM devices d
           WHERE NOT EXISTS (SELECT 1 FROM network_devices nd WHERE nd.device_id = d.id)""",
        (nid,),
    )
    return nid


def attach_default_network(conn: sqlite3.Connection, device_id: int) -> None:
    """设备没有指定网络归属时，挂到 default 默认网络。"""
    nid = ensure_default_network(conn)
    conn.execute(
        "INSERT OR IGNORE INTO network_devices(network_id, device_id) VALUES (?, ?)",
        (nid, int(device_id)),
    )


def network_usage_stats() -> dict[str, dict[str, int]]:
    """各网络常用度统计：归属设备数（network_devices）与已解析设备数（device_assets）。"""
    stats: dict[str, dict[str, int]] = {}

    def slot(name: str) -> dict[str, int]:
        return stats.setdefault(name, {"device_count": 0, "parsed_devices": 0})

    try:
        for r in query(
            """SELECT n.name AS name, COUNT(d.id) AS c
               FROM networks n LEFT JOIN network_devices nd ON nd.network_id = n.id
               LEFT JOIN devices d ON d.id = nd.device_id AND COALESCE(d.parent_ip, '') = ''
               GROUP BY n.id, n.name"""
        ):
            if r.get("name"):
                slot(r["name"])["device_count"] = int(r.get("c") or 0)
        for r in query(
            """SELECT network_name AS name, COUNT(DISTINCT device_ip) AS c
               FROM device_assets
               WHERE COALESCE(network_name, '') <> ''
                 AND device_ip NOT IN (SELECT ip FROM devices WHERE COALESCE(parent_ip, '') <> '')
               GROUP BY network_name"""
        ):
            if r.get("name"):
                slot(r["name"])["parsed_devices"] = int(r.get("c") or 0)
    except Exception:  # noqa: BLE001
        return {}
    return stats


def sort_network_names(names, stats: dict[str, dict[str, int]] | None = None) -> list[str]:
    """网络列表统一排序：常用网络（归属设备多、已解析多）在前，default 默认网络始终最后。"""
    if stats is None:
        stats = network_usage_stats()

    def key(name: str):
        s = stats.get(name) or {}
        return (
            1 if name == DEFAULT_NETWORK else 0,
            -int(s.get("device_count", 0)),
            -int(s.get("parsed_devices", 0)),
            name,
        )

    return sorted({str(n) for n in (names or []) if n}, key=key)


def init_db() -> None:
    config.ensure_dirs()
    with session() as conn:
        conn.executescript(SCHEMA)
        # 兼容旧结构（如果存在）
        for table, col, ddl in (
            ("devices", "device_type", "ALTER TABLE devices ADD COLUMN device_type TEXT DEFAULT 'access'"),
            ("devices", "is_locked", "ALTER TABLE devices ADD COLUMN is_locked INTEGER DEFAULT 0"),
            ("devices", "device_uid", "ALTER TABLE devices ADD COLUMN device_uid TEXT DEFAULT ''"),
            ("devices", "alias", "ALTER TABLE devices ADD COLUMN alias TEXT DEFAULT ''"),
            ("devices", "parent_ip", "ALTER TABLE devices ADD COLUMN parent_ip TEXT DEFAULT ''"),
            ("devices", "arp_bind_enforce", "ALTER TABLE devices ADD COLUMN arp_bind_enforce INTEGER DEFAULT 0"),
            ("networks", "root_ip", "ALTER TABLE networks ADD COLUMN root_ip TEXT DEFAULT ''"),
            ("backup_tasks", "command_profile", "ALTER TABLE backup_tasks ADD COLUMN command_profile TEXT DEFAULT 'full_config'"),
            ("backup_tasks", "device_ips", "ALTER TABLE backup_tasks ADD COLUMN device_ips TEXT DEFAULT ''"),
            ("users", "name", "ALTER TABLE users ADD COLUMN name TEXT DEFAULT ''"),
            ("users", "phone", "ALTER TABLE users ADD COLUMN phone TEXT DEFAULT ''"),
            ("users", "org", "ALTER TABLE users ADD COLUMN org TEXT DEFAULT ''"),
            ("users", "wecom_account", "ALTER TABLE users ADD COLUMN wecom_account TEXT DEFAULT ''"),
            ("users", "must_change_password", "ALTER TABLE users ADD COLUMN must_change_password INTEGER DEFAULT 0"),
            ("users", "totp_secret", "ALTER TABLE users ADD COLUMN totp_secret TEXT DEFAULT ''"),
            ("users", "totp_enabled", "ALTER TABLE users ADD COLUMN totp_enabled INTEGER DEFAULT 0"),
            ("ip_addresses", "conflict_ack", "ALTER TABLE ip_addresses ADD COLUMN conflict_ack TEXT DEFAULT ''"),
            ("ip_addresses", "expires_at", "ALTER TABLE ip_addresses ADD COLUMN expires_at TEXT DEFAULT ''"),
            ("alerts", "silenced", "ALTER TABLE alerts ADD COLUMN silenced INTEGER DEFAULT 0"),
            ("alerts", "flap", "ALTER TABLE alerts ADD COLUMN flap INTEGER DEFAULT 0"),
            ("alerts", "flap_count", "ALTER TABLE alerts ADD COLUMN flap_count INTEGER DEFAULT 0"),
            ("user_sessions", "ip", "ALTER TABLE user_sessions ADD COLUMN ip TEXT DEFAULT ''"),
            ("user_sessions", "user_agent", "ALTER TABLE user_sessions ADD COLUMN user_agent TEXT DEFAULT ''"),
            ("manual_links", "link_type", "ALTER TABLE manual_links ADD COLUMN link_type TEXT DEFAULT 'transit'"),
            ("interface_table", "in_util", "ALTER TABLE interface_table ADD COLUMN in_util REAL DEFAULT 0"),
            ("interface_table", "out_util", "ALTER TABLE interface_table ADD COLUMN out_util REAL DEFAULT 0"),
            ("interface_table", "in_errors", "ALTER TABLE interface_table ADD COLUMN in_errors INTEGER DEFAULT 0"),
            ("interface_table", "out_errors", "ALTER TABLE interface_table ADD COLUMN out_errors INTEGER DEFAULT 0"),
        ):
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                try:
                    conn.execute(ddl)
                except sqlite3.OperationalError:
                    pass
        # 兼容旧结构（如果存在）
        # 为存量设备补齐不可变唯一标识，并建立唯一索引
        for r in conn.execute("SELECT id FROM devices WHERE COALESCE(device_uid, '') = ''").fetchall():
            conn.execute("UPDATE devices SET device_uid = ? WHERE id = ?", (new_device_uid(), r["id"]))
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_devices_uid ON devices(device_uid) WHERE device_uid <> ''"
        )
        # 旧角色 user 统一迁移为 maintainer（维护人员）
        conn.execute("UPDATE users SET role = 'maintainer' WHERE role = 'user'")
        # 历史导入的台账记录改为“参考登记”状态（是否占用以设备快照观测为准）
        conn.execute("UPDATE ip_addresses SET status = 'registered' WHERE source = 'import' AND status = 'allocated'")
        conn.execute(
            """DELETE FROM ip_addresses WHERE status = 'registered'
               AND COALESCE(observed_mac, '') = '' AND COALESCE(observed_hostname, '') = ''
               AND COALESCE(owner, '') = '' AND COALESCE(org, '') = '' AND COALESCE(phone, '') = ''
               AND COALESCE(mac_address, '') = '' AND COALESCE(hostname, '') = '' AND COALESCE(note, '') = ''"""
        )
        # 历史数据修复：旧解析器把 10GE/100GE 等接口名误写入 ARP 的 vpn_instance，回填到 interface
        conn.execute(
            "UPDATE arp_table SET interface = vpn_instance, vpn_instance = '' "
            "WHERE (interface IS NULL OR interface = '') AND ("
            "vpn_instance GLOB '[0-9]GE*' OR vpn_instance GLOB '[0-9][0-9]GE*' "
            "OR vpn_instance GLOB '[0-9][0-9][0-9]GE*')"
        )
        # 初始化默认设置
        for k, v in config.SETTINGS_DEFAULTS.items():
            conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))
        conn.execute("INSERT OR IGNORE INTO wecom_config(id) VALUES (1)")
        conn.execute("INSERT OR IGNORE INTO remote_server(id) VALUES (1)")
        # 默认网络：没有指定归属的设备统一挂在 default 网络下，避免出现“所属网络为空”
        ensure_default_network(conn)
        # 首次初始化：创建默认管理员 admin / netpivot
        user_count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        if user_count == 0:
            from .security import hash_password

            conn.execute(
                "INSERT INTO users(username, password_hash, role, enabled) VALUES (?, ?, 'admin', 1)",
                ("admin", hash_password("netpivot")),
            )


def rows_to_dicts(rows: Iterable[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def query(sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
    conn = connect()
    try:
        return [dict(r) for r in conn.execute(sql, tuple(params)).fetchall()]
    finally:
        conn.close()


def query_one(sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
    conn = connect()
    try:
        r = conn.execute(sql, tuple(params)).fetchone()
        return dict(r) if r else None
    finally:
        conn.close()


def execute(sql: str, params: Iterable[Any] = ()) -> int:
    """执行写操作，返回 lastrowid。"""
    with session() as conn:
        cur = conn.execute(sql, tuple(params))
        return cur.lastrowid


def executemany(sql: str, seq: Iterable[Iterable[Any]]) -> None:
    with session() as conn:
        conn.executemany(sql, [tuple(p) for p in seq])


# ===== settings 辅助 =====
def get_setting(key: str, default: str = "") -> str:
    row = query_one("SELECT value FROM settings WHERE key = ?", (key,))
    if row and row["value"] is not None:
        return row["value"]
    return config.SETTINGS_DEFAULTS.get(key, default)


def set_setting(key: str, value: str) -> None:
    with session() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def get_json_setting(key: str, default: Any = None) -> Any:
    raw = get_setting(key, "")
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return default


def set_json_setting(key: str, value: Any) -> None:
    set_setting(key, json.dumps(value, ensure_ascii=False))
