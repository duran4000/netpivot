"""新手管理员初始化向导：引导从空项目逐步建立必要数据，并可一键加载脱敏演示数据。"""
from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any

from .. import db
from . import guard

DEMO_NETWORK = "DEMO"
DEMO_CIDR = "192.168.100.0/24"

_DEMO_CORE = """[DEMO-CORE]display version
Huawei Versatile Routing Platform Software
VRP (R) software, Version 5.160 (S5720 V200R019C10SPC500)
HUAWEI S5720-28X-SI uptime is 3 days, 1 hour, 2 minutes
[DEMO-CORE]display current-configuration
#
 sysname DEMO-CORE
#
interface GigabitEthernet0/0/1
 port link-type trunk
 port trunk allow-pass vlan 100
#
interface Vlanif100
 ip address 192.168.100.1 255.255.255.0
#
return
[DEMO-CORE]display lldp neighbor brief
Local Interface         Exptime(s) Neighbor Interface            Neighbor Device
-------------------------------------------------------------------------------------
GigabitEthernet0/0/1              110  Ethernet0/0/24             DEMO-ACCESS
[DEMO-CORE]display lldp neighbor
GigabitEthernet0/0/1 has 1 neighbors:

Neighbor index : 1
Chassis type   :macAddress
Chassis ID     :4827-c537-3de2
Port ID type   :interfaceName
Port ID        :Ethernet0/0/24
System name         :DEMO-ACCESS
System description  :Huawei Versatile Routing Platform Software
HUAWEI S5735-L24T4X
System capabilities supported   :bridge
Management address type  :ipV4
Management address       : 192.168.100.2
Expired time   :110s
[DEMO-CORE]display arp
IP ADDRESS      MAC ADDRESS    EXPIRE(M) TYPE INTERFACE      VPN-INSTANCE
192.168.100.50  00e0-fc00-0050         D-0  Vlanif100
192.168.100.2   4827-c537-3de2  20     D-0  GE0/0/1
[DEMO-CORE]display mac-address
00e0-fc00-0050 100/-        GE0/0/1        dynamic             120
[DEMO-CORE]display ip routing-table
Destination/Mask    Proto  Pre  Cost       Flags NextHop         Interface
      192.168.100.0/24 Direct 0    0            D   192.168.100.1    Vlanif100
[DEMO-CORE]display interface brief
Interface                   PHY   Protocol InUti OutUti   inErrors  outErrors
GigabitEthernet0/0/1        up    up       0.35%  0.42%          0          0
Vlanif100                   up    up       0.10%  0.10%          0          0
[DEMO-CORE]display interface description
Interface                     PHY     Protocol Description
GigabitEthernet0/0/1          up      up       to-access
[DEMO-CORE]display stp brief
 MSTID  Port                        Role  STP State     Protection
   0    GigabitEthernet0/0/1        DESI  FORWARDING    NONE
"""

_DEMO_ACCESS = """[DEMO-ACCESS]display version
Huawei Versatile Routing Platform Software
VRP (R) software, Version 5.160 (S5735 V200R019C10SPC500)
HUAWEI S5735-L24T4X uptime is 3 days, 1 hour
[DEMO-ACCESS]display current-configuration
#
 sysname DEMO-ACCESS
#
interface GigabitEthernet0/0/24
 port link-type trunk
 port trunk allow-pass vlan 100
#
interface GigabitEthernet0/0/5
 port link-type access
 port default vlan 100
#
interface Vlanif100
 ip address 192.168.100.2 255.255.255.0
#
return
[DEMO-ACCESS]display lldp neighbor brief
Local Interface         Exptime(s) Neighbor Interface            Neighbor Device
-------------------------------------------------------------------------------------
GigabitEthernet0/0/24              110  GigabitEthernet0/0/1      DEMO-CORE
[DEMO-ACCESS]display lldp neighbor
GigabitEthernet0/0/24 has 1 neighbors:

Neighbor index : 1
Chassis type   :macAddress
Chassis ID     :4827-c537-3de1
Port ID type   :interfaceName
Port ID        :GigabitEthernet0/0/1
System name         :DEMO-CORE
System description  :Huawei Versatile Routing Platform Software
HUAWEI S5720-28X-SI
System capabilities supported   :bridge
Management address type  :ipV4
Management address       : 192.168.100.1
Expired time   :110s
[DEMO-ACCESS]display arp
IP ADDRESS      MAC ADDRESS    EXPIRE(M) TYPE INTERFACE      VPN-INSTANCE
192.168.100.50  00e0-fc00-0050         D-0  GE0/0/5
192.168.100.1   4827-c537-3de1  20     D-0  GE0/0/24
[DEMO-ACCESS]display mac-address
00e0-fc00-0050 100/-        GE0/0/5        dynamic             120
[DEMO-ACCESS]display ip routing-table
Destination/Mask    Proto  Pre  Cost       Flags NextHop         Interface
      192.168.100.0/24 Direct 0    0            D   192.168.100.2    Vlanif100
[DEMO-ACCESS]display interface brief
Interface                   PHY   Protocol InUti OutUti   inErrors  outErrors
GigabitEthernet0/0/24       up    up       0.30%  0.35%          0          0
GigabitEthernet0/0/5        up    up       3.20%  1.10%          0          0
[DEMO-ACCESS]display interface description
Interface                     PHY     Protocol Description
GigabitEthernet0/0/24         up      up       to-core
GigabitEthernet0/0/5          up      up       to-pc
[DEMO-ACCESS]display stp brief
 MSTID  Port                        Role  STP State     Protection
   0    GigabitEthernet0/0/24        ROOT  FORWARDING    NONE
   0    GigabitEthernet0/0/5         DESI  FORWARDING    NONE
"""


def _scalar(sql: str, params: tuple = ()) -> int:
    try:
        row = db.query_one(sql, params)
        return int((row or {}).get("c") or 0)
    except Exception:  # noqa: BLE001
        return 0


def _count_snapshot_files(limit: int = 500) -> int:
    try:
        from ..core import sync

        root = sync.get_snapshot_root()
        if not root.exists():
            return 0
        count = 0
        for _ in root.rglob("*.txt"):
            count += 1
            if count >= limit:
                break
        return count
    except Exception:  # noqa: BLE001
        return 0


def status() -> dict[str, Any]:
    """汇总新手初始化进度与每一步状态（仅管理员可见）。"""
    from ..core import sync

    counts = {
        "credentials": _scalar("SELECT COUNT(*) AS c FROM credentials"),
        "networks": _scalar("SELECT COUNT(*) AS c FROM networks"),
        "devices": _scalar("SELECT COUNT(*) AS c FROM devices"),
        "assets": _scalar("SELECT COUNT(*) AS c FROM device_assets"),
        "subnets": _scalar("SELECT COUNT(*) AS c FROM ip_subnets"),
        "snapshot_files": _count_snapshot_files(),
    }
    try:
        snapshot_root = str(sync.get_snapshot_root())
    except Exception:  # noqa: BLE001
        snapshot_root = ""
    default_pwd = guard.default_admin_password_in_use()

    def step(key: str, title: str, description: str, done: bool, *, required: bool = True,
             tips: list[str] | None = None, actions: list[dict[str, str]] | None = None,
             optional: bool = False) -> dict[str, Any]:
        return {
            "key": key, "title": title, "description": description, "required": required,
            "optional": optional, "status": "done" if done else ("optional" if optional and not required else "pending"),
            "tips": tips or [], "actions": actions or [],
        }

    steps = [
        step("password", "修改默认管理员密码",
             "内置管理员 admin 默认密码为 netpivot。首次登录必须先改成符合安全规范的新密码，修改后需重新登录。",
             not default_pwd,
             tips=["至少 8 位，包含大写字母、小写字母、数字、特殊符号中的至少 3 类，不能包含用户名",
                   "入口：左下角用户名菜单 → 修改密码"],
             actions=[]),
        step("network", "创建一个网络",
             "网络是拓扑、快照、IPAM 与设备归属的逻辑分组，例如「办公网」「生产网」「数据中心」。",
             counts["networks"] > 0,
             tips=["路径：网络与设备 → 网络管理 → 新增网络", "网络名称建议简短且不含路径特殊字符"],
             actions=[{"label": "前往网络与设备", "route": "/devices"}]),
        step("snapshots", "准备设备快照",
             "快照是平台的解析数据源，支持三种方式：① 通过平台 SSH/Telnet 自动采集；② 手工放入快照目录；③ 一键加载演示数据先体验。",
             counts["snapshot_files"] > 0,
             tips=[f"当前快照根目录：{snapshot_root}",
                   "手工目录结构：快照根目录/网络名/批次目录/设备IP.txt",
                   "可先点击下方「一键加载演示数据」生成 DEMO 网络与两台模拟交换机快照，立即体验全部功能"],
             actions=[{"label": "快照管理", "route": "/snapshots"}, {"label": "采集中心", "route": "/collect"}]),
        step("parse", "解析快照生成资产数据",
             "解析后系统会自动生成设备资产、LLDP 拓扑、ARP/MAC、端口、路由、STP 数据，并记录变更与健康指标。",
             counts["assets"] > 0,
             tips=["路径：快照管理 → 解析全部最新快照", "解析完成后即可查看拓扑视图、端口面板、终端追踪与排障向导"],
             actions=[{"label": "前往快照管理", "route": "/snapshots"}, {"label": "查看拓扑视图", "route": "/topology"}]),
        step("collect_setup", "配置设备凭证与设备台账（自动采集需要）",
             "若要使用平台的定时采集功能，需要先录入登录凭证（SSH/Telnet 用户名、密码或 Enable）并把设备登记到网络中。",
             counts["credentials"] > 0 and counts["devices"] > 0,
             required=False, optional=True,
             tips=["凭证密码使用 AES-GCM 加密存储，接口仅显示掩码",
                   "设备需填写 IP、厂商（华为/H3C/思科/中兴/TP-Link/Linux）并绑定网络与凭证"],
             actions=[{"label": "配置凭证 / 网络 / 设备", "route": "/devices"}, {"label": "采集中心", "route": "/collect"}]),
        step("ipam", "配置 IP 地址管理（IPAM）",
             "配置业务网段与网关后，可自动对账快照观测到的在用 IP、检测冲突，并支持网络申请审批自动分配 IP。",
             counts["subnets"] > 0,
             required=False, optional=True,
             tips=["路径：IP 地址管理 → 新增网段（填写 CIDR、网关、VLAN）",
                   "支持 /20 ~ /30 网段，可按 C 段方块图查看真实占用状态"],
             actions=[{"label": "前往 IP 地址管理", "route": "/ipam"}]),
        step("security", "公网暴露安全加固（可选）",
             "若仅本机/内网使用可跳过；如需对公网或 Tailscale 开放，请配置 IP 白名单、限流、HTTPS 与公网模式。",
             False,
             required=False, optional=True,
             tips=["系统默认仅监听 127.0.0.1 与本机 Tailscale 地址，白名单默认 100.64.0.0/28",
                   "入口：系统维护 → 安全加固，可一键公网加固"],
             actions=[{"label": "打开安全加固", "route": "/system"}]),
        step("explore", "开始使用：拓扑 / 端口 / 终端 / 排障",
             "数据准备完成后，可从拓扑视图查看全网结构，用端口面板看真实端口占用，用终端追踪定位 IP/MAC 接入端口，用排障向导一键诊断。",
             counts["assets"] > 0,
             required=False, optional=True,
             tips=["Ctrl+K 全局命令面板可快速搜索 IP/MAC/设备/功能",
                   "网络与设备、快照、IPAM、告警、巡检报告均可在左侧菜单进入"],
             actions=[{"label": "拓扑视图", "route": "/topology"}, {"label": "端口面板", "route": "/ports"},
                      {"label": "排障向导", "route": "/diagnose"}]),
    ]

    required_steps = [s for s in steps if s["required"]]
    required_done = sum(1 for s in required_steps if s["status"] == "done")
    required_total = len(required_steps)
    percent = round(required_done / required_total * 100) if required_total else 100
    return {
        "initialized": required_done >= required_total,
        "progress": percent,
        "completed": required_done,
        "total": required_total,
        "counts": counts,
        "snapshot_root": snapshot_root,
        "demo_network": DEMO_NETWORK,
        "demo_exists": counts["snapshot_files"] > 0 and _scalar(
            "SELECT COUNT(*) AS c FROM device_assets WHERE network_name = ?", (DEMO_NETWORK,)
        ) > 0,
        "steps": steps,
    }


def ensure_demo_devices(network_name: str = DEMO_NETWORK) -> int:
    """确保演示设备已登记到设备台账并绑定到演示网络（幂等）。"""
    net_row = db.query_one("SELECT id FROM networks WHERE name = ?", (network_name,))
    if not net_row:
        return 0
    nid = net_row["id"]
    specs = [
        ("192.168.100.1", "DEMO-CORE", "huawei", "core", "演示核心交换机（由新手引导自动创建）"),
        ("192.168.100.2", "DEMO-ACCESS", "huawei", "access", "演示接入交换机（由新手引导自动创建）"),
    ]
    with db.session() as conn:
        for ip, name, vendor, dtype, desc in specs:
            row = conn.execute("SELECT id FROM devices WHERE ip = ?", (ip,)).fetchone()
            if row:
                did = row["id"]
            else:
                cur = conn.execute(
                    "INSERT INTO devices(name, ip, device_uid, vendor, description, device_type) VALUES (?,?,?,?,?,?)",
                    (name, ip, db.new_device_uid(), vendor, desc, dtype),
                )
                did = cur.lastrowid
            conn.execute("INSERT OR IGNORE INTO network_devices(network_id, device_id) VALUES (?,?)", (nid, did))
    return len(specs)


def seed_demo(operator: str = "system") -> dict[str, Any]:
    """生成脱敏演示数据：DEMO 网络 + 两台模拟华为交换机（台账 + 快照）+ 演示网段 + 已分配示例。"""
    from ..core import sync
    from . import ipam

    net = DEMO_NETWORK
    if not db.query_one("SELECT id FROM networks WHERE name = ?", (net,)):
        db.execute("INSERT INTO networks(name, description) VALUES (?, ?)", (net, "演示网络（由新手引导自动创建）"))
    ensure_demo_devices(net)
    root = sync.get_snapshot_root()
    batch = f"demo_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
    batch_dir: Path = root / net / batch
    batch_dir.mkdir(parents=True, exist_ok=True)
    (batch_dir / "192.168.100.1.txt").write_text(_DEMO_CORE, encoding="utf-8")
    (batch_dir / "192.168.100.2.txt").write_text(_DEMO_ACCESS, encoding="utf-8")

    res = sync.sync_snapshots(network=net)
    subnet = None
    try:
        subs = ipam.list_subnets(net)
        if not subs:
            subnet = ipam.create_subnet({
                "network_name": net, "name": "演示业务网段", "cidr": DEMO_CIDR,
                "gateway": "192.168.100.1", "vlan": "100", "purpose": "演示数据",
            }, operator=operator)
        else:
            subnet = subs[0]
    except Exception:  # noqa: BLE001
        subnet = None
    try:
        existing = db.query_one(
            "SELECT 1 AS ok FROM ip_addresses WHERE network_name = ? AND ip_address = ?",
            (net, "192.168.100.51"),
        )
        if not existing:
            ipam.allocate_ip(
                net, "192.168.100.51", mac_address="00e0-fc00-0051", hostname="DEMO-PC-51",
                owner="演示用户", org="演示部门", purpose="演示终端", source="manual", operator=operator,
            )
    except Exception:  # noqa: BLE001
        pass
    try:
        ipam.reconcile(net, operator=operator)
    except Exception:  # noqa: BLE001
        pass
    msg = (f"演示数据已生成：网络 {net}，设备台账 2 台，成功解析 {res.get('success', 0)}/{res.get('total', 0)} 台设备，"
           f"已创建 {DEMO_CIDR} 演示网段")
    return {
        "ok": True, "network": net, "success": res.get("success", 0), "failed": res.get("failed", 0),
        "subnet": (subnet or {}).get("cidr") or DEMO_CIDR,
        "snapshot_dir": str(batch_dir), "message": msg,
    }
