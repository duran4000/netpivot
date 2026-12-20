"""NetPivot 后端自测：解析器、归一化、拓扑、分析与 API。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

# 在导入 netpivot 前指定独立测试数据目录
_TMP_DATA = tempfile.mkdtemp(prefix="netpivot_unittest_")
os.environ["NETPIVOT_DATA_DIR"] = _TMP_DATA
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from netpivot import db  # noqa: E402
from netpivot.core import parser, sync, topology, analysis  # noqa: E402
from netpivot.core import vendor as V  # noqa: E402
from netpivot.core.normalizer import (normalize_interface, normalize_mac, display_port, look_like_interface,  # noqa: E402
                                       build_interface_index, align_interface_name)


HUAWEI_SAMPLE = """[SW-CORE]display version
Huawei Versatile Routing Platform Software
VRP (R) software, Version 5.160 (S5720 V200R019C10SPC500)
HUAWEI S5720-28X-SI uptime is 10 days, 2 hours, 5 minutes
[SW-CORE]display current-configuration
#
 sysname SW-CORE
#
interface GigabitEthernet0/0/1
 port link-type trunk
 port trunk allow-pass vlan 10 20 to 30
#
interface GigabitEthernet0/0/2
 port link-type access
 port default vlan 10
#
return
[SW-CORE]display lldp neighbor brief
Local Interface         Exptime(s) Neighbor Interface            Neighbor Device
-------------------------------------------------------------------------------------
GigabitEthernet0/0/1              110  Ethernet0/0/48             SW-ACCESS-1
[SW-CORE]display lldp neighbor
GigabitEthernet0/0/1 has 1 neighbors:

Neighbor index : 1
Chassis type   :macAddress
Chassis ID     :4827-c537-3de1
Port ID type   :interfaceName
Port ID        :Ethernet0/0/48
System name         :SW-ACCESS-1
System description  :Huawei Versatile Routing Platform Software
HUAWEI S5735-L24T4X
System capabilities supported   :bridge
Management address type  :ipV4
Management address       : 192.168.1.2
Expired time   :110s
[SW-CORE]display arp
IP ADDRESS      MAC ADDRESS    EXPIRE(M) TYPE INTERFACE      VPN-INSTANCE
172.16.1.10     00e0-fc09-bcf9  20     D-0  GE0/0/2
                                       10
172.16.1.1      0046-4bcd-947b         I -  Vlanif10
[SW-CORE]display mac-address
00e0-fc09-bcf9 10/-           GE0/0/2        dynamic             120
[SW-CORE]display ip routing-table
Destination/Mask    Proto  Pre  Cost       Flags NextHop         Interface
      10.0.0.0/8    Static 60   0           RD   192.168.1.254   Vlanif10
      172.16.1.0/24 Direct 0    0            D   172.16.1.1      Vlanif10
[SW-CORE]display interface brief
Interface                   PHY   Protocol InUti OutUti   inErrors  outErrors
GigabitEthernet0/0/1        up    up       0.01%  0.01%          0          0
GigabitEthernet0/0/2        up    up       0.01%  0.01%          0          0
[SW-CORE]display interface description
Interface                     PHY     Protocol Description
GigabitEthernet0/0/1          up      up       to-access
GigabitEthernet0/0/2          up      up       to-host
[SW-CORE]display stp brief
 MSTID  Port                        Role  STP State     Protection
   0    GigabitEthernet0/0/1        ROOT  FORWARDING    NONE
   0    GigabitEthernet0/0/2        DESI  DISCARDING    NONE
"""

CISCO_SAMPLE = """Router#show version
Cisco IOS Software, C2960 Software, Version 15.0(2)SE, RELEASE SOFTWARE
cisco WS-C2960-24TT-L (PowerPC405) processor
Processor board ID FOC12345678
Router uptime is 3 days, 4 hours
Router#show lldp neighbors detail
------------------------------------------------
Local Intf: Gi0/1
Chassis id: 0011.2233.4455
Port id: Gi0/2
Port Description: uplink
System Name: SW-DIST
System Description: Cisco IOS Software
Management Addresses:
    IP: 10.0.0.2
------------------------------------------------
Router#show arp
Protocol  Address          Age (min)  Hardware Addr   Type   Interface
Internet  10.0.0.10               5   0011.2233.4455  ARPA   Gi0/1
Router#show mac address-table
          Mac Address Table
-------------------------------------------
Vlan    Mac Address       Type        Ports
----    -----------       --------    -----
   1    0011.2233.4455    DYNAMIC     Gi0/1
Router#show ip route
C    10.0.0.0/24 is directly connected, Gi0/1
S    192.168.0.0/16 [1/0] via 10.0.0.2
Router#show interfaces description
Interface                      Status         Protocol Description
Gi0/1                          up             up       uplink
"""


def login_ready_user(c, username: str, password: str, new_password: str = "NetPivot@2026!") -> dict:
    """登录测试用户；若被要求强制改密（管理员创建/重置/审批生成的初始密码），先改密再重新登录。"""
    r = c.post("/api/auth/login", json={"username": username, "password": password})
    data = r.json()
    token = data.get("token", "")
    if (data.get("user") or {}).get("must_change_password"):
        ch = c.post("/api/auth/change-password", headers={"Authorization": f"Bearer {token}"},
                    json={"old_password": password, "new_password": new_password})
        if ch.status_code != 200:
            raise AssertionError(f"初始密码改密失败: {ch.status_code} {ch.text}")
        r = c.post("/api/auth/login", json={"username": username, "password": new_password})
        token = r.json().get("token", "")
    return {"Authorization": f"Bearer {token}"}


class NormalizerTests(unittest.TestCase):
    def test_interface(self):
        self.assertEqual(normalize_interface("GigabitEthernet0/0/1"), "ge0/0/1")
        self.assertEqual(normalize_interface("Ten-GigabitEthernet1/2/1/6"), "xge1/2/1/6")
        self.assertEqual(normalize_interface("XGigabitEthernet0/0/4"), "xge0/0/4")
        self.assertEqual(normalize_interface("10GE1/0/1"), "xge1/0/1")
        self.assertEqual(normalize_interface("100GE1/0/1"), "hge1/0/1")
        self.assertEqual(normalize_interface("Ethernet0/0/1"), "eth0/0/1")
        self.assertEqual(normalize_interface("Dia0"), "dialer0")
        self.assertEqual(normalize_interface("Dialer0"), "dialer0")
        self.assertEqual(normalize_interface("Tun135"), "tunnel135")
        # 通用简写：Gi -> GE、Te -> XGE（TP-Link 接口表与华为 LLDP 对端接口名对齐）
        self.assertEqual(normalize_interface("Gi1/0/28"), "ge1/0/28")
        self.assertEqual(normalize_interface("GE1/0/28"), "ge1/0/28")
        self.assertEqual(normalize_interface("Te1/0/1"), "xge1/0/1")
        self.assertEqual(normalize_interface("Fa0/1"), "fe0/1")
        self.assertEqual(normalize_interface("Hu1/0/1"), "hge1/0/1")
        self.assertEqual(normalize_interface("Twe1/0/1"), "25ge1/0/1")
        self.assertEqual(normalize_interface("Fo1/0/1"), "fge1/0/1")
        self.assertEqual(normalize_interface("Vl10"), "vlan10")
        self.assertEqual(normalize_interface("gei_1/1"), "ge1/1")
        self.assertEqual(normalize_interface("xgei_1/1"), "xge1/1")

    def test_align_interface_name(self):
        """LLDP 端口写法应对齐到设备自身接口清单中的名称（与厂商无关）。"""
        index = build_interface_index(["Gi1/0/28", "Te1/0/25", "Vlanif10", "GigabitEthernet0/0/1"])
        self.assertEqual(align_interface_name("1/0/28", index), "Gi1/0/28")
        self.assertEqual(align_interface_name("GE1/0/28", index), "Gi1/0/28")
        self.assertEqual(align_interface_name("gi1/0/28", index), "Gi1/0/28")
        self.assertEqual(align_interface_name("1/0/25", index), "Te1/0/25")
        self.assertEqual(align_interface_name("GigabitEthernet0/0/1", index), "GigabitEthernet0/0/1")
        self.assertEqual(align_interface_name("9/0/9", index), "9/0/9")
        self.assertEqual(align_interface_name("Gi1/0/28", None), "Gi1/0/28")
        # 同一槽位存在多个不同接口时不按槽位对齐，避免误合并
        ambiguous = build_interface_index(["Gi1/0/1", "Te1/0/1"])
        self.assertEqual(align_interface_name("1/0/1", ambiguous), "1/0/1")
        self.assertTrue(look_like_interface("10GE2/0/2"))
        self.assertTrue(look_like_interface("100GE1/0/1"))
        self.assertFalse(look_like_interface("S/6"))

    def test_mac(self):
        self.assertEqual(normalize_mac("00E0-FC09-BCF9"), "00e0fc09bcf9")
        self.assertEqual(normalize_mac("00:11:22:33:44:55"), "001122334455")
        self.assertEqual(normalize_mac("bad"), "")

    def test_display_port(self):
        self.assertEqual(display_port("GigabitEthernet0/0/1"), "GE0/0/1")
        self.assertEqual(display_port("Ten-GigabitEthernet1/0/1"), "XGE1/0/1")
        self.assertEqual(display_port("HundredGigE1/0/1"), "HGE1/0/1")
        # 简写统一为标准缩写：Gi -> GE、Te -> XGE 等
        self.assertEqual(display_port("Gi1/0/28"), "GE1/0/28")
        self.assertEqual(display_port("GE1/0/28"), "GE1/0/28")
        self.assertEqual(display_port("Te1/0/25"), "XGE1/0/25")
        self.assertEqual(display_port("Fa0/1"), "FE0/1")
        self.assertEqual(display_port("Hu1/0/1"), "HGE1/0/1")
        self.assertEqual(display_port("Twe1/0/1"), "25GE1/0/1")
        self.assertEqual(display_port("gei_1/1"), "GE1/1")


class ParserTests(unittest.TestCase):
    def test_vendor_detection(self):
        self.assertEqual(V.detect_vendor(HUAWEI_SAMPLE), "huawei")
        self.assertEqual(V.detect_vendor(CISCO_SAMPLE), "cisco")
        self.assertEqual(V.detect_vendor("H3C Comware Software. Software Version 7.1\n<H3C>display version"), "h3c")
        self.assertEqual(V.detect_vendor("[ZTE]show version\nZTE ZXR10 5900E"), "zte")
        self.assertEqual(V.detect_vendor("TL-SG3428>show system-info"), "tplink")
        self.assertEqual(V.detect_vendor("$ uname -a\nLinux host 6.1.0 x86_64"), "linux")

    def test_parse_huawei(self):
        r = parser.parse_snapshot_text(HUAWEI_SAMPLE, "192.168.1.1", "TEST")
        self.assertEqual(r["asset"]["hostname"], "SW-CORE")
        self.assertEqual(r["asset"]["model"], "S5720-28X-SI")
        self.assertEqual(r["asset"]["software_version"], "V200R019C10SPC500")
        self.assertEqual(len(r["lldp"]), 1)
        n = r["lldp"][0]
        self.assertEqual(n["remote_device_name"], "SW-ACCESS-1")
        self.assertEqual(n["remote_interface"], "Ethernet0/0/48")
        self.assertEqual(n["remote_ip"], "192.168.1.2")
        self.assertEqual(n["remote_vendor_hint"], "huawei")
        self.assertEqual(n["remote_model_hint"], "S5735-L24T4X")
        self.assertEqual(len(r["arp"]), 2)
        mac = [x for x in r["arp"] if x["ip_address"] == "172.16.1.10"][0]
        self.assertEqual(mac["vlan"], "10")
        self.assertEqual(mac["type"], "Dynamic")
        self.assertEqual(mac["interface"], "GE0/0/2")
        self.assertEqual(len(r["mac"]), 1)
        self.assertEqual(r["mac"][0]["interface"], "GE0/0/2")
        self.assertEqual(r["mac"][0]["vlan"], "10")
        routes = {x["dest_network"]: x for x in r["route"]}
        self.assertEqual(routes["172.16.1.0"]["proto"], "Direct")
        self.assertEqual(routes["10.0.0.0"]["next_hop"], "192.168.1.254")
        ifaces = {x["name"]: x for x in r["interfaces"]}
        self.assertEqual(ifaces["GigabitEthernet0/0/1"]["mode"], "trunk")
        self.assertIn("20", ifaces["GigabitEthernet0/0/1"]["vlan"])
        self.assertEqual(ifaces["GigabitEthernet0/0/2"]["mode"], "access")
        self.assertEqual(ifaces["GigabitEthernet0/0/2"]["vlan"], "10")
        self.assertEqual(ifaces["GigabitEthernet0/0/2"]["description"], "to-host")
        self.assertEqual(len(r["stp"]), 2)
        self.assertEqual(r["stp"][1]["state"], "DISCARDING")

    def test_parse_tplink_lldp_slot_port_mapping(self):
        """TP-Link LLDP 本端接口 '1/0/28' 应映射为接口表中的 Gi1/0/28，避免拓扑把同一端口认成两个。"""
        sample = """TL-SW#show system-info
 Device Name          - TL-SW
 Device Module        - TL-SG3428
 Software Version     - 1.1.1
 Running Time         - 10 day
TL-SW#show lldp neighbor-information interface
LLDP Neighbor Information:

1/0/28:

Neighbor index 1:
        Chassis type:                           MAC address
        Chassis ID:                             A8:2B:CD:02:98:40
        Port ID type:                           Interface name
        Port ID:                                XGigabitEthernet0/0/1
        System name:                            XG-1L-S5335
        Management address type:                ipv4
        Management address:                     192.168.1.253
TL-SW#show interface status
Port        Status      Speed     Duplex    FlowCtrl    Active-Medium
 ----        ------      -----     ------    --------    -------------
 Gi1/0/28    LinkUp      1000M     Full      Disable     Copper
TL-SW#
"""
        r = parser.parse_snapshot_text(sample, "172.31.9.11", "T", "tplink")
        self.assertEqual(len(r["lldp"]), 1)
        self.assertEqual(r["lldp"][0]["local_interface"], "Gi1/0/28")
        self.assertEqual(r["lldp"][0]["remote_device_name"], "XG-1L-S5335")
        # 没有接口表时回退为 GE 前缀
        only_lldp = sample.split("TL-SW#show interface status")[0]
        r2 = parser.parse_snapshot_text(only_lldp, "172.31.9.12", "T", "tplink")
        self.assertEqual(r2["lldp"][0]["local_interface"], "GE1/0/28")

    def test_parse_arp_numeric_ge_interface(self):
        rows = parser.parse_arp_huawei("10.29.219.207   2cf0-5d46-540b        S/6             10GE2/0/2\n")
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["interface"], "10GE2/0/2")
        self.assertEqual(r["vlan"], "6")
        self.assertEqual(r["type"], "Static")
        self.assertEqual(r["vpn_instance"], "")

    def test_merge_lldp_dedup_abbreviated_ports(self):
        verbose = [{
            "local_interface": "XGigabitEthernet0/0/1", "remote_device_name": "TL-SW-1",
            "remote_interface": "GE1/0/28", "remote_ip": "10.0.0.2",
        }]
        brief = [
            {"local_interface": "XGE0/0/1", "remote_device_name": "TL-SW-1",
             "remote_interface": "GE1/0/28", "remote_ip": ""},
            {"local_interface": "XGE0/0/2", "remote_device_name": "TL-SW-2",
             "remote_interface": "GE1/0/28", "remote_ip": ""},
        ]
        merged = parser.merge_lldp(verbose, brief)
        # 简表中与详表缩写相同的接口应被去重，其余接口正常补充
        self.assertEqual([r["local_interface"] for r in merged],
                         ["XGigabitEthernet0/0/1", "XGE0/0/2"])

    def test_merge_interfaces_dedup_abbreviated(self):
        brief = {
            "gigabitethernet0/0/1": {
                "name": "GigabitEthernet0/0/1", "phy_status": "up", "proto_status": "up",
                "speed": "1000M", "duplex": "full", "description": "", "mode": "", "vlan": "",
                "in_util": 12.5, "out_util": 3.0, "in_errors": 0, "out_errors": 1,
            },
            "ge0/0/1": {
                "name": "ge0/0/1", "phy_status": "up", "proto_status": "up",
                "speed": "", "duplex": "", "description": "", "mode": "", "vlan": "",
                "in_util": 0, "out_util": 0, "in_errors": 0, "out_errors": 0,
            },
        }
        desc = {"ge0/0/1": "to-host", "ge0/0/2": "unused"}
        merged = parser.merge_interfaces(brief, desc, {}, {})
        names = sorted(x["name"] for x in merged)
        self.assertEqual(names, ["GigabitEthernet0/0/1", "ge0/0/2"])
        rec = next(x for x in merged if x["name"] == "GigabitEthernet0/0/1")
        self.assertEqual(rec["description"], "to-host")
        self.assertEqual(rec["in_util"], 12.5)
        self.assertEqual(rec["out_errors"], 1)

    def test_parse_cisco(self):
        r = parser.parse_snapshot_text(CISCO_SAMPLE, "10.0.0.1", "TEST")
        self.assertEqual(r["asset"]["hostname"], "Router")
        self.assertEqual(r["asset"]["model"], "WS-C2960-24TT-L")
        self.assertEqual(r["asset"]["serial_number"], "FOC12345678")
        self.assertEqual(len(r["lldp"]), 1)
        self.assertEqual(r["lldp"][0]["remote_device_name"], "SW-DIST")
        self.assertEqual(r["lldp"][0]["remote_ip"], "10.0.0.2")
        self.assertEqual(len(r["arp"]), 1)
        self.assertEqual(len(r["mac"]), 1)
        self.assertEqual(len(r["route"]), 2)
        self.assertEqual(r["interfaces"][0]["description"], "uplink")


class TopologyAndAnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db()
        with db.session() as conn:
            for table in ("device_assets", "lldp_neighbors", "arp_table", "mac_table",
                          "route_table", "interface_table", "stp_table"):
                conn.execute(f"DELETE FROM {table} WHERE network_name = 'T'")
            conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                            VALUES ('T','10.0.0.1','SW-CORE','Huawei','S5720')""")
            conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                            VALUES ('T','10.0.0.2','SW-ACCESS','Huawei','S5735')""")
            conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                            remote_device_name, remote_interface, remote_ip)
                            VALUES ('T','10.0.0.1','GigabitEthernet0/0/1','SW-ACCESS','Ethernet0/0/48','10.0.0.2')""")
            conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                            remote_device_name, remote_interface, remote_ip)
                            VALUES ('T','10.0.0.2','Ethernet0/0/48','SW-CORE','GigabitEthernet0/0/1','10.0.0.1')""")
            conn.execute("""INSERT INTO interface_table(network_name, device_ip, name, mode, vlan)
                            VALUES ('T','10.0.0.2','Ethernet0/0/48','trunk','10 20 to 30')""")
            conn.execute("""INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, interface, type, vlan)
                            VALUES ('T','10.0.0.1','192.168.1.50','00e0-fc09-bcf9','GE0/0/2','Dynamic','10')""")
            conn.execute("""INSERT INTO mac_table(network_name, device_ip, mac_address, vlan, interface, type)
                            VALUES ('T','10.0.0.2','00e0-fc09-bcf9','10','Ethernet0/0/10','dynamic')""")

    def test_build_graph_merges_mutual(self):
        g = topology.build_graph("T")
        self.assertEqual(g["stats"]["nodes"], 2)
        self.assertEqual(g["stats"]["edges"], 1)
        self.assertTrue(g["edges"][0]["mutual"])
        self.assertEqual(g["stats"]["mutualEdges"], 1)
        # 两个方向只产生一条边，端口取自两端
        e = g["edges"][0]
        ports = {e["sourcePort"], e["targetPort"]}
        self.assertIn("GigabitEthernet0/0/1", ports)
        self.assertIn("Ethernet0/0/48", ports)

    def test_build_graph_dedups_abbreviated_duplicate_links(self):
        net = "T_DUP"
        try:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                VALUES (?,'10.9.0.1','SW-A','Huawei','S5335')""", (net,))
                conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                VALUES (?,'10.9.0.2','SW-B','Huawei','S5335')""", (net,))
                # 同一物理链路在详表与简表中各出现一次，端口分别为长名与缩写
                for local, remote in (
                    ("XGigabitEthernet0/0/2", "GigabitEthernet0/0/4"),
                    ("XGE0/0/2", "GE0/0/4"),
                ):
                    conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                                    remote_device_name, remote_interface, remote_ip)
                                    VALUES (?,'10.9.0.1',?,'SW-B',?,'10.9.0.2')""", (net, local, remote))
                for local, remote in (
                    ("GigabitEthernet0/0/4", "XGigabitEthernet0/0/2"),
                    ("GE0/0/4", "XGE0/0/2"),
                ):
                    conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                                    remote_device_name, remote_interface, remote_ip)
                                    VALUES (?,'10.9.0.2',?,'SW-A',?,'10.9.0.1')""", (net, local, remote))
            g = topology.build_graph(net)
            self.assertEqual(g["stats"]["edges"], 1)
            self.assertEqual(g["stats"]["aggregatedPairs"], 0)
            e = g["edges"][0]
            self.assertTrue(e["mutual"])
            self.assertEqual(e["sourcePort"], "XGigabitEthernet0/0/2")
            self.assertEqual(e["targetPort"], "GigabitEthernet0/0/4")
        finally:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))

    def test_build_graph_dedups_tplink_slot_ports(self):
        """华为侧 GE1/0/28 与 TP-Link 侧 Gi1/0/28 应合并为同一条双向链路。"""
        net = "T_TPLINK_DUP"
        try:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                VALUES (?,'10.9.1.1','XG-1L-S5335','Huawei','S5335')""", (net,))
                conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                VALUES (?,'10.9.1.2','TL-SG3428-1L-TP1','TP-Link','TL-SG3428')""", (net,))
                conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                                remote_device_name, remote_interface, remote_ip)
                                VALUES (?,'10.9.1.1','XGigabitEthernet0/0/1','TL-SG3428-1L-TP1','GE1/0/28','10.9.1.2')""", (net,))
                conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                                remote_device_name, remote_interface, remote_ip)
                                VALUES (?,'10.9.1.2','Gi1/0/28','XG-1L-S5335','XGigabitEthernet0/0/1','192.168.1.253')""", (net,))
            g = topology.build_graph(net)
            self.assertEqual(g["stats"]["edges"], 1)
            self.assertEqual(g["stats"]["aggregatedPairs"], 0)
            e = g["edges"][0]
            self.assertTrue(e["mutual"])
            self.assertEqual(
                {normalize_interface(e["sourcePort"]), normalize_interface(e["targetPort"])},
                {"xge0/0/1", "ge1/0/28"},
            )
        finally:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))

    def test_mermaid_and_graphml(self):
        g = topology.build_graph("T")
        mm = topology.mermaid_source(g)
        self.assertTrue(mm.startswith("```mermaid\n%%{init:"))
        self.assertIn("flowchart TD", mm)
        self.assertIn("GE0/0/1 -- Eth0/0/48", mm)
        gl = topology.graphml(g)
        self.assertIn("<graphml", gl)
        self.assertIn("<node id=", gl)
        self.assertIn("<edge ", gl)

    def test_terminal_and_vlan(self):
        res = analysis.find_terminal("192.168.1.50", "T")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["type"], "L2_Access")
        self.assertEqual(res[0]["interface"], "Ethernet0/0/10")
        self.assertTrue(res[0]["is_edge"])
        self.assertFalse(res[0]["is_uplink"])
        self.assertEqual(res[0]["gateway_ip"], "10.0.0.1")
        v = analysis.vlan_distribution("T", 25)
        self.assertEqual(v["devices"], ["10.0.0.2"])

    def test_terminal_unmanaged_neighbor_edge_ranking(self):
        net = "T_UNM"
        try:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors", "arp_table", "mac_table", "interface_table"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                VALUES (?,'10.8.0.1','CORE-SW','Huawei','S5720')""", (net,))
                conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                VALUES (?,'10.8.0.2','ACCESS-SW','Huawei','S5735')""", (net,))
                # 核心与接入交换机互联（纳管对端），接入交换机 0/0/8 下联未纳管设备
                conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface, remote_device_name, remote_interface, remote_ip)
                                VALUES (?,'10.8.0.1','GigabitEthernet0/0/1','ACCESS-SW','GigabitEthernet0/0/24','10.8.0.2')""", (net,))
                conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface, remote_device_name, remote_interface, remote_ip)
                                VALUES (?,'10.8.0.2','GigabitEthernet0/0/24','CORE-SW','GigabitEthernet0/0/1','10.8.0.1')""", (net,))
                conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface, remote_device_name, remote_interface, remote_ip)
                                VALUES (?,'10.8.0.2','GigabitEthernet0/0/8','UNMANAGED-SWITCH','GE0/0/1','')""", (net,))
                conn.execute("""INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface, type)
                                VALUES (?,'10.8.0.1','10.8.0.50','2cf0-5d46-540b','6','GigabitEthernet0/0/1','Static')""", (net,))
                conn.execute("""INSERT INTO mac_table(network_name, device_ip, mac_address, vlan, interface, type)
                                VALUES (?,'10.8.0.1','2cf0-5d46-540b','6','GigabitEthernet0/0/1','dynamic')""", (net,))
                conn.execute("""INSERT INTO mac_table(network_name, device_ip, mac_address, vlan, interface, type)
                                VALUES (?,'10.8.0.2','2cf0-5d46-540b','6','GigabitEthernet0/0/8','dynamic')""", (net,))
            res = analysis.find_terminal("10.8.0.50", net)
            self.assertEqual(len(res), 2)
            top = res[0]
            # 下联未纳管设备的端口应排在上联端口之前，并标记为对端未纳管
            self.assertEqual(top["switch_name"], "ACCESS-SW")
            self.assertEqual(top["edge_kind"], "unmanaged")
            self.assertTrue(top["is_edge"])
            self.assertEqual(top["neighbor_device"], "UNMANAGED-SWITCH")
            self.assertEqual(top["neighbor_interface"], "GE0/0/1")
            self.assertFalse(top["neighbor_managed"])
            self.assertEqual(top["topology_depth"], 1)
            self.assertEqual(top["hop_distance"], 1)
            up = res[1]
            self.assertEqual(up["edge_kind"], "uplink")
            self.assertFalse(up["is_edge"])
            self.assertTrue(up["neighbor_managed"])
            self.assertEqual(up["neighbor_device"], "ACCESS-SW")
        finally:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors", "arp_table", "mac_table"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))

    def test_terminal_prefers_deeper_switch_in_disconnected_component(self):
        net = "T_TOPO"
        try:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors", "arp_table", "mac_table"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                # 网关分量：CORE 单独一台；另一分量：AGG 下挂 EDGE 与 SUBA（LLDP 未与网关连通）
                for ip, host in (("10.6.0.1", "CORE-GW"), ("10.6.0.2", "AGG-HJ"),
                                 ("10.6.0.3", "EDGE-4L"), ("10.6.0.4", "SUBA-1L")):
                    conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                    VALUES (?,?,?,'Huawei','S5335')""", (net, ip, host))
                for dev, local, rname, rport, rip in (
                    ("10.6.0.2", "GigabitEthernet0/0/1", "EDGE-4L", "GigabitEthernet0/0/1", "10.6.0.3"),
                    ("10.6.0.2", "GigabitEthernet0/0/2", "SUBA-1L", "GigabitEthernet0/0/1", "10.6.0.4"),
                    ("10.6.0.3", "GigabitEthernet0/0/1", "AGG-HJ", "GigabitEthernet0/0/1", "10.6.0.2"),
                    # 网关端口下联外部未纳管设备
                    ("10.6.0.1", "GigabitEthernet0/0/9", "EXT-6300", "gei_6/3", "193.2.5.254"),
                    # 接入交换机下联未纳管接入设备
                    ("10.6.0.3", "GigabitEthernet0/0/9", "UNM-TP", "GE1/0/28", "10.6.9.46"),
                ):
                    conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                                    remote_device_name, remote_interface, remote_ip)
                                    VALUES (?,?,?,?,?,?)""", (net, dev, local, rname, rport, rip))
                conn.execute("""INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address,
                                vlan, interface, type) VALUES (?,'10.6.0.1','10.6.0.50','2cf0-5d46-540b','6',
                                'GigabitEthernet0/0/9','Static')""", (net,))
                conn.execute("""INSERT INTO mac_table(network_name, device_ip, mac_address, vlan, interface, type)
                                VALUES (?,'10.6.0.1','2cf0-5d46-540b','6','GigabitEthernet0/0/9','dynamic')""", (net,))
                conn.execute("""INSERT INTO mac_table(network_name, device_ip, mac_address, vlan, interface, type)
                                VALUES (?,'10.6.0.3','2cf0-5d46-540b','6','GigabitEthernet0/0/9','static')""", (net,))
            res = analysis.find_terminal("10.6.0.50", net)
            self.assertEqual(len(res), 2)
            top = res[0]
            # 另一分量中层级更深的接入交换机（EDGE-4L）应优先于网关本机命中的下联端口
            self.assertEqual(top["switch_name"], "EDGE-4L")
            self.assertEqual(top["interface"], "GigabitEthernet0/0/9")
            self.assertEqual(top["edge_kind"], "unmanaged")
            self.assertEqual(top["topology_depth"], 1)
            self.assertIsNone(top["hop_distance"])
            second = res[1]
            self.assertEqual(second["switch_name"], "CORE-GW")
            self.assertEqual(second["topology_depth"], 0)
            self.assertTrue(second["gateway_port_match"])
        finally:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors", "arp_table", "mac_table"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))

    def test_audit(self):
        a = analysis.audit("T")
        self.assertEqual(a["summary"]["bridges"], 1)
        self.assertEqual(a["summary"]["redundantPairs"], 0)
        self.assertEqual(a["summary"]["cycles"], 0)


class ApiSmokeTests(unittest.TestCase):
    def test_api_flow(self):
        from fastapi.testclient import TestClient
        from netpivot.app import app

        with TestClient(app) as c:
            # 未登录访问业务接口应返回 401，健康检查保持公开
            self.assertEqual(c.get("/api/overview").status_code, 401)
            self.assertTrue(c.get("/api/health").json()["ok"])
            login = c.post("/api/auth/login", json={"username": "admin", "password": "netpivot"})
            self.assertEqual(login.status_code, 200)
            h = {"Authorization": f"Bearer {login.json()['token']}"}

            r = c.post("/api/networks", json={"name": "UT", "description": "unit"}, headers=h)
            self.assertEqual(r.status_code, 200)
            nid = r.json()["id"]
            r = c.post("/api/credentials", json={"name": "ut-cred", "protocol": "ssh", "username": "admin", "password": "x"}, headers=h)
            self.assertEqual(r.status_code, 200)
            cid = r.json()["id"]
            r = c.post("/api/devices", json={
                "name": "UT-SW", "ip": "10.9.9.9", "vendor": "huawei",
                "credential_id": cid, "network_ids": [nid], "device_type": "core",
            }, headers=h)
            self.assertEqual(r.status_code, 200)
            did = r.json()["id"]
            devices = c.get(f"/api/devices?network_id={nid}", headers=h).json()
            self.assertEqual(len(devices), 1)
            self.assertEqual(devices[0]["networks"][0]["name"], "UT")
            self.assertEqual(c.put(f"/api/devices/{did}", json={
                "name": "UT-SW2", "ip": "10.9.9.9", "vendor": "huawei", "credential_id": cid,
                "network_ids": [nid], "device_type": "aggregation",
            }, headers=h).status_code, 200)
            self.assertEqual(c.delete(f"/api/devices/{did}", headers=h).status_code, 200)
            self.assertEqual(c.delete(f"/api/networks/{nid}", headers=h).status_code, 200)
            self.assertEqual(c.delete(f"/api/credentials/{cid}", headers=h).status_code, 200)

            # 拓扑接口对空网络返回空图
            r = c.get("/api/topology/NOT_EXIST", headers=h)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["stats"]["nodes"], 0)
            self.assertEqual(c.get("/api/analysis/inventory", headers=h).status_code, 200)
            self.assertEqual(c.get("/api/settings", headers=h).status_code, 200)


@unittest.skip("旧单角色认证流程已由 AuthWorkflowTests 替代")
class AuthTests(unittest.TestCase):
    def test_auth_flow(self):
        from fastapi.testclient import TestClient
        from netpivot.app import app

        with TestClient(app) as c:
            # 默认管理员 admin / netpivot 可登录
            r = c.post("/api/auth/login", json={"username": "admin", "password": "netpivot"})
            self.assertEqual(r.status_code, 200)
            admin_token = r.json()["token"]
            self.assertEqual(r.json()["user"]["role"], "admin")
            ah = {"Authorization": f"Bearer {admin_token}"}
            self.assertEqual(c.get("/api/auth/me", headers=ah).json()["username"], "admin")

            # 登录失败
            self.assertEqual(c.post("/api/auth/login", json={"username": "admin", "password": "wrong"}).status_code, 400)

            # 注册普通用户
            r = c.post("/api/auth/register", json={"username": "ut_reg_user", "password": "pass1234"})
            if r.status_code == 400 and "已存在" in r.text:
                # 上次运行残留，管理员清理后重试
                users = c.get("/api/auth/users", headers=ah).json()
                for u in users:
                    if u["username"] == "ut_reg_user":
                        c.delete(f"/api/auth/users/{u['id']}", headers=ah)
                r = c.post("/api/auth/register", json={"username": "ut_reg_user", "password": "pass1234"})
            self.assertEqual(r.status_code, 200)
            user_token = r.json()["token"]
            user_id = r.json()["user"]["id"]
            uh = {"Authorization": f"Bearer {user_token}"}
            self.assertEqual(r.json()["user"]["role"], "user")
            self.assertEqual(c.get("/api/auth/me", headers=uh).json()["username"], "ut_reg_user")

            # 普通用户无权管理用户，但可访问业务接口
            self.assertEqual(c.get("/api/auth/users", headers=uh).status_code, 403)
            self.assertEqual(c.get("/api/topology/NOT_EXIST", headers=uh).status_code, 200)

            # 管理员可查看用户、创建、修改、禁用、删除
            users = c.get("/api/auth/users", headers=ah).json()
            self.assertTrue(any(u["username"] == "ut_reg_user" for u in users))
            r = c.post("/api/auth/users", json={"username": "ut_admin_created", "password": "init1234", "role": "user", "enabled": True}, headers=ah)
            if r.status_code == 400:
                for u in users:
                    if u["username"] == "ut_admin_created":
                        c.delete(f"/api/auth/users/{u['id']}", headers=ah)
                r = c.post("/api/auth/users", json={"username": "ut_admin_created", "password": "init1234", "role": "user", "enabled": True}, headers=ah)
            self.assertEqual(r.status_code, 200)
            created_id = r.json()["id"]
            # 修改密码 + 校验原密码
            self.assertEqual(c.post("/api/auth/change-password", json={"old_password": "bad", "new_password": "newpass123"}, headers=uh).status_code, 400)
            self.assertEqual(c.post("/api/auth/change-password", json={"old_password": "pass1234", "new_password": "newpass123"}, headers=uh).status_code, 200)
            # 改密后旧 token 失效，新密码可登录
            self.assertEqual(c.get("/api/auth/me", headers=uh).status_code, 401)
            r = c.post("/api/auth/login", json={"username": "ut_reg_user", "password": "newpass123"})
            self.assertEqual(r.status_code, 200)
            uh = {"Authorization": f"Bearer {r.json()['token']}"}
            # 管理员禁用该用户后无法登录
            self.assertEqual(c.put(f"/api/auth/users/{user_id}", json={"enabled": False}, headers=ah).status_code, 200)
            self.assertEqual(c.post("/api/auth/login", json={"username": "ut_reg_user", "password": "newpass123"}).status_code, 400)
            # 清理
            self.assertEqual(c.delete(f"/api/auth/users/{created_id}", headers=ah).status_code, 200)
            self.assertEqual(c.delete(f"/api/auth/users/{user_id}", headers=ah).status_code, 200)
            # 不能删除当前登录管理员
            admin_me = c.get("/api/auth/me", headers=ah).json()
            self.assertEqual(c.delete(f"/api/auth/users/{admin_me['id']}", headers=ah).status_code, 400)
            # 退出登录后令牌失效
            self.assertEqual(c.post("/api/auth/logout", headers=ah).status_code, 200)
            self.assertEqual(c.get("/api/auth/me", headers=ah).status_code, 401)


class AuthWorkflowTests(unittest.TestCase):
    def _admin(self, c):
        r = c.post("/api/auth/login", json={"username": "admin", "password": "netpivot"})
        self.assertEqual(r.status_code, 200, r.text)
        return {"Authorization": f"Bearer {r.json()['token']}"}

    def _suffix(self):
        import secrets

        return str(secrets.randbelow(90000000) + 10000000)

    def _register(self, c, username, phone, role, wecom_account="wx_test"):
        return c.post("/api/auth/register", json={
            "username": username, "name": "测试人员", "phone": phone, "org": "测试单位",
            "role": role, "wecom_account": wecom_account, "reason": "自动化测试",
        })

    def _approve(self, c, ah, rid, channel="sms"):
        return c.post(f"/api/auth/registration-requests/{rid}/approve",
                      json={"channel": channel, "origin": "http://127.0.0.1:8800"}, headers=ah)

    def test_registration_approval_and_maintainer_permissions(self):
        from fastapi.testclient import TestClient
        from netpivot.app import app

        with TestClient(app) as c:
            ah = self._admin(c)
            s = self._suffix()
            uname = f"ut_m_{s}"
            phone = f"13{s}"
            # 提交注册申请
            r = self._register(c, uname, phone, "maintainer")
            self.assertEqual(r.status_code, 200, r.text)
            rid = r.json()["request_id"]
            self.assertEqual(r.json()["request"]["status"], "pending")
            # 审批前无法登录
            self.assertEqual(c.post("/api/auth/login", json={"username": uname, "password": "whatever"}).status_code, 400)
            # 重复待审批用户名被拒
            self.assertEqual(self._register(c, uname, "13900000001", "maintainer").status_code, 400)
            # 管理员查看待审批列表
            reqs = c.get("/api/auth/registration-requests?status=pending", headers=ah).json()
            self.assertTrue(any(x["id"] == rid for x in reqs))
            # 审批通过：创建账号 + 随机密码（短信网关未配置时 delivery 失败，但密码返回给管理员）
            r = self._approve(c, ah, rid, channel="sms")
            self.assertEqual(r.status_code, 200, r.text)
            data = r.json()
            pwd = data["password"]
            uid = data["user"]["id"]
            self.assertEqual(data["user"]["role"], "maintainer")
            self.assertGreaterEqual(len(pwd), 10)
            self.assertFalse(data["delivery"]["ok"])
            # 重复审批被拒
            self.assertEqual(self._approve(c, ah, rid).status_code, 400)
            # 用随机密码登录（首次登录会被要求改密，helper 自动完成改密）
            uh = login_ready_user(c, uname, pwd)
            # 维护人员：只读与排障查询可用
            self.assertEqual(c.get("/api/overview", headers=uh).status_code, 200)
            self.assertEqual(c.get("/api/topology/NOT_EXIST", headers=uh).status_code, 200)
            self.assertEqual(c.get("/api/analysis/inventory", headers=uh).status_code, 200)
            self.assertEqual(c.get("/api/snapshots/tree", headers=uh).status_code, 200)
            self.assertEqual(c.get("/api/backups/tasks", headers=uh).status_code, 200)
            # 维护人员：管理/设置/凭证/采集执行/申请 全部禁止
            self.assertEqual(c.post("/api/networks", json={"name": "X"}, headers=uh).status_code, 403)
            self.assertEqual(c.post("/api/devices", json={"ip": "1.1.1.1"}, headers=uh).status_code, 403)
            self.assertEqual(c.get("/api/credentials", headers=uh).status_code, 403)
            self.assertEqual(c.get("/api/settings", headers=uh).status_code, 403)
            self.assertEqual(c.get("/api/auth/users", headers=uh).status_code, 403)
            self.assertEqual(c.post("/api/backups/run", json={"network": "OA"}, headers=uh).status_code, 403)
            self.assertEqual(c.post("/api/snapshots/parse", json={}, headers=uh).status_code, 403)
            self.assertEqual(c.post("/api/requests", json={}, headers=uh).status_code, 403)
            self.assertEqual(c.get("/api/requests/mine", headers=uh).status_code, 403)
            # 清理
            self.assertEqual(c.delete(f"/api/auth/users/{uid}", headers=ah).status_code, 200)

    def test_registration_reject(self):
        from fastapi.testclient import TestClient
        from netpivot.app import app

        with TestClient(app) as c:
            ah = self._admin(c)
            s = self._suffix()
            uname = f"ut_rej_{s}"
            r = self._register(c, uname, f"13{s}", "requester")
            rid = r.json()["request_id"]
            r = c.post(f"/api/auth/registration-requests/{rid}/reject", json={"note": "信息不完整"}, headers=ah)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["request"]["status"], "rejected")
            self.assertEqual(self._approve(c, ah, rid).status_code, 400)
            self.assertEqual(c.post("/api/auth/login", json={"username": uname, "password": "x"}).status_code, 400)

    def test_requester_network_requests_flow(self):
        from fastapi.testclient import TestClient
        from netpivot.app import app

        with TestClient(app) as c:
            ah = self._admin(c)
            s = self._suffix()
            uname = f"ut_r_{s}"
            r = self._register(c, uname, f"13{s}", "requester")
            rid = r.json()["request_id"]
            r = self._approve(c, ah, rid, channel="wecom")
            self.assertEqual(r.status_code, 200, r.text)
            pwd = r.json()["password"]
            uid = r.json()["user"]["id"]
            uh = login_ready_user(c, uname, pwd)
            net_name = f"UTREQ_{s}"
            self.assertEqual(c.post("/api/networks", json={"name": net_name, "description": "test"}, headers=ah).status_code, 200)
            nets = c.get("/api/networks", headers=ah).json()
            net_id = next(n["id"] for n in nets if n["name"] == net_name)
            try:
                # 申请角色无权访问总览/拓扑/设置等
                self.assertEqual(c.get("/api/overview", headers=uh).status_code, 403)
                self.assertEqual(c.get("/api/topology/NOT_EXIST", headers=uh).status_code, 403)
                self.assertEqual(c.get("/api/auth/users", headers=uh).status_code, 403)
                # 空闲 IP 推荐
                r = c.get(f"/api/requests/free-ips?network={net_name}&subnet=192.168.50.0/29&count=3", headers=uh)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["free_ips"][:3], ["192.168.50.1", "192.168.50.2", "192.168.50.3"])
                # 参数校验
                self.assertEqual(c.post("/api/requests", json={"request_type": "bind_ip_mac", "network_name": net_name, "purpose": "x", "ip_address": "192.168.50.10"}, headers=uh).status_code, 400)
                # 提交分配空闲 IP 申请
                r = c.post("/api/requests", json={
                    "request_type": "allocate_ip", "network_name": net_name,
                    "subnet": "192.168.50.0/29", "quantity": 2, "purpose": "新服务器上线",
                }, headers=uh)
                self.assertEqual(r.status_code, 200, r.text)
                req_id = r.json()["request"]["id"]
                # 提交绑定/解绑申请
                r2 = c.post("/api/requests", json={
                    "request_type": "bind_ip_mac", "network_name": net_name,
                    "ip_address": "192.168.50.6", "mac_address": "00:e0:fc:09:bc:f9", "purpose": "绑定测试",
                }, headers=uh)
                self.assertEqual(r2.status_code, 200, r2.text)
                # 我的申请
                mine = c.get("/api/requests/mine", headers=uh).json()
                self.assertTrue(any(x["id"] == req_id for x in mine))
                self.assertTrue(all(x["requester_id"] == uid for x in mine))
                # 申请角色不能查看全部或审批
                self.assertEqual(c.get("/api/requests", headers=uh).status_code, 403)
                self.assertEqual(c.patch(f"/api/requests/{req_id}", json={"action": "approve"}, headers=uh).status_code, 403)
                # 管理员可查看全部并审批
                all_reqs = c.get("/api/requests", headers=ah).json()
                self.assertTrue(any(x["id"] == req_id for x in all_reqs))
                r = c.patch(f"/api/requests/{req_id}", json={"action": "approve", "assigned_ip": "192.168.50.3", "note": "已分配"}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["request"]["status"], "approved")
                self.assertEqual(r.json()["request"]["ip_address"], "192.168.50.3")
                self.assertEqual(c.patch(f"/api/requests/{req_id}", json={"action": "reject"}, headers=ah).status_code, 400)
                mine = c.get("/api/requests/mine", headers=uh).json()
                self.assertEqual(next(x for x in mine if x["id"] == req_id)["status"], "approved")
            finally:
                c.delete(f"/api/auth/users/{uid}", headers=ah)
                c.delete(f"/api/networks/{net_id}", headers=ah)

    def test_admin_limits_password_policy_and_disable(self):
        from fastapi.testclient import TestClient
        from netpivot.app import app

        with TestClient(app) as c:
            ah = self._admin(c)
            s = self._suffix()
            admin_me = c.get("/api/auth/me", headers=ah).json()
            # 内置 admin 不可降级/禁用/删除
            self.assertEqual(c.put(f"/api/auth/users/{admin_me['id']}", json={"role": "maintainer"}, headers=ah).status_code, 400)
            self.assertEqual(c.put(f"/api/auth/users/{admin_me['id']}", json={"enabled": False}, headers=ah).status_code, 400)
            self.assertEqual(c.delete(f"/api/auth/users/{admin_me['id']}", headers=ah).status_code, 400)
            # 最多一名额外管理员
            uname1 = f"ut_a1_{s}"
            uname2 = f"ut_a2_{s}"
            r = c.post("/api/auth/users", json={"username": uname1, "role": "admin", "enabled": True}, headers=ah)
            self.assertEqual(r.status_code, 200, r.text)
            uid1 = r.json()["user"]["id"]
            self.assertTrue(r.json()["generated_password"])
            r = c.post("/api/auth/users", json={"username": uname2, "role": "admin", "enabled": True}, headers=ah)
            self.assertEqual(r.status_code, 400)
            self.assertIn("管理员", r.json()["detail"])
            # 降级后可以再设另一名管理员
            self.assertEqual(c.put(f"/api/auth/users/{uid1}", json={"role": "maintainer"}, headers=ah).status_code, 200)
            r = c.post("/api/auth/users", json={"username": uname2, "role": "admin", "enabled": True}, headers=ah)
            self.assertEqual(r.status_code, 200, r.text)
            uid2 = r.json()["user"]["id"]
            self.assertEqual(c.delete(f"/api/auth/users/{uid1}", headers=ah).status_code, 200)
            self.assertEqual(c.delete(f"/api/auth/users/{uid2}", headers=ah).status_code, 200)
            # 密码安全规范
            uname3 = f"ut_p_{s}"
            r = c.post("/api/auth/users", json={"username": uname3, "role": "maintainer", "enabled": True}, headers=ah)
            self.assertEqual(r.status_code, 200, r.text)
            uid3 = r.json()["user"]["id"]
            pwd = r.json()["generated_password"]
            r = c.post("/api/auth/login", json={"username": uname3, "password": pwd})
            self.assertEqual(r.status_code, 200)
            uh = {"Authorization": f"Bearer {r.json()['token']}"}
            self.assertEqual(c.post("/api/auth/change-password", json={"old_password": pwd, "new_password": "abc12345"}, headers=uh).status_code, 400)
            self.assertEqual(c.post("/api/auth/change-password", json={"old_password": "wrong", "new_password": "NetP@ssw0rd2026"}, headers=uh).status_code, 400)
            self.assertEqual(c.post("/api/auth/change-password", json={"old_password": pwd, "new_password": "NetP@ssw0rd2026"}, headers=uh).status_code, 200)
            self.assertEqual(c.get("/api/auth/me", headers=uh).status_code, 401)
            r = c.post("/api/auth/login", json={"username": uname3, "password": "NetP@ssw0rd2026"})
            self.assertEqual(r.status_code, 200)
            # 管理员禁用后立即无法登录
            self.assertEqual(c.put(f"/api/auth/users/{uid3}", json={"enabled": False}, headers=ah).status_code, 200)
            self.assertEqual(c.post("/api/auth/login", json={"username": uname3, "password": "NetP@ssw0rd2026"}).status_code, 400)
            self.assertEqual(c.delete(f"/api/auth/users/{uid3}", headers=ah).status_code, 200)

    def test_login_lockout(self):
        from fastapi.testclient import TestClient
        from netpivot.app import app

        with TestClient(app) as c:
            uname = f"ut_lock_{self._suffix()}"
            for _ in range(5):
                r = c.post("/api/auth/login", json={"username": uname, "password": "bad"})
                self.assertEqual(r.status_code, 400)
            r = c.post("/api/auth/login", json={"username": uname, "password": "bad"})
            self.assertEqual(r.status_code, 400)
            self.assertIn("登录失败次数过多", r.json()["detail"])


class IpamTests(unittest.TestCase):
    def _admin(self, c):
        r = c.post("/api/auth/login", json={"username": "admin", "password": "netpivot"})
        self.assertEqual(r.status_code, 200, r.text)
        return {"Authorization": f"Bearer {r.json()['token']}"}

    def _suffix(self):
        import secrets

        return str(secrets.randbelow(90000000) + 10000000)

    def _cleanup(self, c, ah, net, users=()):
        from netpivot import db

        for u in c.get("/api/auth/users", headers=ah).json():
            if u["username"].startswith("ut_ipam_"):
                c.delete(f"/api/auth/users/{u['id']}", headers=ah)
        db.execute("DELETE FROM ip_history WHERE network_name = ?", (net,))
        db.execute("DELETE FROM ip_addresses WHERE network_name = ?", (net,))
        db.execute("DELETE FROM ip_subnets WHERE network_name = ?", (net,))
        db.execute("DELETE FROM network_requests WHERE network_name = ?", (net,))
        db.execute("DELETE FROM arp_table WHERE network_name = ?", (net,))
        nets = c.get("/api/networks", headers=ah).json()
        for n in nets:
            if n["name"] == net:
                c.delete(f"/api/networks/{n['id']}", headers=ah)

    def test_ipam_subnet_and_lifecycle(self):
        from fastapi.testclient import TestClient
        from netpivot.app import app

        with TestClient(app) as c:
            ah = self._admin(c)
            s = self._suffix()
            net = f"UTIPAM_{s}"
            self.assertEqual(c.post("/api/networks", json={"name": net}, headers=ah).status_code, 200)
            try:
                # 网段创建与校验
                self.assertEqual(c.post("/api/ipam/subnets", json={"network_name": net, "cidr": "10.77.0.0/29", "gateway": "10.77.9.1"}, headers=ah).status_code, 400)
                r = c.post("/api/ipam/subnets", json={
                    "network_name": net, "name": "测试网段", "cidr": "10.77.0.0/29",
                    "gateway": "10.77.0.1", "vlan": "77", "reserved_ranges": "10.77.0.6",
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                sub = r.json()
                sid = sub["id"]
                self.assertEqual(sub["usable_total"], 6)
                self.assertEqual(sub["reserved"], 2)  # 网关 + 保留地址
                self.assertEqual(sub["free"], 4)
                self.assertEqual(c.post("/api/ipam/subnets", json={"network_name": net, "cidr": "10.77.0.0/28"}, headers=ah).status_code, 400)
                # IP 列表
                ips = c.get(f"/api/ipam/ips?subnet_id={sid}", headers=ah).json()
                self.assertEqual(ips["total"], 6)
                by_ip = {x["ip_address"]: x for x in ips["items"]}
                self.assertEqual(by_ip["10.77.0.1"]["status"], "reserved")
                self.assertEqual(by_ip["10.77.0.2"]["status"], "free")
                # C 段方块视图
                grid = c.get(f"/api/ipam/grid?subnet_id={sid}", headers=ah).json()
                self.assertEqual(len(grid["groups"]), 1)
                self.assertEqual(grid["groups"][0]["c_segment"], "10.77.0.0/24")
                self.assertEqual(grid["totals"]["ips"], 6)
                tiles = {t["ip_address"]: t["tile_state"] for t in grid["groups"][0]["ips"]}
                self.assertEqual(tiles["10.77.0.1"], "reserved")
                self.assertTrue(grid["groups"][0]["ips"][0]["is_gateway"])
                self.assertEqual(tiles["10.77.0.2"], "free")
                self.assertEqual(tiles["10.77.0.6"], "reserved")
                # 分配
                r = c.post("/api/ipam/ips/allocate", json={
                    "network_name": net, "ip_address": "10.77.0.2", "mac_address": "00:e0:fc:00:00:02",
                    "hostname": "host-a", "owner": "张三", "org": "信息部", "purpose": "测试服务器",
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["status"], "allocated")
                self.assertEqual(r.json()["mac_address"], "00e0fc000002")
                ip2_id = r.json()["id"]
                grid2 = c.get(f"/api/ipam/grid?subnet_id={sid}", headers=ah).json()
                tiles2 = {t["ip_address"]: t["tile_state"] for t in grid2["groups"][0]["ips"]}
                self.assertEqual(tiles2["10.77.0.2"], "allocated")
                # 重复分配 / 网关 / 保留地址 / MAC 冲突
                self.assertEqual(c.post("/api/ipam/ips/allocate", json={"network_name": net, "ip_address": "10.77.0.2", "owner": "李四"}, headers=ah).status_code, 400)
                self.assertEqual(c.post("/api/ipam/ips/allocate", json={"network_name": net, "ip_address": "10.77.0.1", "owner": "x"}, headers=ah).status_code, 400)
                self.assertEqual(c.post("/api/ipam/ips/allocate", json={"network_name": net, "ip_address": "10.77.0.6", "owner": "x"}, headers=ah).status_code, 400)
                self.assertEqual(c.post("/api/ipam/ips/allocate", json={"network_name": net, "ip_address": "10.77.0.3", "mac_address": "00e0-fc00-0002", "owner": "x"}, headers=ah).status_code, 400)
                # 保留 / 释放 / 编辑 / 绑定
                r = c.post("/api/ipam/ips/reserve", json={"network_name": net, "ip_address": "10.77.0.4", "owner": "预留", "purpose": "扩容预留"}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                ip4_id = r.json()["id"]
                self.assertEqual(c.post(f"/api/ipam/ips/{ip4_id}/release", headers=ah).status_code, 200)
                self.assertEqual(c.put(f"/api/ipam/ips/{ip2_id}", json={"owner": "张三丰", "hostname": "host-a2"}, headers=ah).json()["owner"], "张三丰")
                self.assertEqual(c.post(f"/api/ipam/ips/{ip2_id}/unbind", headers=ah).status_code, 200)
                self.assertEqual(c.post(f"/api/ipam/ips/{ip2_id}/bind", json={"mac_address": "00-11-22-33-44-55"}, headers=ah).json()["mac_address"], "001122334455")
                # 详情历史
                detail = c.get(f"/api/ipam/ips/{ip2_id}", headers=ah).json()
                self.assertGreaterEqual(len(detail["history"]), 4)
                # 释放
                self.assertEqual(c.post(f"/api/ipam/ips/{ip2_id}/release", headers=ah).json()["status"], "free")
                # 概览与权限
                ov = c.get("/api/overview", headers=ah).json()
                self.assertIn("ipam", ov)
                mu = c.post("/api/auth/users", json={"username": f"ut_ipam_m_{s}", "role": "maintainer", "enabled": True}, headers=ah).json()
                mh = login_ready_user(c, mu["user"]["username"], mu["generated_password"])
                self.assertEqual(c.get("/api/ipam/subnets", headers=mh).status_code, 200)
                self.assertEqual(c.post("/api/ipam/subnets", json={"network_name": net, "cidr": "10.78.0.0/29"}, headers=mh).status_code, 403)
                self.assertEqual(c.post("/api/ipam/ips/reserve", json={"network_name": net, "ip_address": "10.77.0.5"}, headers=mh).status_code, 403)
            finally:
                self._cleanup(c, ah, net)

    def test_ipam_reconcile_conflicts_and_request_flow(self):
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        with TestClient(app) as c:
            ah = self._admin(c)
            s = self._suffix()
            net = f"UTIPAMR_{s}"
            self.assertEqual(c.post("/api/networks", json={"name": net}, headers=ah).status_code, 200)
            try:
                r = c.post("/api/ipam/subnets", json={"network_name": net, "cidr": "10.88.0.0/29", "gateway": "10.88.0.1"}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                sid = r.json()["id"]
                # 快照观测：ARP 中 10.88.0.2 在用
                db.execute("INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address) VALUES (?,?,?,?)",
                           (net, "10.88.0.1", "10.88.0.2", "00:e0:fc:00:00:02"))
                r = c.post("/api/ipam/reconcile", json={"network": net}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertGreaterEqual(r.json()["result"]["added"], 1)
                row2 = c.get(f"/api/ipam/ips?subnet_id={sid}&q=10.88.0.2", headers=ah).json()["items"][0]
                self.assertEqual(row2["status"], "observed")
                self.assertEqual(row2["observed_mac"], "00e0fc000002")
                conflicts = c.get(f"/api/ipam/conflicts?network={net}", headers=ah).json()["items"]
                self.assertTrue(any(x["type"] == "unregistered" and x["ip_address"] == "10.88.0.2" for x in conflicts))
                # 申请人员
                ru = c.post("/api/auth/users", json={"username": f"ut_ipam_r_{s}", "name": "申请甲", "phone": "13800009999", "org": "测试部", "role": "requester", "enabled": True}, headers=ah).json()
                rh = login_ready_user(c, ru["user"]["username"], ru["generated_password"])
                # 空闲推荐排除网关、保留与已观测地址
                fr = c.get(f"/api/requests/free-ips?network={net}&subnet=10.88.0.0/29&count=3", headers=rh).json()
                self.assertEqual(fr["free_ips"], ["10.88.0.3", "10.88.0.4", "10.88.0.5"])
                # 期望 IP 已在用 → 提交被拒
                self.assertEqual(c.post("/api/requests", json={"request_type": "allocate_ip", "network_name": net, "subnet": "10.88.0.0/29", "ip_address": "10.88.0.2", "purpose": "IPAM"}, headers=rh).status_code, 400)
                # 提交分配申请 → 审批自动从台账取空闲 IP（.3）
                r = c.post("/api/requests", json={"request_type": "allocate_ip", "network_name": net, "subnet": "10.88.0.0/29", "quantity": 1, "purpose": "IPAM自动化分配"}, headers=rh)
                self.assertEqual(r.status_code, 200, r.text)
                req_id = r.json()["request"]["id"]
                r = c.patch(f"/api/requests/{req_id}", json={"action": "approve", "note": "通过"}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["request"]["ip_address"], "10.88.0.3")
                row3 = c.get(f"/api/ipam/ips?subnet_id={sid}&q=10.88.0.3", headers=ah).json()["items"][0]
                self.assertEqual(row3["status"], "allocated")
                self.assertEqual(row3["source"], "request")
                self.assertEqual(row3["request_id"], req_id)
                self.assertEqual(row3["owner"], "申请甲")
                # 绑定申请 → 审批写入台账绑定
                r = c.post("/api/requests", json={"request_type": "bind_ip_mac", "network_name": net, "ip_address": "10.88.0.4", "mac_address": "00:11:22:33:44:55", "purpose": "绑定"}, headers=rh)
                self.assertEqual(r.status_code, 200, r.text)
                bind_req = r.json()["request"]["id"]
                self.assertEqual(c.patch(f"/api/requests/{bind_req}", json={"action": "approve"}, headers=ah).status_code, 200)
                row4 = c.get(f"/api/ipam/ips?subnet_id={sid}&q=10.88.0.4", headers=ah).json()["items"][0]
                self.assertEqual(row4["status"], "allocated")
                self.assertEqual(row4["mac_address"], "001122334455")
                # 解绑申请 → 审批清除台账绑定
                r = c.post("/api/requests", json={"request_type": "unbind_ip_mac", "network_name": net, "ip_address": "10.88.0.4", "purpose": "解绑"}, headers=rh)
                unbind_req = r.json()["request"]["id"]
                self.assertEqual(c.patch(f"/api/requests/{unbind_req}", json={"action": "approve"}, headers=ah).status_code, 200)
                row4 = c.get(f"/api/ipam/ips?subnet_id={sid}&q=10.88.0.4", headers=ah).json()["items"][0]
                self.assertEqual(row4["mac_address"], "")
                # MAC 与快照观测不一致冲突
                db.execute("INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address) VALUES (?,?,?,?)",
                           (net, "10.88.0.1", "10.88.0.5", "00:e0:fc:99:99:99"))
                c.post("/api/ipam/reconcile", json={"network": net}, headers=ah)
                self.assertEqual(c.post("/api/ipam/ips/allocate", json={"network_name": net, "ip_address": "10.88.0.5", "mac_address": "00e0-fc00-0005", "owner": "冲突测试"}, headers=ah).status_code, 200)
                conflicts = c.get(f"/api/ipam/conflicts?network={net}", headers=ah).json()["items"]
                self.assertTrue(any(x["type"] == "mac_mismatch" and x["ip_address"] == "10.88.0.5" for x in conflicts))
                grid = c.get(f"/api/ipam/grid?network={net}", headers=ah).json()
                gtiles = {t["ip_address"]: t["tile_state"] for g in grid["groups"] for t in g["ips"]}
                self.assertEqual(gtiles["10.88.0.5"], "conflict")
                self.assertEqual(gtiles["10.88.0.3"], "allocated")
                self.assertEqual(gtiles["10.88.0.2"], "observed")
                self.assertEqual(gtiles["10.88.0.1"], "reserved")
                # 导出 CSV
                exp = c.get(f"/api/ipam/export?network={net}", headers=ah)
                self.assertEqual(exp.status_code, 200)
                self.assertIn("10.88.0.3", exp.text)
                # 删除网段被占用时拒绝
                self.assertEqual(c.delete(f"/api/ipam/subnets/{sid}", headers=ah).status_code, 400)
            finally:
                self._cleanup(c, ah, net)


class OpsFeatureTests(unittest.TestCase):
    @staticmethod
    def _suffix() -> str:
        import uuid

        return uuid.uuid4().hex[:8]

    @staticmethod
    def _admin(c):
        r = c.post("/api/auth/login", json={"username": "admin", "password": "netpivot"})
        return {"Authorization": f"Bearer {r.json()['token']}"}

    @staticmethod
    def _register_device(net: str, ip: str, hostname: str, role: str = "access"):
        from netpivot import db

        did = db.execute(
            "INSERT INTO devices(name, ip, vendor, device_type) VALUES (?,?,?,?)", (hostname, ip, "huawei", role)
        )
        nid = db.query_one("SELECT id FROM networks WHERE name = ?", (net,))["id"]
        db.execute("INSERT OR IGNORE INTO network_devices(network_id, device_id) VALUES (?,?)", (nid, did))
        db.execute(
            "INSERT OR REPLACE INTO device_assets(network_name, device_ip, hostname, vendor, model, software_version) VALUES (?,?,?,?,?,?)",
            (net, ip, hostname, "huawei", "S5720", "V200R019"),
        )
        return did

    def test_health_ports_diagnose_search_impact_audit(self):
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        with TestClient(app) as c:
            ah = self._admin(c)
            s = self._suffix()
            net = f"UTOPS_{s}"
            self.assertEqual(c.post("/api/networks", json={"name": net}, headers=ah).status_code, 200)
            try:
                # 构造：核心/汇聚/接入三台设备 + 终端数据
                self._register_device(net, "10.200.0.1", f"CORE-SW-{s}", "core")
                self._register_device(net, "10.200.0.2", f"AGG-SW-{s}", "aggregation")
                self._register_device(net, "10.200.0.3", f"ACCESS-SW-{s}", "access")
                db.execute(
                    "INSERT INTO lldp_neighbors(network_name, device_ip, local_interface, remote_device_name, remote_interface, remote_ip) VALUES (?,?,?,?,?,?)",
                    (net, "10.200.0.1", "GE0/0/1", f"AGG-SW-{s}", "GE0/0/2", "10.200.0.2"),
                )
                db.execute(
                    "INSERT INTO lldp_neighbors(network_name, device_ip, local_interface, remote_device_name, remote_interface, remote_ip) VALUES (?,?,?,?,?,?)",
                    (net, "10.200.0.2", "GE0/0/2", f"CORE-SW-{s}", "GE0/0/1", "10.200.0.1"),
                )
                db.execute(
                    "INSERT INTO lldp_neighbors(network_name, device_ip, local_interface, remote_device_name, remote_interface, remote_ip) VALUES (?,?,?,?,?,?)",
                    (net, "10.200.0.2", "GE0/0/3", f"ACCESS-SW-{s}", "GE0/0/24", "10.200.0.3"),
                )
                db.execute(
                    "INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status, speed, description, mode, vlan, in_util, out_util, in_errors, out_errors) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (net, "10.200.0.3", "GigabitEthernet0/0/5", "up", "up", "1000M", "to-pc", "access", "17", 92.0, 15.0, 0, 3),
                )
                db.execute(
                    "INSERT INTO mac_table(network_name, device_ip, mac_address, vlan, interface) VALUES (?,?,?,?,?)",
                    (net, "10.200.0.3", "00e0-fc11-2233", "17", "GE0/0/5"),
                )
                db.execute(
                    "INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface) VALUES (?,?,?,?,?,?)",
                    (net, "10.200.0.1", "10.200.0.50", "00e0-fc11-2233", "17", "Vlanif17"),
                )
                db.execute(
                    "INSERT INTO lldp_neighbors(network_name, device_ip, local_interface, remote_device_name, remote_interface, remote_ip) VALUES (?,?,?,?,?,?)",
                    (net, "10.200.0.3", "GE0/0/24", f"AGG-SW-{s}", "GE0/0/3", "10.200.0.2"),
                )
                db.execute(
                    "INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status) VALUES (?,?,?,?,?)",
                    (net, "10.200.0.3", "GigabitEthernet0/0/24", "up", "up"),
                )
                # 逻辑接口（VLAN 接口 / NULL0）不应混入物理端口列表
                db.execute(
                    "INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status) VALUES (?,?,?,?,?)",
                    (net, "10.200.0.3", "Vlanif17", "up", "up"),
                )
                db.execute(
                    "INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status) VALUES (?,?,?,?,?)",
                    (net, "10.200.0.3", "NULL0", "up", "up(s)"),
                )
                # 同一物理接口的缩写重复记录应合并
                db.execute(
                    "INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status) VALUES (?,?,?,?,?)",
                    (net, "10.200.0.3", "GE0/0/24", "up", "up"),
                )
                db.execute(
                    "INSERT INTO stp_table(network_name, device_ip, interface, role, state, vlan) VALUES (?,?,?,?,?,?)",
                    (net, "10.200.0.3", "GE0/0/24", "DESI", "FORWARDING", "0"),
                )
                self.assertEqual(c.post("/api/ipam/subnets", json={"network_name": net, "cidr": "10.200.0.0/24", "gateway": "10.200.0.1"}, headers=ah).status_code, 200)
                c.post("/api/ipam/reconcile", json={"network": net}, headers=ah)

                # 健康驾驶舱
                r = c.get(f"/api/health/overview?network={net}", headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                h = r.json()
                self.assertTrue(0 <= h["score"] <= 100)
                self.assertEqual(len(h["dimensions"]), 7)

                # 端口墙 / 面板
                wall = c.get(f"/api/ops/ports/wall?network={net}", headers=ah).json()
                self.assertEqual(wall["totals"]["devices"], 3)
                acc = next(d for d in wall["devices"] if d["device_ip"] == "10.200.0.3")
                self.assertEqual(acc["counts"]["up"], 2)
                panel = c.get(f"/api/ops/ports/panel?network={net}&device_ip=10.200.0.3", headers=ah).json()
                p5 = next(p for p in panel["ports"] if p["name"] == "GigabitEthernet0/0/5")
                self.assertEqual(p5["status"], "up")
                self.assertEqual(p5["terminal_count"], 1)
                self.assertEqual(p5["terminals"][0]["ip"], "10.200.0.50")
                self.assertEqual(p5["in_util"], 92.0)
                self.assertEqual(p5["out_errors"], 3)
                p24 = next(p for p in panel["ports"] if p["name"] == "GigabitEthernet0/0/24")
                self.assertIsNotNone(p24["neighbor"])
                self.assertEqual(p24["neighbor"]["ip"], "10.200.0.2")
                # 物理端口与逻辑接口分开返回，且缩写重复接口已合并
                physical_names = [p["name"] for p in panel["ports"]]
                logical_names = sorted(p["name"] for p in panel["logical_ports"])
                self.assertEqual(physical_names.count("GigabitEthernet0/0/24"), 1)
                self.assertFalse(any(n in physical_names for n in ("GE0/0/24", "Vlanif17", "NULL0")))
                self.assertEqual(logical_names, ["NULL0", "Vlanif17"])
                self.assertEqual(panel["counts"]["total"], len(panel["ports"]))
                self.assertEqual(panel["counts"]["up"], 2)
                self.assertEqual(panel["counts"]["logical_total"], 2)
                self.assertTrue(all(p["logical"] for p in panel["logical_ports"]))
                self.assertTrue(all(not p["logical"] for p in panel["ports"]))
                self.assertEqual(wall["totals"]["logical_ports"], 2)

                # 一键排障（终端 IP）
                d = c.get(f"/api/ops/diagnose?q=10.200.0.50&network={net}", headers=ah)
                self.assertEqual(d.status_code, 200, d.text)
                dj = d.json()
                self.assertEqual(dj["kind"], "terminal")
                self.assertTrue(any(x["key"] == "terminal" and x["status"] == "ok" for x in dj["steps"]))
                self.assertTrue(any(x["key"] == "port" and x["status"] == "ok" for x in dj["steps"]))
                self.assertTrue(dj["path"] and dj["path"]["found"])
                # 设备排障
                dd = c.get(f"/api/ops/diagnose?q=10.200.0.1&network={net}", headers=ah).json()
                self.assertEqual(dd["kind"], "device")
                self.assertTrue(any(x["key"] == "ports" for x in dd["steps"]))

                # 全局搜索
                sr = c.get("/api/ops/search?q=ACCESS-SW", headers=ah).json()
                self.assertTrue(any(x["type"] == "device" and "ACCESS-SW" in x["label"] for x in sr["items"]))
                sr2 = c.get("/api/ops/search?q=10.200.0.50", headers=ah).json()
                self.assertTrue(any(x["type"] == "ip" for x in sr2["items"]))

                # 故障影响模拟 + 关键节点排行
                imp = c.get(f"/api/analysis/{net}/impact", headers=ah).json()
                self.assertIn("ranking", imp)
                core_node = next(n for n in imp["nodes"] if n["ip"] == "10.200.0.2")
                sim = c.get(f"/api/analysis/{net}/impact?node={core_node['id']}", headers=ah).json()
                self.assertEqual(sim["target"]["ip"], "10.200.0.2")
                self.assertGreaterEqual(sim["summary"]["affected_total"], 1)
                edge_id = imp["edges"][0]["id"]
                esim = c.get(f"/api/analysis/{net}/impact?edge={edge_id}", headers=ah).json()
                self.assertEqual(esim["type"], "edge")

                # 审计日志
                ar = c.get("/api/audit?action=新增网段", headers=ah)
                self.assertEqual(ar.status_code, 200)
                self.assertTrue(any(net in (row.get("target") or "") for row in ar.json()["items"]))
                # 维护人员只读边界
                mu = c.post("/api/auth/users", json={"username": f"ut_ops_m_{s}", "role": "maintainer", "enabled": True}, headers=ah).json()
                mh = login_ready_user(c, mu["user"]["username"], mu["generated_password"])
                self.assertEqual(c.get(f"/api/ops/ports/wall?network={net}", headers=mh).status_code, 200)
                self.assertEqual(c.get("/api/audit", headers=mh).status_code, 403)
                self.assertEqual(c.get("/api/system/diagnostics", headers=mh).status_code, 403)
                self.assertEqual(c.post("/api/alerts/1/ack", headers=mh).status_code, 403)
                c.delete(f"/api/auth/users/{mu['user']['id']}", headers=ah)

                # 巡检报告、运维设置、系统自检、备份恢复
                rg = c.post("/api/reports/generate", json={"network": net}, headers=ah)
                self.assertEqual(rg.status_code, 200, rg.text)
                rn = rg.json()["name"]
                self.assertIn("html", rg.json())
                self.assertIn(net, c.get(f"/api/reports/{rn}", headers=ah).json()["html"])
                self.assertTrue(any(x["name"] == rn for x in c.get("/api/reports", headers=ah).json()["items"]))
                self.assertEqual(c.put("/api/settings/ops", json={"report_enabled": False, "util_alert_threshold": 88}, headers=ah).status_code, 200)
                self.assertEqual(c.get("/api/settings/ops", headers=ah).json()["util_alert_threshold"], 88.0)
                dg = c.get("/api/system/diagnostics", headers=ah)
                self.assertEqual(dg.status_code, 200)
                self.assertTrue(any(x["key"] == "database" and x["status"] == "ok" for x in dg.json()["checks"]))
                bk = c.get("/api/system/backup", headers=ah)
                self.assertEqual(bk.status_code, 200)
                self.assertGreater(len(bk.content), 1000)
                import base64

                rs = c.post("/api/system/restore", json={"data_base64": base64.b64encode(bk.content).decode()}, headers=ah)
                self.assertEqual(rs.status_code, 200, rs.text)
                ah2 = self._admin(c)
                self.assertEqual(c.get(f"/api/networks", headers=ah2).status_code, 200)
            finally:
                try:
                    db.execute("DELETE FROM interface_table WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM mac_table WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM arp_table WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM lldp_neighbors WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM stp_table WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM device_assets WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM ip_addresses WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM ip_subnets WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM change_events WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM parse_runs WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM alerts WHERE network_name = ?", (net,))
                    ids = [r["id"] for r in db.query("SELECT id FROM devices WHERE ip LIKE '10.200.0.%'")]
                    if ids:
                        db.execute(f"DELETE FROM devices WHERE id IN ({','.join('?' * len(ids))})", ids)
                    c.delete(f"/api/networks/{db.query_one('SELECT id FROM networks WHERE name = ?', (net,))['id']}", headers=ah)
                except Exception:
                    pass

    def test_changes_timeline_alerts_and_crypto(self):
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        with TestClient(app) as c:
            ah = self._admin(c)
            s = self._suffix()
            net = f"UTCHG_{s}"
            self.assertEqual(c.post("/api/networks", json={"name": net}, headers=ah).status_code, 200)
            root = sync.get_snapshot_root()
            batch1 = root / net / "20261219_000001_full_snapshot"
            batch2 = root / net / "20261219_000002_full_snapshot"
            text1 = HUAWEI_SAMPLE.replace("sysname SW-CORE", f"sysname SW-CORE-{s}").replace("to-host", "to-host-old")
            text2 = text1.replace("SW-ACCESS-1", "SW-ACCESS-2").replace("to-host-old", "to-host-new")
            try:
                batch1.mkdir(parents=True, exist_ok=True)
                (batch1 / "192.168.1.1.txt").write_text(text1, encoding="utf-8")
                r = sync.sync_snapshots(network=net)
                self.assertEqual(r["failed"], 0)
                batch2.mkdir(parents=True, exist_ok=True)
                (batch2 / "192.168.1.1.txt").write_text(text2, encoding="utf-8")
                r2 = sync.sync_snapshots(network=net)
                self.assertEqual(r2["failed"], 0)
                runs = c.get(f"/api/changes/runs?network={net}", headers=ah).json()["runs"]
                self.assertGreaterEqual(len(runs), 2)
                run2 = runs[0]
                detail = c.get(f"/api/changes/runs/{run2['id']}", headers=ah).json()
                titles = [e["title"] for e in detail["events"]]
                self.assertIn("端口描述变更", titles)
                self.assertIn("LLDP 邻居消失", titles)
                chg = c.get(f"/api/changes?network={net}&category=link", headers=ah).json()
                self.assertTrue(any(x["title"] == "LLDP 邻居消失" for x in chg["items"]))
                # 拓扑时间线与差异
                tl = c.get(f"/api/topology/{net}/timeline", headers=ah).json()["runs"]
                self.assertGreaterEqual(len(tl), 2)
                tg = c.get(f"/api/topology/{net}/timeline/{tl[0]['id']}", headers=ah).json()
                self.assertIn("graph", tg)
                self.assertIsNotNone(tg["diff"])
                # 告警生成与确认/关闭
                alerts = c.get(f"/api/alerts?network={net}", headers=ah).json()
                self.assertGreaterEqual(alerts["total"], 1)
                aid = alerts["items"][0]["id"]
                self.assertEqual(c.post(f"/api/alerts/{aid}/ack", headers=ah).json()["status"], "acked")
                self.assertEqual(c.post(f"/api/alerts/{aid}/close", headers=ah).json()["status"], "closed")
                # 通知接口
                nr = c.get("/api/notifications", headers=ah)
                self.assertEqual(nr.status_code, 200)
                # 凭据加密存储 + 返回掩码
                cr = c.post("/api/credentials", json={"name": f"cred-{s}", "protocol": "ssh", "username": "admin", "password": "Secret123!", "secret": "En@ble456"}, headers=ah).json()
                self.assertEqual(cr["password"], "******")
                row = db.query_one("SELECT * FROM credentials WHERE id = ?", (cr["id"],))
                self.assertTrue(row["password"].startswith("enc:v1:"))
                self.assertTrue(row["secret"].startswith("enc:v1:"))
                # 携带掩码更新时保留原密文
                c.put(f"/api/credentials/{cr['id']}", json={"name": f"cred-{s}", "protocol": "ssh", "username": "admin", "password": "******", "secret": "******"}, headers=ah)
                from netpivot.services import crypto

                self.assertEqual(crypto.decrypt(db.query_one("SELECT password FROM credentials WHERE id = ?", (cr["id"],))["password"]), "Secret123!")
                c.delete(f"/api/credentials/{cr['id']}", headers=ah)
                # 会话令牌哈希存储
                login = c.post("/api/auth/login", json={"username": "admin", "password": "netpivot"}).json()
                from netpivot.services import auth as auth_svc

                self.assertIsNone(db.query_one("SELECT 1 AS ok FROM user_sessions WHERE token = ?", (login["token"],)))
                self.assertIsNotNone(db.query_one("SELECT 1 AS ok FROM user_sessions WHERE token = ?", (auth_svc.token_digest(login["token"]),)))
            finally:
                import shutil

                shutil.rmtree(root / net, ignore_errors=True)
                try:
                    db.execute("DELETE FROM device_assets WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM lldp_neighbors WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM arp_table WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM mac_table WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM route_table WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM interface_table WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM stp_table WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM device_configs WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM change_events WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM parse_runs WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM alerts WHERE network_name = ?", (net,))
                    c.delete(f"/api/networks/{db.query_one('SELECT id FROM networks WHERE name = ?', (net,))['id']}", headers=ah)
                except Exception:
                    pass


class CollectSelectionTests(unittest.TestCase):
    def test_device_pick_and_pending_recollect(self):
        import uuid

        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            net = f"UTCS_{uuid.uuid4().hex[:8]}"
            self.assertEqual(c.post("/api/networks", json={"name": net}, headers=ah).status_code, 200)
            net_id = db.query_one("SELECT id FROM networks WHERE name = ?", (net,))["id"]
            try:
                OpsFeatureTests._register_device(net, "10.92.0.1", "OLD-SW")
                OpsFeatureTests._register_device(net, "10.92.0.2", "NEW-SW")
                # _register_device 会写入资产；删除第二台资产模拟“新增但未采集”的设备
                db.execute("DELETE FROM device_assets WHERE network_name = ? AND device_ip = '10.92.0.2'", (net,))
                res = c.get(f"/api/backups/devices?network={net}", headers=ah)
                self.assertEqual(res.status_code, 200, res.text)
                data = res.json()
                self.assertEqual(data["total"], 2)
                self.assertEqual(data["collected"], 1)
                self.assertEqual(data["pending"], 1)
                by_ip = {d["ip"]: d for d in data["devices"]}
                self.assertTrue(by_ip["10.92.0.1"]["collected"])
                self.assertFalse(by_ip["10.92.0.2"]["collected"])
                # 按 network_id 查询同样可用
                by_id = c.get(f"/api/backups/devices?network_id={net_id}", headers=ah).json()
                self.assertEqual(by_id["pending"], 1)

                # 新建任务只采集未采集设备
                r = c.post("/api/backups/tasks", json={
                    "network_id": net_id, "command_profile": "full_snapshot",
                    "backup_type": "manual", "device_ips": ["10.92.0.2"],
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                task = r.json()
                self.assertEqual(task["device_ips"], ["10.92.0.2"])
                tid = task["id"]
                listed = c.get("/api/backups/tasks", headers=ah).json()
                hit = next(t for t in listed if t["id"] == tid)
                self.assertEqual(hit["device_ips"], ["10.92.0.2"])
                # 更新为全部设备
                self.assertEqual(c.put(f"/api/backups/tasks/{tid}", json={
                    "network_id": net_id, "command_profile": "full_snapshot",
                    "backup_type": "manual", "device_ips": [],
                }, headers=ah).status_code, 200)
                listed = c.get("/api/backups/tasks", headers=ah).json()
                hit = next(t for t in listed if t["id"] == tid)
                self.assertEqual(hit["device_ips"], [])
                # 非法设备 IP 被拒绝
                bad = c.post("/api/backups/tasks", json={
                    "network_id": net_id, "device_ips": ["10.99.99.99"],
                }, headers=ah)
                self.assertEqual(bad.status_code, 400)

                # 采集进度：开始连接后进度应大于 0，结束后归位 100
                from unittest import mock
                from netpivot.services import collector as col
                from netpivot.services.tasks import task_manager as tm

                task = tm.create("collect", "测试采集", {"network": net})
                seen: list[int] = []
                orig_progress = tm.progress

                def spy_progress(tid, value, *a, **kw):
                    if tid == task.id:
                        seen.append(value)
                    return orig_progress(tid, value, *a, **kw)

                def slow_collect(d, out_dir, commands, auto_lldp, log, on_stage=None):
                    import time
                    ip = d["ip"]
                    time.sleep(0.1)
                    if on_stage:
                        on_stage(ip, 0.42, "connected")
                    time.sleep(0.2)
                    if on_stage:
                        on_stage(ip, 0.7, "done:1/2:show version")
                    return True, ip, ""

                with mock.patch.object(tm, "progress", side_effect=spy_progress), \
                        mock.patch.object(col, "_collect_one", side_effect=slow_collect):
                    res = col.run_collection(task.id, net, "full_snapshot",
                                             device_ips=["10.92.0.2"], max_workers=1)
                    self.assertTrue(res.get("success"), res)
                    resolved = tm.get(task.id)
                    self.assertTrue(resolved)
                    self.assertGreater(len(seen), 0)
                    self.assertTrue(any(0 < v < 100 for v in seen), f"未观察到中间进度: {seen}")
                    self.assertEqual(resolved.progress, 100)
                    self.assertTrue(any("正在采集 10.92.0.2" in (l.get("text") or "") for l in resolved.logs))

                # 失败任务结束进度也归位 100
                failed = tm.create("collect", "空设备采集", {"network": net})
                empty_res = col.run_collection(failed.id, net, "full_snapshot", device_ips=["10.92.0.3"])
                self.assertFalse(empty_res.get("success"))
                tm.finish(failed.id, False, empty_res.get("message", ""))
                self.assertEqual(tm.get(failed.id).progress, 100)
            finally:
                for table in ("device_assets", "network_devices"):
                    try:
                        db.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,)) if table == "device_assets" else None
                    except Exception:
                        pass
                db.execute("DELETE FROM backup_tasks WHERE network_name = ?", (net,))
                db.execute("DELETE FROM devices WHERE ip IN ('10.92.0.1', '10.92.0.2')")
                c.delete(f"/api/networks/{net_id}", headers=ah)

    def test_tplink_pager_auto_advance(self):
        """TP-Link 设备分页提示应自动翻页并结束，不能卡住直到超时。"""
        from netpivot.services import collector as col

        class FakeConn:
            protocol = "telnet"
            device_type = "tplink_jetstream_telnet"
            base_prompt = "TL-SW"

            def __init__(self):
                self.writes = []
                self.chunks = ["show lldp neighbor-information interface\r\nPort 1/0/1 ...\r\nPress any key to continue (Q to quit)"]

            def write_channel(self, text):
                self.writes.append(text)
                if text == " ":
                    self.chunks.append("\r\nPort 1/0/2 neighbor ...\r\nTL-SW#")

            def read_channel(self):
                return self.chunks.pop(0) if self.chunks else ""

        conn = FakeConn()
        out = col._send_with_paging_manual(conn, "show lldp neighbor-information interface", "TL-SW", read_timeout=5)
        self.assertIn(" ", conn.writes)
        self.assertIn("Port 1/0/1", out)
        self.assertIn("Port 1/0/2", out)
        self.assertNotIn("Press any key", out)
        self.assertNotIn("TL-SW#", out)

    def test_tplink_commands_deduplicated(self):
        """同一厂商命令被多个抽象命令映射时只采集一次（TP-Link LLDP/接口命令去重）。"""
        import tempfile
        from unittest import mock
        from netpivot.services import collector as col

        class FakeConn:
            protocol = "telnet"
            device_type = "tplink_jetstream_telnet"
            base_prompt = "TL-SW"

            def __init__(self):
                self.commands = []
                self.queue = []

            def find_prompt(self, strip_prompt=False):
                return "TL-SW#"

            def send_command_timing(self, cmd, read_timeout=10):
                return ""

            def write_channel(self, text):
                cmd = (text or "").strip()
                if cmd:
                    self.commands.append(cmd)
                    self.queue.append(f"{cmd}\r\nsome output\r\nTL-SW#")

            def read_channel(self):
                return self.queue.pop(0) if self.queue else ""

            def disconnect(self):
                pass

        fake = FakeConn()
        dev = {"ip": "10.92.0.9", "vendor": "tplink", "protocol": "telnet",
               "username": "admin", "password": "pw", "secret": ""}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("netmiko.ConnectHandler", return_value=fake):
            ok, ip, msg = col._collect_one(dev, Path(tmp), V.COMMAND_PROFILES["full_snapshot"]["commands"], False,
                                           lambda lvl, text: None)
            self.assertTrue(ok, msg)
            data = (Path(tmp) / "10.92.0.9.txt").read_text(encoding="utf-8")
        sent = [c for c in fake.commands if c != "terminal length 0"]
        self.assertEqual(sent, [
            "show system-info", "show running-config", "show lldp neighbor-information interface",
            "show mac address-table", "show ip arp", "show ip route",
            "show interface status", "show interface configuration",
        ])
        for cmd in sent:
            self.assertEqual(data.count(cmd), 1, f"{cmd} 应只采集一次")


    def test_run_collection_records_backup_task_id_and_plan_dedup(self):
        """采集日志应直接关联 backup_tasks.id；计划命令清单与实际采集同样去重。"""
        import uuid
        from unittest import mock
        from netpivot.services import collector as col
        from netpivot.services.tasks import task_manager as tm

        net = f"UTTID_{uuid.uuid4().hex[:8]}"
        dev = {"ip": "10.92.1.9", "vendor": "tplink", "protocol": "telnet",
               "username": "u", "password": "p", "secret": "", "name": "", "description": ""}
        try:
            task = tm.create("collect", "备份关联测试", {"network": net})
            with mock.patch.object(col, "get_collection_devices", return_value=[dev]), \
                    mock.patch.object(col, "_collect_one", return_value=(True, "10.92.1.9", "采集成功")):
                res = col.run_collection(task.id, net, "full_snapshot", max_workers=1, backup_task_id=77)
            self.assertTrue(res.get("success"), res)
            row = db.query_one("SELECT * FROM backup_logs WHERE network_name = ? ORDER BY id DESC LIMIT 1", (net,))
            self.assertIsNotNone(row)
            self.assertEqual(row["task_id"], 77)
            self.assertEqual(row["status"], "success")
            cmds = [x["command"] for x in col.plan_commands("tplink", "telnet", "full_snapshot")]
            self.assertEqual(len(cmds), 8)
            self.assertEqual(len(cmds), len(set(cmds)))
        finally:
            db.execute("DELETE FROM backup_logs WHERE network_name = ?", (net,))

    def test_scheduler_daily_catch_up_and_new_task_guard(self):
        import datetime
        from netpivot.services.scheduler import _should_run

        task = {"enabled": 1, "backup_type": "daily", "schedule_time": "02:00", "last_run": ""}
        yesterday_run = "2026-12-20 02:00:05"
        now = datetime.datetime(2026, 12, 21, 9, 0, 0)
        # 今日计划时间已过且今日未运行 -> 即使错过整点也会补跑
        self.assertTrue(_should_run(dict(task, last_run=yesterday_run), now))
        # 计划时间未到 -> 不运行
        self.assertFalse(_should_run(dict(task, last_run=yesterday_run), datetime.datetime(2026, 12, 21, 1, 59, 0)))
        # 今日已运行 -> 不重复
        self.assertFalse(_should_run(dict(task, last_run="2026-12-21 02:00:03"), now))
        # 今日计划时间之后才首次出现的从未运行任务 -> 今日不误触发
        self.assertFalse(_should_run(dict(task), now, seen_at=datetime.datetime(2026, 12, 21, 8, 0, 0)))
        # 之前已存在的从未运行任务 -> 允许补跑
        self.assertTrue(_should_run(dict(task), now, seen_at=datetime.datetime(2026, 12, 20, 8, 30, 0)))
        # 禁用任务不运行
        self.assertFalse(_should_run(dict(task, enabled=0, last_run=yesterday_run), now))
        # interval 任务保持原语义
        itask = {"enabled": 1, "backup_type": "interval", "interval_minutes": 60,
                 "last_run": "2026-12-21 08:00:00"}
        self.assertTrue(_should_run(itask, now))
        self.assertFalse(_should_run(dict(itask, last_run="2026-12-21 08:30:00"), now))

    def test_scheduler_passes_backup_task_id(self):
        import datetime
        from contextlib import contextmanager
        from unittest import mock
        from netpivot.services.scheduler import Scheduler

        sch = Scheduler()
        yesterday = (datetime.datetime.now() - datetime.timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
        row = {"id": 123, "enabled": 1, "backup_type": "daily", "schedule_time": "00:00",
               "last_run": yesterday, "network_name": "NET_SCH", "command_profile": "full_snapshot",
               "device_ips": ""}
        executed: list[str] = []
        ran: dict = {}

        class FakeTask:
            id = "sched-task-1"

        class FakeConn:
            def execute(self, sql, params=()):
                executed.append(sql)

        @contextmanager
        def fake_session():
            yield FakeConn()

        def fake_run_async(tid, fn):
            ran["res"] = fn()

        with mock.patch("netpivot.services.scheduler.db.query", return_value=[row]), \
                mock.patch("netpivot.services.scheduler.db.session", side_effect=fake_session), \
                mock.patch("netpivot.services.scheduler.task_manager.create", return_value=FakeTask()), \
                mock.patch("netpivot.services.scheduler.task_manager.run_async", side_effect=fake_run_async), \
                mock.patch("netpivot.services.scheduler.collector.run_collection",
                           return_value={"success": True, "message": "ok"}) as m_run:
            sch.check_once()
        self.assertEqual(m_run.call_args.kwargs.get("backup_task_id"), 123)
        self.assertTrue(ran.get("res", {}).get("success"))
        self.assertTrue(any("last_run" in s for s in executed))


class InterfaceAlignmentTests(unittest.TestCase):
    """端口名对齐应与厂商无关：拓扑链路合并与端口面板邻居挂载都用设备自身接口清单校正。"""

    def test_topology_aligns_ports_with_device_interfaces(self):
        net = "T_ALIGN"
        try:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors", "interface_table"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                VALUES (?,'10.9.2.1','SW-A','Huawei','S5335')""", (net,))
                conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                VALUES (?,'10.9.2.2','SW-B','TP-Link','TL-SG3428')""", (net,))
                conn.execute("""INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status)
                                VALUES (?,'10.9.2.1','XGigabitEthernet0/0/1','up','up')""", (net,))
                conn.execute("""INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status)
                                VALUES (?,'10.9.2.2','Gi1/0/28','up','up')""", (net,))
                # A 侧上报对端为 GE1/0/28，B 侧 LLDP 本端只有裸槽位 1/0/28
                conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                                remote_device_name, remote_interface, remote_ip)
                                VALUES (?,'10.9.2.1','XGigabitEthernet0/0/1','SW-B','GE1/0/28','10.9.2.2')""", (net,))
                conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                                remote_device_name, remote_interface, remote_ip)
                                VALUES (?,'10.9.2.2','1/0/28','SW-A','XGigabitEthernet0/0/1','10.9.2.1')""", (net,))
            g = topology.build_graph(net)
            self.assertEqual(g["stats"]["edges"], 1)
            e = g["edges"][0]
            self.assertTrue(e["mutual"])
            self.assertEqual(
                {normalize_interface(e["sourcePort"]), normalize_interface(e["targetPort"])},
                {"xge0/0/1", "ge1/0/28"},
            )
        finally:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors", "interface_table"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))

    def test_ports_panel_attaches_neighbor_by_aligned_port(self):
        from netpivot.services import ports as ports_svc

        net = "T_PORTS_ALIGN"
        try:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors", "interface_table"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                VALUES (?,'10.9.3.1','TL-SW','TP-Link','TL-SG3428')""", (net,))
                conn.execute("""INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status)
                                VALUES (?,'10.9.3.1','Gi1/0/28','up','up')""", (net,))
                conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                                remote_device_name, remote_interface, remote_ip)
                                VALUES (?,'10.9.3.1','1/0/28','XG-1L-S5335','XGigabitEthernet0/0/1','10.9.3.2')""", (net,))
            data = ports_svc.panel(net, "10.9.3.1")
            port = [p for p in data["ports"] if p["name"] == "Gi1/0/28"][0]
            self.assertIsNotNone(port["neighbor"])
            self.assertEqual(port["neighbor"]["device"], "XG-1L-S5335")
        finally:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors", "interface_table"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))


class ManualLinkTests(unittest.TestCase):
    def test_manual_link_crud_candidates_and_topology(self):
        import uuid

        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            net = f"UTML_{uuid.uuid4().hex[:8]}"
            self.assertEqual(c.post("/api/networks", json={"name": net}, headers=ah).status_code, 200)
            try:
                OpsFeatureTests._register_device(net, "10.91.0.1", "SW-A")
                OpsFeatureTests._register_device(net, "10.91.0.2", "SW-B")
                db.execute("INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status) VALUES (?,?,?,?,?)",
                           (net, "10.91.0.1", "GigabitEthernet0/0/1", "up", "up"))
                db.execute("INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status) VALUES (?,?,?,?,?)",
                           (net, "10.91.0.2", "GigabitEthernet0/0/2", "up", "up"))
                db.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                              remote_device_name, remote_interface, remote_ip) VALUES (?,?,?,?,?,?)""",
                           (net, "10.91.0.1", "GigabitEthernet0/0/1", "TRANS-C", "GE0/1", ""))
                cand = c.get(f"/api/topology/{net}/manual-link-candidates", headers=ah).json()
                dev = next(d for d in cand["devices"] if d["ip"] == "10.91.0.1")
                p = next(p for p in dev["ports"] if p["name"] == "GigabitEthernet0/0/1")
                self.assertEqual(p["neighbor"]["device"], "TRANS-C")
                self.assertFalse(p["neighbor"]["managed"])
                payload = {
                    "a_device_ip": "10.91.0.1", "a_port": "GigabitEthernet0/0/1",
                    "b_device_ip": "10.91.0.2", "b_port": "GigabitEthernet0/0/2",
                    "label": "跨传输电路", "circuit_no": "OTN-1", "transport_desc": "经传输 C→D",
                }
                r = c.post(f"/api/topology/{net}/manual-links", json=payload, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                lid = r.json()["id"]
                topo = c.get(f"/api/topology/{net}", headers=ah).json()
                self.assertEqual(topo["stats"]["manualEdges"], 1)
                me = next(e for e in topo["edges"] if e.get("manual"))
                self.assertEqual(me["transportLabel"], "跨传输电路")
                self.assertTrue(me["mutual"])
                # 重复登记拒绝
                self.assertEqual(c.post(f"/api/topology/{net}/manual-links", json=payload, headers=ah).status_code, 400)
                # 维护人员只读：可查看补充链路，不可新增
                mu = c.post("/api/auth/users", json={"username": f"ut_ml_m_{uuid.uuid4().hex[:6]}", "role": "maintainer", "enabled": True}, headers=ah).json()
                mh = login_ready_user(c, mu["user"]["username"], mu["generated_password"])
                self.assertEqual(c.get(f"/api/topology/{net}/manual-links", headers=mh).status_code, 200)
                self.assertEqual(c.post(f"/api/topology/{net}/manual-links", json=payload, headers=mh).status_code, 403)
                c.delete(f"/api/auth/users/{mu['user']['id']}", headers=ah)
                # 删除后拓扑恢复
                self.assertEqual(c.delete(f"/api/topology/{net}/manual-links/{lid}", headers=ah).status_code, 200)
                self.assertEqual(c.get(f"/api/topology/{net}", headers=ah).json()["stats"]["manualEdges"], 0)
                # 拖拽建立的手工链路（link_type=manual）应标记为手工并生成拓扑边
                payload2 = {
                    "a_device_ip": "10.91.0.1", "a_port": "GigabitEthernet0/0/1",
                    "b_device_ip": "10.91.0.2", "b_port": "GigabitEthernet0/0/2",
                    "link_type": "manual", "label": "手工链路", "remark": "拖拽创建",
                }
                r2 = c.post(f"/api/topology/{net}/manual-links", json=payload2, headers=ah)
                self.assertEqual(r2.status_code, 200, r2.text)
                self.assertEqual(r2.json()["link_type"], "manual")
                topo2 = c.get(f"/api/topology/{net}", headers=ah).json()
                me2 = next(e for e in topo2["edges"] if e.get("manual"))
                self.assertEqual(me2["kind"], "manual")
                self.assertEqual(me2["linkType"], "manual")
                self.assertTrue(me2["manual"])
            finally:
                for table in ("manual_links", "interface_table", "lldp_neighbors", "device_assets"):
                    db.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                row = db.query_one("SELECT id FROM networks WHERE name = ?", (net,))
                if row:
                    c.delete(f"/api/networks/{row['id']}", headers=ah)


class SecurityGuardTests(unittest.TestCase):
    def setUp(self):
        from netpivot import db
        from netpivot.services import guard

        db.init_db()
        self._saved = {k: db.get_setting(k, guard.DEFAULTS[k]) for k in guard.DEFAULTS}
        self._clear_guard(guard)

    def tearDown(self):
        from netpivot import db
        from netpivot.services import guard

        for k, v in self._saved.items():
            db.set_setting(k, v)
        self._clear_guard(guard)

    @staticmethod
    def _clear_guard(guard):
        for ip in ("testclient", "127.0.0.1", "8.8.8.8", "10.1.1.1"):
            guard.unblock(ip)
        with guard._lock:
            guard._hits.clear()
            guard._violations.clear()
            guard._login_fails.clear()

    @staticmethod
    def _login(c, username="admin", password="netpivot"):
        r = c.post("/api/auth/login", json={"username": username, "password": password})
        return r.json()

    def test_headers_public_mode_and_default_password(self):
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        with TestClient(app) as c:
            h = c.get("/api/health")
            self.assertEqual(h.status_code, 200)
            self.assertEqual(h.headers.get("x-content-type-options"), "nosniff")
            self.assertEqual(h.headers.get("x-frame-options"), "SAMEORIGIN")
            self.assertIn("default-src 'self'", h.headers.get("content-security-policy", ""))
            self.assertIn("no-store", h.headers.get("cache-control", ""))
            # 静态首页不应被强制 no-store
            idx = c.get("/")
            self.assertEqual(idx.status_code, 200)
            self.assertNotIn("no-store", idx.headers.get("cache-control", ""))

            token = self._login(c)["token"]
            auth = {"Authorization": f"Bearer {token}"}
            self.assertEqual(c.get("/api/overview", headers=auth).status_code, 200)

            # 公网模式 + 默认口令：业务接口被拒绝，文档关闭，健康检查仍可用
            db.set_setting("sec_public_mode", "true")
            r = c.get("/api/overview", headers=auth)
            self.assertEqual(r.status_code, 403)
            self.assertIn("默认", r.json()["detail"])
            self.assertEqual(c.get("/docs").status_code, 404)
            self.assertEqual(c.get("/api/health").status_code, 200)
            # 同源检查：公网模式下跨域 Origin 被拒绝
            r = c.get("/api/overview", headers={**auth, "Origin": "https://evil.example.com"})
            self.assertEqual(r.status_code, 403)
            db.set_setting("sec_public_mode", "false")
            self.assertEqual(c.get("/api/overview", headers=auth).status_code, 200)
            # 安全事件已记录
            ev = c.get("/api/audit?action=安全事件", headers=auth).json()
            self.assertGreaterEqual(ev["total"], 1)

    def test_ip_allowlist_rate_limit_and_block(self):
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.services import guard

        with TestClient(app) as c:
            # IP 白名单 + 受信任代理：仅当直连来源是受信任代理时才采信 XFF
            db.set_setting("sec_ip_allowlist", "10.0.0.0/8")
            db.set_setting("sec_trusted_proxies", "testclient")
            self.assertEqual(c.get("/api/health", headers={"X-Forwarded-For": "8.8.8.8"}).status_code, 403)
            self.assertEqual(c.get("/api/health", headers={"X-Forwarded-For": "10.1.1.1"}).status_code, 200)
            # 未配置受信任代理时忽略 XFF（TestClient 本机回环视为可信，不因伪造头改变来源）
            db.set_setting("sec_trusted_proxies", "")
            self.assertEqual(c.get("/api/health", headers={"X-Forwarded-For": "8.8.8.8"}).status_code, 200)
            db.set_setting("sec_ip_allowlist", "")
            self._clear_guard(guard)

            # 限流：超出阈值返回 429
            db.set_setting("sec_rate_limit_enabled", "true")
            db.set_setting("sec_rate_per_min", "10")
            self._clear_guard(guard)
            codes = [c.get("/api/health").status_code for _ in range(13)]
            self.assertIn(429, codes)
            self.assertEqual(codes[:10], [200] * 10)
            self._clear_guard(guard)
            db.set_setting("sec_rate_per_min", self._saved["sec_rate_per_min"])

            # 登录失败 IP 级封禁：达到阈值后该 IP 所有请求被拒绝
            db.set_setting("sec_login_fail_limit", "3")
            db.set_setting("sec_login_rate_per_min", "100")
            for i in range(3):
                r = c.post("/api/auth/login", json={"username": f"nobody_{i}", "password": "wrong-pass"})
                self.assertEqual(r.status_code, 400)
            r = c.get("/api/health")
            self.assertEqual(r.status_code, 403)
            self.assertIn("封禁", r.json()["detail"])
            guard.unblock("testclient")
            self.assertEqual(c.get("/api/health").status_code, 200)

    def test_must_change_password_flow(self):
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        with TestClient(app) as c:
            admin = self._login(c)
            ah = {"Authorization": f"Bearer {admin['token']}"}
            uname = f"ut_sec_{__import__('uuid').uuid4().hex[:6]}"
            created = c.post("/api/auth/users", json={"username": uname, "role": "maintainer", "enabled": True}, headers=ah)
            self.assertEqual(created.status_code, 200, created.text)
            pwd = created.json()["generated_password"]
            uid = created.json()["user"]["id"]
            first = self._login(c, uname, pwd)
            self.assertTrue(first["user"]["must_change_password"])
            uh = {"Authorization": f"Bearer {first['token']}"}
            r = c.get("/api/overview", headers=uh)
            self.assertEqual(r.status_code, 403)
            self.assertIn("修改密码", r.json()["detail"])
            self.assertEqual(c.get("/api/auth/me", headers=uh).status_code, 200)
            r = c.post("/api/auth/change-password", headers=uh,
                       json={"old_password": pwd, "new_password": "NetPivot@2026!"})
            self.assertEqual(r.status_code, 200, r.text)
            second = self._login(c, uname, "NetPivot@2026!")
            self.assertFalse(second["user"]["must_change_password"])
            self.assertEqual(c.get("/api/overview", headers={"Authorization": f"Bearer {second['token']}"}).status_code, 200)
            c.delete(f"/api/auth/users/{uid}", headers=ah)

    def test_default_admin_password_forced_change(self):
        """内置 admin 仍使用默认口令 netpivot 时：登录响应标记必须改密，非测试客户端业务接口被拒绝，改密后恢复。"""
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.security import hash_password
        from netpivot.services import guard

        with TestClient(app) as c:
            login = self._login(c)
            self.assertTrue(login["user"]["must_change_password"])
            ah = {"Authorization": f"Bearer {login['token']}"}
            me = c.get("/api/auth/me", headers=ah).json()
            self.assertTrue(me["must_change_password"])
            try:
                # 模拟真实来源（非 TestClient）：未改密前业务接口被拒绝，改密接口允许
                with patch.object(guard, "client_ip", return_value="127.0.0.1"):
                    r = c.get("/api/overview", headers=ah)
                    self.assertEqual(r.status_code, 403)
                    self.assertIn("修改密码", r.json()["detail"])
                    r = c.post("/api/auth/change-password", headers=ah,
                               json={"old_password": "netpivot", "new_password": "NetPivot@2026!"})
                    self.assertEqual(r.status_code, 200, r.text)
                # 改密后重新登录：不再强制改密
                new_login = self._login(c, "admin", "NetPivot@2026!")
                self.assertFalse(new_login["user"]["must_change_password"])
                nh = {"Authorization": f"Bearer {new_login['token']}"}
                self.assertEqual(c.get("/api/overview", headers=nh).status_code, 200)
            finally:
                # 恢复默认 admin 口令与状态，避免影响其他测试
                db.execute(
                    "UPDATE users SET password_hash = ?, must_change_password = 0 WHERE username = 'admin'",
                    (hash_password("netpivot"),),
                )
                db.execute("DELETE FROM user_sessions")
                guard._default_pw_cache.clear()

    def test_body_size_limit(self):
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.services import guard

        with TestClient(app) as c:
            db.set_setting("sec_max_body_mb", "1")
            self._clear_guard(guard)
            big = {"username": "a", "password": "x" * (1200 * 1024)}
            r = c.post("/api/auth/login", json=big)
            self.assertEqual(r.status_code, 413)
            db.set_setting("sec_max_body_mb", self._saved["sec_max_body_mb"])
            self._clear_guard(guard)
            r = c.post("/api/auth/login", json={"username": "admin", "password": "netpivot"})
            self.assertEqual(r.status_code, 200)


class OnboardingTests(unittest.TestCase):
    def test_onboarding_status_and_demo_seed(self):
        import shutil
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.core import sync

        with TestClient(app) as c:
            login = c.post("/api/auth/login", json={"username": "admin", "password": "netpivot"}).json()
            ah = {"Authorization": f"Bearer {login['token']}"}
            try:
                st = c.get("/api/onboarding", headers=ah).json()
                self.assertIn("steps", st)
                self.assertGreaterEqual(st["total"], 3)
                pwd_step = next(s for s in st["steps"] if s["key"] == "password")
                self.assertEqual(pwd_step["status"], "pending")
                # 一键生成脱敏演示数据
                r = c.post("/api/onboarding/demo", headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                res = r.json()
                self.assertTrue(res["ok"])
                self.assertEqual(res["network"], "DEMO")
                self.assertGreaterEqual(res["success"], 2)
                st2 = c.get("/api/onboarding", headers=ah).json()
                for key in ("snapshots", "parse", "ipam"):
                    step = next(s for s in st2["steps"] if s["key"] == key)
                    self.assertEqual(step["status"], "done", f"{key} 未完成")
                self.assertGreaterEqual(st2["counts"]["assets"], 2)
                self.assertGreaterEqual(st2["counts"]["devices"], 2)
                dev_list = c.get("/api/devices", headers=ah).json()
                demo_devs = [d for d in dev_list if d.get("ip", "").startswith("192.168.100.")]
                self.assertEqual(len(demo_devs), 2)
                topo = c.get("/api/topology/DEMO", headers=ah).json()
                self.assertGreaterEqual(topo["stats"]["nodes"], 2)
                self.assertGreaterEqual(topo["stats"]["edges"], 1)
                diag = c.get("/api/ops/diagnose?q=192.168.100.50&network=DEMO", headers=ah)
                self.assertEqual(diag.status_code, 200, diag.text)
            finally:
                try:
                    shutil.rmtree(sync.get_snapshot_root() / "DEMO", ignore_errors=True)
                    for table in ("device_assets", "lldp_neighbors", "arp_table", "mac_table", "route_table",
                                  "interface_table", "stp_table", "ip_addresses", "ip_history", "ip_subnets",
                                  "parse_runs", "change_events", "metric_samples", "device_configs", "alerts",
                                  "topology_layouts", "network_requests", "audit_logs"):
                        try:
                            db.execute(f"DELETE FROM {table} WHERE network_name = ?", ("DEMO",))
                        except Exception:
                            pass
                    demo_rows = db.query("SELECT id FROM devices WHERE ip LIKE '192.168.100.%'")
                    if demo_rows:
                        db.execute(
                            f"DELETE FROM devices WHERE id IN ({','.join('?' * len(demo_rows))})",
                            [r["id"] for r in demo_rows],
                        )
                    db.execute("DELETE FROM networks WHERE name = 'DEMO'")
                except Exception:
                    pass


_REAL_ENV = os.environ.get("NETPIVOT_REAL_SNAPSHOTS", "").strip()
class DeviceExecTests(unittest.TestCase):
    def _login_admin(self, c):
        r = c.post("/api/auth/login", json={"username": "admin", "password": "netpivot"})
        self.assertEqual(r.status_code, 200, r.text)
        return {"Authorization": f"Bearer {r.json()['token']}"}

    def _make_user(self, c, ah, role, prefix):
        import uuid
        uname = f"{prefix}_{uuid.uuid4().hex[:6]}"
        created = c.post("/api/auth/users", json={"username": uname, "role": role, "enabled": True}, headers=ah)
        self.assertEqual(created.status_code, 200, created.text)
        pwd = created.json()["generated_password"]
        uid = created.json()["user"]["id"]
        login = c.post("/api/auth/login", json={"username": uname, "password": pwd})
        self.assertEqual(login.status_code, 200, login.text)
        token = login.json()["token"]
        cfg = c.post("/api/auth/change-password", headers={"Authorization": f"Bearer {token}"},
                     json={"old_password": pwd, "new_password": "NetPivot@2026!"})
        self.assertEqual(cfg.status_code, 200, cfg.text)
        login2 = c.post("/api/auth/login", json={"username": uname, "password": "NetPivot@2026!"})
        self.assertEqual(login2.status_code, 200, login2.text)
        return uid, {"Authorization": f"Bearer {login2.json()['token']}"}

    def test_command_policy(self):
        from netpivot.services import device_exec as de
        self.assertEqual(de.validate_command("display version", read_only=True), "display version")
        self.assertEqual(de.validate_command("show version", role="maintainer"), "show version")
        # 常见命令缩写兼容
        for abbr in ("disp inter brief", "dis inter", "disp version", "sho ip int br", "ver", "scr 0 temporary"):
            self.assertEqual(de.validate_command(abbr, role="maintainer"), abbr)
        for unsafe in ("sav", "sys", "reb", "del flash:/x", "shutdown"):
            with self.assertRaises(de.DeviceExecError, msg=unsafe):
                de.validate_command(unsafe, role="maintainer")
        self.assertEqual(de.validate_command("ping 192.0.2.1", role="maintainer"), "ping 192.0.2.1")
        self.assertEqual(de.validate_command("system-view", role="admin"), "system-view")
        for bad in ("reboot", "reset saved-configuration", "save", "write memory", "delete flash:/x",
                    "undo shutdown", "shutdown", "erase startup-config", "local-user test privilege 15"):
            with self.assertRaises(de.DeviceExecError, msg=bad):
                de.validate_command(bad, role="admin")
        for bad in ("system-view", "interface GigabitEthernet0/0/1", "save", "undo vlan 10", "reboot",
                    "display version\nreboot", "display version;reboot"):
            with self.assertRaises(de.DeviceExecError, msg=bad):
                de.validate_command(bad, role="maintainer")
        with self.assertRaises(de.DeviceExecError):
            de.validate_command("   ", role="admin")

    def test_exec_api_permissions_one_shot_and_ws(self):
        import uuid
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.services import device_exec as de

        with TestClient(app) as c:
            ah = self._login_admin(c)
            uid_m = uuid.uuid4().hex[:6]
            maint_uid, mh = self._make_user(c, ah, "maintainer", "ut_exec_m")
            req_uid, rh = self._make_user(c, ah, "requester", "ut_exec_r")
            cred = c.post("/api/credentials", json={
                "name": f"ut_exec_cred_{uid_m}", "protocol": "ssh", "username": "netops",
                "password": "Lab@Pass12345", "description": "单测模拟凭证",
            }, headers=ah)
            self.assertEqual(cred.status_code, 200, cred.text)
            cred_id = cred.json()["id"]
            dev = c.post("/api/devices", json={
                "name": "UT-EXEC-SW", "ip": "192.0.2.99", "vendor": "huawei",
                "credential_id": cred_id, "device_type": "access", "description": "单测设备",
            }, headers=ah)
            self.assertEqual(dev.status_code, 200, dev.text)
            did = dev.json()["id"]
            fake_dev = {"id": did, "name": "UT-EXEC-SW", "ip": "192.0.2.99", "vendor": "huawei", "network_names": []}
            fake_conn = object()
            try:
                # 权限：网络申请人员无权使用
                self.assertEqual(c.post("/api/device-exec/run", json={"device_id": did, "command": "display version"},
                                        headers=rh).status_code, 403)
                self.assertEqual(c.post("/api/device-exec/session", json={"device_id": did},
                                        headers=rh).status_code, 403)
                # 高危命令在连接设备前即被拦截
                r = c.post("/api/device-exec/run", json={"device_id": did, "command": "reboot"}, headers=ah)
                self.assertEqual(r.status_code, 400)
                self.assertIn("禁止", r.json()["detail"])
                # 单次执行（mock 设备连接）
                with patch.object(de, "connect_device", return_value=(fake_dev, fake_conn)), \
                     patch.object(de, "exec_on_connection", return_value="Huawei VRP version 5.160"), \
                     patch.object(de, "close_connection"):
                    r = c.post("/api/device-exec/run", json={"device_id": did, "command": "display version"}, headers=ah)
                    self.assertEqual(r.status_code, 200, r.text)
                    self.assertIn("VRP version", r.json()["output"])
                    self.assertFalse(r.json()["read_only"])
                    # 维护人员：只读命令允许
                    r = c.post("/api/device-exec/run", json={"device_id": did, "command": "display version"}, headers=mh)
                    self.assertEqual(r.status_code, 200, r.text)
                    self.assertTrue(r.json()["read_only"])
                    # 维护人员：配置/高危命令拒绝
                    for bad in ("system-view", "save", "undo shutdown"):
                        r = c.post("/api/device-exec/run", json={"device_id": did, "command": bad}, headers=mh)
                        self.assertEqual(r.status_code, 400, f"{bad}: {r.text}")
                    # 交互式终端 WebSocket（mock 设备连接）
                    with patch.object(de, "connect_device", return_value=(fake_dev, fake_conn)), \
                         patch.object(de, "exec_on_connection", return_value="VRP version output"), \
                         patch.object(de, "current_prompt", return_value="<UT-EXEC-SW>"), \
                         patch.object(de, "close_connection"):
                        t = c.post("/api/device-exec/session", json={"device_id": did, "read_only": True}, headers=ah)
                        self.assertEqual(t.status_code, 200, t.text)
                        ticket = t.json()["ticket"]
                        with c.websocket_connect(f"/api/device-exec/ws?ticket={ticket}") as ws:
                            first = ws.receive_json()
                            self.assertEqual(first["type"], "info")
                            self.assertEqual(ws.receive_json()["type"], "prompt")
                            ws.send_json({"type": "command", "command": "display version"})
                            out_msg = ws.receive_json()
                            self.assertEqual(out_msg["type"], "output")
                            self.assertIn("VRP version output", out_msg["data"])
                            self.assertEqual(ws.receive_json()["prompt"], "<UT-EXEC-SW>")
                            ws.send_json({"type": "command", "command": "reboot"})
                            err_msg = ws.receive_json()
                            self.assertEqual(err_msg["type"], "error")
                            self.assertIn("禁止", err_msg["message"])
                            ws.receive_json()  # prompt
                            ws.send_json({"type": "command", "command": "/exit"})
                            self.assertEqual(ws.receive_json()["type"], "closed")
                        # 票据一次性使用
                        with self.assertRaises(Exception):
                            with c.websocket_connect(f"/api/device-exec/ws?ticket={ticket}") as ws2:
                                ws2.receive_json()
                        # 维护人员票据强制只读
                        tm = c.post("/api/device-exec/session", json={"device_id": did, "read_only": False}, headers=mh)
                        self.assertEqual(tm.status_code, 200, tm.text)
                        self.assertTrue(tm.json()["read_only"])
                # 会话记录与审计（服务端在 WebSocket 关闭后异步落库，稍等片刻）
                import time
                time.sleep(0.4)
                sessions = c.get("/api/device-exec/sessions", headers=ah).json()
                self.assertTrue(any(s["device_name"] == "UT-EXEC-SW" for s in sessions))
                latest = next(s for s in sessions if s["device_name"] == "UT-EXEC-SW")
                self.assertEqual(latest["command_count"], 1)
                self.assertEqual(latest["mode"], "readonly")
                # 会话日志详情（管理员/会话所属用户可查看与复制）
                detail = c.get(f"/api/device-exec/sessions/{latest['id']}", headers=ah)
                self.assertEqual(detail.status_code, 200, detail.text)
                text = detail.json()["text"]
                self.assertIn("display version", text)
                self.assertIn("VRP version output", text)
                self.assertIn("会话ID", text)
                self.assertEqual(c.get(f"/api/device-exec/sessions/{latest['id']}", headers=mh).status_code, 403)
                audits = db.query("SELECT action, detail FROM audit_logs WHERE action IN ('执行设备命令','设备命令被拦截','交互式终端会话') ORDER BY id DESC LIMIT 20")
                self.assertTrue(any(a["action"] == "执行设备命令" for a in audits))
                self.assertTrue(any(a["action"] == "设备命令被拦截" for a in audits))
                self.assertTrue(any(a["action"] == "交互式终端会话" for a in audits))
            finally:
                db.execute("DELETE FROM device_exec_sessions WHERE device_name = 'UT-EXEC-SW' OR username LIKE 'ut_exec_%'")
                db.execute("DELETE FROM devices WHERE id = ?", (did,))
                db.execute("DELETE FROM credentials WHERE id = ?", (cred_id,))
                for uid in (maint_uid, req_uid):
                    try:
                        c.delete(f"/api/auth/users/{uid}", headers=ah)
                    except Exception:
                        pass


REAL_SNAPSHOTS = Path(_REAL_ENV).expanduser() if _REAL_ENV else None


@unittest.skipUnless(REAL_SNAPSHOTS is not None and REAL_SNAPSHOTS.exists(),
                     "未设置 NETPIVOT_REAL_SNAPSHOTS 或目录不存在，跳过真实快照解析测试")
class RealSnapshotTests(unittest.TestCase):
    def test_real_huawei_snapshot(self):
        files = list(REAL_SNAPSHOTS.glob("OA/*/*.txt"))
        if not files:
            self.skipTest("没有 OA 快照文件")
        f = files[0]
        text = f.read_text(encoding="utf-8", errors="ignore")
        r = parser.parse_snapshot_text(text, f.stem, "OA")
        self.assertNotEqual(r["asset"]["hostname"], "Unknown")
        self.assertGreater(len(r["lldp"]) + len(r["interfaces"]), 0)

    def test_real_sync_scan(self):
        old_root = sync.get_snapshot_root()
        try:
            db.set_setting("snapshot_root", str(REAL_SNAPSHOTS))
            tree = sync.scan_snapshot_tree()
            self.assertGreater(len(tree), 0)
            latest = sync.find_latest_snapshots("OA")
            self.assertGreater(len(latest), 0)
        finally:
            db.set_setting("snapshot_root", str(old_root))


if __name__ == "__main__":
    unittest.main(verbosity=2)
