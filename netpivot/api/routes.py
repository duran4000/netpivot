"""FastAPI 路由：配置管理、快照、拓扑、分析、采集与设置。"""
from __future__ import annotations

import base64
import binascii
import datetime
import json
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import FileResponse, PlainTextResponse

from .. import config, db, tray_auth
from ..core import analysis, sync, topology as topo
from ..core import vendor as V
from ..core.normalizer import normalize_device_name, normalize_mac
from ..services import alerts as alerts_svc
from ..services import audit, collector, crypto, health as health_svc, ipam, remote, wecom
from ..services.tasks import task_manager

router = APIRouter(prefix="/api")


# ================= 总览 =================
@router.get("/health")
def health():
    return {"ok": True, "name": "netpivot", "version": "1.0.0"}


@router.get("/overview")
def overview():
    networks = analysis.network_overview()
    roots = sync.list_networks_on_disk()
    pending = {
        "registrations": db.query_one(
            "SELECT COUNT(*) AS c FROM registration_requests WHERE status = 'pending'")["c"],
        "requests": db.query_one(
            "SELECT COUNT(*) AS c FROM network_requests WHERE status = 'pending'")["c"],
    }
    last_parsed_at = db.query_one("SELECT MAX(updated_at) AS t FROM device_assets")["t"] or ""
    last_collect_at = db.query_one(
        "SELECT MAX(CASE WHEN end_time != '' THEN end_time ELSE start_time END) AS t FROM backup_logs")["t"] or ""
    changes_24h = db.query_one(
        "SELECT COUNT(*) AS c FROM change_events WHERE created_at >= datetime('now','-1 day','localtime')")["c"]
    return {
        "networks": networks,
        "disk_networks": roots,
        "snapshot_root": str(sync.get_snapshot_root()),
        "pending": pending,
        "last_parsed_at": last_parsed_at,
        "last_collect_at": last_collect_at,
        "ipam": ipam.summary(),
        "alerts": alerts_svc.summary(),
        "changes_24h": changes_24h,
        "counts": {
            "networks": db.query_one("SELECT COUNT(*) AS c FROM networks")["c"],
            "devices": db.query_one("SELECT COUNT(*) AS c FROM devices")["c"],
            "credentials": db.query_one("SELECT COUNT(*) AS c FROM credentials")["c"],
            "assets": db.query_one("SELECT COUNT(*) AS c FROM device_assets")["c"],
            "lldp": db.query_one("SELECT COUNT(*) AS c FROM lldp_neighbors")["c"],
            "tasks": len(task_manager.list(100)),
        },
        "tasks": task_manager.list(8),
    }


# ================= 设置 =================
@router.get("/settings")
def get_settings():
    llm = db.get_json_setting("llm_config", {}) or {}
    try:
        collect_max_workers = int(float(str(db.get_setting("collect_max_workers", "16"))))
    except (TypeError, ValueError):
        collect_max_workers = 16
    collect_max_workers = max(1, min(128, collect_max_workers))
    return {
        "snapshot_root": str(sync.get_snapshot_root()),
        "auto_enable_lldp": db.get_setting("auto_enable_lldp", "false").lower() == "true",
        "collect_max_workers": collect_max_workers,
        "llm_config": {
            "api_base": llm.get("api_base", ""),
            "api_key": llm.get("api_key", ""),
            "model": llm.get("model", ""),
            "system_prompt": llm.get("system_prompt", topo.DEFAULT_SYSTEM_PROMPT),
        },
    }


@router.put("/settings")
def update_settings(payload: dict[str, Any] = Body(...)):
    if "snapshot_root" in payload:
        root = str(payload["snapshot_root"]).strip()
        if not root:
            raise HTTPException(400, "快照目录不能为空")
        Path(root).mkdir(parents=True, exist_ok=True)
        db.set_setting("snapshot_root", root)
    if "auto_enable_lldp" in payload:
        db.set_setting("auto_enable_lldp", "true" if payload["auto_enable_lldp"] else "false")
    if "collect_max_workers" in payload:
        try:
            workers = int(payload["collect_max_workers"])
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, "采集并发数量必须为整数") from exc
        if workers < 1 or workers > 128:
            raise HTTPException(400, "采集并发数量需在 1~128 之间")
        db.set_setting("collect_max_workers", str(workers))
    if "llm_config" in payload and isinstance(payload["llm_config"], dict):
        current = db.get_json_setting("llm_config", {}) or {}
        current.update(payload["llm_config"])
        db.set_json_setting("llm_config", current)
    audit.log("修改系统设置", "通用设置", ", ".join(k for k in payload if k != "llm_config"))
    return get_settings()


@router.post("/settings/llm/test")
def test_llm(payload: dict[str, Any] = Body(default={})):
    cfg = db.get_json_setting("llm_config", {}) or {}
    cfg.update({k: v for k, v in (payload or {}).items() if v is not None})
    api_base = (cfg.get("api_base") or "").rstrip("/")
    api_key = cfg.get("api_key") or ""
    model = cfg.get("model") or ""
    if not api_base or not api_key or not model:
        return {"ok": False, "message": "请填写 API 地址、Key 与模型名称"}
    try:
        with httpx.Client(timeout=30) as client:
            resp = client.post(
                f"{api_base}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": model, "messages": [{"role": "user", "content": "你是什么模型？"}], "max_tokens": 256},
            )
            resp.raise_for_status()
            data = resp.json()
        content = data["choices"][0]["message"]["content"]
        return {"ok": True, "message": "连接成功", "reply": content}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": f"连接失败: {exc}"}


@router.get("/settings/llm/templates")
def llm_templates():
    return {
        "templates": [
            {"key": "deepseek", "name": "DeepSeek", "api_base": "https://api.deepseek.com/v1", "model": "deepseek-chat"},
            {"key": "zhipu", "name": "智谱 GLM", "api_base": "https://open.bigmodel.cn/api/paas/v4", "model": "glm-4.5"},
            {"key": "siliconflow", "name": "硅基流动", "api_base": "https://api.siliconflow.cn/v1", "model": "deepseek-ai/DeepSeek-V3"},
            {"key": "moonshot", "name": "Kimi", "api_base": "https://api.moonshot.cn/v1", "model": "moonshot-v1-8k"},
            {"key": "aliyun", "name": "通义千问", "api_base": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-plus"},
            {"key": "openai", "name": "OpenAI", "api_base": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
        ],
        "default_system_prompt": topo.DEFAULT_SYSTEM_PROMPT,
    }


# ================= 凭证 =================
@router.get("/credentials")
def list_credentials():
    rows = db.query("SELECT * FROM credentials ORDER BY id")
    for r in rows:
        r["password"] = "******" if r.get("password") else ""
        r["secret"] = "******" if r.get("secret") else ""
    return rows


@router.post("/credentials")
def create_credential(payload: dict[str, Any] = Body(...)):
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "凭证名称不能为空")
    try:
        cid = db.execute(
            "INSERT INTO credentials(name, protocol, username, password, secret, description) VALUES (?,?,?,?,?,?)",
            (name, payload.get("protocol", "telnet"), payload.get("username", ""),
             crypto.encrypt(payload.get("password", "")), crypto.encrypt(payload.get("secret", "")),
             payload.get("description", "")),
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"创建失败: {exc}") from exc
    audit.log("新增凭证", name, f"协议 {payload.get('protocol', 'telnet')}，用户 {payload.get('username', '')}")
    row = db.query_one("SELECT * FROM credentials WHERE id = ?", (cid,))
    row["password"] = "******" if row.get("password") else ""
    row["secret"] = "******" if row.get("secret") else ""
    return row


@router.put("/credentials/{cid}")
def update_credential(cid: int, payload: dict[str, Any] = Body(...)):
    existing = db.query_one("SELECT * FROM credentials WHERE id = ?", (cid,)) or {}
    new_pw = payload.get("password", "")
    new_sec = payload.get("secret", "")
    if new_pw in ("", "******"):
        new_pw = existing.get("password", "")
    else:
        new_pw = crypto.encrypt(new_pw)
    if new_sec in ("", "******"):
        new_sec = existing.get("secret", "")
    else:
        new_sec = crypto.encrypt(new_sec)
    db.execute(
        "UPDATE credentials SET name=?, protocol=?, username=?, password=?, secret=?, description=? WHERE id=?",
        (payload.get("name", ""), payload.get("protocol", "telnet"), payload.get("username", ""),
         new_pw, new_sec, payload.get("description", ""), cid),
    )
    audit.log("修改凭证", payload.get("name", "") or f"#{cid}", f"协议 {payload.get('protocol', '')}")
    row = db.query_one("SELECT * FROM credentials WHERE id = ?", (cid,))
    row["password"] = "******" if row.get("password") else ""
    row["secret"] = "******" if row.get("secret") else ""
    return row


@router.delete("/credentials/{cid}")
def delete_credential(cid: int):
    row = db.query_one("SELECT name FROM credentials WHERE id = ?", (cid,)) or {}
    db.execute("DELETE FROM credentials WHERE id = ?", (cid,))
    audit.log("删除凭证", row.get("name", "") or f"#{cid}", "")
    return {"ok": True}


# ================= 网络 =================
def _network_root_name(root_ip: str) -> str:
    ip = (root_ip or "").strip()
    if not ip:
        return ""
    dev = db.query_one("SELECT alias, name FROM devices WHERE ip = ?", (ip,)) or {}
    asset = db.query_one(
        "SELECT hostname FROM device_assets WHERE device_ip = ? ORDER BY updated_at DESC LIMIT 1",
        (ip,),
    ) or {}
    return ((dev.get("alias") or "").strip() or (asset.get("hostname") or "").strip()
            or (dev.get("name") or "").strip() or ip)


def _attach_network_root(row: dict[str, Any]) -> dict[str, Any]:
    root_ip = str(row.get("root_ip") or "").strip()
    row["root_ip"] = root_ip
    row["root_name"] = _network_root_name(root_ip) if root_ip else ""
    return row


def _validate_network_root_ip(network_id: int, value: Any) -> str:
    ip = str(value or "").strip()
    if not ip:
        return ""
    row = db.query_one(
        """SELECT d.ip FROM devices d
           JOIN network_devices nd ON nd.device_id = d.id
           WHERE nd.network_id = ? AND d.ip = ? AND COALESCE(d.parent_ip, '') = ''""",
        (network_id, ip),
    )
    if not row:
        raise HTTPException(400, "根设备必须是该网络下的独立设备（不能是附属 IP）")
    return ip


@router.get("/networks")
def list_networks():
    nets = db.query("SELECT * FROM networks ORDER BY name")
    disk = set(sync.list_networks_on_disk())
    stats = db.network_usage_stats()
    for n in nets:
        st = stats.get(n["name"]) or {}
        n["device_count"] = int(st.get("device_count", 0))
        n["parsed_devices"] = int(st.get("parsed_devices", 0))
        n["on_disk"] = n["name"] in disk
        _attach_network_root(n)
    # 常用网络（设备多的）排在前面，default 默认网络放最后
    order = {name: i for i, name in enumerate(db.sort_network_names([n["name"] for n in nets], stats))}
    nets.sort(key=lambda n: order.get(n["name"], 9999))
    return nets


@router.post("/networks")
def create_network(payload: dict[str, Any] = Body(...)):
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "网络名称不能为空")
    if str(payload.get("root_ip") or "").strip():
        raise HTTPException(400, "请先创建网络并添加设备后再设置根设备")
    try:
        nid = db.execute("INSERT INTO networks(name, description) VALUES (?,?)", (name, payload.get("description", "")))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"创建失败: {exc}") from exc
    net_dir = sync.get_snapshot_root() / name
    net_dir.mkdir(parents=True, exist_ok=True)
    audit.log("新增网络", name, payload.get("description", ""))
    return _attach_network_root(db.query_one("SELECT * FROM networks WHERE id = ?", (nid,)))


@router.put("/networks/{nid}")
def update_network(nid: int, payload: dict[str, Any] = Body(...)):
    existing = db.query_one("SELECT * FROM networks WHERE id = ?", (nid,)) or {}
    if not existing:
        raise HTTPException(404, "网络不存在")
    new_name = str(payload.get("name", existing.get("name") or "")).strip()
    if not new_name:
        raise HTTPException(400, "网络名称不能为空")
    if existing.get("name") == db.DEFAULT_NETWORK and new_name != db.DEFAULT_NETWORK:
        raise HTTPException(400, "默认网络 default 不可重命名（用于承载未指定归属的设备）")
    description = payload.get("description", existing.get("description") or "")
    if "root_ip" in payload:
        root_ip = _validate_network_root_ip(nid, payload.get("root_ip"))
    else:
        root_ip = str(existing.get("root_ip") or "").strip()
    db.execute("UPDATE networks SET name=?, description=?, root_ip=? WHERE id=?",
               (new_name, description, root_ip, nid))
    audit.log("修改网络", new_name or f"#{nid}", f"根设备 {root_ip}" if root_ip else "")
    return _attach_network_root(db.query_one("SELECT * FROM networks WHERE id = ?", (nid,)))


@router.delete("/networks/{nid}")
def delete_network(nid: int):
    row = db.query_one("SELECT name FROM networks WHERE id = ?", (nid,)) or {}
    if row.get("name") == db.DEFAULT_NETWORK:
        raise HTTPException(400, "默认网络 default 不可删除（用于承载未指定归属的设备）")
    with db.session() as conn:
        affected = [r["device_id"] for r in conn.execute(
            "SELECT device_id FROM network_devices WHERE network_id = ?", (nid,)).fetchall()]
        conn.execute("DELETE FROM networks WHERE id = ?", (nid,))
        # 删除网络后失去全部归属的设备自动回落到默认网络
        for did in affected:
            has = conn.execute("SELECT 1 FROM network_devices WHERE device_id = ? LIMIT 1", (did,)).fetchone()
            if not has:
                db.attach_default_network(conn, did)
    audit.log("删除网络", row.get("name", "") or f"#{nid}", "")
    return {"ok": True}


# ================= 设备 =================
@router.get("/devices")
def list_devices(network_id: int | None = None, q: str = ""):
    sql = """SELECT d.*, c.name AS credential_name FROM devices d
             LEFT JOIN credentials c ON d.credential_id = c.id"""
    params: list[Any] = []
    where: list[str] = []
    if network_id is not None:
        sql = """SELECT d.*, c.name AS credential_name FROM devices d
                 LEFT JOIN credentials c ON d.credential_id = c.id
                 JOIN network_devices nd ON nd.device_id = d.id"""
        where.append("nd.network_id = ?")
        params.append(network_id)
    if q:
        where.append("(d.name LIKE ? OR d.alias LIKE ? OR d.ip LIKE ? OR d.vendor LIKE ? OR d.description LIKE ? OR d.device_uid LIKE ?)")
        params.extend([f"%{q}%"] * 6)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY d.ip"
    rows = db.query(sql, params)
    # 已采集标记：有解析入库的资产记录，或该网络快照目录下存在对应 IP 的快照文件
    asset_ips = {r["device_ip"] for r in db.query("SELECT DISTINCT device_ip FROM device_assets")}
    snap_ips: set[str] = set()
    try:
        from ..core.sync import get_snapshot_root

        root = get_snapshot_root()
        if root.exists():
            for f in root.glob("*/*.txt"):
                snap_ips.add(f.stem)
    except Exception:  # noqa: BLE001
        pass
    for r in rows:
        r["collected"] = bool(r["ip"] in asset_ips or r["ip"] in snap_ips)
    for r in rows:
        nets = db.query(
            """SELECT n.id, n.name FROM networks n JOIN network_devices nd ON nd.network_id = n.id
               WHERE nd.device_id = ? ORDER BY n.name""", (r["id"],))
        r["networks"] = nets
        r["network_ids"] = [n["id"] for n in nets]
        r["network_names"] = [n["name"] for n in nets]
    return rows


def _validate_parent_ip(conn, parent_ip: Any, *, child_ids: list[int], child_ip: str = "") -> str:
    """校验附属 IP 的主 IP：不能是自身，主 IP 必须存在且不是附属 IP、也没有自己的附属 IP。返回规范化后的主 IP。"""
    parent_ip = str(parent_ip or "").strip()
    if not parent_ip:
        return ""
    if child_ip and parent_ip == child_ip:
        raise HTTPException(400, "主 IP 不能与设备自身 IP 相同")
    row = conn.execute("SELECT id, parent_ip FROM devices WHERE ip = ?", (parent_ip,)).fetchone()
    if not row:
        raise HTTPException(400, f"主 IP {parent_ip} 不在设备台账中，请先添加该设备")
    if row["id"] in child_ids:
        raise HTTPException(400, "不能把所选设备自身设置为主 IP")
    if (row["parent_ip"] or "").strip():
        raise HTTPException(400, f"主 IP {parent_ip} 本身是附属 IP，请选择主设备 IP")
    if child_ids:
        ph = ",".join("?" * len(child_ids))
        child_ips = [
            r["ip"] for r in conn.execute(f"SELECT ip FROM devices WHERE id IN ({ph})", list(child_ids)).fetchall()
            if r["ip"]
        ]
        if child_ips:
            ph2 = ",".join("?" * len(child_ips))
            has_child = conn.execute(
                f"SELECT 1 FROM devices WHERE parent_ip IN ({ph2}) AND id NOT IN ({ph}) LIMIT 1",
                child_ips + list(child_ids),
            ).fetchone()
            if has_child:
                raise HTTPException(400, "所选设备已有附属 IP，不能再设为附属 IP（不支持多级附属）")
    return parent_ip


@router.post("/devices")
def create_device(payload: dict[str, Any] = Body(...)):
    ip = (payload.get("ip") or "").strip()
    if not ip:
        raise HTTPException(400, "设备 IP 不能为空")
    uid = db.new_device_uid()
    try:
        with db.session() as conn:
            parent_ip = _validate_parent_ip(conn, payload.get("parent_ip"), child_ids=[], child_ip=ip)
            cur = conn.execute(
                """INSERT INTO devices(name, alias, ip, device_uid, vendor, credential_id, description, is_locked,
                                       device_type, parent_ip, arp_bind_enforce)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (payload.get("name") or ip, str(payload.get("alias") or "").strip()[:100], ip, uid,
                 payload.get("vendor") or "huawei",
                 payload.get("credential_id") or None, payload.get("description", ""),
                 1 if payload.get("is_locked") else 0, payload.get("device_type") or "access", parent_ip,
                 1 if payload.get("arp_bind_enforce") else 0),
            )
            did = cur.lastrowid
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"创建失败: {exc}") from exc
    _set_device_networks(did, payload.get("network_ids") or [])
    audit.log("新增设备", payload.get("name") or ip,
              f"IP {ip}，设备标识 {uid}，厂商 {payload.get('vendor') or 'huawei'}" + (f"，所属主设备 {parent_ip}" if parent_ip else ""))
    if payload.get("arp_bind_enforce"):
        try:
            from ..services import arp_binding

            for r in db.query(
                    """SELECT n.name FROM networks n JOIN network_devices nd ON nd.network_id = n.id
                       WHERE nd.device_id = ?""", (did,)):
                arp_binding.evaluate_device(r["name"], ip)
        except Exception:  # noqa: BLE001
            pass
    return {"id": did, "device_uid": uid}


def _set_device_networks(device_id: int, network_ids: list[int]) -> None:
    with db.session() as conn:
        conn.execute("DELETE FROM network_devices WHERE device_id = ?", (device_id,))
        for nid in network_ids:
            conn.execute("INSERT OR IGNORE INTO network_devices(network_id, device_id) VALUES (?,?)", (nid, device_id))
        # 未指定网络（或清空网络）时归入 default 默认网络，避免出现“所属网络为空”的设备
        has = conn.execute("SELECT 1 FROM network_devices WHERE device_id = ? LIMIT 1", (device_id,)).fetchone()
        if not has:
            db.attach_default_network(conn, device_id)


@router.put("/devices/{did}")
def update_device(did: int, payload: dict[str, Any] = Body(...)):
    ip = (payload.get("ip") or "").strip()
    if not ip:
        raise HTTPException(400, "设备 IP 不能为空")
    conflict = db.query_one("SELECT id, name FROM devices WHERE ip = ? AND id <> ?", (ip, did))
    if conflict:
        raise HTTPException(400, f"IP {ip} 已被设备「{conflict.get('name') or conflict['id']}」占用")
    old_nets = [r["name"] for r in db.query(
        """SELECT n.name FROM networks n JOIN network_devices nd ON nd.network_id = n.id
           WHERE nd.device_id = ?""", (did,))]
    with db.session() as conn:
        current = conn.execute("SELECT ip, parent_ip FROM devices WHERE id = ?", (did,)).fetchone()
        old_ip = (current["ip"] or "") if current else ""
        if "parent_ip" in payload:
            parent_ip = _validate_parent_ip(conn, payload.get("parent_ip"), child_ids=[did], child_ip=ip)
        else:
            parent_ip = ((current["parent_ip"] or "") if current else "").strip()
        # 修改 IP / 名称不会改变设备标识（device_uid 创建后保持不可变）
        conn.execute(
            """UPDATE devices SET name=?, alias=?, ip=?, vendor=?, credential_id=?, description=?, is_locked=?,
               device_type=?, parent_ip=?, arp_bind_enforce=? WHERE id=?""",
            (payload.get("name") or ip, str(payload.get("alias") or "").strip()[:100], ip,
             payload.get("vendor") or "huawei",
             payload.get("credential_id") or None, payload.get("description", ""),
             1 if payload.get("is_locked") else 0, payload.get("device_type") or "access", parent_ip,
             1 if payload.get("arp_bind_enforce") else 0, did),
        )
        # 主设备 IP 变更时，附属 IP 指向同步更新
        if old_ip and old_ip != ip:
            conn.execute("UPDATE devices SET parent_ip = ? WHERE parent_ip = ?", (ip, old_ip))
            conn.execute("UPDATE networks SET root_ip = ? WHERE root_ip = ?", (ip, old_ip))
        # 被标记为附属 IP 的设备不再作为根设备
        if parent_ip:
            conn.execute("UPDATE networks SET root_ip = '' WHERE root_ip = ?", (ip,))
    if "network_ids" in payload:
        _set_device_networks(did, payload.get("network_ids") or [])
        # 设备移出网络后，清空该网络失效的根设备配置
        db.execute(
            """UPDATE networks SET root_ip = '' WHERE root_ip = ?
               AND id NOT IN (SELECT nd.network_id FROM network_devices nd WHERE nd.device_id = ?)""",
            (ip, did),
        )
    audit.log("修改设备", payload.get("name") or ip,
              f"IP {ip}" + (f"，所属主设备 {parent_ip}" if parent_ip else "")
              + ("，作为 IP-MAC 绑定生效设备" if payload.get("arp_bind_enforce") else ""))
    try:
        from ..services import arp_binding

        new_nets = [r["name"] for r in db.query(
            """SELECT n.name FROM networks n JOIN network_devices nd ON nd.network_id = n.id
               WHERE nd.device_id = ?""", (did,))]
        for net_name in set(old_nets) - set(new_nets):
            arp_binding.resolve_device(net_name, old_ip or ip)
        if old_ip and old_ip != ip:
            for net_name in new_nets:
                arp_binding.resolve_device(net_name, old_ip)
        for net_name in new_nets:
            arp_binding.evaluate_device(net_name, ip)
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True}


@router.delete("/devices/{did}")
def delete_device(did: int):
    row = db.query_one("SELECT name, ip FROM devices WHERE id = ?", (did,)) or {}
    nets = [r["name"] for r in db.query(
        """SELECT n.name FROM networks n JOIN network_devices nd ON nd.network_id = n.id
           WHERE nd.device_id = ?""", (did,))]
    db.execute("DELETE FROM devices WHERE id = ?", (did,))
    if row.get("ip"):
        # 主设备被删除后，其附属 IP 恢复为独立设备
        db.execute("UPDATE devices SET parent_ip = '' WHERE parent_ip = ?", (row.get("ip"),))
        db.execute("UPDATE networks SET root_ip = '' WHERE root_ip = ?", (row.get("ip"),))
        try:
            from ..services import arp_binding

            for net_name in nets:
                arp_binding.resolve_device(net_name, row.get("ip"))
        except Exception:  # noqa: BLE001
            pass
    audit.log("删除设备", row.get("name") or row.get("ip") or f"#{did}", f"IP {row.get('ip', '')}")
    return {"ok": True}


@router.post("/devices/batch")
def batch_devices(payload: dict[str, Any] = Body(...)):
    action = payload.get("action")
    ids = payload.get("ids") or []
    if not ids:
        return {"ok": True, "affected": 0}
    ph = ",".join("?" * len(ids))
    audit_args: tuple[str, str, str] | None = None
    with db.session() as conn:
        if action == "delete":
            for r in conn.execute(f"SELECT ip FROM devices WHERE id IN ({ph})", ids).fetchall():
                if r["ip"]:
                    conn.execute("UPDATE networks SET root_ip = '' WHERE root_ip = ?", (r["ip"],))
            conn.execute(f"DELETE FROM devices WHERE id IN ({ph})", ids)
        elif action == "lock":
            conn.execute(f"UPDATE devices SET is_locked=? WHERE id IN ({ph})",
                         [1 if payload.get("value") else 0] + ids)
        elif action == "credential":
            val = payload.get("value")
            if val in ("", None):
                val = None
            else:
                try:
                    val = int(val)
                except (TypeError, ValueError) as exc:
                    raise HTTPException(400, "无效的登录凭证") from exc
                if not conn.execute("SELECT id FROM credentials WHERE id = ?", (val,)).fetchone():
                    raise HTTPException(400, "指定的登录凭证不存在")
            conn.execute(f"UPDATE devices SET credential_id=? WHERE id IN ({ph})",
                         [val] + ids)
            audit_args = ("批量设置登录凭证", f"{len(ids)} 台设备",
                          f"凭证 ID={val if val is not None else 'default'}")
        elif action == "vendor":
            vendor = str(payload.get("value") or "").strip()[:50]
            if not vendor:
                raise HTTPException(400, "请选择或填写厂商")
            conn.execute(f"UPDATE devices SET vendor=? WHERE id IN ({ph})", [vendor] + ids)
            audit_args = ("批量设置厂商", f"{len(ids)} 台设备", f"厂商={vendor}")
        elif action == "attach":
            parent_ip = _validate_parent_ip(conn, payload.get("value"), child_ids=list(ids))
            conn.execute(f"UPDATE devices SET parent_ip=? WHERE id IN ({ph})", [parent_ip] + ids)
            audit_args = ("批量标记附属IP", f"{len(ids)} 台设备", f"所属主设备={parent_ip}")
        elif action == "detach":
            conn.execute(f"UPDATE devices SET parent_ip='' WHERE id IN ({ph})", ids)
            audit_args = ("批量取消附属IP", f"{len(ids)} 台设备", "恢复为独立设备")
        elif action == "network":
            net_ids: list[int] = []
            for raw in payload.get("network_ids") or []:
                try:
                    nid = int(raw)
                except (TypeError, ValueError):
                    continue
                if nid not in net_ids:
                    net_ids.append(nid)
            if not net_ids:
                raise HTTPException(400, "请选择至少一个网络")
            found_nets = {
                r["id"] for r in conn.execute(
                    f"SELECT id FROM networks WHERE id IN ({','.join('?' * len(net_ids))})", net_ids).fetchall()
            }
            if len(found_nets) != len(net_ids):
                raise HTTPException(400, "所选网络不存在")
            # 默认“仅保留所选网络（替换原归属）”
            mode = str(payload.get("mode") or "set").lower()
            if mode not in ("add", "set"):
                raise HTTPException(400, "无效的设置方式")
            for did in ids:
                if mode == "set":
                    conn.execute("DELETE FROM network_devices WHERE device_id = ?", (did,))
                for nid in net_ids:
                    conn.execute("INSERT OR IGNORE INTO network_devices(network_id, device_id) VALUES (?,?)", (nid, did))
            audit_args = ("批量设置所属网络", f"{len(ids)} 台设备",
                          f"方式={'仅保留所选' if mode == 'set' else '加入所选'}，网络 ID={net_ids}")
    # 审计日志必须在事务提交后再写，避免同一线程嵌套连接等待写锁导致卡顿
    if audit_args:
        audit.log(*audit_args)
    return {"ok": True}


@router.post("/devices/batch-add")
def batch_add_devices(payload: dict[str, Any] = Body(...)):
    """按 IP 列表 / 末段范围 / 完整范围 / CIDR 批量新增设备（已存在 IP 自动跳过）。"""
    from ..services.ip_batch import parse_ip_spec

    spec = payload.get("ips_text") or payload.get("ips") or ""
    try:
        ips, errors = parse_ip_spec(str(spec), max_ips=int(payload.get("max_ips") or 1024))
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    if not ips:
        raise HTTPException(400, "未解析到有效的 IPv4 地址，请检查输入格式（例如 192.168.1.1,192.168.1.3-6,192.168.1.0/28）")
    network_ids: list[int] = []
    for raw in payload.get("network_ids") or []:
        try:
            nid = int(raw)
        except (TypeError, ValueError):
            continue
        if nid not in network_ids:
            network_ids.append(nid)
    if network_ids:
        existing_nets = {
            r["id"] for r in db.query(
                f"SELECT id FROM networks WHERE id IN ({','.join('?' * len(network_ids))})", network_ids)
        }
        if len(existing_nets) != len(network_ids):
            raise HTTPException(400, "所选网络不存在")
    vendor = V.normalize_vendor(payload.get("vendor") or "huawei")
    dtype = payload.get("device_type") or "access"
    if dtype not in V.DEVICE_TYPES:
        raise HTTPException(400, "无效的设备角色")
    cred_id = payload.get("credential_id")
    if cred_id in ("", 0, None):
        cred_id = None
    else:
        try:
            cred_id = int(cred_id)
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, "无效的登录凭证") from exc
        if not db.query_one("SELECT id FROM credentials WHERE id = ?", (cred_id,)):
            raise HTTPException(400, "指定的登录凭证不存在")
    description = str(payload.get("description") or "")[:500]
    locked = 1 if payload.get("is_locked") else 0
    existing_ips = {r["ip"] for r in db.query("SELECT ip FROM devices")}
    created: list[dict[str, Any]] = []
    skipped: list[str] = []
    with db.session() as conn:
        for ip in ips:
            if ip in existing_ips:
                skipped.append(ip)
                continue
            uid = db.new_device_uid()
            cur = conn.execute(
                """INSERT INTO devices(name, ip, device_uid, vendor, credential_id, description, is_locked, device_type)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (ip, ip, uid, vendor, cred_id, description, locked, dtype),
            )
            did = cur.lastrowid
            if network_ids:
                for nid in network_ids:
                    conn.execute("INSERT OR IGNORE INTO network_devices(network_id, device_id) VALUES (?,?)", (nid, did))
            else:
                db.attach_default_network(conn, did)
            created.append({"id": did, "ip": ip, "device_uid": uid})
            existing_ips.add(ip)
    audit.log("批量新增设备", f"解析到 {len(ips)} 个 IP",
              f"新增 {len(created)}，已存在跳过 {len(skipped)}，无效 {len(errors)}")
    return {
        "created": len(created), "existing": skipped, "errors": errors,
        "ips": ips, "items": created,
    }


# ================= 设备重复检测与合并（基于硬件指纹） =================
@router.get("/devices/duplicates")
def device_duplicates(network: str = ""):
    from ..services import device_identity

    return device_identity.detect_duplicates(network, refresh=True)


@router.post("/devices/merge")
def device_merge(payload: dict[str, Any] = Body(...)):
    from ..services import device_identity

    try:
        keep_id = int(payload.get("keep_id") or 0)
        drop_id = int(payload.get("drop_id") or 0)
        res = device_identity.merge_devices(keep_id, drop_id)
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    dev = res.get("device") or {}
    attached = res.get("attached") or {}
    audit.log("标记重复设备为附属 IP", f"{attached.get('ip')} → 主设备 {dev.get('ip')}",
              f"两台设备均保留；{attached.get('name') or ''}（{attached.get('device_uid') or ''}）不再参与采集与分析")
    return res


# ================= 快照 =================
def _safe_under(root: Path, target: str) -> Path:
    p = Path(target).resolve()
    root_r = root.resolve()
    if root_r != p and root_r not in p.parents:
        raise HTTPException(400, "非法路径")
    return p


@router.get("/snapshots/tree")
def snapshot_tree(network: str | None = None):
    tree = sync.scan_snapshot_tree()
    parsed: dict[tuple[str, str], dict] = {}
    for r in db.query("SELECT network_name, device_ip, hostname, vendor, model, updated_at FROM device_assets"):
        parsed[(r["network_name"], r["device_ip"])] = r
    if network:
        tree = [t for t in tree if t["network"] == network]
    for net in tree:
        for batch in net["batches"]:
            for dev in batch["devices"]:
                info = parsed.get((net["network"], dev["ip"]))
                dev["parsed"] = bool(info)
                dev["hostname"] = info["hostname"] if info else ""
                dev["vendor"] = info["vendor"] if info else ""
                dev["model"] = info["model"] if info else ""
    return {"root": str(sync.get_snapshot_root()), "tree": tree}


@router.post("/snapshots/parse")
def parse_snapshots(payload: dict[str, Any] = Body(default={})):
    network = payload.get("network") or None
    ips = payload.get("ips") or None
    only_latest = bool(payload.get("only_latest", True))
    task = task_manager.create("parse", f"解析快照: {network or '全部网络'}",
                               {"network": network, "ips": ips, "only_latest": only_latest})

    def _run():
        res = sync.sync_snapshots(
            emit=lambda m: task_manager.log(task.id, m),
            progress=lambda p: task_manager.progress(task.id, p),
            network=network, ips=ips, only_latest=only_latest,
        )
        try:
            rec = ipam.reconcile(network)
            task_manager.log(task.id, f"IP 台账对账完成：观测 {rec['observed']}，新增 {rec['added']}，更新 {rec['updated']}，清理 {rec['cleared']}")
            target_nets = [network] if network else sorted({
                r.get("network") for r in res.get("results", []) if r.get("network")
            })
            for net in target_nets:
                try:
                    health_svc.evaluate_alerts(net)
                    unreg = ipam.compute_conflicts(net)
                    unreg_count = sum(1 for c in unreg if c.get("type") == "unregistered")
                    if unreg_count == 0:
                        alerts_svc.resolve(net, "unregistered_new")
                except Exception:  # noqa: BLE001
                    pass
            if rec.get("added"):
                alerts_svc.create(network or "全部网络", "unregistered_new",
                                  f"本次解析新增 {rec.get('added', 0)} 个未登记占用 IP",
                                  f"对账新增观测 {rec.get('added', 0)} 个（更新 {rec.get('updated', 0)}，清理 {rec.get('cleared', 0)}）",
                                  severity="warning", object_type="network", object_id=network or "all")
        except Exception as exc:  # noqa: BLE001
            task_manager.log(task.id, f"IP 台账对账失败: {exc}", "warning")
        return {"success": res["failed"] == 0 or res["success"] > 0,
                "message": f"解析完成：成功 {res['success']}，失败 {res['failed']}", "result": res}

    audit.log("解析快照", network or "全部网络", f"仅最新={only_latest}")
    task_manager.run_async(task.id, _run)
    return {"task_id": task.id}


@router.get("/snapshots/file")
def read_snapshot_file(path: str = Query(...)):
    root = sync.get_snapshot_root()
    p = _safe_under(root, path)
    if not p.exists() or not p.is_file():
        raise HTTPException(404, "文件不存在")
    if p.stat().st_size > 8 * 1024 * 1024:
        raise HTTPException(400, "文件过大，无法在线预览")
    for enc in ("utf-8", "gbk", "gb18030", "latin1"):
        try:
            return {"path": str(p), "name": p.name, "size": p.stat().st_size, "content": p.read_text(encoding=enc)}
        except UnicodeDecodeError:
            continue
    return PlainTextResponse("无法解码文件")


def _backup_snapshot_file(p: Path) -> str:
    """在修改/删除原始快照前保留一份副本，失败不阻塞但返回空字符串。"""
    try:
        target_dir = config.BACKUP_DIR / "snapshot_edits"
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        dst = target_dir / f"{stamp}_{p.name}"
        shutil.copy2(p, dst)
        return dst.name
    except OSError:
        return ""


@router.put("/snapshots/file")
def save_snapshot_file(payload: dict[str, Any] = Body(...)):
    root = sync.get_snapshot_root()
    p = _safe_under(root, payload.get("path", ""))
    if not p.exists():
        raise HTTPException(404, "文件不存在")
    backup_name = _backup_snapshot_file(p)
    p.write_text(payload.get("content", ""), encoding="utf-8")
    audit.log("修改快照文件", p.name, f"路径={p.relative_to(root)} 备份={backup_name or '无'}")
    return {"ok": True}


@router.delete("/snapshots/file")
def delete_snapshot_file(path: str = Query(...)):
    root = sync.get_snapshot_root()
    p = _safe_under(root, path)
    backup_name = ""
    if p.exists() and p.is_file():
        backup_name = _backup_snapshot_file(p)
        p.unlink()
    audit.log("删除快照文件", p.name, f"路径={p.relative_to(root)} 备份={backup_name or '无'}")
    return {"ok": True}


def _trash_snapshot_files(root: Path, targets: list[Path]) -> tuple[int, str]:
    """批量删除快照前先整体移入备份目录（保留相对路径），便于误删后找回。"""
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    trash_root = config.BACKUP_DIR / "snapshot_trash" / stamp
    moved = 0
    for p in targets:
        if not p.exists() or not p.is_file():
            continue
        try:
            rel = p.relative_to(root)
        except ValueError:
            continue
        dst = trash_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            dst = dst.with_name(f"{dst.stem}_{moved}{dst.suffix}")
        shutil.move(str(p), str(dst))
        moved += 1
    return moved, str(trash_root) if moved else ""


def _prune_empty_dirs(base: Path, keep_base: bool = True) -> None:
    if not base.exists():
        return
    dirs = [p for p in base.rglob("*") if p.is_dir()]
    for d in sorted(dirs, key=lambda x: len(x.parts), reverse=True):
        try:
            d.rmdir()
        except OSError:
            pass
    if not keep_base:
        try:
            base.rmdir()
        except OSError:
            pass


@router.post("/snapshots/delete")
def delete_snapshot_files(payload: dict[str, Any] = Body(...)):
    """批量删除指定快照文件（单个删除也走此接口）。"""
    root = sync.get_snapshot_root()
    raw_paths = payload.get("paths") or []
    if not isinstance(raw_paths, list) or not raw_paths:
        raise HTTPException(400, "请选择要删除的快照文件")
    targets: list[Path] = []
    for item in raw_paths[:2000]:
        try:
            p = _safe_under(root, str(item or ""))
        except HTTPException:
            continue
        if p.exists() and p.is_file() and p.suffix.lower() == ".txt":
            targets.append(p)
    if not targets:
        raise HTTPException(404, "未找到可删除的快照文件")
    moved, trash = _trash_snapshot_files(root, targets)
    # 删除后清理空的批次目录
    for parent in {p.parent for p in targets}:
        if parent.exists() and parent != root:
            _prune_empty_dirs(parent, keep_base=False)
    audit.log("批量删除快照", f"{moved} 个文件", f"备份目录={trash or '无'}")
    return {"ok": True, "deleted": moved, "backup_dir": trash}


@router.post("/snapshots/clear")
def clear_snapshot_files(payload: dict[str, Any] = Body(default={})):
    """清空快照文件：指定 network 清空该网络，留空则一键清空全部网络。"""
    root = sync.get_snapshot_root()
    network = str((payload or {}).get("network") or "").strip()
    base = _safe_under(root, str(root / network)) if network else root
    if not base.exists():
        return {"ok": True, "deleted": 0, "backup_dir": ""}
    targets = [p for p in base.rglob("*.txt") if p.is_file()]
    moved, trash = _trash_snapshot_files(root, targets)
    _prune_empty_dirs(base, keep_base=not network)
    audit.log("清空快照", network or "全部网络", f"删除 {moved} 个文件，备份目录={trash or '无'}")
    return {"ok": True, "deleted": moved, "backup_dir": trash}


# ================= 拓扑 =================
@router.get("/topology/{network}")
def get_topology(network: str):
    return topo.build_graph(network)


@router.get("/topology/{network}/device-info")
def topology_device_info(network: str, ip: str = Query(...)):
    """拓扑设备右键查看：最新快照文本 + 解析出的主要信息。"""
    ip = (ip or "").strip()
    asset = db.query_one(
        "SELECT * FROM device_assets WHERE network_name = ? AND device_ip = ?", (network, ip))
    device = db.query_one("SELECT * FROM devices WHERE ip = ? LIMIT 1", (ip,))
    tables = [
        ("interfaces", "interface_table"),
        ("lldp", "lldp_neighbors"),
        ("arp", "arp_table"),
        ("mac", "mac_table"),
        ("routes", "route_table"),
        ("stp", "stp_table"),
    ]
    counts: dict[str, int] = {}
    for key, table in tables:
        row = db.query_one(
            f"SELECT COUNT(*) AS c FROM {table} WHERE network_name = ? AND device_ip = ?", (network, ip))
        counts[key] = int(row["c"]) if row else 0
    interfaces = [
        dict(r) for r in db.query(
            """SELECT name, phy_status, proto_status, speed, duplex, description, mode, vlan
               FROM interface_table WHERE network_name = ? AND device_ip = ?
               ORDER BY name LIMIT 300""", (network, ip))
    ]
    lldp = [
        dict(r) for r in db.query(
            """SELECT local_interface, remote_device_name, remote_interface, remote_ip, remote_chassis
               FROM lldp_neighbors WHERE network_name = ? AND device_ip = ?
               ORDER BY local_interface LIMIT 200""", (network, ip))
    ]

    snapshot = None
    latest = sync.find_latest_snapshots(network, [ip])
    if latest:
        item = latest[0]
        p = Path(item["path"])
        content = ""
        truncated = False
        size = 0
        if p.exists() and p.is_file():
            size = p.stat().st_size
            raw = p.read_bytes()
            max_bytes = 4 * 1024 * 1024
            if len(raw) > max_bytes:
                raw = raw[:max_bytes]
                truncated = True
            for enc in ("utf-8", "gbk", "gb18030", "latin1"):
                try:
                    content = raw.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
        snapshot = {
            "file": item.get("file", ""),
            "batch": item.get("batch", ""),
            "timestamp": item.get("timestamp", ""),
            "size": size,
            "truncated": truncated,
            "content": content,
        }

    return {
        "network": network,
        "ip": ip,
        "asset": dict(asset) if asset else None,
        "device": {
            "name": (device or {}).get("name", ""),
            "alias": (device or {}).get("alias", ""),
            "parent_ip": (device or {}).get("parent_ip", ""),
        } if device else None,
        "counts": counts,
        "interfaces": interfaces,
        "lldp": lldp,
        "snapshot": snapshot,
    }


@router.get("/topology/{network}/mermaid")
def get_topology_mermaid(network: str, direction: str = "TD"):
    graph = topo.build_graph(network)
    return {"content": topo.mermaid_source(graph, direction="LR" if direction.upper() == "LR" else "TD"),
            "graph": graph}


@router.get("/topology/{network}/graphml")
def download_graphml(network: str):
    graph = topo.build_graph(network)
    content = topo.graphml(graph)
    config.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]', "_", network)
    path = config.EXPORT_DIR / f"{safe}.graphml"
    path.write_text(content, encoding="utf-8")
    return FileResponse(str(path), filename=f"{safe}.graphml", media_type="application/graphml+xml")


@router.post("/topology/{network}/llm")
def generate_topology_llm(network: str):
    graph = topo.build_graph(network)
    llm_cfg = db.get_json_setting("llm_config", {}) or {}
    try:
        content = topo.generate_mermaid_via_llm(graph, llm_cfg)
        source = "llm"
        message = "已通过大模型生成 Mermaid"
    except Exception as exc:  # noqa: BLE001
        content = topo.mermaid_source(graph)
        source = "local"
        message = f"大模型生成失败，已回退本地生成：{exc}"
    saved = topo.save_mermaid(network, content)
    return {"content": content, "source": source, "message": message, "saved": saved}


@router.get("/topology/{network}/artifacts")
def topology_artifacts(network: str):
    config.TOPO_DIR.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]', "_", network)
    items = []
    for p in sorted(config.TOPO_DIR.glob(f"{safe}*"), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.is_file():
            items.append({"name": p.name, "path": str(p), "size": p.stat().st_size,
                          "mtime": p.stat().st_mtime})
    md = config.TOPO_DIR / f"{safe}.md"
    content = md.read_text(encoding="utf-8") if md.exists() else ""
    return {"items": items, "mermaid": content}


@router.post("/topology/{network}/save-mermaid")
def save_topology_mermaid(network: str, payload: dict[str, Any] = Body(...)):
    content = payload.get("content", "")
    saved = topo.save_mermaid(network, content)
    return {"ok": True, "path": saved}


@router.post("/topology/{network}/export")
def save_topology_export(network: str, payload: dict[str, Any] = Body(...)):
    """保存前端导出的 PNG / SVG 图片。payload: {format, data_base64 或 data_url}"""
    fmt = (payload.get("format") or "png").lower()
    if fmt not in ("png", "svg"):
        raise HTTPException(400, "仅支持导出 png 或 svg")
    raw = payload.get("data") or payload.get("data_base64") or ""
    if "," in raw and raw.startswith("data:"):
        raw = raw.split(",", 1)[1]
    try:
        blob = base64.b64decode(raw)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(400, "导出数据格式错误") from exc
    config.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]', "_", network)
    ts = datetime.datetime.now().strftime("%m%d_%H%M%S")
    path = config.EXPORT_DIR / f"{safe}_{ts}.{fmt}"
    path.write_bytes(blob)
    return {"ok": True, "path": str(path), "name": path.name}


# ================= 分析 =================
@router.get("/analysis/inventory")
def get_inventory(network: str | None = None):
    return analysis.inventory(network)


@router.get("/analysis/terminal")
def terminal(q: str = Query(...), network: str | None = None):
    return {"results": analysis.find_terminal(q, network)}


@router.get("/analysis/{network}/ips")
def analysis_ips(network: str):
    return {"ips": analysis.known_ips(network)}


@router.get("/analysis/{network}/trace")
def analysis_trace(network: str, src: str = Query(...), dst: str = Query(...)):
    return analysis.PathTracer(network).trace(src, dst)


@router.get("/analysis/{network}/vlan")
def analysis_vlan(network: str, vlan_id: int = Query(...)):
    return analysis.vlan_distribution(network, vlan_id)


@router.get("/analysis/{network}/stp")
def analysis_stp(network: str):
    return {"items": analysis.stp_topology(network)}


@router.get("/analysis/{network}/audit")
def analysis_audit(network: str):
    return analysis.audit(network)


# ================= 采集任务 =================
@router.get("/backups/profiles")
def backup_profiles():
    return {
        "profiles": [{"key": k, "name": v["name"], "commands": v["commands"]} for k, v in V.COMMAND_PROFILES.items()],
        "commands": {k: v for k, v in V.VENDOR_COMMANDS.items()},
    }


@router.get("/backups/devices")
def backup_devices(network: str = Query(default=""), network_id: int = Query(default=0)):
    """返回指定网络下的设备及采集状态（collected/pending），用于任务指定设备与补采。"""
    name = (network or "").strip()
    if not name and network_id:
        row = db.query_one("SELECT name FROM networks WHERE id = ?", (network_id,))
        name = row["name"] if row else ""
    if not name or not db.query_one("SELECT id FROM networks WHERE name = ?", (name,)):
        raise HTTPException(404, "网络不存在")
    return collector.list_collectable_devices(name)


def _task_ips_text(net_name: str, payload: dict[str, Any], existing: Any = "") -> str:
    try:
        if "device_ips" in payload:
            ips = collector.normalize_device_ips(net_name, payload.get("device_ips"))
        else:
            ips = collector.normalize_device_ips(net_name, existing)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return json.dumps(ips, ensure_ascii=False) if ips else ""


@router.get("/backups/tasks")
def list_backup_tasks():
    rows = db.query("SELECT * FROM backup_tasks ORDER BY id DESC")
    profiles = V.COMMAND_PROFILES
    for r in rows:
        r["profile_name"] = profiles.get(r.get("command_profile") or "", {}).get("name", r.get("command_profile"))
        r["device_ips"] = collector.parse_device_ips(r.get("device_ips") or "")
    return rows


@router.post("/backups/tasks")
def create_backup_task(payload: dict[str, Any] = Body(...)):
    net = db.query_one("SELECT * FROM networks WHERE id = ?", (payload.get("network_id"),))
    if not net:
        raise HTTPException(400, "请选择有效的网络")
    ips_text = _task_ips_text(net["name"], payload)
    tid = db.execute(
        """INSERT INTO backup_tasks(network_id, network_name, backup_type, schedule_time, interval_minutes,
           last_run, enabled, command_profile, device_ips) VALUES (?,?,?,?,?,?,?,?,?)""",
        (net["id"], net["name"], payload.get("backup_type", "manual"), payload.get("schedule_time", ""),
         int(payload.get("interval_minutes") or 0), "", 1 if payload.get("enabled", True) else 0,
         payload.get("command_profile") or "full_snapshot", ips_text),
    )
    row = db.query_one("SELECT * FROM backup_tasks WHERE id = ?", (tid,))
    if row:
        row["device_ips"] = collector.parse_device_ips(row.get("device_ips") or "")
    return row


@router.put("/backups/tasks/{tid}")
def update_backup_task(tid: int, payload: dict[str, Any] = Body(...)):
    old = db.query_one("SELECT * FROM backup_tasks WHERE id = ?", (tid,))
    if not old:
        raise HTTPException(404, "任务不存在")
    net = db.query_one("SELECT * FROM networks WHERE id = ?", (payload.get("network_id"),))
    net_name = net["name"] if net else ""
    existing_ips = old.get("device_ips") or ""
    if net_name and net_name != old.get("network_name"):
        existing_ips = ""  # 换网络后默认改为全部设备
    ips_text = _task_ips_text(net_name, payload, existing_ips) if net_name else ""
    db.execute(
        """UPDATE backup_tasks SET network_id=?, network_name=?, backup_type=?, schedule_time=?,
           interval_minutes=?, enabled=?, command_profile=?, device_ips=? WHERE id=?""",
        (net["id"] if net else 0, net_name, payload.get("backup_type", "manual"),
         payload.get("schedule_time", ""), int(payload.get("interval_minutes") or 0),
         1 if payload.get("enabled", True) else 0, payload.get("command_profile") or "full_snapshot",
         ips_text, tid),
    )
    return {"ok": True}


@router.delete("/backups/tasks/{tid}")
def delete_backup_task(tid: int):
    db.execute("DELETE FROM backup_tasks WHERE id = ?", (tid,))
    return {"ok": True}


@router.post("/backups/tasks/{tid}/run")
def run_backup_task(tid: int, payload: dict[str, Any] = Body(default={})):
    t = db.query_one("SELECT * FROM backup_tasks WHERE id = ?", (tid,))
    if not t:
        raise HTTPException(404, "任务不存在")
    if payload and payload.get("ips") is not None:
        try:
            ips = collector.normalize_device_ips(t["network_name"], payload.get("ips"))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    else:
        ips = collector.parse_device_ips(t.get("device_ips") or "")
    return _start_collect(t["network_name"], t.get("command_profile") or "full_snapshot",
                          ips or None, task_id_db=tid)


@router.post("/backups/run")
def run_backup_now(payload: dict[str, Any] = Body(...)):
    network = payload.get("network")
    if not network:
        raise HTTPException(400, "缺少网络名称")
    try:
        ips = collector.normalize_device_ips(network, payload.get("ips"))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _start_collect(network, payload.get("profile") or "full_snapshot", ips or None)


# ================= 本机托盘内部接口 =================
def _require_tray(request: Request) -> None:
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(403, "仅允许本机托盘调用")
    token = request.headers.get("x-netpivot-tray", "")
    if not token or token != tray_auth.read_token():
        raise HTTPException(403, "托盘令牌校验失败")


@router.get("/tray/networks")
def tray_networks(request: Request):
    _require_tray(request)
    rows = db.query("SELECT name FROM networks ORDER BY name")
    return {"networks": [r["name"] for r in rows if r.get("name")]}


@router.post("/tray/collect")
def tray_collect(request: Request, payload: dict[str, Any] = Body(default={})):
    """托盘菜单触发的采集：不指定 network 时采集全部网络。"""
    _require_tray(request)
    profile = payload.get("profile") or "full_snapshot"
    if profile not in V.COMMAND_PROFILES:
        raise HTTPException(400, f"未知命令模板: {profile}")
    network = (payload.get("network") or "").strip()
    if network:
        if not db.query_one("SELECT id FROM networks WHERE name = ?", (network,)):
            raise HTTPException(404, "网络不存在")
        networks = [network]
    else:
        networks = [r["name"] for r in db.query("SELECT name FROM networks ORDER BY name") if r.get("name")]
    started: list[dict[str, Any]] = []
    for net in networks:
        try:
            ips = collector.normalize_device_ips(net, payload.get("ips")) if payload.get("ips") else None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        started.append({"network": net, "task": _start_collect(net, profile, ips or None)})
    return {"count": len(started), "started": started}


def _start_collect(network: str, profile: str, ips: list[str] | None = None, task_id_db: int = 0) -> dict:
    if profile not in V.COMMAND_PROFILES:
        raise HTTPException(400, f"未知命令模板: {profile}")
    task = task_manager.create("collect", f"采集快照: {network}",
                               {"network": network, "profile": profile, "ips": ips})

    def _run():
        res = collector.run_collection(task.id, network, profile, ips, backup_task_id=task_id_db)
        if task_id_db:
            now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with db.session() as conn:
                conn.execute("UPDATE backup_tasks SET last_run = ? WHERE id = ?", (now, task_id_db))
        return res

    task_manager.run_async(task.id, _run)
    return {"task_id": task.id}


@router.get("/backups/logs")
def backup_logs(limit: int = 50):
    return db.query("SELECT * FROM backup_logs ORDER BY id DESC LIMIT ?", (limit,))


# ================= 任务 =================
@router.get("/tasks")
def list_tasks():
    return task_manager.list(50)


@router.get("/tasks/{task_id}")
def get_task(task_id: str):
    t = task_manager.get(task_id)
    if not t:
        raise HTTPException(404, "任务不存在")
    return t.to_dict()


# ================= 维护 =================
@router.post("/maintenance/clear-parsed")
def clear_parsed(payload: dict[str, Any] = Body(default={})):
    network = payload.get("network")
    with db.session() as conn:
        for table in ("device_assets", "lldp_neighbors", "arp_table", "mac_table",
                      "route_table", "interface_table", "stp_table"):
            if network:
                conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (network,))
            else:
                conn.execute(f"DELETE FROM {table}")
    audit.log("清理解析数据", network or "全部网络", "清除 device_assets/lldp/arp/mac/route/interface/stp 表数据")
    return {"ok": True}


@router.post("/maintenance/reset-config")
def reset_config(payload: dict[str, Any] = Body(default={})):
    with db.session() as conn:
        if payload.get("networks"):
            conn.execute("DELETE FROM backup_logs")
            conn.execute("DELETE FROM backup_tasks")
            conn.execute("DELETE FROM network_devices")
            conn.execute("DELETE FROM networks")
        if payload.get("devices"):
            conn.execute("DELETE FROM network_devices")
            conn.execute("DELETE FROM devices")
        if payload.get("credentials"):
            if not payload.get("devices"):
                conn.execute("UPDATE devices SET credential_id = NULL")
            conn.execute("DELETE FROM credentials")
    detail = f"网络={bool(payload.get('networks'))} 设备={bool(payload.get('devices'))} 凭证={bool(payload.get('credentials'))}"
    audit.log("重置配置数据", "系统维护", detail)
    return {"ok": True}


@router.post("/maintenance/import-legacy")
def import_legacy(payload: dict[str, Any] = Body(...)):
    """从 TopoNet 旧版数据库（db/global_config.db）导入凭证、网络与设备台账。"""
    base_dir = Path((payload.get("base_dir") or "").strip())
    old_db = base_dir / "db" / "global_config.db"
    if not old_db.exists():
        raise HTTPException(400, f"未找到旧版数据库: {old_db}")
    try:
        src = sqlite3.connect(f"file:{old_db.as_posix()}?mode=ro", uri=True)
        src.row_factory = sqlite3.Row
    except sqlite3.Error as exc:
        raise HTTPException(400, f"无法打开旧版数据库: {exc}") from exc

    def table_exists(name: str) -> bool:
        return src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None

    stats = {"credentials": 0, "networks": 0, "devices": 0, "links": 0, "wecom": False, "remote": False}
    try:
        cred_map: dict[int, int] = {}
        net_map: dict[int, int] = {}
        dev_map: dict[int, int] = {}
        with db.session() as conn:
            if table_exists("credentials"):
                for r in src.execute("SELECT * FROM credentials").fetchall():
                    d = dict(r)
                    row = conn.execute("SELECT id FROM credentials WHERE name = ?", (d.get("name"),)).fetchone()
                    if row:
                        cred_map[d["id"]] = row["id"]
                        continue
                    cur = conn.execute(
                        "INSERT INTO credentials(name, protocol, username, password, secret, description) VALUES (?,?,?,?,?,?)",
                        (d.get("name") or f"legacy-{d['id']}", d.get("protocol") or "telnet", d.get("username") or "",
                         d.get("password") or "", d.get("secret") or "", d.get("description") or ""),
                    )
                    cred_map[d["id"]] = cur.lastrowid
                    stats["credentials"] += 1
            if table_exists("networks"):
                for r in src.execute("SELECT * FROM networks").fetchall():
                    d = dict(r)
                    row = conn.execute("SELECT id FROM networks WHERE name = ?", (d.get("name"),)).fetchone()
                    if row:
                        net_map[d["id"]] = row["id"]
                        continue
                    cur = conn.execute("INSERT INTO networks(name, description) VALUES (?,?)",
                                       (d.get("name"), d.get("description") or "从 TopoNet 导入"))
                    net_map[d["id"]] = cur.lastrowid
                    stats["networks"] += 1
            if table_exists("devices"):
                cols = {r["name"] for r in src.execute("PRAGMA table_info(devices)")}
                has_type = "device_type" in cols
                has_lock = "is_locked" in cols
                for r in src.execute("SELECT * FROM devices").fetchall():
                    d = dict(r)
                    row = conn.execute("SELECT id FROM devices WHERE ip = ?", (d.get("ip"),)).fetchone()
                    if row:
                        dev_map[d["id"]] = row["id"]
                        continue
                    cred_id = cred_map.get(d.get("credential_id"))
                    dtype = (d.get("device_type") if has_type else None) or "access"
                    locked = (d.get("is_locked") if has_lock else 0) or 0
                    cur = conn.execute(
                        """INSERT INTO devices(name, ip, device_uid, vendor, credential_id, description, is_locked, device_type)
                           VALUES (?,?,?,?,?,?,?,?)""",
                        (d.get("name") or d.get("ip"), d.get("ip"), db.new_device_uid(),
                         d.get("vendor") or "huawei", cred_id, d.get("description") or "", locked, dtype),
                    )
                    dev_map[d["id"]] = cur.lastrowid
                    stats["devices"] += 1
            if table_exists("network_devices"):
                for r in src.execute("SELECT network_id, device_id FROM network_devices").fetchall():
                    nid = net_map.get(r["network_id"])
                    did = dev_map.get(r["device_id"])
                    if nid is None or did is None:
                        continue
                    cur = conn.execute("INSERT OR IGNORE INTO network_devices(network_id, device_id) VALUES (?,?)", (nid, did))
                    if cur.rowcount > 0:
                        stats["links"] += 1
            if table_exists("wecom_config"):
                row = src.execute("SELECT * FROM wecom_config WHERE id = 1").fetchone()
                if row:
                    w = dict(row)
                    conn.execute(
                        """INSERT INTO wecom_config(id, company_id, app_id, app_secret, enabled) VALUES (1,?,?,?,?)
                           ON CONFLICT(id) DO UPDATE SET company_id=excluded.company_id, app_id=excluded.app_id,
                           app_secret=excluded.app_secret, enabled=excluded.enabled""",
                        (w.get("company_id") or "", str(w.get("app_id") or ""), w.get("app_secret") or "",
                         1 if w.get("enabled") else 0),
                    )
                    stats["wecom"] = True
            if table_exists("remote_server"):
                row = src.execute("SELECT * FROM remote_server WHERE id = 1").fetchone()
                if row:
                    rs = dict(row)
                    conn.execute(
                        """INSERT INTO remote_server(id, name, host, ssh_port, username, password, private_key_path,
                           remote_topo_dir, enabled) VALUES (1,'default',?,?,?,?,?,?,?)
                           ON CONFLICT(id) DO UPDATE SET host=excluded.host, ssh_port=excluded.ssh_port,
                           username=excluded.username, password=excluded.password,
                           private_key_path=excluded.private_key_path, remote_topo_dir=excluded.remote_topo_dir,
                           enabled=excluded.enabled""",
                        (rs.get("host") or "", int(rs.get("ssh_port") or 22), rs.get("username") or "",
                         rs.get("password") or "", rs.get("private_key_path") or "",
                         rs.get("remote_topo_dir") or "/root/wecom/topo", 1 if rs.get("enabled") else 0),
                    )
                    stats["remote"] = True
    finally:
        src.close()
    audit.log("导入旧版数据", str(base_dir),
              f"网络 {stats['networks']} 设备 {stats['devices']} 凭证 {stats['credentials']} 链路 {stats['links']}")
    return {"ok": True, "stats": stats}
