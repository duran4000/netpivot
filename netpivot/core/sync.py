"""快照扫描、解析入库与同步编排。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

from .. import config, db
from . import vendor as V
from .parser import parse_snapshot_text, split_sections

_IP_RE = re.compile(r"((?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?))")


def get_snapshot_root() -> Path:
    raw = db.get_setting("snapshot_root", config.DEFAULT_SNAPSHOT_ROOT)
    return Path(raw)


def extract_ip_from_filename(filename: str) -> str | None:
    m = _IP_RE.search(filename)
    return m.group(1) if m else None


def _batch_sort_key(batch: str) -> str:
    m = re.match(r"^(\d{8})[_\-]?(\d{6})", batch)
    if m:
        return m.group(1) + m.group(2)
    return batch


def _order_network_dirs(dirs: list[Path]) -> list[Path]:
    """按网络常用度排序快照目录（与系统网络列表保持一致：常用在前，default 最后）。"""
    names = [p.name for p in dirs]
    try:
        ordered = db.sort_network_names(names)
    except Exception:  # noqa: BLE001
        ordered = sorted(names)
    by_name = {p.name: p for p in dirs}
    out = [by_name[n] for n in ordered if n in by_name]
    seen = {p.name for p in out}
    out.extend(p for p in dirs if p.name not in seen)
    return out


def list_networks_on_disk(root: Path | None = None) -> list[str]:
    root = root or get_snapshot_root()
    if not root.exists():
        return []
    return [p.name for p in _order_network_dirs([p for p in root.iterdir() if p.is_dir()])]


def scan_snapshot_tree(root: Path | None = None) -> list[dict[str, Any]]:
    """扫描快照目录，返回层次结构：网络 -> 批次 -> 设备文件（网络按常用度排序）。"""
    root = root or get_snapshot_root()
    result: list[dict[str, Any]] = []
    if not root.exists():
        return result
    for net_dir in _order_network_dirs([p for p in root.iterdir() if p.is_dir()]):
        batches: list[dict[str, Any]] = []
        # 批次目录（含时间戳命名）
        subdirs = sorted([p for p in net_dir.iterdir() if p.is_dir()], key=lambda p: _batch_sort_key(p.name), reverse=True)
        for bdir in subdirs:
            files = sorted(bdir.glob("*.txt"))
            devices = []
            for f in files:
                if f.name.endswith("_session.log"):
                    continue
                ip = extract_ip_from_filename(f.stem) or f.stem
                devices.append({"ip": ip, "file": f.name, "path": str(f), "size": f.stat().st_size})
            if devices:
                batches.append({"name": bdir.name, "path": str(bdir), "devices": devices})
        # 也兼容直接放在网络目录下的 *.txt
        flat_files = sorted(net_dir.glob("*.txt"))
        if flat_files:
            devices = []
            for f in flat_files:
                ip = extract_ip_from_filename(f.stem) or f.stem
                devices.append({"ip": ip, "file": f.name, "path": str(f), "size": f.stat().st_size})
            batches.append({"name": "(根目录)", "path": str(net_dir), "devices": devices})
        if batches:
            result.append({"network": net_dir.name, "path": str(net_dir), "batches": batches})
    return result


def find_latest_snapshots(network: str | None = None, ips: list[str] | None = None) -> list[dict[str, Any]]:
    """每个网络 + IP 取最新时间戳的一份快照。"""
    tree = scan_snapshot_tree()
    found: list[dict[str, Any]] = []
    for net in tree:
        if network and net["network"] != network:
            continue
        latest: dict[str, dict] = {}
        for batch in net["batches"]:
            ts = _batch_sort_key(batch["name"])
            for dev in batch["devices"]:
                if ips and dev["ip"] not in ips:
                    continue
                prev = latest.get(dev["ip"])
                if prev is None or ts > prev["timestamp"]:
                    latest[dev["ip"]] = {
                        "network": net["network"], "ip": dev["ip"], "path": dev["path"],
                        "file": dev["file"], "batch": batch["name"], "timestamp": ts,
                    }
        found.extend(sorted(latest.values(), key=lambda x: x["ip"]))
    return found


def section_refresh_flags(present_sections: set[str] | None) -> dict[str, bool]:
    """按快照实际包含的命令段决定要刷新哪些解析表；present_sections 为 None 时按全量处理。"""
    keys = ("asset", "lldp", "arp", "mac", "route", "interfaces", "stp", "config")
    if present_sections is None:
        return {k: True for k in keys}
    secs = set(present_sections)
    return {
        "asset": bool(secs & {"get_version", "get_config"}),
        "lldp": bool(secs & {"get_lldp_brief", "get_lldp_detail"}),
        "arp": "get_arp" in secs,
        "mac": "get_mac" in secs,
        "route": "get_route" in secs,
        "interfaces": bool(secs & {"get_interface_brief", "get_interface_desc", "get_interface_detail"}),
        "stp": "get_stp" in secs,
        "config": "get_config" in secs,
    }


def save_parsed_result(result: dict[str, Any], source_file: str = "", run_id: int = 0,
                       present_sections: set[str] | None = None) -> dict[str, Any]:
    """把解析结果写入数据库（按 network + device_ip），并记录与旧状态的差异事件。

    present_sections 为空时按全量覆盖写入；指定后只刷新快照实际包含的命令对应的表，
    避免只采集 L2 转发表等局部快照时把该设备的其他解析数据清空。
    """
    from ..services import changes

    net = result["network_name"]
    ip = result["device_ip"]
    asset = result["asset"]
    flags = section_refresh_flags(present_sections)
    alert_actions: list[dict[str, Any]] = []
    with db.session() as conn:
        old_state = changes.snapshot_old_state(conn, net, ip)
        for table, enabled in (
            ("device_assets", flags["asset"]), ("lldp_neighbors", flags["lldp"]),
            ("arp_table", flags["arp"]), ("mac_table", flags["mac"]),
            ("route_table", flags["route"]), ("interface_table", flags["interfaces"]),
            ("stp_table", flags["stp"]),
        ):
            if enabled:
                conn.execute(f"DELETE FROM {table} WHERE network_name = ? AND device_ip = ?", (net, ip))
        if flags["asset"]:
            conn.execute(
                """INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model, serial_number,
                   software_version, uptime, source_file, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?, datetime('now','localtime'))""",
                (net, ip, asset.get("hostname", "Unknown"), asset.get("vendor", ""), asset.get("model", ""),
                 asset.get("serial_number", ""), asset.get("software_version", ""), asset.get("uptime", ""), source_file),
            )
            # 采集解析后，用设备自身 sysname（hostname）自动回填设备管理列表中的名称
            hostname = (asset.get("hostname") or "").strip()
            if hostname and hostname.lower() not in ("unknown", "-", "none", "null"):
                conn.execute(
                    """UPDATE devices SET name = ? WHERE ip = ? AND id IN (
                           SELECT nd.device_id FROM network_devices nd
                           JOIN networks n ON n.id = nd.network_id
                           WHERE n.name = ?)""",
                    (hostname, ip, net),
                )
        if flags["lldp"]:
            conn.executemany(
                """INSERT INTO lldp_neighbors(network_name, device_ip, local_interface, remote_device_name,
                   remote_interface, remote_ip, remote_chassis, remote_vendor_hint, remote_model_hint)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                [(net, ip, r.get("local_interface", ""), r.get("remote_device_name", ""), r.get("remote_interface", ""),
                  r.get("remote_ip", ""), r.get("remote_chassis", ""), r.get("remote_vendor_hint", ""),
                  r.get("remote_model_hint", "")) for r in result.get("lldp", [])],
            )
        if flags["arp"]:
            conn.executemany(
                """INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface, type, vpn_instance)
                   VALUES (?,?,?,?,?,?,?,?)""",
                [(net, ip, r.get("ip_address", ""), r.get("mac_address", ""), r.get("vlan", ""), r.get("interface", ""),
                  r.get("type", ""), r.get("vpn_instance", "")) for r in result.get("arp", [])],
            )
        if flags["mac"]:
            conn.executemany(
                """INSERT INTO mac_table(network_name, device_ip, mac_address, vlan, interface, type, status)
                   VALUES (?,?,?,?,?,?,?)""",
                [(net, ip, r.get("mac_address", ""), r.get("vlan", ""), r.get("interface", ""),
                  r.get("type", ""), r.get("status", "")) for r in result.get("mac", [])],
            )
        if flags["route"]:
            conn.executemany(
                """INSERT INTO route_table(network_name, device_ip, dest_network, mask, proto, pre, cost, next_hop, interface)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                [(net, ip, r.get("dest_network", ""), r.get("mask", ""), r.get("proto", ""),
                  int(r.get("pre") or 0), int(r.get("cost") or 0), r.get("next_hop", ""), r.get("interface", ""))
                 for r in result.get("route", [])],
            )
        if flags["interfaces"]:
            conn.executemany(
                """INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status, speed, duplex,
                   description, mode, vlan, in_util, out_util, in_errors, out_errors)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                [(net, ip, r.get("name", ""), r.get("phy_status", ""), r.get("proto_status", ""), r.get("speed", ""),
                  r.get("duplex", ""), r.get("description", ""), r.get("mode", ""), r.get("vlan", ""),
                  float(r.get("in_util") or 0), float(r.get("out_util") or 0),
                  int(r.get("in_errors") or 0), int(r.get("out_errors") or 0))
                 for r in result.get("interfaces", [])],
            )
        if flags["stp"]:
            conn.executemany(
                """INSERT INTO stp_table(network_name, device_ip, interface, role, state, protection, vlan)
                   VALUES (?,?,?,?,?,?,?)""",
                [(net, ip, r.get("interface", ""), r.get("role", ""), r.get("state", ""),
                  r.get("protection", ""), r.get("vlan", "")) for r in result.get("stp", [])],
            )
        try:
            event_count = changes.diff_and_record(conn, run_id, net, ip, old_state, result, alert_actions,
                                                  present_sections=present_sections)
        except Exception:  # noqa: BLE001
            event_count = 0
    # 事务提交后再执行告警联动，避免 SQLite 写锁等待
    if alert_actions:
        try:
            from . import alerts as alerts_svc

            for act in alert_actions:
                if act.get("op") == "create":
                    alerts_svc.create(
                        act.get("network", ""), act.get("rule_key", ""), act.get("title", ""),
                        act.get("detail", ""), severity=act.get("severity", "warning"),
                        object_type=act.get("object_type", ""), object_id=act.get("object_id", ""),
                        fingerprint=act.get("fingerprint", ""),
                    )
                elif act.get("op") == "resolve":
                    alerts_svc.resolve(act.get("network", ""), act.get("rule_key", ""), act.get("object_id", ""))
        except Exception:  # noqa: BLE001
            pass
    # 若该设备被标记为“IP-MAC 绑定生效设备”，解析 ARP 表后检查是否存在动态 ARP 表项
    if flags["arp"]:
        try:
            from ..services import arp_binding

            arp_binding.evaluate_device(net, ip)
        except Exception:  # noqa: BLE001
            pass
    return {
        "ip": ip, "network": net, "hostname": asset.get("hostname", ""), "vendor": result.get("vendor", ""),
        "model": asset.get("model", ""), "lldp": len(result.get("lldp", [])), "arp": len(result.get("arp", [])),
        "mac": len(result.get("mac", [])), "route": len(result.get("route", [])),
        "interfaces": len(result.get("interfaces", [])), "stp": len(result.get("stp", [])),
        "issues": result.get("issues", []), "changes": event_count,
    }


def parse_snapshot_file(path: str | Path, network_name: str, device_ip: str | None = None,
                        vendor: str | None = None, run_id: int = 0) -> dict[str, Any]:
    p = Path(path)
    text = p.read_text(encoding="utf-8", errors="ignore")
    if not device_ip:
        device_ip = extract_ip_from_filename(p.stem) or p.stem
    if not vendor:
        vendor = V.detect_vendor(text)
    result = parse_snapshot_text(text, device_ip, network_name, vendor)
    sections = set(split_sections(text).keys())
    stats = save_parsed_result(result, source_file=str(p), run_id=run_id,
                               present_sections=sections or None)
    stats["issues"] = result.get("issues", [])
    return stats


def sync_snapshots(emit: Callable[[str], None] | None = None, progress: Callable[[int], None] | None = None,
                   network: str | None = None, ips: list[str] | None = None,
                   only_latest: bool = True) -> dict[str, Any]:
    """同步（解析）快照文件入库。emit 接收日志文本，progress 接收 0-100。"""
    log = emit or (lambda _m: None)
    tree = scan_snapshot_tree()
    if not tree:
        log(f"快照目录为空或不存在: {get_snapshot_root()}")
        return {"total": 0, "success": 0, "failed": 0, "results": []}

    if only_latest:
        tasks = find_latest_snapshots(network, ips)
        # 校验网络目录是否在磁盘上存在
        known_nets = {n["network"] for n in tree}
        tasks = [t for t in tasks if t["network"] in known_nets]
    else:
        tasks = []
        for net in tree:
            if network and net["network"] != network:
                continue
            for batch in net["batches"]:
                for dev in batch["devices"]:
                    if ips and dev["ip"] not in ips:
                        continue
                    tasks.append({"network": net["network"], "ip": dev["ip"], "path": dev["path"],
                                  "file": dev["file"], "batch": batch["name"]})

    # 附属 IP 不参与快照解析分析，其数据以主 IP 设备为准
    try:
        attached_ips = {
            r["ip"] for r in db.query("SELECT ip FROM devices WHERE COALESCE(parent_ip, '') <> ''")
        }
    except Exception:  # noqa: BLE001
        attached_ips = set()
    if attached_ips:
        tasks = [t for t in tasks if t["ip"] not in attached_ips]

    from ..services import changes

    total = len(tasks)
    log(f"发现 {total} 个待解析快照文件（范围: {network or '全部网络'}）")
    success = failed = 0
    results = []
    # 按网络分组，每组生成一次解析运行（用于变更记录 / 拓扑时间线 / 指标采样）
    grouped: dict[str, list[dict[str, Any]]] = {}
    for t in tasks:
        grouped.setdefault(t["network"], []).append(t)
    run_map: dict[str, int] = {}
    batch_map: dict[str, str] = {}
    for net, items in grouped.items():
        batch_map[net] = (items[0].get("batch") or "") if items else ""
        rid = changes.start_run(net, batch_map[net])
        run_map[net] = rid
        for t in items:
            t["_run_id"] = rid
    net_stats: dict[str, dict[str, Any]] = {
        net: {"success": 0, "failed": 0, "ips": []} for net in grouped
    }
    full_parse = not ips
    for idx, t in enumerate(tasks, 1):
        if progress:
            progress(int((idx - 1) / max(total, 1) * 100))
        st = net_stats[t["network"]]
        try:
            stats = parse_snapshot_file(t["path"], t["network"], t["ip"], run_id=t.get("_run_id", 0))
            success += 1
            st["success"] += 1
            st["ips"].append(t["ip"])
            results.append(stats)
            log(f"[{idx}/{total}] {t['network']} / {t['ip']} 解析成功: {stats['hostname']} "
                f"[{stats['vendor']}] LLDP={stats['lldp']} ARP={stats['arp']} MAC={stats['mac']} "
                f"路由={stats['route']} 接口={stats['interfaces']}")
            for issue in stats.get("issues", []):
                log(f"    ⚠ {issue}")
        except Exception as exc:
            failed += 1
            st["failed"] += 1
            log(f"[{idx}/{total}] {t['network']} / {t['ip']} 解析失败: {exc}")
    if progress:
        progress(100)
    # 逐网络收尾：缺失设备检测、拓扑快照、指标采样、规则告警
    for net, items in grouped.items():
        st = net_stats[net]
        try:
            summary = changes.finish_run(
                run_map[net], net, devices=len(items), success=st["success"], failed=st["failed"],
                parsed_ips=st["ips"], batch=batch_map.get(net, ""), full_parse=full_parse,
            )
            if summary.get("changes"):
                log(f"[{net}] 本次解析记录 {summary['changes']} 项变更，已生成拓扑时间线快照")
            try:
                from ..services import observability

                metrics = observability.record_port_metrics(net)
                if metrics:
                    log(f"[{net}] 记录端口指标历史 {metrics} 条")
            except Exception:  # noqa: BLE001
                pass
            try:
                from ..services import device_identity

                device_identity.refresh_fingerprints(net)
                dup = device_identity.detect_duplicates(net, refresh=False)
                if dup.get("total"):
                    log(f"[{net}] 检测到 {dup['total']} 组疑似重复设备（IP/sysname 变化但硬件指纹一致），已生成告警")
            except Exception:  # noqa: BLE001
                pass
        except Exception as exc:  # noqa: BLE001
            log(f"[{net}] 变更记录/拓扑快照生成失败: {exc}")
    log(f"同步完成：成功 {success}，失败 {failed}")
    return {"total": total, "success": success, "failed": failed, "results": results}
