"""故障影响模拟（What-if）：评估节点/链路失效后的断网范围与关键节点排行。"""
from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from .. import db
from ..core import topology as topo

CORE_ROLES = {"core", "router", "firewall"}


def _brief(n: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": n.get("id"), "label": n.get("label"), "ip": n.get("ip", ""),
        "role": n.get("role", ""), "managed": bool(n.get("managed")),
    }


def _components(node_ids: list[str], edges: list[dict[str, Any]], skip_node: str | None = None,
                skip_edge: str | None = None) -> list[set[str]]:
    adj: dict[str, set[str]] = defaultdict(set)
    node_set = set(node_ids)
    for e in edges:
        if skip_edge and e.get("id") == skip_edge:
            continue
        s, t = e.get("source"), e.get("target")
        if skip_node and (s == skip_node or t == skip_node):
            continue
        if s in node_set and t in node_set:
            adj[s].add(t)
            adj[t].add(s)
    seen: set[str] = set()
    comps: list[set[str]] = []
    for nid in node_ids:
        if nid in seen or nid == skip_node:
            continue
        comp: set[str] = set()
        queue = deque([nid])
        seen.add(nid)
        while queue:
            cur = queue.popleft()
            comp.add(cur)
            for nxt in adj.get(cur, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        comps.append(comp)
    return comps


def _find_node(nodes: list[dict[str, Any]], key: str) -> dict[str, Any] | None:
    key = (key or "").strip()
    if not key:
        return None
    for n in nodes:
        if str(n.get("id")) == key:
            return n
    low = key.lower()
    for n in nodes:
        if (n.get("ip") or "").lower() == low or (n.get("label") or "").strip().lower() == low:
            return n
    return None


def _reference_core(nodes: list[dict[str, Any]], skip_node: str | None = None) -> tuple[set[str], bool]:
    """返回 (核心参考节点集合, 是否属于拓扑本身就无核心角色的情况)。"""
    all_core = {n["id"] for n in nodes if n.get("managed") and (n.get("role") or "") in CORE_ROLES}
    if not all_core:
        return set(), True
    remain = {i for i in all_core if i != skip_node}
    return remain, False


def simulate_node(network: str, node_key: str) -> dict[str, Any]:
    graph = topo.build_graph(network)
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    node = _find_node(nodes, node_key)
    if not node:
        raise ValueError("未找到指定拓扑节点")
    failed_id = node["id"]
    node_ids = [n["id"] for n in nodes]
    by_id = {n["id"]: n for n in nodes}
    remaining_ids = [i for i in node_ids if i != failed_id]
    comps = _components(node_ids, edges, skip_node=failed_id)
    core_ref, no_core_def = _reference_core(nodes, skip_node=failed_id)

    if not core_ref:
        if no_core_def:
            # 拓扑中没有任何核心角色：以最大连通分量作为“仍可达”的基准
            largest = max(comps, key=len) if comps else set()
            core_ref = set(largest)
        # 否则说明唯一核心节点被移除：其余节点全部受影响
    if core_ref:
        main_comps = [c for c in comps if c & core_ref]
        main_nodes = set().union(*main_comps) if main_comps else set()
    else:
        main_nodes = set()
    affected_ids = [i for i in remaining_ids if i not in main_nodes]
    affected_set = set(affected_ids)
    affected_nodes = sorted(
        [_brief(by_id[i]) for i in affected_ids if i in by_id],
        key=lambda x: (not x["managed"], x["label"] or ""),
    )
    affected_edges = []
    for e in edges:
        s, t = e.get("source"), e.get("target")
        if s == failed_id or t == failed_id or s in affected_set or t in affected_set:
            affected_edges.append({
                "id": e.get("id"), "source": s, "target": t,
                "source_label": (by_id.get(s) or {}).get("label") or s,
                "target_label": (by_id.get(t) or {}).get("label") or t,
                "sourcePort": e.get("sourcePort", ""), "targetPort": e.get("targetPort", ""),
            })
    access_nodes = [n for n in affected_nodes if (n.get("role") or "") == "access" or n.get("managed")]
    affected_ips = [n["ip"] for n in affected_nodes if n.get("ip")]
    terminal_est = 0
    if affected_ips:
        placeholders = ",".join("?" * len(affected_ips))
        try:
            terminal_est = db.query_one(
                f"SELECT COUNT(DISTINCT mac_address) AS c FROM mac_table WHERE network_name = ? AND device_ip IN ({placeholders})",
                [network] + affected_ips,
            )["c"] or 0
        except Exception:  # noqa: BLE001
            terminal_est = 0
    total_managed = sum(1 for n in nodes if n.get("managed"))
    return {
        "network": network, "type": "node", "target": _brief(node),
        "is_core": (node.get("role") or "") in CORE_ROLES,
        "affected_nodes": affected_nodes,
        "affected_edges": affected_edges,
        "summary": {
            "affected_total": len(affected_nodes),
            "affected_managed": sum(1 for n in affected_nodes if n.get("managed")),
            "affected_access": sum(1 for n in access_nodes if (n.get("role") or "") == "access"),
            "affected_edges": len(affected_edges),
            "estimated_terminals": terminal_est,
            "total_nodes": len(nodes),
            "total_managed": total_managed,
            "message": ("该节点失效将导致其余设备与核心失联" if not core_ref and not no_core_def
                        else "该节点失效影响范围较小" if not affected_nodes
                        else f"该节点失效将影响 {len(affected_nodes)} 个拓扑节点"),
        },
    }


def simulate_edge(network: str, edge_key: str) -> dict[str, Any]:
    graph = topo.build_graph(network)
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    edge = next((e for e in edges if str(e.get("id")) == str(edge_key)), None)
    if not edge:
        raise ValueError("未找到指定链路")
    by_id = {n["id"]: n for n in nodes}
    node_ids = [n["id"] for n in nodes]
    parallel = [e for e in edges if e.get("id") != edge["id"]
                and {e.get("source"), e.get("target")} == {edge.get("source"), edge.get("target")}]
    comps = _components(node_ids, edges, skip_edge=edge["id"])
    core_ref, no_core_def = _reference_core(nodes)
    if not core_ref and no_core_def:
        largest = max(comps, key=len) if comps else set()
        core_ref = set(largest)
    if core_ref:
        main_nodes = set().union(*[c for c in comps if c & core_ref]) if any(c & core_ref for c in comps) else set()
    else:
        main_nodes = set()
    affected_ids = [i for i in node_ids if i not in main_nodes]
    affected_set = set(affected_ids)
    affected_edges = [
        {"id": e.get("id"), "source": e.get("source"), "target": e.get("target"),
         "source_label": (by_id.get(e.get("source")) or {}).get("label") or e.get("source"),
         "target_label": (by_id.get(e.get("target")) or {}).get("label") or e.get("target")}
        for e in edges if e["id"] != edge["id"] and (e.get("source") in affected_set or e.get("target") in affected_set)
    ]
    return {
        "network": network, "type": "edge",
        "target": {
            "id": edge["id"],
            "source": edge.get("source"), "target": edge.get("target"),
            "source_label": (by_id.get(edge.get("source")) or {}).get("label") or edge.get("source"),
            "target_label": (by_id.get(edge.get("target")) or {}).get("label") or edge.get("target"),
            "sourcePort": edge.get("sourcePort", ""), "targetPort": edge.get("targetPort", ""),
        },
        "redundant": bool(parallel),
        "parallel_count": len(parallel) + 1,
        "affected_nodes": [_brief(by_id[i]) for i in affected_ids if i in by_id],
        "affected_edges": affected_edges,
        "summary": {
            "affected_total": len(affected_ids),
            "affected_managed": sum(1 for i in affected_ids if (by_id.get(i) or {}).get("managed")),
            "affected_edges": len(affected_edges) + 1,
            "estimated_terminals": 0,
            "message": (f"该链路存在 {len(parallel) + 1} 条并行链路，断开一条不会造成断网"
                        if parallel else
                        "断开后不影响核心连通性" if not affected_ids else
                        f"断开该链路将影响 {len(affected_ids)} 个节点"),
        },
    }


def node_ranking(network: str, limit: int = 10) -> list[dict[str, Any]]:
    """关键节点排行：按任意纳管节点失效后的受影响设备数量排序。"""
    graph = topo.build_graph(network)
    nodes = graph.get("nodes", [])
    managed = [n for n in nodes if n.get("managed")]
    ranking: list[dict[str, Any]] = []
    for n in managed:
        try:
            res = simulate_node(network, n["id"])
            s = res["summary"]
            ranking.append({
                "id": n["id"], "label": n.get("label"), "ip": n.get("ip", ""),
                "role": n.get("role", ""), "is_core": res["is_core"],
                "affected_total": s["affected_total"], "affected_managed": s["affected_managed"],
                "affected_edges": s["affected_edges"], "estimated_terminals": s["estimated_terminals"],
                "message": s["message"],
            })
        except Exception:  # noqa: BLE001
            continue
    ranking.sort(key=lambda x: (-x["affected_managed"], -x["affected_total"], x["label"] or ""))
    return ranking[: max(1, min(int(limit or 10), 50))]
