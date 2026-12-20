"""配置治理：基线合规检查、配置全文搜索、配置版本对比。"""
from __future__ import annotations

import difflib
import re
from pathlib import Path
from typing import Any

from .. import db
from ..core import parser, vendor as V
from ..core.sync import get_snapshot_root

# 基线规则：type=require 表示配置中应出现（未出现即违规）；forbid 表示不应出现（出现即违规）
BASELINE_RULES: list[dict[str, str]] = [
    {
        "key": "ntp", "label": "已配置 NTP 时间同步", "severity": "warning", "type": "require",
        "pattern": r"(?im)^\s*(ntp-service\s|ntp\s+(server|peer|source|unicast-server|enable)|sntp\s|ntp-service\s+source)",
        "hint": "建议配置统一的 NTP 服务器，保证日志与审计时间准确",
    },
    {
        "key": "loghost", "label": "已配置日志服务器", "severity": "warning", "type": "require",
        "pattern": r"(?im)^\s*(info-center\s+loghost|logging\s+(host\s+)?\d{1,3}\.|logging\s+server|loghost\s)",
        "hint": "建议配置日志服务器集中留存设备日志",
    },
    {
        "key": "stp", "label": "已启用生成树协议", "severity": "warning", "type": "require",
        "pattern": r"(?im)^\s*(stp\s+(enable|mode|region|root|edged-port)|spanning-tree\s|spanning-tree\s*$)",
        "hint": "二层网络建议启用 STP 防止环路",
    },
    {
        "key": "snmp_default_community", "label": "未使用默认 SNMP 团体字", "severity": "critical", "type": "forbid",
        "pattern": r"(?i)(snmp-agent\s+community\s+(read|cipher|simple)?\s*(public|private)\b|snmp-server\s+community\s+(public|private)\b)",
        "hint": "检测到默认团体字 public/private，存在安全风险，请更换为强团体字",
    },
    {
        "key": "telnet_enabled", "label": "未启用明文 Telnet 服务", "severity": "warning", "type": "forbid",
        "pattern": r"(?im)^\s*(telnet\s+server\s+enable|telnet\s+enable|transport\s+input\s+telnet)\b",
        "hint": "建议关闭 Telnet，改用 SSH 管理",
    },
    {
        "key": "plaintext_password", "label": "未配置明文密码", "severity": "critical", "type": "forbid",
        "pattern": r"(?im)^\s*(password\s+(simple|0)\s+\S+|set\s+authentication\s+password\s+simple\s+\S+)",
        "hint": "检测到明文密码配置，请改为加密存储",
    },
    {
        "key": "default_hostname", "label": "已修改默认主机名", "severity": "info", "type": "forbid",
        "pattern": r"(?im)^\s*(sysname|hostname)\s+(Huawei|H3C|Switch|SW|Router|Quidway|TP-Link|Ruijie|Quidway)\s*$",
        "hint": "设备仍使用默认主机名，建议按命名规范修改",
    },
]


def list_rules() -> list[dict[str, str]]:
    return [dict(r) for r in BASELINE_RULES]


def evaluate_config(config_text: str) -> dict[str, Any]:
    """按基线规则评估单台设备配置，返回得分与违规项。"""
    text = config_text or ""
    total = len(BASELINE_RULES)
    violations: list[dict[str, Any]] = []
    if not text.strip():
        return {"score": 0, "checked": total, "passed": 0, "violations": [
            {"key": "no_config", "label": "缺少配置文本", "severity": "warning",
             "hint": "未采集到设备配置，无法进行合规检查"}
        ]}
    for rule in BASELINE_RULES:
        hit = bool(re.search(rule["pattern"], text))
        ok = hit if rule["type"] == "require" else not hit
        if not ok:
            violations.append({
                "key": rule["key"], "label": rule["label"], "severity": rule["severity"],
                "hint": rule["hint"], "rule_type": rule["type"],
            })
    passed = total - len(violations)
    score = int(round(passed / total * 100)) if total else 100
    return {"score": score, "checked": total, "passed": passed, "violations": violations}


def _detect_vendor(config_text: str, fallback: str = "") -> str:
    try:
        return V.detect_vendor(config_text) or fallback or "huawei"
    except Exception:  # noqa: BLE001
        return fallback or "huawei"


def evaluate(network: str = "", keyword: str = "") -> dict[str, Any]:
    """评估配置合规情况；可按网络与主机名/IP 关键字过滤。"""
    sql = """SELECT c.network_name, c.device_ip, c.config_text, c.updated_at,
                    a.hostname, a.vendor, a.model
             FROM device_configs c
             LEFT JOIN device_assets a
               ON a.network_name = c.network_name AND a.device_ip = c.device_ip"""
    params: list[Any] = []
    if network:
        sql += " WHERE c.network_name = ?"
        params.append(network)
    sql += " ORDER BY c.network_name, c.device_ip"
    rows = db.query(sql, params)
    kw = (keyword or "").strip().lower()
    devices: list[dict[str, Any]] = []
    rule_fail: dict[str, int] = {r["key"]: 0 for r in BASELINE_RULES}
    for r in rows:
        host = r.get("hostname") or ""
        if kw and kw not in (r.get("device_ip") or "").lower() and kw not in host.lower() \
                and kw not in (r.get("network_name") or "").lower():
            continue
        cfg = r.get("config_text") or ""
        res = evaluate_config(cfg)
        for v in res["violations"]:
            if v["key"] in rule_fail:
                rule_fail[v["key"]] += 1
        devices.append({
            "network_name": r.get("network_name") or "",
            "device_ip": r.get("device_ip") or "",
            "hostname": host or r.get("device_ip") or "",
            "vendor": r.get("vendor") or _detect_vendor(cfg),
            "model": r.get("model") or "",
            "updated_at": r.get("updated_at") or "",
            "config_lines": len([x for x in cfg.splitlines() if x.strip()]),
            **res,
        })
    devices.sort(key=lambda d: (d["score"], d["network_name"], d["device_ip"]))
    total_violations = sum(len(d["violations"]) for d in devices)
    avg = round(sum(d["score"] for d in devices) / len(devices), 1) if devices else 0
    return {
        "network": network,
        "rules": list_rules(),
        "devices": devices,
        "summary": {
            "devices": len(devices),
            "average_score": avg,
            "compliant": sum(1 for d in devices if d["score"] >= 80),
            "violations": total_violations,
            "rule_failures": rule_fail,
        },
    }


def search_configs(q: str, network: str = "", limit: int = 100) -> dict[str, Any]:
    """在已入库的设备配置中逐行搜索关键字。"""
    query = (q or "").strip()
    if len(query) < 2:
        return {"query": query, "total": 0, "items": [], "truncated": False}
    sql = """SELECT c.network_name, c.device_ip, c.config_text, a.hostname
             FROM device_configs c
             LEFT JOIN device_assets a
               ON a.network_name = c.network_name AND a.device_ip = c.device_ip"""
    params: list[Any] = []
    if network:
        sql += " WHERE c.network_name = ?"
        params.append(network)
    sql += " ORDER BY c.network_name, c.device_ip"
    limit = max(1, min(int(limit or 100), 500))
    low = query.lower()
    items: list[dict[str, Any]] = []
    total = 0
    for r in db.query(sql, params):
        for idx, line in enumerate((r.get("config_text") or "").splitlines(), 1):
            if low in line.lower():
                total += 1
                if len(items) < limit:
                    items.append({
                        "network_name": r.get("network_name") or "",
                        "device_ip": r.get("device_ip") or "",
                        "hostname": r.get("hostname") or r.get("device_ip") or "",
                        "line_no": idx,
                        "line": line.strip()[:300],
                    })
    return {"query": query, "total": total, "items": items, "truncated": total > len(items)}


def _safe_batch(name: str) -> str:
    s = (name or "").strip()
    if not s or s in (".", "..") or Path(s).name != s or "/" in s or "\\" in s:
        raise ValueError("非法的快照批次名")
    return s


def _device_file(network: str, device_ip: str, batch: str) -> tuple[Path, str]:
    ip = (device_ip or "").strip()
    if not re.fullmatch(r"[0-9A-Za-z_.\-]+", ip):
        raise ValueError("非法的设备地址")
    net = (network or "").strip()
    if not net or Path(net).name != net:
        raise ValueError("非法的网络名")
    root = get_snapshot_root() / net / _safe_batch(batch)
    if not root.is_dir():
        raise ValueError("快照批次不存在")
    path = root / f"{ip}.txt"
    if not path.exists():
        raise ValueError("该设备在该批次没有快照文件")
    return path, ip


def _config_from_file(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="ignore")
    try:
        sections = parser.split_sections(text)
        cfg = sections.get("get_config") or ""
        if cfg.strip():
            return cfg
    except Exception:  # noqa: BLE001
        pass
    return text


def list_config_versions(network: str, device_ip: str) -> dict[str, Any]:
    """列出某设备在快照目录中的历史配置版本（按批次时间倒序）。"""
    net = (network or "").strip()
    ip = (device_ip or "").strip()
    if not net or Path(net).name != net:
        raise ValueError("非法的网络名")
    if not re.fullmatch(r"[0-9A-Za-z_.\-]+", ip):
        raise ValueError("非法的设备地址")
    net_dir = get_snapshot_root() / net
    items: list[dict[str, Any]] = []
    if net_dir.is_dir():
        for bdir in sorted([p for p in net_dir.iterdir() if p.is_dir()], key=lambda p: p.name, reverse=True):
            f = bdir / f"{ip}.txt"
            if not f.exists():
                continue
            cfg = _config_from_file(f)
            items.append({
                "batch": bdir.name,
                "updated_at": __import__("datetime").datetime.fromtimestamp(f.stat().st_mtime).strftime(
                    "%Y-%m-%d %H:%M:%S"),
                "lines": len([x for x in cfg.splitlines() if x.strip()]),
                "chars": len(cfg),
            })
    return {"network": net, "device_ip": ip, "versions": items}


def config_diff(network: str, device_ip: str, a: str, b: str) -> dict[str, Any]:
    """对比某设备两个快照批次的配置差异（unified diff）。"""
    path_a, _ = _device_file(network, device_ip, a)
    path_b, _ = _device_file(network, device_ip, b)
    cfg_a = _config_from_file(path_a)
    cfg_b = _config_from_file(path_b)
    diff_lines = list(difflib.unified_diff(
        cfg_a.splitlines(), cfg_b.splitlines(),
        fromfile=f"{a}", tofile=f"{b}", lineterm="", n=2,
    ))
    added = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))
    return {
        "network": network, "device_ip": device_ip, "a": a, "b": b,
        "added": added, "removed": removed, "changed": added + removed > 0,
        "unified": diff_lines[:2000], "truncated": len(diff_lines) > 2000,
    }
