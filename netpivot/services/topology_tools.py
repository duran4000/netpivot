"""拓扑深化工具：VLAN 平面图层、任意两次拓扑快照对比。"""
from __future__ import annotations

import json
import re
from typing import Any

from .. import db
from ..core import topology as topo
from ..core.normalizer import normalize_interface


def _vlan_contains(vlan_str: str, target: int) -> bool:
    if not vlan_str:
        return False
    s = re.sub(r"\([^)]*\)", " ", str(vlan_str))
    s = s.replace(",", " ").replace("到", "to")
    s = re.sub(r"(\d+)\s*(?:to|-)\s*(\d+)", r"\1-\2", s)
    for token in s.split():
        if "-" in token:
            try:
                a, b = token.split("-", 1)
                if int(a) <= target <= int(b):
                    return True
            except ValueError:
                continue
        else:
            try:
                if int(token) == target:
                    return True
            except ValueError:
                continue
    return False


def vlan_layer(network: str, vlan_id: int) -> dict[str, Any]:
    """按 VLAN 构建二层平面：承载该 VLAN 的设备端口、链路与接入终端数量。"""
    vlan_id = int(vlan_id)
    if vlan_id <= 0 or vlan_id > 4094:
        raise ValueError("VLAN ID 需在 1-4094 之间")
    iface_rows = db.query(
        """SELECT device_ip, name, mode, vlan, phy_status, description
           FROM interface_table WHERE network_name = ?""", (network,))
    assets = {r["device_ip"]: r for r in db.query(
        "SELECT device_ip, hostname, vendor, model FROM device_assets WHERE network_name = ?", (network,))}
    port_by_dev: dict[str, list[dict[str, Any]]] = {}
    port_lookup: set[tuple[str, str]] = set()
    for r in iface_rows:
        if not _vlan_contains(r.get("vlan") or "", vlan_id):
            continue
        port = {
            "device_ip": r["device_ip"], "name": r.get("name") or "",
            "mode": r.get("mode") or "", "vlan": r.get("vlan") or "",
            "status": r.get("phy_status") or "", "description": r.get("description") or "",
        }
        port_by_dev.setdefault(r["device_ip"], []).append(port)
        port_lookup.add((r["device_ip"], normalize_interface(r.get("name") or "")))

    # 终端统计：该 VLAN 端口上学习到的 MAC 数量
    mac_counts: dict[tuple[str, str], int] = {}
    for r in db.query(
            "SELECT device_ip, interface, mac_address FROM mac_table WHERE network_name = ?", (network,)):
        key = (r["device_ip"], normalize_interface(r.get("interface") or ""))
        mac_counts[key] = mac_counts.get(key, 0) + 1
    total_terminals = 0
    for dev, ports in port_by_dev.items():
        for p in ports:
            n = mac_counts.get((dev, normalize_interface(p["name"])), 0)
            p["mac_count"] = n
            total_terminals += n

    graph = topo.build_graph(network)
    node_ip = {n["id"]: n.get("ip") or "" for n in graph.get("nodes", [])}
    edges: list[dict[str, Any]] = []
    for e in graph.get("edges", []):
        sip, dip = node_ip.get(e["source"], ""), node_ip.get(e["target"], "")
        sp, tp = normalize_interface(e.get("sourcePort") or ""), normalize_interface(e.get("targetPort") or "")
        # 至少一端端口明确承载该 VLAN 即纳入该 VLAN 平面
        if (sip, sp) in port_lookup or (dip, tp) in port_lookup:
            edges.append({
                "source": e["source"], "target": e["target"],
                "sourceIp": sip, "targetIp": dip,
                "sourcePort": e.get("sourcePort") or "", "targetPort": e.get("targetPort") or "",
                "mutual": bool(e.get("mutual")),
            })
    devices = []
    for ip, ports in sorted(port_by_dev.items()):
        a = assets.get(ip) or {}
        devices.append({
            "ip": ip, "hostname": a.get("hostname") or ip,
            "vendor": a.get("vendor") or "", "model": a.get("model") or "",
            "ports": sorted(ports, key=lambda x: x["name"]),
        })
    return {
        "network": network, "vlan": vlan_id,
        "devices": devices, "device_count": len(devices),
        "port_count": sum(len(v) for v in port_by_dev.values()),
        "edges": edges, "edge_count": len(edges),
        "terminal_count": total_terminals,
    }


def topology_runs(network: str, limit: int = 30) -> list[dict[str, Any]]:
    rows = db.query(
        """SELECT id, started_at, finished_at, batch, devices, success, failed
           FROM parse_runs WHERE network_name = ? AND topology_json != ''
           ORDER BY id DESC LIMIT ?""", (network, max(1, min(int(limit or 30), 100))))
    return rows


def compare_runs(network: str, from_run: int, to_run: int) -> dict[str, Any]:
    """对比任意两次解析运行保存的拓扑快照差异。"""
    from .changes import _graph_diff

    a = db.query_one(
        "SELECT * FROM parse_runs WHERE network_name = ? AND id = ? AND topology_json != ''",
        (network, int(from_run)))
    if not a:
        raise ValueError("起始拓扑快照不存在")
    b = db.query_one(
        "SELECT * FROM parse_runs WHERE network_name = ? AND id = ? AND topology_json != ''",
        (network, int(to_run)))
    if not b:
        raise ValueError("目标拓扑快照不存在")
    ga = json.loads(a["topology_json"])
    gb = json.loads(b["topology_json"])
    diff = _graph_diff(ga, gb)
    return {
        "network": network,
        "from_run": {"id": a["id"], "started_at": a.get("started_at") or ""},
        "to_run": {"id": b["id"], "started_at": b.get("started_at") or ""},
        "diff": diff,
        "stats": {
            "from_nodes": len(ga.get("nodes", [])), "to_nodes": len(gb.get("nodes", [])),
            "from_edges": len(ga.get("edges", [])), "to_edges": len(gb.get("edges", [])),
            "nodes_added": len(diff["nodes_added"]), "nodes_removed": len(diff["nodes_removed"]),
            "edges_added": len(diff["edges_added"]), "edges_removed": len(diff["edges_removed"]),
        },
    }
