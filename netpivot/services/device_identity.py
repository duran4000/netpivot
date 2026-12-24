"""设备身份识别：基于硬件指纹（序列号 / LLDP 机箱 ID / 管理 MAC）识别 IP 与 sysname 变化后的同一台设备。"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from .. import db
from ..core.normalizer import normalize_mac

KIND_LABELS = {"serial": "序列号", "chassis": "LLDP 机箱 ID", "mac": "管理 MAC"}
# 匹配强度：序列号 / 机箱 ID 属于强指纹，MAC 为辅助指纹
KIND_WEIGHT = {"serial": 3, "chassis": 2, "mac": 1}


def _norm_value(kind: str, value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    if kind in ("chassis", "mac"):
        norm = normalize_mac(raw)
        return norm if len(norm) == 12 else ""
    if kind == "serial":
        norm = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
        return norm if len(norm) >= 4 else ""
    return raw.lower()


def _device_asset_map() -> dict[tuple[str, str], dict[str, Any]]:
    rows = db.query("SELECT network_name, device_ip, hostname, serial_number FROM device_assets")
    return {(r["network_name"] or "", r["device_ip"] or ""): r for r in rows}


def observe_device_fingerprints(network: str, ip: str, hostname: str = "", serial: str = "") -> dict[tuple[str, str], str]:
    """从当前数据中观测某台设备的硬件指纹：{ (kind, value): source }。"""
    out: dict[tuple[str, str], str] = {}
    if not network or not ip:
        return out
    ser = _norm_value("serial", serial)
    if ser:
        out[("serial", ser)] = "asset-serial"
    # 邻居 LLDP 中指向本设备的机箱 ID（按 remote_ip 或 remote_device_name 匹配）
    if hostname or ip:
        rows = db.query(
            """SELECT remote_chassis FROM lldp_neighbors
               WHERE network_name = ?
                 AND ((remote_ip <> '' AND remote_ip = ?)
                      OR (? <> '' AND LOWER(remote_device_name) = LOWER(?)))""",
            (network, ip, hostname, hostname),
        )
        for r in rows:
            ch = _norm_value("chassis", r.get("remote_chassis") or "")
            if ch:
                out[("chassis", ch)] = "lldp-chassis"
    # 网络中其他设备 ARP 表里该 IP 对应的 MAC（设备三层接口/桥 MAC）
    for r in db.query(
        "SELECT mac_address FROM arp_table WHERE network_name = ? AND ip_address = ?",
        (network, ip),
    ):
        mac = _norm_value("mac", r.get("mac_address") or "")
        if mac:
            out[("mac", mac)] = "arp-mac"
    return out


def refresh_fingerprints(network: str = "") -> dict[str, Any]:
    """扫描设备、LLDP、ARP、资产序列号，累积写入设备硬件指纹（只增不删，保留历史指纹用于变更后匹配）。"""
    assets = _device_asset_map()
    devices = db.query("SELECT id, ip, name FROM devices")
    links = db.query(
        """SELECT nd.device_id, n.name AS network_name FROM network_devices nd
           JOIN networks n ON n.id = nd.network_id""")
    dev_nets: dict[int, list[str]] = defaultdict(list)
    for l in links:
        if network and l["network_name"] != network:
            continue
        dev_nets[l["device_id"]].append(l["network_name"])
    stats = {"devices": 0, "fingerprints": 0}
    with db.session() as conn:
        for dev in devices:
            nets = dev_nets.get(dev["id"]) or []
            if network and network not in nets:
                continue
            for net in nets:
                asset = assets.get((net, dev["ip"] or "")) or {}
                hostname = (asset.get("hostname") or dev.get("name") or "").strip()
                obs = observe_device_fingerprints(net, dev["ip"] or "", hostname, asset.get("serial_number") or "")
                for (kind, value), source in obs.items():
                    conn.execute(
                        """INSERT INTO device_fingerprints(device_id, kind, value, source, network_name)
                           VALUES (?,?,?,?,?)
                           ON CONFLICT(device_id, kind, value) DO UPDATE SET
                               last_seen = datetime('now','localtime')""",
                        (dev["id"], kind, value, source, net),
                    )
                    stats["fingerprints"] += 1
            stats["devices"] += 1
    return stats


def detect_duplicates(network: str = "", *, refresh: bool = True) -> dict[str, Any]:
    """检测疑似重复设备（不同设备记录共享硬件指纹）；network 为空时检测全部网络。"""
    if refresh:
        refresh_fingerprints(network)
    devices = db.query(
        "SELECT id, name, ip, device_uid, created_at, COALESCE(parent_ip, '') AS parent_ip FROM devices")
    dev_by_id = {d["id"]: d for d in devices}
    links = db.query(
        """SELECT nd.device_id, n.name AS network_name FROM network_devices nd
           JOIN networks n ON n.id = nd.network_id""")
    dev_nets: dict[int, set[str]] = defaultdict(set)
    for l in links:
        dev_nets[l["device_id"]].add(l["network_name"])

    fps = db.query("SELECT device_id, kind, value, source, network_name FROM device_fingerprints")
    value_index: dict[tuple[str, str], set[int]] = defaultdict(set)
    fp_by_dev: dict[int, set[tuple[str, str]]] = defaultdict(set)
    for f in fps:
        did = f["device_id"]
        if did not in dev_by_id:
            continue
        if network and network not in dev_nets.get(did, set()):
            continue
        key = (f["kind"], f["value"])
        value_index[key].add(did)
        fp_by_dev[did].add(key)

    pair_matches: dict[tuple[int, int], set[tuple[str, str]]] = defaultdict(set)
    for key, ids in value_index.items():
        if len(ids) < 2:
            continue
        ordered = sorted(ids)
        for i in range(len(ordered)):
            for j in range(i + 1, len(ordered)):
                a, b = ordered[i], ordered[j]
                if network and not (network in dev_nets.get(a, set()) and network in dev_nets.get(b, set())):
                    continue
                pair_matches[(a, b)].add(key)

    from . import alerts as alerts_svc

    items: list[dict[str, Any]] = []
    active_fps: set[str] = set()
    for (older_id, newer_id), matches in pair_matches.items():
        old, new = dev_by_id[older_id], dev_by_id[newer_id]
        # 已人工确认过归属关系（一方是另一方的附属 IP）时，不再重复提示
        if (old.get("parent_ip") or "") == new.get("ip") or (new.get("parent_ip") or "") == old.get("ip"):
            continue
        matched = [
            {"kind": k, "value": v, "label": KIND_LABELS.get(k, k)}
            for k, v in sorted(matches, key=lambda kv: (-KIND_WEIGHT.get(kv[0], 0), kv[1]))
        ]
        strong = any(m["kind"] in ("serial", "chassis") for m in matched)
        fp_key = f"dup|{older_id}|{newer_id}"
        active_fps.add(fp_key)
        items.append({
            "fingerprint": fp_key,
            "confidence": "high" if strong else "medium",
            "existing": {"id": old["id"], "name": old["name"], "ip": old["ip"],
                         "device_uid": old.get("device_uid") or "", "created_at": old.get("created_at") or ""},
            "duplicate": {"id": new["id"], "name": new["name"], "ip": new["ip"],
                          "device_uid": new.get("device_uid") or "", "created_at": new.get("created_at") or ""},
            "matched": matched,
        })
    # 生成/恢复重复设备告警
    for it in items:
        old, new = it["existing"], it["duplicate"]
        matched_text = "\n".join(f"- {m['label']}: {m['value']}" for m in it["matched"])
        try:
            alerts_svc.create(
                network, "device_duplicate",
                f"疑似重复设备：{new['name']}（{new['ip']}）与 {old['name']}（{old['ip']}）",
                f"已有设备：{old['name']}（IP {old['ip']}，标识 {old['device_uid']}）\n"
                f"新设备：{new['name']}（IP {new['ip']}，标识 {new['device_uid']}）\n"
                f"匹配硬件指纹：\n{matched_text}\n"
                f"判定强度：{'高（序列号/机箱 ID 一致）' if it['confidence'] == 'high' else '中（仅 MAC 一致）'}\n"
                f"可在「网络与设备 → 设备管理 → 重复检测」中确认，并把其中一台标记为另一台的附属 IP（两台设备均保留）。",
                severity="warning", object_type="device", object_id=new["ip"],
                fingerprint=it["fingerprint"],
            )
        except Exception:  # noqa: BLE001
            pass
    try:
        for a in db.query("SELECT id, fingerprint FROM alerts WHERE status IN ('open','acked') AND rule_key = 'device_duplicate'"):
            if a.get("fingerprint") not in active_fps:
                alerts_svc.resolve(fingerprint=a["fingerprint"])
    except Exception:  # noqa: BLE001
        pass
    items.sort(key=lambda x: (0 if x["confidence"] == "high" else 1, x["existing"]["id"]))
    return {"items": items, "total": len(items)}


def merge_devices(keep_id: int, drop_id: int) -> dict[str, Any]:
    """把重复设备标记为附属 IP：两台设备都保留，drop 的 parent_ip 指向 keep 的 IP。

    不删除、不改名、不改 IP；仅建立“附属 IP → 主设备”的归属关系，之后该 IP 不参与采集与分析。
    """
    keep_id, drop_id = int(keep_id), int(drop_id)
    if keep_id == drop_id:
        raise ValueError("不能把设备设为自身的附属 IP")
    keep = db.query_one("SELECT * FROM devices WHERE id = ?", (keep_id,))
    drop = db.query_one("SELECT * FROM devices WHERE id = ?", (drop_id,))
    if not keep:
        raise ValueError("主设备不存在")
    if not drop:
        raise ValueError("待标记的设备不存在")
    if (keep.get("parent_ip") or "").strip():
        raise ValueError(f"主设备 {keep['ip']} 本身是附属 IP，请先解除其附属关系")
    if (drop.get("parent_ip") or "").strip():
        raise ValueError(f"{drop['ip']} 已经是附属 IP（主 IP {drop['parent_ip']}）")
    if db.query_one("SELECT 1 AS x FROM devices WHERE parent_ip = ? LIMIT 1", (drop["ip"],)):
        raise ValueError(f"{drop['ip']} 已有自己的附属 IP，不支持多级附属")
    with db.session() as conn:
        conn.execute("UPDATE devices SET parent_ip = ? WHERE id = ?", (keep["ip"], drop_id))
        # 附属 IP 不再作为所在网络的根设备
        conn.execute("UPDATE networks SET root_ip = '' WHERE root_ip = ?", (drop["ip"],))
    from . import alerts as alerts_svc

    try:
        alerts_svc.resolve(fingerprint=f"dup|{min(keep_id, drop_id)}|{max(keep_id, drop_id)}")
    except Exception:  # noqa: BLE001
        pass
    dev = db.query_one("SELECT id, name, ip, device_uid, parent_ip FROM devices WHERE id = ?", (keep_id,))
    attached = db.query_one("SELECT id, name, ip, device_uid, parent_ip FROM devices WHERE id = ?", (drop_id,))
    return {"ok": True, "device": dev, "attached": attached,
            "merged": {"id": drop_id, "name": drop.get("name"), "ip": drop.get("ip")}}
