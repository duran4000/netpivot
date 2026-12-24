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
os.environ["NETPIVOT_TEST_MODE"] = "1"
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


class NetmikoPlatformTests(unittest.TestCase):
    def test_telnet_device_types_use_telnet_driver(self):
        """华为/H3C 等 Telnet 采集必须映射到 *_telnet 平台，不能复用 SSH 平台。"""
        self.assertEqual(V.netmiko_device_type("huawei", "telnet"), "huawei_telnet")
        self.assertEqual(V.netmiko_device_type("huawei", "ssh"), "huawei")
        self.assertEqual(V.netmiko_device_type("h3c", "telnet"), "hp_comware_telnet")
        self.assertEqual(V.netmiko_device_type("h3c", "ssh"), "hp_comware")
        self.assertEqual(V.netmiko_device_type("cisco", "telnet"), "cisco_ios_telnet")
        self.assertEqual(V.netmiko_device_type("zte", "telnet"), "zte_zxros_telnet")
        self.assertEqual(V.netmiko_device_type("tplink", "telnet"), "tplink_jetstream_telnet")
        # 未知厂商默认按华为处理，Telnet 同样必须使用 telnet 驱动
        self.assertEqual(V.netmiko_device_type("unknown_vendor", "telnet"), "huawei_telnet")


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

    def test_lldp_reverse_resolves_misreported_neighbor(self):
        # TP-Link 等设备上报的邻居 sysname/管理 IP 与实际不一致（如默认 192.168.1.253），
        # 应通过邻居侧的反向 LLDP 记录还原真实对端，避免生成假节点和假环路
        net = "T_REV"
        try:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                VALUES (?,'10.18.0.1','AGG-A','Huawei','S5335')""", (net,))
                conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                VALUES (?,'10.18.0.2','ACC-B','tplink','TL-SG3428')""", (net,))
                # 汇聚设备侧正常上报
                conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                                remote_device_name, remote_interface, remote_ip) VALUES (?,?,?,?,?,?)""",
                             (net, "10.18.0.1", "XGigabitEthernet0/0/1", "ACC-B", "GE1/0/28", "10.18.0.2"))
                # TP-Link 侧上报错误的邻居名与默认管理 IP
                conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                                remote_device_name, remote_interface, remote_ip) VALUES (?,?,?,?,?,?)""",
                             (net, "10.18.0.2", "Gi1/0/28", "WRONG-NAME", "XGigabitEthernet0/0/1", "192.168.1.253"))
            g = topology.build_graph(net)
            self.assertEqual({n["ip"] for n in g["nodes"]}, {"10.18.0.1", "10.18.0.2"})
            self.assertEqual(len(g["edges"]), 1)
            e = g["edges"][0]
            self.assertTrue(e["mutual"])
            self.assertEqual({e["sourcePort"], e["targetPort"]},
                             {"XGigabitEthernet0/0/1", "GE1/0/28"})
            self.assertEqual(analysis.audit(net)["summary"]["cycles"], 0)
        finally:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))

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

    def test_network_root_device_reference(self):
        net = "T_ROOT"
        try:
            with db.session() as conn:
                conn.execute("DELETE FROM networks WHERE name = ?", (net,))
                for table in ("device_assets", "lldp_neighbors", "arp_table", "mac_table"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                conn.execute("INSERT INTO networks(name, description, root_ip) VALUES (?,?,?)",
                             (net, "", "10.7.0.2"))
                for ip, host in (("10.7.0.1", "CORE-GW"), ("10.7.0.2", "AGG-HJ"), ("10.7.0.3", "EDGE-1L")):
                    conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                    VALUES (?,?,?,'Huawei','S5335')""", (net, ip, host))
                for dev, local, rname, rport, rip in (
                    ("10.7.0.1", "GigabitEthernet0/0/1", "AGG-HJ", "GigabitEthernet0/0/1", "10.7.0.2"),
                    ("10.7.0.2", "GigabitEthernet0/0/1", "CORE-GW", "GigabitEthernet0/0/1", "10.7.0.1"),
                    ("10.7.0.2", "GigabitEthernet0/0/2", "EDGE-1L", "GigabitEthernet0/0/1", "10.7.0.3"),
                    ("10.7.0.3", "GigabitEthernet0/0/1", "AGG-HJ", "GigabitEthernet0/0/2", "10.7.0.2"),
                ):
                    conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                                    remote_device_name, remote_interface, remote_ip)
                                    VALUES (?,?,?,?,?,?)""", (net, dev, local, rname, rport, rip))
                conn.execute("""INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address,
                                interface, type, vlan) VALUES (?,'10.7.0.1','10.7.0.50','2cf0-5d46-540b',
                                'GigabitEthernet0/0/1','Static','6')""", (net,))
                conn.execute("""INSERT INTO mac_table(network_name, device_ip, mac_address, vlan, interface, type)
                                VALUES (?,'10.7.0.1','2cf0-5d46-540b','6','GigabitEthernet0/0/1','dynamic')""", (net,))
                conn.execute("""INSERT INTO mac_table(network_name, device_ip, mac_address, vlan, interface, type)
                                VALUES (?,'10.7.0.3','2cf0-5d46-540b','6','GigabitEthernet0/0/8','static')""", (net,))
            g = topology.build_graph(net)
            self.assertEqual(g["root"]["ip"], "10.7.0.2")
            root_nodes = [n for n in g["nodes"] if n.get("isRoot")]
            self.assertEqual(len(root_nodes), 1)
            self.assertEqual(root_nodes[0]["ip"], "10.7.0.2")
            # 根设备为 AGG（10.7.0.2），EDGE-1L 层级为 1（默认以网关 CORE 为根则为 2）
            res = analysis.find_terminal("10.7.0.50", net)
            top = next(r for r in res if r["switch_name"] == "EDGE-1L")
            self.assertEqual(top["topology_depth"], 1)
            self.assertEqual(top["root_ip"], "10.7.0.2")
        finally:
            with db.session() as conn:
                conn.execute("DELETE FROM networks WHERE name = ?", (net,))
                for table in ("device_assets", "lldp_neighbors", "arp_table", "mac_table"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))

    def test_audit(self):
        a = analysis.audit("T")
        self.assertEqual(a["summary"]["bridges"], 1)
        self.assertEqual(a["summary"]["redundantPairs"], 0)
        self.assertEqual(a["summary"]["cycles"], 0)
        # 单链路仅统计，不再作为告警/发现项
        self.assertFalse(any(f.get("type") == "spof_link" for f in a["findings"]))
        self.assertFalse(any(f.get("severity") == "warning" and "单链路" in f.get("title", "") for f in a["findings"]))

    def test_audit_loop_reports_ports_and_links(self):
        net = "T_LOOP"
        try:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                for i, name in enumerate(("SW-A", "SW-B", "SW-C"), 1):
                    conn.execute(
                        """INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                           VALUES (?,'10.19.0.{}',?,'Huawei','S5720')""".format(i),
                        (net, name),
                    )
                # A—B—C—A 三角环路，每条链路带明确端口
                for src_ip, local, dst_name, remote, remote_ip in (
                    ("10.19.0.1", "GigabitEthernet0/0/1", "SW-B", "GigabitEthernet0/0/2", "10.19.0.2"),
                    ("10.19.0.2", "GigabitEthernet0/0/1", "SW-C", "GigabitEthernet0/0/2", "10.19.0.3"),
                    ("10.19.0.3", "GigabitEthernet0/0/1", "SW-A", "GigabitEthernet0/0/2", "10.19.0.1"),
                ):
                    conn.execute(
                        """INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                           remote_device_name, remote_interface, remote_ip) VALUES (?,?,?,?,?,?)""",
                        (net, src_ip, local, dst_name, remote, remote_ip),
                    )
            a = analysis.audit(net)
            self.assertEqual(a["summary"]["cycles"], 1)
            loop = next(f for f in a["findings"] if f.get("type") == "loop")
            # 详情中能看到环路经过的端口，且提供可用于拓扑高亮的链路列表
            self.assertIn("GigabitEthernet0/0/1", loop["detail"])
            self.assertIn("GigabitEthernet0/0/2", loop["detail"])
            self.assertEqual(len(loop.get("links") or []), 3)
            self.assertTrue(all(l.get("srcPort") and l.get("dstPort") for l in loop["links"]))
        finally:
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))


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
                self.assertEqual(sub["gateway"], 1)   # 网关单独统计
                self.assertEqual(sub["reserved"], 3)  # 保留地址（含网段网络/广播地址）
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
                self.assertEqual(grid["totals"]["ips"], 8)
                tiles = {t["ip_address"]: t["tile_state"] for t in grid["groups"][0]["ips"]}
                self.assertEqual(tiles["10.77.0.0"], "reserved")   # 网段网络地址补齐显示
                self.assertEqual(tiles["10.77.0.1"], "gateway")
                self.assertTrue(next(t for t in grid["groups"][0]["ips"] if t["ip_address"] == "10.77.0.1")["is_gateway"])
                self.assertEqual(tiles["10.77.0.2"], "free")
                self.assertEqual(tiles["10.77.0.6"], "reserved")
                self.assertEqual(tiles["10.77.0.7"], "reserved")   # 网段广播地址补齐显示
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
                # 重复分配 / 网关 / 保留地址校验；多个 IP 共用同一 MAC（如多子网网关）允许登记
                self.assertEqual(c.post("/api/ipam/ips/allocate", json={"network_name": net, "ip_address": "10.77.0.2", "owner": "李四"}, headers=ah).status_code, 400)
                self.assertEqual(c.post("/api/ipam/ips/allocate", json={"network_name": net, "ip_address": "10.77.0.1", "owner": "x"}, headers=ah).status_code, 400)
                self.assertEqual(c.post("/api/ipam/ips/allocate", json={"network_name": net, "ip_address": "10.77.0.6", "owner": "x"}, headers=ah).status_code, 400)
                r = c.post("/api/ipam/ips/allocate", json={"network_name": net, "ip_address": "10.77.0.3", "mac_address": "00e0-fc00-0002", "owner": "共用网关MAC"}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["mac_address"], "00e0fc000002")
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
                self.assertEqual(gtiles["10.88.0.1"], "gateway")
                # 冲突处理：保留登记 MAC（忽略本次快照观测差异，冲突消失）
                row5 = c.get(f"/api/ipam/ips?subnet_id={sid}&q=10.88.0.5", headers=ah).json()["items"][0]
                r = c.post("/api/ipam/conflicts/resolve", json={"ip_id": row5["id"], "action": "keep_ledger_mac"}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                conflicts = c.get(f"/api/ipam/conflicts?network={net}", headers=ah).json()["items"]
                self.assertFalse(any(x["type"] == "mac_mismatch" and x["ip_address"] == "10.88.0.5" for x in conflicts))
                self.assertEqual(db.query_one("SELECT mac_address FROM ip_addresses WHERE id = ?", (row5["id"],))["mac_address"], "00e0fc000005")
                # 冲突处理：采纳快照观测 MAC（覆盖登记 MAC）
                r = c.post("/api/ipam/conflicts/resolve", json={"ip_id": row5["id"], "action": "adopt_snapshot_mac"}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(db.query_one("SELECT mac_address FROM ip_addresses WHERE id = ?", (row5["id"],))["mac_address"], "00e0fc999999")
                conflicts = c.get(f"/api/ipam/conflicts?network={net}", headers=ah).json()["items"]
                self.assertFalse(any(x["type"] == "mac_mismatch" and x["ip_address"] == "10.88.0.5" for x in conflicts))
                # 多个 IP 共用同一 MAC（如同 VLAN 接口下的多个子网网关）视为正常，不产生冲突
                r = c.post("/api/ipam/ips/allocate", json={"network_name": net, "ip_address": "10.88.0.6", "mac_address": "00e0-fc99-99-99", "owner": "共用MAC"}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                conflicts = c.get(f"/api/ipam/conflicts?network={net}", headers=ah).json()["items"]
                self.assertFalse(any(x["type"].startswith("duplicate_mac") for x in conflicts))
                row6 = c.get(f"/api/ipam/ips?subnet_id={sid}&q=10.88.0.6", headers=ah).json()["items"][0]
                self.assertEqual(row6["mac_address"], "00e0fc999999")
                self.assertEqual(db.query_one("SELECT mac_address FROM ip_addresses WHERE id = ?", (row5["id"],))["mac_address"], "00e0fc999999")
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
        # 复用进程内缓存的管理员会话，避免大量用例反复登录触发登录限流
        cached = getattr(OpsFeatureTests, "_admin_token", "")
        if cached:
            chk = c.get("/api/auth/me", headers={"Authorization": f"Bearer {cached}"})
            if chk.status_code == 200:
                return {"Authorization": f"Bearer {cached}"}
        r = c.post("/api/auth/login", json={"username": "admin", "password": "netpivot"})
        data = r.json()
        if "token" not in data:
            raise AssertionError(f"管理员登录失败: {r.status_code} {r.text}")
        OpsFeatureTests._admin_token = data["token"]
        return {"Authorization": f"Bearer {data['token']}"}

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

    def test_alert_silence_flap_ip_expiry_and_sessions(self):
        """告警静默/抖动抑制、IP 到期回收提示、登录会话列表。"""
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.services import alerts as alerts_svc

        with TestClient(app) as c:
            ah = self._admin(c)
            s = self._suffix()
            net = f"UTSIL_{s}"
            self.assertEqual(c.post("/api/networks", json={"name": net}, headers=ah).status_code, 200)
            sil_id = 0
            try:
                # 维护窗口：静默期间告警照常记录，但标记 silenced
                r = c.post("/api/alerts/silences",
                           json={"network_name": net, "hours": 2, "reason": "割接测试"}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                sil_id = r.json()["id"]
                listed = c.get("/api/alerts/silences", headers=ah).json()["items"]
                self.assertTrue(any(x["id"] == sil_id and x["active"] for x in listed))
                row = alerts_svc.create(net, "link_removed", "测试链路消失", "GE0/0/1",
                                        object_type="link", object_id="l1")
                self.assertEqual(int(row["silenced"]), 1)
                # 删除静默后新告警不再静默
                self.assertEqual(c.delete(f"/api/alerts/silences/{sil_id}", headers=ah).status_code, 200)
                sil_id = 0
                self.assertIsNone(alerts_svc.active_silence(net, "link_removed"))
                row2 = alerts_svc.create(net, "link_removed", "测试链路消失2", "GE0/0/2",
                                         object_type="link", object_id="l2")
                self.assertEqual(int(row2["silenced"]), 0)
                # 抖动抑制：关闭后立即重现，累计抖动次数
                alerts_svc.close(row2["id"], {"username": "admin"})
                again = alerts_svc.create(net, "link_removed", "测试链路消失2", "GE0/0/2",
                                          object_type="link", object_id="l2")
                self.assertGreaterEqual(int(again["flap_count"]), 1)

                # IP 到期：过去时间应出现在临期清单并标记已过期
                subnet = c.post("/api/ipam/subnets",
                                json={"network_name": net, "cidr": "10.201.0.0/24", "gateway": "10.201.0.1"},
                                headers=ah).json()
                self.assertIsNotNone(subnet.get("id"))
                a = c.post("/api/ipam/ips/allocate",
                           json={"network_name": net, "ip_address": "10.201.0.20", "owner": "张三",
                                 "expires_at": "2020-01-01 00:00:00"}, headers=ah)
                self.assertEqual(a.status_code, 200, a.text)
                self.assertEqual(a.json()["expires_at"], "2020-01-01 00:00:00")
                self.assertTrue(a.json()["expired"])
                exp = c.get(f"/api/ipam/ips/expiring?days=30&network={net}", headers=ah).json()
                self.assertGreaterEqual(exp["expired"], 1)
                self.assertTrue(any(x["ip_address"] == "10.201.0.20" for x in exp["items"]))

                # 登录会话：当前会话可见，且不返回令牌
                sess = c.get("/api/auth/sessions", headers=ah).json()["items"]
                self.assertTrue(any(x.get("current") for x in sess))
                self.assertTrue(all("token" not in x for x in sess))
            finally:
                try:
                    if sil_id:
                        db.execute("DELETE FROM alert_silences WHERE id = ?", (sil_id,))
                    db.execute("DELETE FROM alert_silences WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM ip_addresses WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM ip_subnets WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM ip_history WHERE network_name = ?", (net,))
                    db.execute("DELETE FROM alerts WHERE network_name = ?", (net,))
                    nid = db.query_one("SELECT id FROM networks WHERE name = ?", (net,))
                    if nid:
                        c.delete(f"/api/networks/{nid['id']}", headers=ah)
                except Exception:
                    pass

    def test_migration_package_export(self):
        """整机迁移包应包含数据库、主密钥与清单，且不把历史迁移包再次打包。"""
        import json
        import zipfile

        from netpivot.services import crypto, migration

        crypto.encrypt("probe")  # 确保主密钥已生成，迁移包必须携带
        res = migration.export_package(include_files=True)
        self.assertTrue(res["name"].endswith(".zip"))
        self.assertGreater(res["size"], 1000)
        with zipfile.ZipFile(res["path"]) as zf:
            names = set(zf.namelist())
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        self.assertIn("db/netpivot.db", names)
        self.assertIn("secret/.master.key", names)
        self.assertEqual(manifest["package_version"], migration.PACKAGE_VERSION)
        self.assertTrue(manifest["has_master_key"])
        self.assertIn("counts", manifest)
        self.assertFalse(any(n.startswith("files/exports/netpivot-migration-") for n in names))
        try:
            from pathlib import Path

            Path(res["path"]).unlink()
        except OSError:
            pass

    def test_snapshot_delete_batch_and_clear(self):
        """快照单个删除、批量删除、按网络清空：文件移入备份目录并清理空目录，维护人员无权限。"""
        import shutil

        from fastapi.testclient import TestClient
        from netpivot.app import app
        from netpivot.core import sync

        with TestClient(app) as c:
            ah = self._admin(c)
            root = sync.get_snapshot_root()
            net = f"UTSNAP_{self._suffix()}"
            b1 = root / net / "20261224_000001_full_snapshot"
            b2 = root / net / "20261224_000002_full_snapshot"
            b1.mkdir(parents=True, exist_ok=True)
            b2.mkdir(parents=True, exist_ok=True)
            f1, f2, f3 = b1 / "10.9.0.1.txt", b1 / "10.9.0.2.txt", b2 / "10.9.0.1.txt"
            for p in (f1, f2, f3):
                p.write_text("dummy", encoding="utf-8")
            uid = None
            try:
                # 单个删除
                r = c.delete("/api/snapshots/file", params={"path": str(f1)}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertFalse(f1.exists())
                # 批量删除
                r2 = c.post("/api/snapshots/delete", json={"paths": [str(f2), str(f3)]}, headers=ah)
                self.assertEqual(r2.status_code, 200, r2.text)
                self.assertEqual(r2.json()["deleted"], 2)
                self.assertTrue(r2.json()["backup_dir"])
                self.assertFalse(f2.exists() or f3.exists())
                # 按网络清空
                b1.mkdir(parents=True, exist_ok=True)
                (b1 / "10.9.0.3.txt").write_text("dummy", encoding="utf-8")
                r3 = c.post("/api/snapshots/clear", json={"network": net}, headers=ah)
                self.assertEqual(r3.status_code, 200, r3.text)
                self.assertEqual(r3.json()["deleted"], 1)
                self.assertFalse((root / net).exists())
                # 维护人员无权删除
                mu = c.post("/api/auth/users",
                            json={"username": f"ut_snap_m_{self._suffix()}", "role": "maintainer", "enabled": True},
                            headers=ah).json()
                uid = mu["user"]["id"]
                mh = login_ready_user(c, mu["user"]["username"], mu["generated_password"])
                b1.mkdir(parents=True, exist_ok=True)
                (b1 / "10.9.0.4.txt").write_text("dummy", encoding="utf-8")
                self.assertEqual(c.post("/api/snapshots/clear", json={"network": net}, headers=mh).status_code, 403)
                self.assertEqual(c.post("/api/snapshots/delete", json={"paths": [str(b1 / "10.9.0.4.txt")]}, headers=mh).status_code, 403)
            finally:
                shutil.rmtree(root / net, ignore_errors=True)
                if uid:
                    c.delete(f"/api/auth/users/{uid}", headers=ah)

    def test_oui_vendor_lookup(self):
        """内置 IEEE OUI 数据库应识别常见厂商，并排除 1111-1111-1111 占位 MAC。"""
        from netpivot.services import terminals

        self.assertEqual(terminals.oui_vendor("00:00:0c:11:22:33"), "Cisco")
        self.assertEqual(terminals.oui_vendor("48:27:c5:37:3d:e7"), "Huawei")
        self.assertEqual(terminals.oui_vendor("2c:f0:5d:46:31:22"), "MSI")
        self.assertEqual(terminals.oui_vendor("64:6e:97:11:22:33"), "TP-Link")
        self.assertEqual(terminals.oui_vendor("11:11:11:11:11:11"), "")
        self.assertEqual(terminals.oui_vendor("ffff-ffff-ffff"), "")
        self.assertEqual(terminals.oui_vendor("not-a-mac"), "")
        self.assertEqual(terminals.guess_kind("48:27:c5:37:3d:e7"), "网络设备")

    def test_raisecom_vendor_and_lldp_parse(self):
        """Raisecom 设备识别厂商、版本资产与 show lldp remote 邻居表解析。"""
        from netpivot.core import vendor as V
        from netpivot.core.parser import parse_snapshot_text

        sample = """AL-yidong-xindalou-OA-SW#show lldp remote
Port       ChassisId          PortId       SysName   MgtAddress      ExpiredTime
--------------------------------------------------------------------------------
line1      CC1A.FAA5.9E90     gei_5/4      6220_anlu 189.134.6.40    101
client3    YANG               10E7.C638.90           N/A             2969
client3    DESKTOP-E38IGBC    00E0.4CF8.6B           N/A             2666
AL-yidong-xindalou-OA-SW#show arp
ARP table aging-time: 1200 seconds(default: 1200s)
Ip Address         Mac Address           Type     Interface ip
-------------------------------------------------------
     172.31.7.30  4827.c537.3dee        dynamic   0
Total: 1
AL-yidong-xindalou-OA-SW#show version
Raisecom Operating System Software
Product name: RC551B-4FE-S1-AC
Software Version: V1.0.2.20121211
Serial number: 100504005920S13513S0069P
Switch uptime is 11 days, 17 hours, 1 minutes
AL-yidong-xindalou-OA-SW#
"""
        self.assertEqual(V.detect_vendor(sample), "raisecom")
        self.assertEqual(V.normalize_vendor("Raisecom"), "raisecom")
        self.assertEqual(V.netmiko_device_type("raisecom", "telnet"), "raisecom_ros_telnet")
        self.assertEqual(V.VENDOR_COMMANDS["raisecom"]["get_lldp_detail"], "show lldp remote")
        res = parse_snapshot_text(sample, "172.31.7.60", "OA")
        self.assertEqual(res["vendor"], "raisecom")
        self.assertEqual(res["asset"]["hostname"], "AL-yidong-xindalou-OA-SW")
        self.assertEqual(res["asset"]["model"], "RC551B-4FE-S1-AC")
        self.assertEqual(res["asset"]["software_version"], "V1.0.2.20121211")
        # 只有带 SysName + 管理 IP 的条目是网络邻居（进入拓扑）；client3 上的都是终端
        self.assertEqual(len(res["lldp"]), 1)
        first = res["lldp"][0]
        self.assertEqual(first["local_interface"], "line1")
        self.assertEqual(first["remote_device_name"], "6220_anlu")
        self.assertEqual(first["remote_interface"], "gei_5/4")
        self.assertEqual(first["remote_ip"], "189.134.6.40")
        self.assertEqual(len(res["terminal_lldp"]), 2)
        client = res["terminal_lldp"][0]
        self.assertEqual(client["local_interface"], "client3")
        self.assertEqual(client["remote_device_name"], "YANG")
        self.assertEqual(client["remote_interface"], "10E7.C638.90")
        self.assertEqual(client["remote_ip"], "")
        # Raisecom ARP 解析
        self.assertEqual(len(res["arp"]), 1)
        self.assertEqual(res["arp"][0]["ip_address"], "172.31.7.30")
        self.assertEqual(res["arp"][0]["type"], "Dynamic")

    def test_vlan_interface_gateways_and_reserved_detection(self):
        """VLAN 接口子网网关与子网网络/广播地址应自动识别为网关/保留地址，不再算未登记占用。"""
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        with TestClient(app) as c:
            ah = self._admin(c)
            s = uuid.uuid4().hex[:6]
            o = uuid.uuid4().int % 60 + 120
            net = f"UTGW_{s}"
            gw1, gw2, dev_ip = f"10.{o}.0.1", f"10.{o}.0.65", f"10.{o}.0.254"
            base = f"10.{o}.0.0/22"
            nid = None
            did = None
            try:
                nid = c.post("/api/networks", json={"name": net}, headers=ah).json()["id"]
                r = c.post("/api/ipam/subnets", json={"network_name": net, "cidr": base, "gateway": gw1}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                sid = r.json()["id"]
                with db.session() as conn:
                    cur = conn.execute("INSERT INTO devices(name, ip, device_uid, vendor) VALUES (?,?,?,?)",
                                       (f"UT-GW-{s}", dev_ip, f"NP-GW-{s}", "huawei"))
                    did = cur.lastrowid
                    conn.execute("INSERT INTO network_devices(network_id, device_id) VALUES (?,?)", (nid, did))
                    for dest, mask, nh, iface in ((f"10.{o}.0.0", "26", gw1, "Vlanif2"),
                                                  (f"10.{o}.0.64", "26", gw2, "Vlanif3")):
                        conn.execute(
                            "INSERT INTO route_table(network_name, device_ip, dest_network, mask, proto, pre, cost, next_hop, interface) "
                            "VALUES (?,?,?,?,?,?,?,?,?)", (net, dev_ip, dest, mask, "Direct", 0, 0, nh, iface))
                    conn.execute(
                        "INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface, type, vpn_instance) "
                        "VALUES (?,?,?,?,?,?,?,?)", (net, dev_ip, gw1, "00e0-fc00-0001", "", "Vlanif2", "Interface", "vrf2"))
                    conn.execute(
                        "INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface, type, vpn_instance) "
                        "VALUES (?,?,?,?,?,?,?,?)", (net, dev_ip, gw2, "00e0-fc00-0002", "", "Vlanif3", "Interface", "vrf3"))
                    conn.execute(
                        "INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface, type, vpn_instance) "
                        "VALUES (?,?,?,?,?,?,?,?)", (net, dev_ip, f"10.{o}.0.10", "00e0-fc00-0010", "2", "GE0/0/1", "Dynamic", ""))
                self.assertEqual(c.post("/api/ipam/reconcile", json={"network": net}, headers=ah).status_code, 200)

                items = c.get("/api/ipam/ips", params={"subnet_id": sid, "page_size": 500}, headers=ah).json()["items"]
                by_ip = {x["ip_address"]: x for x in items}
                self.assertTrue(by_ip[gw2]["purpose"].startswith("VLAN接口网关"))
                self.assertIn("Vlanif3", by_ip[gw2]["purpose"])
                self.assertEqual(by_ip[gw2]["ledger_status"], "reserved")
                # 每个 IP 标注所属 VLAN 接口子网、VLAN/VRF 与子网网关
                self.assertEqual(by_ip[f"10.{o}.0.10"]["vlan_cidr"], f"10.{o}.0.0/26")
                self.assertEqual(by_ip[f"10.{o}.0.10"]["vlan_interface"], "Vlanif2")
                self.assertEqual(by_ip[f"10.{o}.0.10"]["vlan_id"], "2")
                self.assertEqual(by_ip[f"10.{o}.0.10"]["vlan_vrf"], "vrf2")
                self.assertEqual(by_ip[f"10.{o}.0.10"]["vlan_gateway"], gw1)
                self.assertEqual(by_ip[gw2]["vlan_cidr"], f"10.{o}.0.64/26")
                self.assertEqual(by_ip[gw2]["vlan_interface"], "Vlanif3")
                self.assertEqual(by_ip[gw2]["vlan_vrf"], "vrf3")
                self.assertIn("网络地址", by_ip[f"10.{o}.0.64"]["purpose"])
                self.assertIn("广播地址", by_ip[f"10.{o}.0.63"]["purpose"])
                self.assertIn("广播地址", by_ip[f"10.{o}.0.127"]["purpose"])
                self.assertEqual(by_ip[f"10.{o}.0.10"]["status"], "observed")

                # 网关与子网保留地址不提示未登记占用
                conflicts = c.get("/api/ipam/conflicts", params={"network": net}, headers=ah).json()["items"]
                self.assertFalse(any(x["type"] == "unregistered" and x["ip_address"] == gw2 for x in conflicts))

                grid = c.get("/api/ipam/grid", params={"subnet_id": sid}, headers=ah).json()
                tiles = {t["ip_address"]: t["tile_state"] for g in grid["groups"] for t in g["ips"]}
                self.assertEqual(tiles[gw1], "gateway")
                self.assertEqual(tiles[gw2], "gateway")
                self.assertEqual(tiles[f"10.{o}.0.64"], "reserved")
                self.assertEqual(tiles[f"10.{o}.0.63"], "reserved")
                self.assertEqual(tiles[f"10.{o}.0.127"], "reserved")
                self.assertEqual(tiles[f"10.{o}.0.10"], "observed")

                sub = next(x for x in c.get("/api/ipam/subnets", params={"network": net}, headers=ah).json()["subnets"]
                           if x["id"] == sid)
                self.assertEqual(sub["gateway"], 2)
                self.assertGreaterEqual(sub["reserved"], 3)
                self.assertEqual(sub["observed"], 1)

                # 不允许把 VLAN 接口网关/子网保留地址再分配给终端
                r = c.post("/api/ipam/ips/allocate", json={"network_name": net, "ip_address": gw2, "owner": "x"}, headers=ah)
                self.assertEqual(r.status_code, 400)
                self.assertIn("网关", r.json()["detail"])
            finally:
                with db.session() as conn:
                    for table in ("device_assets", "arp_table", "mac_table", "lldp_neighbors", "route_table",
                                  "interface_table", "stp_table", "change_events", "parse_runs",
                                  "device_configs", "alerts"):
                        conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_user_mappings WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_history WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_addresses WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_subnets WHERE network_name = ?", (net,))
                    if did:
                        conn.execute("DELETE FROM devices WHERE id = ?", (did,))
                    if nid:
                        conn.execute("DELETE FROM network_devices WHERE network_id = ?", (nid,))
                        conn.execute("DELETE FROM networks WHERE id = ?", (nid,))

    def test_arp_dynamic_list_and_bind(self):
        """动态 ARP 列表与单个/批量绑定为静态（含命令生成、设备提交、失败不落库）。"""
        import uuid
        from unittest import mock
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.services import arp_binding

        with TestClient(app) as c:
            ah = self._admin(c)
            s = uuid.uuid4().hex[:6]
            net = f"UTBIND_{s}"
            dev_ip = f"10.{uuid.uuid4().int % 50 + 140}.0.1"
            nid = None
            did = None
            try:
                nid = c.post("/api/networks", json={"name": net}, headers=ah).json()["id"]
                r = c.post("/api/devices", json={
                    "name": f"UT-BIND-{s}", "ip": dev_ip, "vendor": "huawei", "device_type": "core",
                    "network_ids": [nid], "arp_bind_enforce": True,
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                did = r.json()["id"]
                r1 = db.execute(
                    "INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface, type, vpn_instance) "
                    "VALUES (?,?,?,?,?,?,?,?)", (net, dev_ip, "10.140.0.10", "00e0-fc00-0010", "10", "GE0/0/1", "Dynamic", "vrf10"))
                r2 = db.execute(
                    "INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface, type, vpn_instance) "
                    "VALUES (?,?,?,?,?,?,?,?)", (net, dev_ip, "10.140.0.11", "00e0-fc00-0011", "", "", "Dynamic", ""))

                data = c.get("/api/ipam/arp-dynamic", params={"network": net}, headers=ah).json()
                self.assertEqual(data["total"], 2)
                cmds = {x["ip_address"]: x["command"] for x in data["items"]}
                self.assertEqual(cmds["10.140.0.10"], "arp static 10.140.0.10 00e0-fc00-0010 vpn-instance vrf10")
                self.assertEqual(cmds["10.140.0.11"], "arp static 10.140.0.11 00e0-fc00-0011")

                # 华为 CE 型号自动追加 commit
                captured = {}

                class FakeConn:
                    def send_config_set(self, cmds, **kwargs):
                        captured["cmds"] = list(cmds)
                        return "ok\n"

                    def disconnect(self):
                        pass

                with mock.patch.object(arp_binding, "_open_connection", return_value=(FakeConn(), "huawei")):
                    out = arp_binding._apply_on_device(net, dev_ip, {"model": "CE6881-48S6CQ"}, ["arp static 1.1.1.1 00e0-fc00-0001"])
                self.assertEqual(out.strip(), "ok")
                self.assertEqual(captured["cmds"][-1], "commit")

                # 批量绑定成功：类型改为 Static，告警自动解除
                with mock.patch.object(arp_binding, "_apply_on_device", return_value="Applied\n"):
                    r = c.post("/api/ipam/arp-dynamic/bind", json={"ids": [r1, r2]}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertTrue(r.json()["ok"], r.json())
                self.assertEqual(r.json()["applied"], 2)
                self.assertEqual(
                    db.query_one("SELECT type FROM arp_table WHERE id = ?", (r1,))["type"], "Static")
                self.assertEqual(c.get("/api/ipam/arp-dynamic", params={"network": net}, headers=ah).json()["total"], 0)

                # 设备返回错误时不应落库
                r3 = db.execute(
                    "INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface, type, vpn_instance) "
                    "VALUES (?,?,?,?,?,?,?,?)", (net, dev_ip, "10.140.0.12", "00e0-fc00-0012", "", "", "Dynamic", ""))
                with mock.patch.object(arp_binding, "_apply_on_device",
                                       return_value="Error: Unrecognized command found at '^' position.\n"):
                    r = c.post("/api/ipam/arp-dynamic/bind", json={"ids": [r3]}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertFalse(r.json()["ok"])
                self.assertEqual(r.json()["applied"], 0)
                self.assertEqual(
                    db.query_one("SELECT type FROM arp_table WHERE id = ?", (r3,))["type"], "Dynamic")
            finally:
                if did:
                    try:
                        c.delete(f"/api/devices/{did}", headers=ah)
                    except Exception:  # noqa: BLE001
                        pass
                with db.session() as conn:
                    for table in ("device_assets", "arp_table", "mac_table", "lldp_neighbors", "route_table",
                                  "interface_table", "stp_table", "change_events", "parse_runs",
                                  "device_configs", "alerts"):
                        conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                    if nid:
                        conn.execute("DELETE FROM network_devices WHERE network_id = ?", (nid,))
                        conn.execute("DELETE FROM networks WHERE id = ?", (nid,))

    def test_arp_bind_enforce_device_alerts_on_dynamic_arp(self):
        """IP-MAC 绑定生效设备解析 ARP 表时，动态 ARP 表项产生告警，恢复静态绑定后自动关闭。"""
        import shutil
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.core import sync

        with TestClient(app) as c:
            ah = self._admin(c)
            s = self._suffix()
            net = f"UTARP_{s}"
            r = c.post("/api/networks", json={"name": net}, headers=ah)
            self.assertEqual(r.status_code, 200, r.text)
            nid = r.json()["id"]
            root = sync.get_snapshot_root()
            batch1 = root / net / "20261219_000001_full_snapshot"
            batch2 = root / net / "20261219_000002_full_snapshot"
            ip = "192.168.1.1"
            text_dyn = HUAWEI_SAMPLE.replace("sysname SW-CORE", f"sysname SW-CORE-{s}")
            text_static = text_dyn.replace("D-0  GE0/0/2", "S/10 GE0/0/2")
            dev_id = None
            try:
                r = c.post("/api/devices", json={
                    "name": f"SW-CORE-{s}", "ip": ip, "vendor": "huawei", "device_type": "core",
                    "network_ids": [nid], "arp_bind_enforce": False,
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                dev_id = r.json()["id"]
                batch1.mkdir(parents=True, exist_ok=True)
                (batch1 / f"{ip}.txt").write_text(text_dyn, encoding="utf-8")
                self.assertEqual(sync.sync_snapshots(network=net)["failed"], 0)
                alerts = c.get(f"/api/alerts?network={net}", headers=ah).json()["items"]
                self.assertFalse(any(a["rule_key"] == "arp_binding_dynamic" for a in alerts))

                # 标记为 IP-MAC 绑定生效设备后，立即按现有 ARP 检查并产生告警
                r = c.put(f"/api/devices/{dev_id}", json={
                    "name": f"SW-CORE-{s}", "ip": ip, "vendor": "huawei", "device_type": "core",
                    "network_ids": [nid], "arp_bind_enforce": True,
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                alerts = c.get(f"/api/alerts?network={net}", headers=ah).json()["items"]
                hit = [a for a in alerts if a["rule_key"] == "arp_binding_dynamic"]
                self.assertEqual(len(hit), 1)
                self.assertEqual(hit[0]["status"], "open")
                self.assertIn("172.16.1.10", hit[0]["detail"])
                self.assertNotIn("172.16.1.1 ", hit[0]["detail"])  # 接口地址不算动态表项

                # 重新解析后 ARP 全部为静态绑定 → 告警自动关闭
                batch2.mkdir(parents=True, exist_ok=True)
                (batch2 / f"{ip}.txt").write_text(text_static, encoding="utf-8")
                self.assertEqual(sync.sync_snapshots(network=net)["failed"], 0)
                alerts = c.get(f"/api/alerts?network={net}", headers=ah).json()["items"]
                hit = [a for a in alerts if a["rule_key"] == "arp_binding_dynamic"]
                self.assertEqual(len(hit), 1)
                self.assertEqual(hit[0]["status"], "closed")
            finally:
                shutil.rmtree(root / net, ignore_errors=True)
                if dev_id:
                    try:
                        c.delete(f"/api/devices/{dev_id}", headers=ah)
                    except Exception:  # noqa: BLE001
                        pass
                with db.session() as conn:
                    for table in ("device_assets", "lldp_neighbors", "arp_table", "mac_table", "route_table",
                                  "interface_table", "stp_table", "change_events", "parse_runs",
                                  "device_configs", "alerts"):
                        conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM network_devices WHERE network_id = ?", (nid,))
                    conn.execute("DELETE FROM networks WHERE id = ?", (nid,))

    def test_partial_snapshot_parse_preserves_other_tables(self):
        """仅含 MAC/ARP 段的局部快照只刷新对应表，不清空设备资产与其他解析数据。"""
        import shutil
        from netpivot import db
        from netpivot.core import sync

        s = self._suffix()
        net = f"UTPART_{s}"
        db.execute("INSERT INTO networks(name, description) VALUES (?,?)", (net, "partial parse test"))
        root = sync.get_snapshot_root()
        full_batch = root / net / "20261219_000001_full_snapshot"
        l2_batch = root / net / "20261219_000002_l2_forwarding"
        ip = "192.168.1.1"
        full_text = HUAWEI_SAMPLE.replace("sysname SW-CORE", f"sysname SW-CORE-{s}")
        l2_text = (
            f"<SW-CORE-{s}>display mac-address\n"
            "-------------------------------------------------------------------------------\n"
            "MAC Address    VLAN/VSI/BD   Learned-From        Type\n"
            "-------------------------------------------------------------------------------\n"
            "00e0-fc00-0001 10/-/-        GE0/0/1             dynamic\n"
            f"<SW-CORE-{s}>display arp\n"
            "-------------------------------------------------------------------------------\n"
            "IP ADDRESS      MAC ADDRESS    EXP(M) TYPE/VLAN       INTERFACE        VPN-INSTANCE\n"
            "-------------------------------------------------------------------------------\n"
            "192.168.1.50    00e0-fc00-0002        S/10            GE0/0/2\n"
            "-------------------------------------------------------------------------------\n"
            f"<SW-CORE-{s}>\n"
        )
        try:
            full_batch.mkdir(parents=True, exist_ok=True)
            (full_batch / f"{ip}.txt").write_text(full_text, encoding="utf-8")
            self.assertEqual(sync.sync_snapshots(network=net)["failed"], 0)
            asset = db.query_one("SELECT * FROM device_assets WHERE network_name = ? AND device_ip = ?", (net, ip))
            self.assertEqual(asset["hostname"], f"SW-CORE-{s}")
            lldp_before = db.query_one(
                "SELECT COUNT(*) AS c FROM lldp_neighbors WHERE network_name = ? AND device_ip = ?", (net, ip))["c"]
            iface_before = db.query_one(
                "SELECT COUNT(*) AS c FROM interface_table WHERE network_name = ? AND device_ip = ?", (net, ip))["c"]
            self.assertGreater(lldp_before, 0)
            self.assertGreater(iface_before, 0)

            # 采集 L2 转发表（仅 MAC + ARP）后重新解析
            l2_batch.mkdir(parents=True, exist_ok=True)
            (l2_batch / f"{ip}.txt").write_text(l2_text, encoding="utf-8")
            self.assertEqual(sync.sync_snapshots(network=net)["failed"], 0)
            asset2 = db.query_one("SELECT * FROM device_assets WHERE network_name = ? AND device_ip = ?", (net, ip))
            self.assertEqual(asset2["hostname"], f"SW-CORE-{s}")
            self.assertEqual(asset2["model"], asset["model"])
            self.assertEqual(db.query_one(
                "SELECT COUNT(*) AS c FROM lldp_neighbors WHERE network_name = ? AND device_ip = ?", (net, ip))["c"],
                lldp_before)
            self.assertEqual(db.query_one(
                "SELECT COUNT(*) AS c FROM interface_table WHERE network_name = ? AND device_ip = ?", (net, ip))["c"],
                iface_before)
            arp = db.query_one(
                "SELECT * FROM arp_table WHERE network_name = ? AND device_ip = ? AND ip_address = '192.168.1.50'", (net, ip))
            self.assertIsNotNone(arp)
            self.assertEqual(arp["mac_address"], "00e0-fc00-0002")
            # 局部快照不应产生“LLDP 邻居消失”等虚假变更
            self.assertFalse(any(
                e["title"] == "LLDP 邻居消失"
                for e in db.query("SELECT title FROM change_events WHERE network_name = ?", (net,))
            ))
        finally:
            shutil.rmtree(root / net, ignore_errors=True)
            with db.session() as conn:
                for table in ("device_assets", "lldp_neighbors", "arp_table", "mac_table", "route_table",
                              "interface_table", "stp_table", "change_events", "parse_runs",
                              "device_configs", "alerts"):
                    conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                conn.execute("DELETE FROM networks WHERE name = ?", (net,))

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

    def test_scheduler_dispatches_periodic_jobs_async_without_reentry(self):
        import threading
        import time
        from concurrent.futures import ThreadPoolExecutor
        from netpivot.services.scheduler import Scheduler

        sch = Scheduler(interval_seconds=3600)
        sch._executor = ThreadPoolExecutor(max_workers=2)
        started = threading.Event()
        release = threading.Event()
        calls: list[int] = []

        def slow_job():
            calls.append(1)
            started.set()
            release.wait(2)

        try:
            t0 = time.monotonic()
            sch._dispatch_periodic("慢任务", slow_job)
            self.assertLess(time.monotonic() - t0, 0.5)
            self.assertTrue(started.wait(1))
            # 同一任务仍在执行时再次调度应被跳过，避免重入
            sch._dispatch_periodic("慢任务", slow_job)
            time.sleep(0.05)
            self.assertEqual(calls, [1])
        finally:
            release.set()
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline:
                with sch._periodic_lock:
                    if not sch._running_periodic:
                        break
                time.sleep(0.01)
            sch.stop()

    def test_permissions_unknown_api_defaults_to_admin_only(self):
        from netpivot.permissions import has_permission, required_permission

        self.assertEqual(required_permission("GET", "/api/some-new-feature"), "data.manage")
        self.assertEqual(required_permission("POST", "/api/some-new-feature"), "data.manage")
        self.assertFalse(has_permission("maintainer", "data.manage"))
        self.assertFalse(has_permission("requester", "data.manage"))
        self.assertTrue(has_permission("admin", "data.manage"))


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


    def test_auto_infer_transit_link_from_arp_when_no_lldp(self):
        """无 LLDP 的经传输设备互联：两端 ARP 互证时应自动补出逻辑链路。"""
        import uuid

        from netpivot import db
        from netpivot.core import topology

        db.init_db()
        net = f"UTAT_{uuid.uuid4().hex[:8]}"
        try:
            db.execute("INSERT INTO networks(name, created_at) VALUES (?, datetime('now'))", (net,))
            OpsFeatureTests._register_device(net, "10.91.1.1", "CORE-A")
            OpsFeatureTests._register_device(net, "10.91.1.2", "AGG-B")
            for ip, port in (("10.91.1.1", "GigabitEthernet0/0/1"), ("10.91.1.2", "GigabitEthernet0/0/2")):
                db.execute("INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status) "
                           "VALUES (?,?,?,?,?)", (net, ip, port, "up", "up"))
            # 核心侧经未纳管传输设备（LLDP 只看到传输设备）
            db.execute("INSERT INTO lldp_neighbors(network_name, device_ip, local_interface, "
                       "remote_device_name, remote_interface, remote_ip) VALUES (?,?,?,?,?,?)",
                       (net, "10.91.1.1", "GigabitEthernet0/0/1", "TRANS-C", "GE0/1", ""))
            # 双方各自 Vlan 接口 ARP（Interface 类型）
            db.execute("INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface, type) "
                       "VALUES (?,?,?,?,?,?,?)", (net, "10.91.1.1", "10.92.0.1", "0011-2233-4401", "", "Vlanif10", "Interface"))
            db.execute("INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface, type) "
                       "VALUES (?,?,?,?,?,?,?)", (net, "10.91.1.2", "10.92.0.2", "0011-2233-4402", "", "Vlanif20", "Interface"))
            # 互指对端接口 IP/MAC 的动态 ARP，出接口分别是两侧物理上联口
            db.execute("INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface, type) "
                       "VALUES (?,?,?,?,?,?,?)", (net, "10.91.1.1", "10.92.0.2", "0011-2233-4402", "10", "GigabitEthernet0/0/1", "Dynamic"))
            db.execute("INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface, type) "
                       "VALUES (?,?,?,?,?,?,?)", (net, "10.91.1.2", "10.92.0.1", "0011-2233-4401", "20", "GigabitEthernet0/0/2", "Dynamic"))
            g = topology.build_graph(net)
            inferred = [e for e in g["edges"] if e.get("autoInferred")]
            self.assertEqual(len(inferred), 1, g["edges"])
            e = inferred[0]
            byid = {n["id"]: n for n in g["nodes"]}
            ips = {byid[e["source"]]["ip"], byid[e["target"]]["ip"]}
            self.assertEqual(ips, {"10.91.1.1", "10.91.1.2"})
            self.assertEqual({e["sourcePort"], e["targetPort"]}, {"GigabitEthernet0/0/1", "GigabitEthernet0/0/2"})
            self.assertTrue(e["manual"])
            self.assertEqual(e["transportLabel"], "自推")
        finally:
            for table in ("manual_links", "arp_table", "lldp_neighbors", "interface_table", "device_assets"):
                db.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
            db.execute("DELETE FROM networks WHERE name = ?", (net,))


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

    def test_security_settings_roundtrip(self):
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        with TestClient(app) as c:
            token = self._login(c)["token"]
            auth = {"Authorization": f"Bearer {token}"}
            r = c.put("/api/settings/security", headers=auth, json={
                "sec_public_mode": True, "sec_rate_limit_enabled": True, "sec_rate_per_min": 300,
                "sec_login_rate_per_min": 30, "sec_ip_allowlist": "10.0.0.0/8",
            })
            self.assertEqual(r.status_code, 200, r.text)
            body = r.json()
            # 状态接口以无前缀字段返回，需与保存值一致
            self.assertTrue(body["public_mode"])
            self.assertTrue(body["rate_limit_enabled"])
            self.assertEqual(body["rate_per_min"], 300)
            self.assertEqual(body["ip_allowlist"], "10.0.0.0/8")
            self.assertEqual(str(db.get_setting("sec_public_mode", "")).lower(), "true")
            db.set_setting("sec_public_mode", self._saved["sec_public_mode"])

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


class PlatformFeatureTests(unittest.TestCase):
    """平台扩展功能：配置治理、可观测性、终端画像、工单、资产运维、保留策略、令牌与双因子。"""

    def test_config_governance_api(self):
        import shutil
        import uuid
        from pathlib import Path
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            net = f"UTCFG_{uuid.uuid4().hex[:6]}"
            good_cfg = "\n".join([
                "sysname CORE-SW-01",
                "ntp-service unicast-server 10.0.0.1",
                "info-center loghost 10.0.0.2",
                "stp enable",
                "snmp-agent community read cipher MyStrong@123",
                "password cipher xxx",
            ])
            bad_cfg = "\n".join([
                "sysname Huawei",
                "snmp-agent community read public",
                "password simple 123456",
                "telnet server enable",
            ])
            try:
                with db.session() as conn:
                    conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                    VALUES (?, '10.70.0.1', 'CORE-SW-01', 'huawei', 'S5720')""", (net,))
                    conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                    VALUES (?, '10.70.0.2', 'EDGE-SW', 'huawei', 'S5720')""", (net,))
                    conn.execute("INSERT INTO device_configs(network_name, device_ip, config_text) VALUES (?, '10.70.0.1', ?)", (net, good_cfg))
                    conn.execute("INSERT INTO device_configs(network_name, device_ip, config_text) VALUES (?, '10.70.0.2', ?)", (net, bad_cfg))
                res = c.get(f"/api/config/compliance?network={net}", headers=ah)
                self.assertEqual(res.status_code, 200, res.text)
                data = res.json()
                by_ip = {d["device_ip"]: d for d in data["devices"]}
                self.assertEqual(by_ip["10.70.0.1"]["score"], 100)
                self.assertLess(by_ip["10.70.0.2"]["score"], 100)
                keys = {v["key"] for v in by_ip["10.70.0.2"]["violations"]}
                for key in ("snmp_default_community", "plaintext_password", "telnet_enabled", "default_hostname"):
                    self.assertIn(key, keys)
                s = c.get(f"/api/config/search?network={net}&q=unicast-server", headers=ah).json()
                self.assertEqual(s["total"], 1)
                self.assertEqual(s["items"][0]["device_ip"], "10.70.0.1")
                tmp = Path(tempfile.mkdtemp(prefix="np_cfgv_"))
                old_root = db.get_setting("snapshot_root", "")
                try:
                    b1 = tmp / net / "20261220_010000_full_snapshot"
                    b2 = tmp / net / "20261221_010000_full_snapshot"
                    b1.mkdir(parents=True)
                    b2.mkdir(parents=True)
                    (b1 / "10.70.0.1.txt").write_text(
                        "CORE-SW-01#display current-configuration\nsysname CORE-SW-01\nvlan 10\nCORE-SW-01#display version\nHuawei\n",
                        encoding="utf-8")
                    (b2 / "10.70.0.1.txt").write_text(
                        "CORE-SW-01#display current-configuration\nsysname CORE-SW-01\nvlan 10\nvlan 20\nCORE-SW-01#display version\nHuawei\n",
                        encoding="utf-8")
                    db.set_setting("snapshot_root", str(tmp))
                    versions = c.get(f"/api/config/versions?network={net}&device_ip=10.70.0.1", headers=ah).json()
                    self.assertEqual([v["batch"] for v in versions["versions"]],
                                     ["20261221_010000_full_snapshot", "20261220_010000_full_snapshot"])
                    diff = c.get(
                        f"/api/config/diff?network={net}&device_ip=10.70.0.1&a=20261220_010000_full_snapshot&b=20261221_010000_full_snapshot",
                        headers=ah).json()
                    self.assertTrue(diff["changed"])
                    self.assertIn("+vlan 20", diff["unified"])
                    bad = c.get(
                        f"/api/config/diff?network={net}&device_ip=10.70.0.1&a=../x&b=20261221_010000_full_snapshot",
                        headers=ah)
                    self.assertEqual(bad.status_code, 400)
                finally:
                    db.set_setting("snapshot_root", old_root)
                    shutil.rmtree(tmp, ignore_errors=True)
            finally:
                db.execute("DELETE FROM device_configs WHERE network_name = ?", (net,))
                db.execute("DELETE FROM device_assets WHERE network_name = ?", (net,))

    def test_terminals_and_topology_layers(self):
        import json
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            net = f"UTTERM_{uuid.uuid4().hex[:6]}"
            try:
                with db.session() as conn:
                    for ip, host in (("10.71.0.1", "SW-ACCESS-1"), ("10.71.0.2", "SW-ACCESS-2")):
                        conn.execute(
                            "INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model) VALUES (?,?,?,?,?)",
                            (net, ip, host, "huawei", "S5720"))
                    conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface, remote_device_name, remote_interface, remote_ip)
                                    VALUES (?, '10.71.0.1', 'GigabitEthernet0/0/1', 'SW-ACCESS-2', 'GigabitEthernet0/0/1', '10.71.0.2')""", (net,))
                    conn.execute("INSERT INTO mac_table(network_name, device_ip, mac_address, vlan, interface) VALUES (?, '10.71.0.1', '00:00:0C:11:22:33', '10', 'GigabitEthernet0/0/5')", (net,))
                    conn.execute("INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface) VALUES (?, '10.71.0.1', '10.71.0.50', '00:00:0C:11:22:33', '10', 'GigabitEthernet0/0/5')", (net,))
                    conn.execute("INSERT INTO mac_table(network_name, device_ip, mac_address, vlan, interface) VALUES (?, '10.71.0.1', '00:00:0C:11:22:44', '10', 'GigabitEthernet0/0/6')", (net,))
                    conn.execute("INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, vlan, interface) VALUES (?, '10.71.0.1', '10.71.0.50', '00:00:0C:11:22:44', '10', 'GigabitEthernet0/0/6')", (net,))
                    conn.execute("INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address) VALUES (?, '10.71.0.1', '10.71.0.60', '02:11:22:33:44:55')", (net,))
                    conn.execute("INSERT INTO ip_addresses(network_name, ip_address, status, mac_address, owner) VALUES (?, '10.71.0.50', 'allocated', '00:00:0C:99:99:99', '张三')", (net,))
                    conn.execute("INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status, mode, vlan) VALUES (?, '10.71.0.1', 'GigabitEthernet0/0/5', 'up', 'up', 'access', '10')", (net,))
                    conn.execute("INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status, mode, vlan) VALUES (?, '10.71.0.1', 'GigabitEthernet0/0/1', 'up', 'up', 'trunk', '2 to 6 10')", (net,))
                    conn.execute("INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status, mode, vlan) VALUES (?, '10.71.0.2', 'GigabitEthernet0/0/1', 'up', 'up', 'trunk', '10')", (net,))
                res = c.get(f"/api/terminals?network={net}&page_size=50", headers=ah)
                self.assertEqual(res.status_code, 200, res.text)
                by_mac = {x["mac"]: x for x in res.json()["items"]}
                term = by_mac["00000c112233"]
                self.assertEqual(term["vendor"], "Cisco")
                self.assertEqual(term["switch_ip"], "10.71.0.1")
                self.assertEqual(term["interface"], "GigabitEthernet0/0/5")
                keys1 = {a["key"] for a in term["anomalies"]}
                self.assertIn("ip_conflict", keys1)
                self.assertIn("ipam_mac_mismatch", keys1)
                keys2 = {a["key"] for a in by_mac["021122334455"]["anomalies"]}
                self.assertIn("random_mac", keys2)
                self.assertIn("unregistered_ip", keys2)
                only = c.get(f"/api/terminals?network={net}&only_anomaly=1", headers=ah).json()
                self.assertGreaterEqual(only["total"], 2)
                vlan = c.get(f"/api/topology/{net}/layers/vlan?vlan_id=10", headers=ah)
                self.assertEqual(vlan.status_code, 200, vlan.text)
                vd = vlan.json()
                self.assertEqual(vd["device_count"], 2)
                self.assertGreaterEqual(vd["port_count"], 3)
                self.assertGreaterEqual(vd["edge_count"], 1)
                self.assertGreaterEqual(vd["terminal_count"], 1)
                with db.session() as conn:
                    g1 = {"nodes": [{"id": "n1", "label": "A", "ip": "10.71.0.1"},
                                    {"id": "n2", "label": "B", "ip": "10.71.0.2"}],
                          "edges": [{"source": "n1", "target": "n2"}]}
                    g2 = {"nodes": [{"id": "n1", "label": "A", "ip": "10.71.0.1"},
                                    {"id": "n2", "label": "B", "ip": "10.71.0.2"},
                                    {"id": "n3", "label": "C", "ip": "10.71.0.3"}],
                          "edges": [{"source": "n1", "target": "n2"}]}
                    c1 = conn.execute("INSERT INTO parse_runs(network_name, started_at, topology_json) VALUES (?, '2026-12-20 10:00:00', ?)", (net, json.dumps(g1)))
                    c2 = conn.execute("INSERT INTO parse_runs(network_name, started_at, topology_json) VALUES (?, '2026-12-21 10:00:00', ?)", (net, json.dumps(g2)))
                    rid1, rid2 = c1.lastrowid, c2.lastrowid
                cmp_res = c.get(f"/api/topology/{net}/compare?from_run={rid1}&to_run={rid2}", headers=ah).json()
                self.assertEqual(cmp_res["stats"]["nodes_added"], 1)
                self.assertEqual(cmp_res["diff"]["nodes_added"][0]["label"], "C")
            finally:
                for table in ("device_assets", "lldp_neighbors", "mac_table", "arp_table",
                              "interface_table", "ip_addresses", "parse_runs"):
                    db.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))

    def test_tickets_webhook_and_metrics(self):
        import uuid
        from unittest import mock
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.services import alerts as alerts_svc

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            net = f"UTTKT_{uuid.uuid4().hex[:6]}"
            alert_id = None
            tid = None
            try:
                alert = alerts_svc.create(net, "probe_down", "测试告警", "详情", notify=False)
                alert_id = alert["id"]
                t1 = c.post(f"/api/tickets/from-alert/{alert_id}", headers=ah)
                self.assertEqual(t1.status_code, 200, t1.text)
                tid = t1.json()["id"]
                self.assertEqual(t1.json()["source_type"], "alert")
                t2 = c.post(f"/api/tickets/from-alert/{alert_id}", headers=ah).json()
                self.assertEqual(t2["id"], tid)
                upd = c.patch(f"/api/tickets/{tid}", json={"status": "resolved", "resolution": "已修复", "assignee": "张三"}, headers=ah)
                self.assertEqual(upd.status_code, 200, upd.text)
                self.assertEqual(upd.json()["status"], "resolved")
                self.assertEqual(upd.json()["resolved_by"], "admin")
                listed = c.get(f"/api/tickets?network={net}", headers=ah).json()
                self.assertEqual(listed["total"], 1)
                manual = c.post("/api/tickets", json={"title": "人工工单", "priority": "high", "network_name": net}, headers=ah)
                self.assertEqual(manual.status_code, 200)
                searched = c.get("/api/ops/search?q=人工工单", headers=ah).json().get("items", [])
                self.assertTrue(any(x.get("type") == "ticket" and x.get("label") == "人工工单" for x in searched))
                self.assertEqual(c.post("/api/tickets", json={"title": ""}, headers=ah).status_code, 400)
                put = c.put("/api/observability/webhook", json={"enabled": True, "url": "http://127.0.0.1:9/hook"}, headers=ah)
                self.assertEqual(put.status_code, 200)
                self.assertEqual(c.put("/api/observability/webhook", json={"url": "ftp://x"}, headers=ah).status_code, 400)
                with mock.patch("netpivot.services.webhook.post_json", return_value=(True, "HTTP 204")):
                    tw = c.post("/api/observability/webhook/test", headers=ah).json()
                    self.assertTrue(tw["ok"])
                m = c.get("/api/metrics", headers=ah)
                self.assertEqual(m.status_code, 200)
                self.assertIn("netpivot_devices_total", m.text)
                self.assertIn("netpivot_tickets_active", m.text)
            finally:
                db.execute("DELETE FROM tickets WHERE network_name = ?", (net,))
                if alert_id:
                    db.execute("DELETE FROM alerts WHERE id = ?", (alert_id,))
                db.set_setting("webhook_enabled", "false")
                db.set_setting("webhook_url", "")

    def test_observability_syslog_probe_port_snmp(self):
        import socket
        import time
        import uuid
        from unittest import mock
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.services import observability, snmp

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            net = f"UTOBS_{uuid.uuid4().hex[:6]}"
            try:
                parsed = observability.parse_syslog_line(
                    "<34>Oct 11 22:14:15 mymachine su: 'su root' failed for lonvick on /dev/pts/8")
                self.assertEqual(parsed["facility"], 4)
                self.assertEqual(parsed["severity"], 2)
                self.assertEqual(parsed["host"], "mymachine")
                self.assertEqual(parsed["app"], "su")
                # Syslog 接收线程（使用随机 UDP 端口，避免与默认端口冲突）
                observability.syslog_server.stop()
                tmp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                tmp_sock.bind(("127.0.0.1", 0))
                port = tmp_sock.getsockname()[1]
                tmp_sock.close()
                self.assertTrue(observability.syslog_server.start(host="127.0.0.1", port=port))
                try:
                    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    sender.sendto(b"<131>Dec 21 02:00:00 SW-CORE kernel: link error detected on GE0/0/9", ("127.0.0.1", port))
                    sender.close()
                    got = None
                    for _ in range(30):
                        time.sleep(0.05)
                        got = db.query_one("SELECT * FROM syslog_events WHERE host = 'SW-CORE' ORDER BY id DESC LIMIT 1")
                        if got:
                            break
                    self.assertIsNotNone(got)
                    self.assertIn("link error", got["message"])
                    alert = db.query_one("SELECT * FROM alerts WHERE rule_key = 'syslog_keyword' AND object_id LIKE 'SW-CORE|%' ORDER BY id DESC LIMIT 1")
                    self.assertIsNotNone(alert)
                finally:
                    observability.syslog_server.stop()
                # 主动探测：一个成功（本地 TCP 监听），一个失败（未监听端口）
                srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                srv.bind(("127.0.0.1", 0))
                srv.listen(1)
                good_port = srv.getsockname()[1]
                tmp2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                tmp2.bind(("127.0.0.1", 0))
                bad_port = tmp2.getsockname()[1]
                tmp2.close()
                try:
                    targets = [
                        {"name": "本地服务", "target": "127.0.0.1", "method": "tcp", "port": good_port},
                        {"name": "关闭端口", "target": "127.0.0.1", "method": "tcp", "port": bad_port},
                    ]
                    put = c.put("/api/observability/probes", json={"targets": targets, "interval_minutes": 5}, headers=ah)
                    self.assertEqual(put.status_code, 200, put.text)
                    run = c.post("/api/observability/probes/run", headers=ah).json()
                    self.assertEqual(run["ok"], 1)
                    self.assertEqual(run["failed"], 1)
                    ov = c.get("/api/observability/probes", headers=ah).json()
                    self.assertEqual(len(ov["targets"]), 2)
                    self.assertIsNotNone(ov["targets"][0]["latest"])
                    down_alert = db.query_one("SELECT * FROM alerts WHERE rule_key = 'probe_down' AND object_id = '127.0.0.1' AND status = 'open'")
                    self.assertIsNotNone(down_alert)
                finally:
                    srv.close()
                    db.set_setting("probe_targets", "[]")
                    db.execute("DELETE FROM probe_results WHERE target = '127.0.0.1'")
                    db.execute("DELETE FROM alerts WHERE rule_key = 'probe_down'")
                # 端口指标趋势
                with db.session() as conn:
                    conn.execute("INSERT INTO interface_table(network_name, device_ip, name, phy_status, proto_status, in_util, out_util) VALUES (?, '10.72.0.1', 'GE0/0/1', 'up', 'up', 12.5, 3.2)", (net,))
                self.assertEqual(observability.record_port_metrics(net), 1)
                tr = c.get(f"/api/observability/ports/trend?network={net}&device_ip=10.72.0.1&interface=GE0/0/1", headers=ah).json()
                self.assertEqual(len(tr["items"]), 1)
                self.assertAlmostEqual(tr["items"][0]["in_util"], 12.5)
                top = c.get(f"/api/observability/ports/top?network={net}", headers=ah).json()
                self.assertEqual(top["items"][0]["interface"], "GE0/0/1")
                # SNMP 编解码与轮询（mock 传输层）
                oid = "1.3.6.1.2.1.1.5.0"
                req = snmp.build_get_request("public", [oid], 42)
                self.assertTrue(req.startswith(b"\x30"))
                vb = snmp._tlv(0x30, snmp._encode_oid(oid) + snmp._tlv(0x04, b"TEST-SNMP"))
                pdu = snmp._tlv(0xA2, snmp._encode_int(42) + snmp._encode_int(0) + snmp._encode_int(0) + snmp._tlv(0x30, vb))
                resp = snmp._tlv(0x30, snmp._encode_int(1) + snmp._tlv(0x04, b"public") + pdu)
                err, items = snmp.parse_response(resp)
                self.assertEqual(err, 0)
                self.assertEqual(items[0][0], oid)
                self.assertEqual(items[0][2], "TEST-SNMP")
                fake = {"ok": True, "values": {oid: {"type": "str", "value": "TEST-SNMP"}}, "error": "", "latency_ms": 1.0}
                with mock.patch("netpivot.services.snmp.get", return_value=fake):
                    polled = observability.run_snmp([
                        {"name": "SW", "host": "10.72.0.9", "port": 161, "community": "public",
                         "oids": [{"key": "sysName", "oid": oid}]}
                    ])
                self.assertEqual(polled["ok"], 1)
                row = db.query_one("SELECT * FROM snmp_samples WHERE target = '10.72.0.9' AND metric = 'sysName' ORDER BY id DESC LIMIT 1")
                self.assertEqual(row["text_value"], "TEST-SNMP")
                # SNMP 团体字应加密存储，接口只返回掩码；再次保存掩码时保留原团体字
                saved = c.put("/api/observability/snmp", json={
                    "targets": [{"name": "SW", "host": "10.72.0.9", "port": 161, "community": "SecretComm1"}],
                    "interval_minutes": 10,
                }, headers=ah)
                self.assertEqual(saved.status_code, 200, saved.text)
                self.assertEqual(saved.json()["targets"][0]["community"], "******")
                raw_targets = db.get_setting("snmp_targets", "[]")
                self.assertIn("enc:v1:", raw_targets)
                self.assertNotIn("SecretComm1", raw_targets)
                resaved = c.put("/api/observability/snmp", json={
                    "targets": [{"name": "SW", "host": "10.72.0.9", "port": 161, "community": "******"}],
                    "interval_minutes": 10,
                }, headers=ah)
                self.assertEqual(resaved.status_code, 200, resaved.text)
                self.assertIn("enc:v1:", db.get_setting("snmp_targets", "[]"))
                self.assertEqual(observability.snmp_settings()["targets"][0]["community"], "SecretComm1")
            finally:
                db.execute("DELETE FROM syslog_events WHERE host = 'SW-CORE'")
                db.execute("DELETE FROM alerts WHERE rule_key IN ('syslog_keyword','probe_down')")
                db.execute("DELETE FROM port_metric_samples WHERE network_name = ?", (net,))
                db.execute("DELETE FROM interface_table WHERE network_name = ?", (net,))
                db.execute("DELETE FROM snmp_samples WHERE target = '10.72.0.9'")
                db.set_setting("probe_targets", "[]")
                db.set_setting("snmp_targets", "[]")

    def test_retention_cleanup(self):
        import os
        import shutil
        import time
        import uuid
        from pathlib import Path
        from fastapi.testclient import TestClient
        from netpivot import config, db
        from netpivot.app import app
        from netpivot.services import retention

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            net = f"UTRET_{uuid.uuid4().hex[:6]}"
            tmp = Path(tempfile.mkdtemp(prefix="np_ret_"))
            old_root = db.get_setting("snapshot_root", "")
            old_settings = {k: db.get_setting(k, "") for k in retention.RETENTION_KEYS}
            bak = None
            try:
                old_batch = tmp / net / "20200101_000000_full_snapshot"
                old_batch.mkdir(parents=True)
                f_old = old_batch / "1.1.1.1.txt"
                f_old.write_text("x", encoding="utf-8")
                old_ts = time.time() - 200 * 86400
                os.utime(f_old, (old_ts, old_ts))
                os.utime(old_batch, (old_ts, old_ts))
                new_batch = tmp / net / "20261220_000000_full_snapshot"
                new_batch.mkdir(parents=True)
                (new_batch / "1.1.1.1.txt").write_text("y", encoding="utf-8")
                db.set_setting("snapshot_root", str(tmp))
                db.execute("INSERT INTO backup_logs(task_id, network_name, start_time, end_time, status) VALUES (0, ?, '2020-01-01 00:00:00', '2020-01-01 00:01:00', 'success')", (net,))
                db.execute("INSERT INTO device_exec_sessions(username, started_at, status) VALUES ('ret_olduser', '2020-01-01 00:00:00', 'closed')")
                db.execute("INSERT INTO syslog_events(host, message, received_at) VALUES ('RET_OLDHOST', 'old', '2020-01-01 00:00:00')")
                config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
                bak = config.BACKUP_DIR / f"old_{uuid.uuid4().hex[:6]}.db"
                bak.write_bytes(b"x")
                os.utime(bak, (old_ts, old_ts))
                edit_bak = config.BACKUP_DIR / "snapshot_edits" / "2020" / f"old_edit_{uuid.uuid4().hex[:6]}.txt"
                edit_bak.parent.mkdir(parents=True, exist_ok=True)
                edit_bak.write_text("edited", encoding="utf-8")
                os.utime(edit_bak, (old_ts, old_ts))
                for key, default in retention.RETENTION_KEYS.items():
                    db.set_setting(key, str(default))
                prev = retention.preview()
                self.assertGreaterEqual(prev["snapshots"], 1)
                self.assertGreaterEqual(prev["tables"]["backup_logs"], 1)
                res = retention.cleanup(dry_run=False)
                self.assertGreaterEqual(res["snapshots"], 1)
                self.assertFalse(old_batch.exists())
                self.assertTrue(new_batch.exists())
                self.assertFalse(bak.exists())
                self.assertFalse(edit_bak.exists())
                self.assertIsNone(db.query_one("SELECT 1 AS x FROM backup_logs WHERE network_name = ?", (net,)))
                self.assertIsNone(db.query_one("SELECT 1 AS x FROM device_exec_sessions WHERE username = 'ret_olduser'"))
                self.assertIsNone(db.query_one("SELECT 1 AS x FROM syslog_events WHERE host = 'RET_OLDHOST'"))
                got = c.get("/api/system/retention", headers=ah)
                self.assertEqual(got.status_code, 200)
                self.assertIn("retention_snapshot_days", got.json())
                put = c.put("/api/system/retention", json={"enabled": False, "retention_snapshot_days": 120}, headers=ah)
                self.assertEqual(put.status_code, 200)
                self.assertEqual(put.json()["retention_snapshot_days"], 120)
                dry = c.post("/api/system/retention/preview", headers=ah)
                self.assertEqual(dry.status_code, 200)
            finally:
                db.set_setting("snapshot_root", old_root)
                for key, val in old_settings.items():
                    db.set_setting(key, val)
                db.set_setting("retention_enabled", "false")
                db.execute("DELETE FROM backup_logs WHERE network_name = ?", (net,))
                db.execute("DELETE FROM device_exec_sessions WHERE username = 'ret_olduser'")
                db.execute("DELETE FROM syslog_events WHERE host = 'RET_OLDHOST'")
                if bak and bak.exists():
                    bak.unlink()
                shutil.rmtree(tmp, ignore_errors=True)

    def test_assets_csv_lifecycle_and_discovery(self):
        import datetime
        import uuid
        from unittest import mock
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.services import asset_ops

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            net = f"UTAST_{uuid.uuid4().hex[:6]}"
            ip = "10.73.9.9"
            try:
                csv_text = f"ip,name,vendor,device_type,description,network\n{ip},CSV-SW-1,tplink,access,导入测试,{net}\n"
                res = c.post("/api/assets/devices/import", json={"csv": csv_text}, headers=ah)
                self.assertEqual(res.status_code, 200, res.text)
                st = res.json()
                self.assertEqual(st["created"], 1)
                self.assertGreaterEqual(st["linked"], 1)
                self.assertEqual(st["networks_created"], 1)
                dev = db.query_one(
                    """SELECT d.*, n.name AS net FROM devices d
                       JOIN network_devices nd ON nd.device_id = d.id
                       JOIN networks n ON n.id = nd.network_id WHERE d.ip = ?""", (ip,))
                self.assertEqual(dev["vendor"], "tplink")
                self.assertEqual(dev["net"], net)
                st2 = c.post("/api/assets/devices/import", json={"csv": f"ip,name,description\n{ip},CSV-SW-1-新,更新描述\n"}, headers=ah).json()
                self.assertEqual(st2["updated"], 1)
                self.assertEqual(db.query_one("SELECT description FROM devices WHERE ip = ?", (ip,))["description"], "更新描述")
                exp = c.get(f"/api/assets/devices/export?network={net}", headers=ah)
                self.assertEqual(exp.status_code, 200)
                self.assertIn(ip, exp.text)
                self.assertIn("CSV-SW-1-新", exp.text)
                db.execute("INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model) VALUES (?, ?, 'CSV-SW-1', 'tplink', 'TL-SG3428')", (net, ip))
                eol = (datetime.date.today() + datetime.timedelta(days=10)).strftime("%Y-%m-%d")
                put = c.put("/api/assets/lifecycle", json={
                    "network_name": net, "device_ip": ip, "location": "A栋3楼机柜",
                    "owner": "李四", "warranty_until": eol, "eol_date": eol,
                }, headers=ah)
                self.assertEqual(put.status_code, 200, put.text)
                lst = c.get(f"/api/assets/lifecycle?network={net}", headers=ah).json()
                item = lst["items"][0]
                self.assertEqual(item["location"], "A栋3楼机柜")
                self.assertEqual(len(item["flags"]), 2)
                self.assertEqual(lst["expiring"], 1)
                chk = asset_ops.check_lifecycle_alerts()
                self.assertGreaterEqual(chk["flagged"], 2)
                a = db.query_one("SELECT * FROM alerts WHERE rule_key = 'asset_eol' AND object_id = ? AND status = 'open'", (ip,))
                self.assertIsNotNone(a)
                self.assertEqual(c.put("/api/assets/lifecycle", json={"network_name": net, "device_ip": ip, "eol_date": "2026/01/01"}, headers=ah).status_code, 400)
                with mock.patch("netpivot.services.discovery.scan_hosts",
                                return_value=[{"ip": "10.74.0.1", "ports": [22, 23]}, {"ip": "10.74.0.2", "ports": [80]}]):
                    sc = c.post("/api/discovery/scan", json={"network": net, "cidr": "10.74.0.0/29"}, headers=ah)
                    self.assertEqual(sc.status_code, 200, sc.text)
                    sd = sc.json()
                self.assertEqual(sd["found"], 2)
                self.assertEqual(sd["unknown"], 2)
                last = c.get("/api/discovery/last", headers=ah).json()
                self.assertEqual(last["cidr"], "10.74.0.0/29")
                self.assertEqual(len(last["items"]), 2)
                scans = c.get("/api/discovery/scans", headers=ah).json()
                self.assertGreaterEqual(len(scans["items"]), 1)
                self.assertEqual(c.post("/api/discovery/scan", json={"cidr": "999.1.1.0/24"}, headers=ah).status_code, 400)
                # 多网段扫描：cidrs 列表 / cidr 文本混合分隔，结果按 IP 去重
                from netpivot.services import discovery as discovery_svc
                self.assertEqual(discovery_svc.parse_cidrs("10.0.0.0/30, 10.0.0.4/30；10.0.0.0/30"), ["10.0.0.0/30", "10.0.0.4/30"])
                with mock.patch("netpivot.services.discovery.scan_hosts",
                                return_value=[{"ip": "10.74.0.1", "ports": [22]}, {"ip": "10.74.8.1", "ports": [80]}]) as m:
                    sc2 = c.post("/api/discovery/scan", json={
                        "network": net, "cidr": "10.74.8.0/29", "cidrs": ["10.74.0.0/29", "10.74.8.0/29"],
                    }, headers=ah)
                    self.assertEqual(sc2.status_code, 200, sc2.text)
                    sd2 = sc2.json()
                    self.assertEqual(m.call_count, 1)
                    self.assertEqual(len(m.call_args[0][0]), 12)
                self.assertEqual(sd2["cidrs"], ["10.74.0.0/29", "10.74.8.0/29"])
                self.assertEqual(sd2["cidr"], "10.74.0.0/29, 10.74.8.0/29")
                self.assertEqual(sd2["found"], 2)
                self.assertEqual(sd2["per_cidr"], {"10.74.0.0/29": 1, "10.74.8.0/29": 1})
                # 默认端口为 22,23；支持范围写法
                self.assertEqual(discovery_svc.parse_ports(""), [22, 23])
                self.assertEqual(discovery_svc.parse_ports("22, 8000-8002"), [22, 8000, 8001, 8002])
                self.assertEqual(len(discovery_svc.resolve_ports("full", "")), 65535)
                # 单端口未命中时补扫一次，避免高并发下偶发漏报
                calls = {"n": 0}

                def flaky_port(ip, port, timeout):
                    calls["n"] += 1
                    return None if calls["n"] == 1 else port

                with mock.patch("netpivot.services.discovery._probe_port", side_effect=flaky_port):
                    res_retry = discovery_svc.scan_hosts(["10.74.0.9"], ports=[22], timeout=0.1, workers=1)
                self.assertEqual(res_retry, [{"ip": "10.74.0.9", "ports": [22]}])
                self.assertEqual(calls["n"], 2)
                # Ping 探测：无开放端口的主机 ICMP 可达时也会列出
                with mock.patch("netpivot.services.discovery._probe_port", return_value=None), \
                        mock.patch("netpivot.services.discovery._ping_alive", side_effect=lambda ip, t: ip == "10.74.0.8"):
                    res_ping = discovery_svc.scan_hosts(["10.74.0.8", "10.74.0.9"], ports=[22], timeout=0.1,
                                                        workers=2, retries=0, ping=True)
                self.assertEqual(res_ping, [{"ip": "10.74.0.8", "ports": [], "ping": True}])
                # 全端口扫描限制主机数量，避免长时间占用
                with self.assertRaises(ValueError):
                    discovery_svc.prepare_scan(network=net, cidrs=["10.74.0.0/24"], ports_mode="full")
                # 多网段总地址数超过上限（4096）时报错
                big = c.post("/api/discovery/scan", json={
                    "network": net, "cidrs": ["10.74.0.0/20", "10.74.16.0/20"],
                }, headers=ah)
                self.assertEqual(big.status_code, 400, big.text)
                # 4 个 /24 合计 1016 个地址，在新上限内可正常扫描
                with mock.patch("netpivot.services.discovery.scan_hosts", return_value=[]) as m2:
                    ok4 = c.post("/api/discovery/scan", json={
                        "network": net,
                        "cidr": "172.31.7.0/24,172.31.8.0/24,172.31.9.0/24,10.29.255.0/24",
                    }, headers=ah)
                    self.assertEqual(ok4.status_code, 200, ok4.text)
                    self.assertEqual(len(m2.call_args[0][0]), 1016)
                # 异步扫描：立即返回任务，轮询进度直至完成
                import time
                with mock.patch("netpivot.services.discovery.scan_hosts",
                                return_value=[{"ip": "10.74.0.5", "ports": [22]}]) as mh:
                    st = c.post("/api/discovery/scan/start", json={"network": net, "cidrs": ["10.74.0.0/29"]}, headers=ah)
                    self.assertEqual(st.status_code, 200, st.text)
                    jid = st.json()["job_id"]
                    self.assertEqual(st.json()["total"], 6)
                    pr = {}
                    for _ in range(50):
                        pr = c.get("/api/discovery/scan/progress", params={"job_id": jid}, headers=ah).json()
                        if pr["state"] != "running":
                            break
                        time.sleep(0.1)
                    self.assertEqual(pr["state"], "done", pr)
                    self.assertEqual(pr["result"]["found"], 1)
                    self.assertTrue(mh.called)
                # 停止任务：扫描进行中请求取消，最终状态为 cancelled 且无结果
                def slow_scan(hosts, ports=None, timeout=1.0, workers=256, on_progress=None,
                              should_cancel=None, retries=1, ping=False, on_probes=None, on_stage=None):
                    for idx, _ in enumerate(hosts):
                        if should_cancel and should_cancel():
                            break
                        if on_progress:
                            on_progress(idx + 1, 0)
                        time.sleep(0.05)
                    return []

                with mock.patch("netpivot.services.discovery.scan_hosts", side_effect=slow_scan):
                    st2 = c.post("/api/discovery/scan/start", json={"network": net, "cidrs": ["10.74.0.0/24"]}, headers=ah)
                    jid2 = st2.json()["job_id"]
                    time.sleep(0.2)
                    cn = c.post("/api/discovery/scan/cancel", json={"job_id": jid2}, headers=ah)
                    self.assertEqual(cn.status_code, 200, cn.text)
                    pr2 = {}
                    for _ in range(80):
                        pr2 = c.get("/api/discovery/scan/progress", params={"job_id": jid2}, headers=ah).json()
                        if pr2["state"] != "running":
                            break
                        time.sleep(0.1)
                    self.assertEqual(pr2["state"], "cancelled", pr2)
                    self.assertIsNone(pr2["result"])
                    self.assertLess(pr2["scanned"], pr2["total"])
                self.assertEqual(c.get("/api/discovery/scan/progress", params={"job_id": "nope"}, headers=ah).status_code, 404)
            finally:
                db.execute("DELETE FROM device_assets WHERE network_name = ?", (net,))
                db.execute("DELETE FROM asset_lifecycle WHERE network_name = ?", (net,))
                db.execute("DELETE FROM alerts WHERE rule_key IN ('asset_eol','asset_warranty') AND object_id = ?", (ip,))
                db.execute("DELETE FROM discovery_scans WHERE network_name = ?", (net,))
                d = db.query_one("SELECT id FROM devices WHERE ip = ?", (ip,))
                n = db.query_one("SELECT id FROM networks WHERE name = ?", (net,))
                if d:
                    db.execute("DELETE FROM network_devices WHERE device_id = ?", (d["id"],))
                    db.execute("DELETE FROM devices WHERE id = ?", (d["id"],))
                if n:
                    db.execute("DELETE FROM network_devices WHERE network_id = ?", (n["id"],))
                    db.execute("DELETE FROM networks WHERE id = ?", (n["id"],))

    def test_api_tokens_and_totp(self):
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.services import totp as totp_svc

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
            self.assertEqual(totp_svc.totp(secret, for_time=59), "287082")
            self.assertTrue(totp_svc.verify(secret, "287082", for_time=59))
            self.assertFalse(totp_svc.verify(secret, "000000", for_time=59, window=0))
            tok_res = c.post("/api/auth/tokens", json={"name": "监控采集", "role": "maintainer", "days": 30}, headers=ah)
            self.assertEqual(tok_res.status_code, 200, tok_res.text)
            raw = tok_res.json()["token"]
            tid = tok_res.json()["item"]["id"]
            self.assertTrue(raw.startswith("np_"))
            self.assertIsNone(db.query_one("SELECT 1 AS x FROM api_tokens WHERE token_hash = ?", (raw,)))
            th = {"Authorization": f"Bearer {raw}"}
            self.assertEqual(c.get("/api/overview", headers=th).status_code, 200)
            self.assertEqual(c.get("/api/metrics", headers=th).status_code, 200)
            self.assertEqual(c.post("/api/networks", json={"name": "X"}, headers=th).status_code, 403)
            self.assertEqual(c.get("/api/auth/tokens", headers=th).status_code, 403)
            self.assertEqual(c.delete(f"/api/auth/tokens/{tid}", headers=ah).status_code, 200)
            self.assertEqual(c.get("/api/overview", headers=th).status_code, 401)
            uname = f"totp_{uuid.uuid4().hex[:6]}"
            pw = "NetPivot@2026!"
            cu = c.post("/api/auth/users", json={"username": uname, "password": pw, "role": "maintainer"}, headers=ah)
            self.assertEqual(cu.status_code, 200, cu.text)
            uid = cu.json()["user"]["id"]
            try:
                login = c.post("/api/auth/login", json={"username": uname, "password": pw}).json()
                lh = {"Authorization": f"Bearer {login['token']}"}
                setup = c.post("/api/auth/totp/setup", headers=lh)
                self.assertEqual(setup.status_code, 200, setup.text)
                sec = setup.json()["secret"]
                self.assertNotEqual(c.post("/api/auth/totp/enable", json={"code": "000000"}, headers=lh).status_code, 200)
                en = c.post("/api/auth/totp/enable", json={"code": totp_svc.totp(sec)}, headers=lh)
                self.assertEqual(en.status_code, 200, en.text)
                r1 = c.post("/api/auth/login", json={"username": uname, "password": pw})
                self.assertEqual(r1.status_code, 400)
                self.assertIn("动态验证码", r1.json()["detail"])
                code = totp_svc.totp(sec)
                r2 = c.post("/api/auth/login", json={"username": uname, "password": pw, "otp_code": code})
                self.assertEqual(r2.status_code, 200, r2.text)
                r_replay = c.post("/api/auth/login", json={"username": uname, "password": pw, "otp_code": code})
                self.assertEqual(r_replay.status_code, 400)
                self.assertIn("已被使用", r_replay.json()["detail"])
                lh2 = {"Authorization": f"Bearer {r2.json()['token']}"}
                self.assertEqual(c.post("/api/auth/totp/disable", json={"password": "wrong"}, headers=lh2).status_code, 400)
                self.assertEqual(c.post("/api/auth/totp/disable", json={"password": pw}, headers=lh2).status_code, 200)
                self.assertEqual(c.post("/api/auth/login", json={"username": uname, "password": pw}).status_code, 200)
            finally:
                c.delete(f"/api/auth/users/{uid}", headers=ah)

    def test_batch_exec_confirm_and_session_replay(self):
        import json
        from unittest import mock
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.services import device_exec

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            self.assertTrue(device_exec.is_config_command("system-view"))
            self.assertTrue(device_exec.is_config_command("interface GigabitEthernet0/0/1"))
            self.assertFalse(device_exec.is_config_command("display version"))
            self.assertFalse(device_exec.is_config_command("show running-config"))
            admin_user = {"username": "admin", "role": "admin", "id": 1}
            with self.assertRaises(device_exec.DeviceExecError) as ctx:
                device_exec.run_once(99999, "system-view", admin_user)
            self.assertIn("二次确认", str(ctx.exception))

            def fake_once(did, cmd, user, *, timeout=30, read_only=False, confirm=False):
                return {"ok": True, "device": {"id": did}, "command": cmd, "output": f"out-{did}",
                        "duration_ms": 5, "read_only": True}

            with mock.patch.object(device_exec, "run_once", side_effect=fake_once):
                batch = device_exec.run_batch([101, 102], "display version", admin_user)
            self.assertEqual(batch["total"], 2)
            self.assertEqual(batch["success"], 2)
            self.assertEqual({r["output"] for r in batch["results"]}, {"out-101", "out-102"})
            with self.assertRaises(device_exec.DeviceExecError):
                device_exec.run_batch([101], "system-view", admin_user)
            transcript = json.dumps([
                {"ts": "2026-12-21 02:00:00", "command": "display version", "output": "VRP software"},
                {"ts": "2026-12-21 02:00:01", "command": "reboot", "blocked": "安全策略禁止重启/关机/重置类命令"},
            ], ensure_ascii=False)
            sid = db.execute(
                """INSERT INTO device_exec_sessions(username, role, device_name, device_ip, mode, status, transcript)
                   VALUES ('admin', 'admin', 'SW-REPLAY', '10.75.0.1', 'full', 'closed', ?)""", (transcript,))
            try:
                rp = c.get(f"/api/device-exec/sessions/{sid}/replay", headers=ah)
                self.assertEqual(rp.status_code, 200, rp.text)
                data = rp.json()
                self.assertEqual(data["device_name"], "SW-REPLAY")
                self.assertEqual(len(data["items"]), 2)
                self.assertTrue(data["items"][0]["ok"])
                self.assertFalse(data["items"][1]["ok"])
                self.assertIn("安全策略禁止", data["items"][1]["blocked"])
            finally:
                db.execute("DELETE FROM device_exec_sessions WHERE id = ?", (sid,))


class DeviceIdentityTests(unittest.TestCase):
    """设备唯一标识（device_uid 不可变）与解析后自动回填 sysname。"""

    def test_parse_renames_device_and_uid_stable(self):
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.core import sync

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            net = f"UTID_{uuid.uuid4().hex[:6]}"
            ip = "10.80.1.1"
            did = None
            try:
                nid = c.post("/api/networks", json={"name": net}, headers=ah).json()["id"]
                dres = c.post("/api/devices", json={
                    "name": ip, "ip": ip, "vendor": "huawei", "network_ids": [nid],
                }, headers=ah)
                self.assertEqual(dres.status_code, 200, dres.text)
                did = dres.json()["id"]
                uid = dres.json()["device_uid"]
                self.assertRegex(uid, r"^NP-[0-9A-F]{12}$")
                # 解析写入后，设备名称自动替换为 sysname，设备标识不变
                result = {
                    "network_name": net, "device_ip": ip, "vendor": "huawei",
                    "asset": {"hostname": "OA-CORE-NEW", "vendor": "huawei", "model": "S5720",
                              "serial_number": "SN123"},
                    "lldp": [], "arp": [], "mac": [], "route": [], "interfaces": [], "stp": [], "issues": [],
                }
                sync.save_parsed_result(result, source_file="test.txt", run_id=0)
                dev = db.query_one("SELECT * FROM devices WHERE id = ?", (did,))
                self.assertEqual(dev["name"], "OA-CORE-NEW")
                self.assertEqual(dev["device_uid"], uid)
                # 修改 IP / 名称后 UID 保持不变
                new_ip = "10.80.1.2"
                upd = c.put(f"/api/devices/{did}", json={
                    "name": "手工改名", "ip": new_ip, "vendor": "huawei", "network_ids": [nid],
                }, headers=ah)
                self.assertEqual(upd.status_code, 200, upd.text)
                dev = db.query_one("SELECT * FROM devices WHERE id = ?", (did,))
                self.assertEqual(dev["device_uid"], uid)
                self.assertEqual(dev["ip"], new_ip)
                # IP 冲突校验
                other = c.post("/api/devices", json={
                    "name": "OTHER", "ip": "10.80.1.3", "network_ids": [nid],
                }, headers=ah).json()
                conflict = c.put(f"/api/devices/{did}", json={
                    "name": "x", "ip": "10.80.1.3", "vendor": "huawei",
                }, headers=ah)
                self.assertEqual(conflict.status_code, 400)
                db.execute("DELETE FROM network_devices WHERE device_id = ?", (other["id"],))
                db.execute("DELETE FROM devices WHERE id = ?", (other["id"],))
                # CSV 导出包含 device_uid；导入凭 device_uid 在 IP/名称变化时仍更新同一设备
                exp = c.get(f"/api/assets/devices/export?network={net}", headers=ah).text
                self.assertIn("device_uid", exp.splitlines()[0])
                self.assertIn(uid, exp)
                csv_text = f"device_uid,ip,name,description\n{uid},10.80.1.9,CSV-改名,换IP改名\n"
                imp = c.post("/api/assets/devices/import", json={"csv": csv_text}, headers=ah)
                self.assertEqual(imp.status_code, 200, imp.text)
                st = imp.json()
                self.assertEqual(st["updated"], 1)
                self.assertEqual(st["created"], 0)
                dev = db.query_one("SELECT * FROM devices WHERE id = ?", (did,))
                self.assertEqual(dev["ip"], "10.80.1.9")
                self.assertEqual(dev["name"], "CSV-改名")
                self.assertEqual(dev["device_uid"], uid)
            finally:
                db.execute("DELETE FROM device_assets WHERE network_name = ?", (net,))
                db.execute("DELETE FROM change_events WHERE network_name = ?", (net,))
                db.execute("DELETE FROM alerts WHERE network_name = ?", (net,))
                if did:
                    db.execute("DELETE FROM network_devices WHERE device_id = ?", (did,))
                    db.execute("DELETE FROM devices WHERE id = ?", (did,))
                db.execute("DELETE FROM devices WHERE ip IN ('10.80.1.3','10.80.1.9')")
                n = db.query_one("SELECT id FROM networks WHERE name = ?", (net,))
                if n:
                    db.execute("DELETE FROM network_devices WHERE network_id = ?", (n["id"],))
                    db.execute("DELETE FROM networks WHERE id = ?", (n["id"],))


    def test_duplicate_detection_and_merge_by_hardware_fingerprint(self):
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.services import device_identity

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            net = f"UTDUP_{uuid.uuid4().hex[:6]}"
            old_id = new_id = None
            try:
                nid = c.post("/api/networks", json={"name": net}, headers=ah).json()["id"]
                old = c.post("/api/devices", json={
                    "name": "OLD-SW", "ip": "10.82.0.1", "network_ids": [nid],
                }, headers=ah).json()
                old_id = old["id"]
                old_uid = old["device_uid"]
                # 旧设备在位时：邻居 LLDP 机箱 ID + ARP 管理 MAC
                with db.session() as conn:
                    conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface, remote_device_name,
                                    remote_interface, remote_ip, remote_chassis)
                                    VALUES (?, '10.82.0.254', 'GE0/0/1', 'OLD-SW', 'GE0/0/24', '10.82.0.1', '4827-c537-3c81')""", (net,))
                    conn.execute("""INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, interface)
                                    VALUES (?, '10.82.0.254', '10.82.0.1', '4827-c537-3c88', 'GE0/0/1')""", (net,))
                first = device_identity.detect_duplicates(net, refresh=True)
                self.assertEqual(first["total"], 0)
                # 设备更换 IP 与 sysname，作为新设备纳管并采集解析
                new = c.post("/api/devices", json={
                    "name": "NEW-SW", "ip": "10.82.0.2", "network_ids": [nid],
                }, headers=ah).json()
                new_id = new["id"]
                with db.session() as conn:
                    conn.execute("UPDATE lldp_neighbors SET remote_device_name = 'NEW-SW', remote_ip = '10.82.0.2' WHERE network_name = ?", (net,))
                    conn.execute("UPDATE arp_table SET ip_address = '10.82.0.2' WHERE network_name = ?", (net,))
                res = c.get(f"/api/devices/duplicates?network={net}", headers=ah)
                self.assertEqual(res.status_code, 200, res.text)
                items = res.json()["items"]
                self.assertEqual(len(items), 1)
                pair = items[0]
                self.assertEqual(pair["existing"]["id"], old_id)
                self.assertEqual(pair["duplicate"]["id"], new_id)
                kinds = {m["kind"] for m in pair["matched"]}
                self.assertIn("chassis", kinds)
                self.assertIn("mac", kinds)
                self.assertEqual(pair["confidence"], "high")
                alert = db.query_one("SELECT * FROM alerts WHERE rule_key = 'device_duplicate' AND object_id = '10.82.0.2' AND status = 'open'")
                self.assertIsNotNone(alert)
                # 标记为附属 IP：两台设备都保留，仅建立归属关系
                merged = c.post("/api/devices/merge", json={"keep_id": old_id, "drop_id": new_id}, headers=ah)
                self.assertEqual(merged.status_code, 200, merged.text)
                self.assertTrue(merged.json()["ok"])
                kept = db.query_one("SELECT * FROM devices WHERE id = ?", (old_id,))
                self.assertEqual(kept["device_uid"], old_uid)
                self.assertEqual(kept["ip"], "10.82.0.1")
                self.assertEqual(kept["name"], "OLD-SW")
                self.assertEqual((kept.get("parent_ip") or ""), "")
                attached = db.query_one("SELECT * FROM devices WHERE id = ?", (new_id,))
                self.assertIsNotNone(attached)
                self.assertEqual(attached["ip"], "10.82.0.2")
                self.assertEqual(attached["parent_ip"], "10.82.0.1")
                after = c.get(f"/api/devices/duplicates?network={net}", headers=ah).json()
                self.assertEqual(after["total"], 0)
            finally:
                db.execute("DELETE FROM lldp_neighbors WHERE network_name = ?", (net,))
                db.execute("DELETE FROM arp_table WHERE network_name = ?", (net,))
                db.execute("DELETE FROM alerts WHERE network_name = ?", (net,))
                db.execute("DELETE FROM device_fingerprints WHERE network_name = ?", (net,))
                for did in (old_id, new_id):
                    if did:
                        db.execute("DELETE FROM network_devices WHERE device_id = ?", (did,))
                        db.execute("DELETE FROM device_fingerprints WHERE device_id = ?", (did,))
                        db.execute("DELETE FROM devices WHERE id = ?", (did,))
                n = db.query_one("SELECT id FROM networks WHERE name = ?", (net,))
                if n:
                    db.execute("DELETE FROM network_devices WHERE network_id = ?", (n["id"],))
                    db.execute("DELETE FROM networks WHERE id = ?", (n["id"],))


class MergeNameTests(unittest.TestCase):
    """合并重复设备改为“标记附属 IP”：两台设备都保留，不改名、不改 IP。"""

    def test_merge_marks_attached_and_keeps_both_devices(self):
        from netpivot import db
        from netpivot.services import device_identity

        keep_id = drop_id = None
        try:
            keep_id = db.execute(
                "INSERT INTO devices(name, ip, vendor, device_type) VALUES (?,?,?,?)",
                ("UBXG-OA-HJ01&02-BJL4F-HW-CE6881", "10.83.0.1", "huawei", "core"))
            drop_id = db.execute(
                "INSERT INTO devices(name, ip, vendor, device_type) VALUES (?,?,?,?)",
                ("10.83.0.2", "10.83.0.2", "huawei", "unknown"))
            res = device_identity.merge_devices(keep_id, drop_id)
            self.assertTrue(res["ok"])
            kept = db.query_one("SELECT ip, name, COALESCE(parent_ip,'') AS parent_ip FROM devices WHERE id = ?", (keep_id,))
            self.assertEqual(kept["ip"], "10.83.0.1")
            self.assertEqual(kept["name"], "UBXG-OA-HJ01&02-BJL4F-HW-CE6881")
            self.assertEqual(kept["parent_ip"], "")
            attached = db.query_one("SELECT ip, name, parent_ip FROM devices WHERE id = ?", (drop_id,))
            self.assertIsNotNone(attached)
            self.assertEqual(attached["ip"], "10.83.0.2")
            self.assertEqual(attached["parent_ip"], "10.83.0.1")
        finally:
            for did in (keep_id, drop_id):
                if did:
                    db.execute("DELETE FROM network_devices WHERE device_id = ?", (did,))
                    db.execute("DELETE FROM device_fingerprints WHERE device_id = ?", (did,))
                    db.execute("DELETE FROM devices WHERE id = ?", (did,))


class BatchDeviceTests(unittest.TestCase):
    """按 IP 列表 / 地址段批量新增设备，以及批量设置凭证。"""

    def test_ip_spec_parser(self):
        from netpivot.services.ip_batch import parse_ip_spec

        ips, errs = parse_ip_spec("192.168.1.1,192.168.1.4, 192.168.1.200")
        self.assertEqual(ips, ["192.168.1.1", "192.168.1.4", "192.168.1.200"])
        self.assertEqual(errs, [])
        ips, errs = parse_ip_spec("192.168.1.3-6")
        self.assertEqual(ips, ["192.168.1.3", "192.168.1.4", "192.168.1.5", "192.168.1.6"])
        ips, errs = parse_ip_spec("192.168.1.3-192.168.1.5, 192.168.1.4")
        self.assertEqual(ips, ["192.168.1.3", "192.168.1.4", "192.168.1.5"])
        ips, errs = parse_ip_spec("192.168.1.3/28")
        self.assertEqual(len(ips), 14)
        self.assertEqual(ips[0], "192.168.1.1")
        self.assertEqual(ips[-1], "192.168.1.14")
        ips, errs = parse_ip_spec("192.168.1.0/30")
        self.assertEqual(ips, ["192.168.1.1", "192.168.1.2"])
        ips, errs = parse_ip_spec("192.168.1.9-3, bad-ip, 999.1.1.1")
        self.assertEqual(ips, [])
        self.assertEqual(len(errs), 3)
        ips, errs = parse_ip_spec("10.0.0.1，10.0.0.2\n10.0.0.3")
        self.assertEqual(ips, ["10.0.0.1", "10.0.0.2", "10.0.0.3"])
        ips, errs = parse_ip_spec("10.0.0.0/22", max_ips=100)
        self.assertEqual(ips, [])
        self.assertTrue(errs)

    def test_batch_add_devices_and_credential(self):
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        test_ips = ["10.98.1.1", "10.98.1.2", "10.98.1.4",
                    "10.98.1.200", "10.98.1.201", "10.98.1.202"]
        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            net = f"UTBA_{uuid.uuid4().hex[:6]}"
            nid = cid = None
            try:
                nid = c.post("/api/networks", json={"name": net}, headers=ah).json()["id"]
                cred = c.post("/api/credentials", json={
                    "name": f"cred_{uuid.uuid4().hex[:5]}", "protocol": "ssh",
                    "username": "u", "password": "NetPivot@2026!",
                }, headers=ah)
                self.assertEqual(cred.status_code, 200, cred.text)
                cid = cred.json()["id"]
                res = c.post("/api/devices/batch-add", json={
                    "ips_text": "10.98.1.1,10.98.1.4\n10.98.1.200-202, 10.98.1.4, 10.98.1.999",
                    "vendor": "huawei", "device_type": "access", "credential_id": cid,
                    "network_ids": [nid], "description": "批量测试",
                }, headers=ah)
                self.assertEqual(res.status_code, 200, res.text)
                data = res.json()
                self.assertEqual(data["created"], 5)
                self.assertEqual(len(data["errors"]), 1)
                rows = db.query(
                    """SELECT d.* FROM devices d JOIN network_devices nd ON nd.device_id = d.id
                       WHERE nd.network_id = ? ORDER BY d.ip""", (nid,))
                self.assertEqual({r["ip"] for r in rows},
                                 {"10.98.1.1", "10.98.1.4", "10.98.1.200", "10.98.1.201", "10.98.1.202"})
                self.assertTrue(all(r["device_uid"].startswith("NP-") for r in rows))
                self.assertTrue(all(r["credential_id"] == cid for r in rows))
                self.assertTrue(all(r["description"] == "批量测试" for r in rows))
                # 已存在 IP 自动跳过
                res2 = c.post("/api/devices/batch-add", json={
                    "ips_text": "10.98.1.1-2", "network_ids": [nid],
                }, headers=ah).json()
                self.assertEqual(res2["created"], 1)
                self.assertEqual(res2["existing"], ["10.98.1.1"])
                # 批量设置凭证：NULL 回退 default
                ids = [r["id"] for r in rows]
                ph = ",".join("?" * len(ids))
                b1 = c.post("/api/devices/batch", json={"action": "credential", "ids": ids, "value": None}, headers=ah)
                self.assertEqual(b1.status_code, 200, b1.text)
                cleared = db.query(f"SELECT credential_id FROM devices WHERE id IN ({ph})", ids)
                self.assertTrue(all(r["credential_id"] is None for r in cleared))
                b2 = c.post("/api/devices/batch", json={"action": "credential", "ids": ids, "value": cid}, headers=ah)
                self.assertEqual(b2.status_code, 200)
                self.assertTrue(all(r["credential_id"] == cid for r in db.query(
                    f"SELECT credential_id FROM devices WHERE id IN ({ph})", ids)))
                self.assertEqual(c.post("/api/devices/batch", json={
                    "action": "credential", "ids": ids, "value": 999999}, headers=ah).status_code, 400)
                # 非法输入
                self.assertEqual(c.post("/api/devices/batch-add", json={"ips_text": "not-an-ip"}, headers=ah).status_code, 400)
                self.assertEqual(c.post("/api/devices/batch-add", json={
                    "ips_text": "10.98.1.250", "credential_id": 999999}, headers=ah).status_code, 400)
                self.assertEqual(c.post("/api/devices/batch-add", json={
                    "ips_text": "10.98.1.250", "network_ids": [999999]}, headers=ah).status_code, 400)
            finally:
                for ip in test_ips:
                    d = db.query_one("SELECT id FROM devices WHERE ip = ?", (ip,))
                    if d:
                        db.execute("DELETE FROM network_devices WHERE device_id = ?", (d["id"],))
                        db.execute("DELETE FROM devices WHERE id = ?", (d["id"],))
                if nid:
                    db.execute("DELETE FROM network_devices WHERE network_id = ?", (nid,))
                    db.execute("DELETE FROM networks WHERE id = ?", (nid,))
                if cid:
                    db.execute("DELETE FROM credentials WHERE id = ?", (cid,))


    def test_batch_assign_network(self):
        """批量给设备补齐/替换所属网络（用于修复自动发现导入后所属网络为空）。"""
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            s = uuid.uuid4().hex[:6]
            n1, n2 = f"UTNET1_{s}", f"UTNET2_{s}"
            nids: list[int] = []
            did = None
            try:
                for n in (n1, n2):
                    nids.append(c.post("/api/networks", json={"name": n}, headers=ah).json()["id"])
                # 模拟自动发现导入时没有网络归属的设备
                ip = f"10.97.{uuid.uuid4().int % 200 + 10}.{uuid.uuid4().int % 200 + 10}"
                res = c.post("/api/assets/devices/import", json={"csv": f"ip,name\n{ip},AUTODISC\n"}, headers=ah)
                self.assertEqual(res.status_code, 200, res.text)
                did = db.query_one("SELECT id FROM devices WHERE ip = ?", (ip,))["id"]
                default_id = db.query_one("SELECT id FROM networks WHERE name = 'default'")["id"]
                # 未指定网络导入的设备自动归入 default 默认网络
                nets = {r["network_id"] for r in db.query(
                    "SELECT network_id FROM network_devices WHERE device_id = ?", (did,))}
                self.assertEqual(nets, {default_id})
                r1 = c.post("/api/devices/batch", json={
                    "action": "network", "ids": [did], "network_ids": [nids[0]], "mode": "add",
                }, headers=ah)
                self.assertEqual(r1.status_code, 200, r1.text)
                nets = {r["network_id"] for r in db.query(
                    "SELECT network_id FROM network_devices WHERE device_id = ?", (did,))}
                self.assertEqual(nets, {default_id, nids[0]})
                # 追加第二个网络（保留原有）
                c.post("/api/devices/batch", json={
                    "action": "network", "ids": [did], "network_ids": [nids[1]], "mode": "add",
                }, headers=ah)
                nets = {r["network_id"] for r in db.query(
                    "SELECT network_id FROM network_devices WHERE device_id = ?", (did,))}
                self.assertEqual(nets, {default_id, nids[0], nids[1]})
                # 仅保留模式
                c.post("/api/devices/batch", json={
                    "action": "network", "ids": [did], "network_ids": [nids[1]], "mode": "set",
                }, headers=ah)
                nets = {r["network_id"] for r in db.query(
                    "SELECT network_id FROM network_devices WHERE device_id = ?", (did,))}
                self.assertEqual(nets, {nids[1]})
                # 默认模式为“仅保留所选网络（替换原归属）”
                c.post("/api/devices/batch", json={
                    "action": "network", "ids": [did], "network_ids": [nids[0]],
                }, headers=ah)
                nets = {r["network_id"] for r in db.query(
                    "SELECT network_id FROM network_devices WHERE device_id = ?", (did,))}
                self.assertEqual(nets, {nids[0]})
                self.assertEqual(c.post("/api/devices/batch", json={
                    "action": "network", "ids": [did], "network_ids": []}, headers=ah).status_code, 400)
                self.assertEqual(c.post("/api/devices/batch", json={
                    "action": "network", "ids": [did], "network_ids": [999999]}, headers=ah).status_code, 400)
                # 批量设置厂商
                rv = c.post("/api/devices/batch", json={
                    "action": "vendor", "ids": [did], "value": "tplink"}, headers=ah)
                self.assertEqual(rv.status_code, 200, rv.text)
                self.assertEqual(db.query_one("SELECT vendor FROM devices WHERE id = ?", (did,))["vendor"], "tplink")
                self.assertEqual(c.post("/api/devices/batch", json={
                    "action": "vendor", "ids": [did], "value": "  "}, headers=ah).status_code, 400)
            finally:
                if did:
                    db.execute("DELETE FROM network_devices WHERE device_id = ?", (did,))
                    db.execute("DELETE FROM devices WHERE id = ?", (did,))
                for nid in nids:
                    db.execute("DELETE FROM network_devices WHERE network_id = ?", (nid,))
                    db.execute("DELETE FROM networks WHERE id = ?", (nid,))


    def test_default_network_for_unassigned_devices(self):
        """没有指定归属网络的设备统一挂在网络列表的 default 网络中；default 不可删除/重命名。"""
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            ip = f"10.96.{uuid.uuid4().int % 200 + 10}.{uuid.uuid4().int % 200 + 10}"
            tmp_net = f"UTDN_{uuid.uuid4().hex[:6]}"
            did = nid = None
            try:
                nets = c.get("/api/networks", headers=ah).json()
                default_net = next((n for n in nets if n["name"] == "default"), None)
                self.assertIsNotNone(default_net)
                default_id = default_net["id"]
                # 新建设备不指定网络 → 自动归入 default
                d = c.post("/api/devices", json={"name": "NO-NET-SW", "ip": ip}, headers=ah)
                self.assertEqual(d.status_code, 200, d.text)
                did = d.json()["id"]
                self.assertEqual({r["network_id"] for r in db.query(
                    "SELECT network_id FROM network_devices WHERE device_id = ?", (did,))}, {default_id})
                # 指定网络后删除该网络 → 设备自动回落到 default
                nid = c.post("/api/networks", json={"name": tmp_net}, headers=ah).json()["id"]
                c.put(f"/api/devices/{did}", json={"name": "NO-NET-SW", "ip": ip, "network_ids": [nid]}, headers=ah)
                self.assertEqual({r["network_id"] for r in db.query(
                    "SELECT network_id FROM network_devices WHERE device_id = ?", (did,))}, {nid})
                self.assertEqual(c.delete(f"/api/networks/{nid}", headers=ah).status_code, 200)
                nid = None
                self.assertEqual({r["network_id"] for r in db.query(
                    "SELECT network_id FROM network_devices WHERE device_id = ?", (did,))}, {default_id})
                # default 不可删除、不可重命名
                self.assertEqual(c.delete(f"/api/networks/{default_id}", headers=ah).status_code, 400)
                self.assertEqual(c.put(f"/api/networks/{default_id}", json={"name": "renamed"}, headers=ah).status_code, 400)
            finally:
                if nid:
                    db.execute("DELETE FROM network_devices WHERE network_id = ?", (nid,))
                    db.execute("DELETE FROM networks WHERE id = ?", (nid,))
                if did:
                    db.execute("DELETE FROM network_devices WHERE device_id = ?", (did,))
                    db.execute("DELETE FROM devices WHERE id = ?", (did,))


    def test_network_lists_put_common_first_and_default_last(self):
        """所有网络列表：设备多的常用网络排前，default 永远在最后。"""
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        s = uuid.uuid4().hex[:6]
        busy, quiet = f"UTBUSY_{s}", f"UTQUIET_{s}"
        nids: list[int] = []
        dids: list[int] = []
        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            try:
                for name in (quiet, busy):
                    nids.append(c.post("/api/networks", json={"name": name}, headers=ah).json()["id"])
                # busy 挂 3 台设备，quiet 挂 1 台
                for i in range(3):
                    r = c.post("/api/devices", json={
                        "name": f"{busy}-{i}", "ip": f"10.95.{i + 1}.{uuid.uuid4().int % 200 + 10}",
                        "network_ids": [nids[1]],
                    }, headers=ah)
                    dids.append(r.json()["id"])
                r = c.post("/api/devices", json={
                    "name": f"{quiet}-0", "ip": f"10.95.9.{uuid.uuid4().int % 200 + 10}",
                    "network_ids": [nids[0]],
                }, headers=ah)
                dids.append(r.json()["id"])
                nets = [n["name"] for n in c.get("/api/networks", headers=ah).json()]
                self.assertLess(nets.index(busy), nets.index(quiet))
                self.assertEqual(nets[-1], "default")
                ov = [n["network"] for n in c.get("/api/overview", headers=ah).json()["networks"]]
                self.assertLess(ov.index(busy), ov.index(quiet))
                self.assertEqual(ov[-1], "default")
                ipam_nets = c.get("/api/ipam/networks", headers=ah).json()["networks"]
                self.assertLess(ipam_nets.index(busy), ipam_nets.index(quiet))
                self.assertEqual(ipam_nets[-1], "default")
            finally:
                for did in dids:
                    db.execute("DELETE FROM network_devices WHERE device_id = ?", (did,))
                    db.execute("DELETE FROM devices WHERE id = ?", (did,))
                for nid in nids:
                    db.execute("DELETE FROM network_devices WHERE network_id = ?", (nid,))
                    db.execute("DELETE FROM networks WHERE id = ?", (nid,))


class CollectionLoggingTests(unittest.TestCase):
    """批量采集日志完整性：collect.log 落盘、失败/部分失败原因持久化到任务日志与采集历史。"""

    def test_batch_collection_persists_full_log_and_failure_details(self):
        import shutil
        import tempfile
        import uuid
        from pathlib import Path
        from unittest import mock
        from netpivot import db
        from netpivot.services import collector as col
        from netpivot.services.tasks import task_manager

        db.init_db()
        net = f"UTLOG_{uuid.uuid4().hex[:6]}"
        old_root = db.get_setting("snapshot_root", "")
        tmp = Path(tempfile.mkdtemp(prefix="np_collectlog_"))
        db.set_setting("snapshot_root", str(tmp))
        devs = [
            {"ip": "10.94.1.1", "vendor": "huawei", "protocol": "telnet", "username": "u", "password": "p",
             "secret": "", "credential_name": "credA", "name": "SW1", "description": ""},
            {"ip": "10.94.1.2", "vendor": "huawei", "protocol": "telnet", "username": "u", "password": "p",
             "secret": "", "credential_name": "credA", "name": "SW2", "description": ""},
        ]

        def fake_collect(dev, out_dir, commands, auto_lldp, log, on_stage=None):
            ip = dev["ip"]
            if on_stage:
                on_stage(ip, 0.42, "connected")
                on_stage(ip, 0.9, "done:1/1:display version")
            if ip.endswith(".1"):
                msg = "连接失败（TELNET:10.94.1.1:23，用户 u，device_type=huawei_telnet）: Authentication timeout"
                log("error", f"[{ip}] {msg}")
                return False, ip, msg
            msg = "命令 'show version' 重试后仍失败: Read timeout"
            log("warning", f"[{ip}] 采集完成但存在异常: {msg}")
            return True, ip, msg

        try:
            task = task_manager.create("collect", "日志完整性测试", {"network": net})
            with mock.patch.object(col, "get_collection_devices", return_value=devs), \
                    mock.patch.object(col, "_collect_one", side_effect=fake_collect):
                res = col.run_collection(task.id, net, "full_snapshot", max_workers=1)
            self.assertTrue(res["success"])
            result = res["result"]
            self.assertEqual(result["success"], 1)
            self.assertEqual(result["failed"], 1)
            self.assertEqual(result["partial"], 1)
            out_dir = Path(result["dir"])
            log_file = out_dir / "collect.log"
            self.assertTrue(log_file.exists())
            log_text = log_file.read_text(encoding="utf-8")
            for expect in ("开始采集网络", "完整采集日志", "10.94.1.1", "Authentication timeout", "10.94.1.2",
                           "重试后仍失败: Read timeout", "部分异常", "采集完成：成功 1（其中部分异常 1），失败 1"):
                self.assertIn(expect, log_text)
            row = db.query_one("SELECT * FROM backup_logs WHERE network_name = ? ORDER BY id DESC LIMIT 1", (net,))
            self.assertIsNotNone(row)
            self.assertIn(f"完整日志: {log_file}", row["details"])
            self.assertIn("[失败] 10.94.1.1", row["details"])
            self.assertIn("Authentication timeout", row["details"])
            self.assertIn("[完成·部分异常] 10.94.1.2", row["details"])
            self.assertIn("重试后仍失败: Read timeout", row["details"])
            task_logs = task_manager.get(task.id).to_dict()["logs"]
            texts = "\n".join(x["text"] for x in task_logs)
            self.assertIn("Authentication timeout", texts)
            self.assertIn("存在异常/部分失败", texts)
        finally:
            db.set_setting("snapshot_root", old_root)
            db.execute("DELETE FROM backup_logs WHERE network_name = ?", (net,))
            db.execute("DELETE FROM alerts WHERE network_name = ?", (net,))
            shutil.rmtree(tmp, ignore_errors=True)

    def test_collect_one_connect_failure_logs_safe_context(self):
        import shutil
        import tempfile
        from pathlib import Path
        from unittest import mock
        from netpivot import db
        from netpivot.services import collector as col

        db.init_db()
        events: list[tuple[str, str]] = []

        def log(level, msg):
            events.append((level, msg))

        dev = {"ip": "10.94.2.9", "vendor": "huawei", "protocol": "telnet", "username": "opuser",
               "password": "SuperSecret!123", "secret": "", "credential_name": "credA",
               "name": "SWX", "description": ""}
        tmp = Path(tempfile.mkdtemp(prefix="np_collectfail_"))
        try:
            with mock.patch("netmiko.ConnectHandler", side_effect=Exception("TCP connection timeout")):
                ok, ip, msg = col._collect_one(dev, tmp, ["get_version"], False, log)
            self.assertFalse(ok)
            self.assertIn("连接失败", msg)
            self.assertIn("TCP connection timeout", msg)
            self.assertIn("TELNET:10.94.2.9:23", msg)
            self.assertIn("opuser", msg)
            all_text = msg + "\n" + "\n".join(m for _, m in events)
            self.assertIn("凭证 credA", all_text)
            self.assertNotIn("SuperSecret!123", all_text)
            self.assertTrue(any(lvl == "error" and "连接失败" in m for lvl, m in events))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class AttachedIpTests(unittest.TestCase):
    """设备附属 IP：标记/取消、排除采集与快照分析、拓扑并入主 IP 节点展示。"""

    def test_attach_ip_lifecycle_collection_and_topology(self):
        import uuid

        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app
        from netpivot.core import analysis, topology as topo
        from netpivot.services import collector

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            net = f"UTATT_{uuid.uuid4().hex[:8]}"
            self.assertEqual(c.post("/api/networks", json={"name": net}, headers=ah).status_code, 200)
            try:
                OpsFeatureTests._register_device(net, "10.97.0.1", f"MAIN-SW-{net}", "core")
                did_child = OpsFeatureTests._register_device(net, "10.97.0.2", f"CHILD-IP-{net}", "access")
                OpsFeatureTests._register_device(net, "10.97.0.3", f"EDGE-SW-{net}", "access")
                main_id = db.query_one("SELECT id FROM devices WHERE ip = '10.97.0.1'")["id"]
                # LLDP：邻接设备看到的是附属 IP，应归并到主 IP 节点
                db.execute(
                    """INSERT INTO lldp_neighbors(network_name, device_ip, local_interface, remote_device_name,
                       remote_interface, remote_ip) VALUES (?,?,?,?,?,?)""",
                    (net, "10.97.0.3", "GigabitEthernet0/0/1", f"CHILD-IP-{net}", "GigabitEthernet0/0/2", "10.97.0.2"),
                )

                # 校验：主 IP 不能是自身 / 不存在 / 已有附属的设备不能再挂到其他设备
                self.assertEqual(c.post("/api/devices/batch", headers=ah, json={
                    "action": "attach", "ids": [did_child], "value": "10.97.0.2"}).status_code, 400)
                self.assertEqual(c.post("/api/devices/batch", headers=ah, json={
                    "action": "attach", "ids": [did_child], "value": "10.97.0.99"}).status_code, 400)
                r = c.post("/api/devices/batch", headers=ah, json={
                    "action": "attach", "ids": [did_child], "value": "10.97.0.1"})
                self.assertEqual(r.status_code, 200, r.text)
                devs = {d["ip"]: d for d in c.get("/api/devices", headers=ah).json()}
                self.assertEqual(devs["10.97.0.2"]["parent_ip"], "10.97.0.1")
                self.assertIn("collected", devs["10.97.0.1"])
                self.assertTrue(devs["10.97.0.1"]["collected"])  # 用例已写入 device_assets，视为已采集
                # 已是附属 IP 的主 IP 不能再作为主 IP；已有附属 IP 的设备不能再设为附属
                did_edge = devs["10.97.0.3"]["id"]
                self.assertEqual(c.post("/api/devices/batch", headers=ah, json={
                    "action": "attach", "ids": [did_edge], "value": "10.97.0.2"}).status_code, 400)
                self.assertEqual(c.post("/api/devices/batch", headers=ah, json={
                    "action": "attach", "ids": [main_id], "value": "10.97.0.3"}).status_code, 400)

                # 不再被采集
                collect_ips = [d["ip"] for d in collector.get_collection_devices(net)]
                self.assertEqual(collect_ips, ["10.97.0.1", "10.97.0.3"])
                listed = collector.list_collectable_devices(net)
                self.assertEqual({d["ip"] for d in listed["devices"]}, {"10.97.0.1", "10.97.0.3"})
                with self.assertRaises(ValueError):
                    collector.normalize_device_ips(net, ["10.97.0.2"])
                # 不再被分析（资产统计排除）
                self.assertEqual(analysis.inventory(net)["total"], 2)
                # 系统总览设备快照覆盖：已解析/已配置均排除附属 IP
                from netpivot.services import health
                h = health.compute(net, include_trends=False)
                cov = next(d for d in h["dimensions"] if d["key"] == "coverage")
                self.assertEqual(cov["value"], "2/2")
                self.assertEqual(h["raw"]["configured"], 2)
                self.assertEqual(h["raw"]["devices"], 2)
                usage = db.network_usage_stats().get(net) or {}
                self.assertEqual(usage.get("device_count"), 2)
                self.assertEqual(usage.get("parsed_devices"), 2)

                # 拓扑：附属 IP 不单独成节点，挂在主 IP 节点上；LLDP 对端也归并到主 IP
                g = topo.build_graph(net)
                node_ips = {n["ip"] for n in g["nodes"]}
                self.assertNotIn("10.97.0.2", node_ips)
                main_node = next(n for n in g["nodes"] if n["ip"] == "10.97.0.1")
                self.assertEqual(main_node.get("attachedIps"), ["10.97.0.2"])
                edge_ips = {
                    tuple(sorted((next(x["ip"] for x in g["nodes"] if x["id"] == e["source"]),
                                  next(x["ip"] for x in g["nodes"] if x["id"] == e["target"]))))
                    for e in g["edges"]
                }
                self.assertIn(("10.97.0.1", "10.97.0.3"), edge_ips)

                # CSV 导出包含 parent_ip，可再次导入
                csv_text = c.get(f"/api/assets/devices/export?network={net}", headers=ah).text
                self.assertIn("parent_ip", csv_text.splitlines()[0])
                child_line = next(ln for ln in csv_text.splitlines() if "10.97.0.2" in ln)
                self.assertTrue(child_line.endswith(",10.97.0.1"), child_line)

                # 单个设备编辑时把“所属主设备”清空（传空串）应能置空
                self.assertEqual(c.put(f"/api/devices/{did_child}", headers=ah, json={
                    "ip": "10.97.0.2", "parent_ip": ""}).status_code, 200)
                devs_clear = {d["ip"]: d for d in c.get("/api/devices", headers=ah).json()}
                self.assertEqual(devs_clear["10.97.0.2"]["parent_ip"], "")
                # 重新标记为附属，继续验证批量取消
                self.assertEqual(c.put(f"/api/devices/{did_child}", headers=ah, json={
                    "ip": "10.97.0.2", "parent_ip": "10.97.0.1"}).status_code, 200)

                # 取消附属标记后恢复为独立设备
                self.assertEqual(c.post("/api/devices/batch", headers=ah, json={
                    "action": "detach", "ids": [did_child]}).status_code, 200)
                self.assertEqual([d["ip"] for d in collector.get_collection_devices(net)],
                                 ["10.97.0.1", "10.97.0.2", "10.97.0.3"])
                g2 = topo.build_graph(net)
                self.assertIn("10.97.0.2", {n["ip"] for n in g2["nodes"]})
            finally:
                for table in ("lldp_neighbors", "device_assets", "device_fingerprints"):
                    db.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                db.execute("DELETE FROM devices WHERE ip IN ('10.97.0.1','10.97.0.2','10.97.0.3')")
                row = db.query_one("SELECT id FROM networks WHERE name = ?", (net,))
                if row:
                    c.delete(f"/api/networks/{row['id']}", headers=ah)


class UserMappingAndAliasTests(unittest.TestCase):
    """IP-使用者对应关系导入/终端定位 与 设备别名（友好中文名称）。"""

    def test_smart_header_and_tsv_import(self):
        """Excel 制表符表格 + 中英文表头（含是否开机/设备名称/所属部门等列）智能识别导入。"""
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        s = uuid.uuid4().hex[:6]
        net = f"UTTSV_{s}"
        o = uuid.uuid4().int % 200 + 10
        net_id = None
        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            try:
                net_id = c.post("/api/networks", json={"name": net}, headers=ah).json()["id"]
                header = "是否开机\tIP地址\tMAC地址\t设备名称\t使用人\t所属部门\t联系电话"
                csv_text = header + "\n" + (
                    f"已关机\t10.91.{o}.10\tFA:16:3E:98:97:5C\tDESKTOP-1\t王五\t中国移动/信息部\t13797119880\n"
                    f"开机\t10.91.{o}.11\tFA:16:3E:98:97:5D\tDESKTOP-2\t赵六\t中国移动/网络部\t15969771988\n"
                )
                r = c.post("/api/ipam/user-mappings/import", json={"csv": csv_text, "network": net}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                res = r.json()
                self.assertEqual(res["total"], 2)
                self.assertEqual(res["created"], 2)
                self.assertEqual(res["failed"], 0, res)
                items = c.get("/api/ipam/user-mappings", params={"network": net}, headers=ah).json()["items"]
                by_ip = {x["ip_address"]: x for x in items}
                self.assertEqual(by_ip[f"10.91.{o}.10"]["owner"], "王五")
                self.assertEqual(by_ip[f"10.91.{o}.10"]["org"], "中国移动/信息部")
                self.assertEqual(by_ip[f"10.91.{o}.10"]["phone"], "13797119880")
                self.assertEqual(by_ip[f"10.91.{o}.10"]["mac_address"], "fa163e98975c")

                # 使用人对应关系导入：MAC 格式不正确置空后继续导入并提醒
                r = c.post("/api/ipam/user-mappings/import", json={
                    "csv": f"IP地址,MAC地址,使用人,所属部门\n10.91.{o}.12,BAD-MAC,孙七,信息部\n",
                    "network": net,
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                res = r.json()
                self.assertEqual(res["created"], 1)
                self.assertEqual(res["failed"], 0)
                self.assertEqual(res["warning_count"], 1)
                self.assertIn("已置空", res["warnings"][0])
                items2 = c.get("/api/ipam/user-mappings", params={"network": net, "q": f"10.91.{o}.12"}, headers=ah).json()["items"]
                self.assertEqual(len(items2), 1)
                self.assertEqual(items2[0]["mac_address"], "")
                self.assertEqual(items2[0]["owner"], "孙七")

                # IP 台账导入同样智能识别表头与制表符分隔
                r = c.post("/api/ipam/subnets", json={
                    "network_name": net, "cidr": f"10.91.{o}.0/29", "gateway": f"10.91.{o}.1",
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                sid = r.json()["id"]
                out_ip = f"10.95.{o}.99"
                csv2 = header + "\n" + (
                    f"开机\t10.91.{o}.2\tFA:16:3E:98:97:5E\tPC-1\t张三\t信息部\t13800000001\n"
                    f"开机\t10.91.{o}.3\tFA:16:3E:98:97:5F\tPC-2\t李四\t财务部\t13800000002\n"
                    # 不在已配置网段内 + MAC 格式不正确：均应继续导入，仅提醒
                    f"开机\t{out_ip}\tNOT-A-MAC\tPC-3\t王五\t信息部\t13800000003\n"
                )
                r = c.post("/api/ipam/ips/import", json={"subnet_id": sid, "csv": csv2}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                res = r.json()
                self.assertEqual(res["imported"], 3, res)
                self.assertEqual(res["failed"], 0, res)
                self.assertEqual(res["warning_count"], 2, res)
                self.assertEqual(res["out_of_subnet"], 1)
                self.assertEqual(res["mac_cleared"], 1)
                joined = "；".join(res["warnings"])
                self.assertIn("不在已配置的网段内", joined)
                self.assertIn("已置空", joined)
                ips = c.get("/api/ipam/ips", params={"subnet_id": sid}, headers=ah).json()["items"]
                by_ip2 = {x["ip_address"]: x for x in ips}
                self.assertEqual(by_ip2[f"10.91.{o}.2"]["owner"], "张三")
                self.assertEqual(by_ip2[f"10.91.{o}.2"]["org"], "信息部")
                self.assertEqual(by_ip2[f"10.91.{o}.2"]["phone"], "13800000001")
                self.assertEqual(by_ip2[f"10.91.{o}.2"]["hostname"], "PC-1")
                # 网段外的 IP 仍写入台账（不归属网段），MAC 已置空
                outside = c.get("/api/ipam/ips", params={"network": net, "q": out_ip}, headers=ah).json()["items"]
                self.assertEqual(len(outside), 1)
                self.assertEqual(outside[0]["owner"], "王五")
                self.assertEqual(outside[0]["mac_address"], "")
                self.assertEqual(outside[0]["status"], "registered")

                # 台账导入的使用人信息同步到「IP-使用者对应」表
                synced = c.get("/api/ipam/user-mappings", params={"network": net, "q": f"10.91.{o}.2"}, headers=ah).json()["items"]
                self.assertEqual(len(synced), 1)
                self.assertEqual(synced[0]["owner"], "张三")
                self.assertEqual(synced[0]["org"], "信息部")
                self.assertEqual(synced[0]["phone"], "13800000001")

                # 重复导入同一文件：更新已有记录，不重复新增、不判定失败
                csv3 = header + "\n" + (
                    f"开机\t10.91.{o}.2\tFA:16:3E:98:97:5E\tPC-1\t张三\t信息部\t13800000001\n"
                    f"开机\t10.91.{o}.3\tFA:16:3E-98:97:5F\tPC-2\t李四\t研发部\t13800000002\n"
                    f"开机\t{out_ip}\tNOT-A-MAC\tPC-3\t王五\t信息部\t13800000003\n"
                )
                r = c.post("/api/ipam/ips/import", json={"subnet_id": sid, "csv": csv3}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                res2 = r.json()
                self.assertEqual(res2["imported"], 0, res2)
                self.assertEqual(res2["updated"], 3, res2)
                self.assertEqual(res2["failed"], 0, res2)
                self.assertEqual(res2["warning_count"], 2, res2)
                ips3 = c.get("/api/ipam/ips", params={"network": net, "q": f"10.91.{o}.3"}, headers=ah).json()["items"]
                row3 = next(x for x in ips3 if x["ip_address"] == f"10.91.{o}.3")
                self.assertEqual(row3["org"], "研发部")
                m3 = c.get("/api/ipam/user-mappings", params={"network": net, "q": f"10.91.{o}.3"}, headers=ah).json()["items"]
                self.assertEqual(len(m3), 1)
                self.assertEqual(m3[0]["org"], "研发部")

                # 批量修改所属单位（同步更新 IP 台账）
                allm = c.get("/api/ipam/user-mappings", params={"network": net, "page_size": 100}, headers=ah).json()["items"]
                targets = [f"10.91.{o}.2", f"10.91.{o}.3", out_ip]
                sel_ids = [x["id"] for x in allm if x["ip_address"] in targets]
                self.assertEqual(len(sel_ids), 3)
                r = c.post("/api/ipam/user-mappings/batch", json={
                    "action": "update", "ids": sel_ids, "fields": {"org": "集团信息中心"},
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["affected"], 3)
                ips4 = c.get("/api/ipam/ips", params={"subnet_id": sid}, headers=ah).json()["items"]
                by_ip3 = {x["ip_address"]: x for x in ips4}
                self.assertEqual(by_ip3[f"10.91.{o}.2"]["org"], "集团信息中心")
                out4 = c.get("/api/ipam/ips", params={"network": net, "q": out_ip}, headers=ah).json()["items"][0]
                self.assertEqual(out4["org"], "集团信息中心")
                changed = c.get("/api/ipam/user-mappings", params={"network": net, "q": "集团信息中心"}, headers=ah).json()["items"]
                self.assertEqual(len([x for x in changed if x["ip_address"] in targets]), 3)

                # 批量删除对应关系（清空台账使用人信息，但不释放 IP）
                del_ids = [x["id"] for x in allm if x["ip_address"] in (f"10.91.{o}.2", f"10.91.{o}.3")]
                r = c.post("/api/ipam/user-mappings/batch", json={"action": "delete", "ids": del_ids}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["affected"], 2)
                self.assertEqual(
                    c.get("/api/ipam/user-mappings", params={"network": net, "q": f"10.91.{o}.2"}, headers=ah).json()["total"], 0)
                ips5 = c.get("/api/ipam/ips", params={"subnet_id": sid}, headers=ah).json()["items"]
                by_ip4 = {x["ip_address"]: x for x in ips5}
                self.assertEqual(by_ip4[f"10.91.{o}.2"]["owner"], "")
                self.assertEqual(by_ip4[f"10.91.{o}.2"]["org"], "")
                self.assertEqual(by_ip4[f"10.91.{o}.2"]["mac_address"], "")
                self.assertEqual(by_ip4[f"10.91.{o}.2"]["hostname"], "")
                # 参考登记记录删除后回到空闲（未观测到）；若被快照观测到则回到“已观测未登记”
                self.assertEqual(by_ip4[f"10.91.{o}.2"]["status"], "free")

                # 表头缺少 IP 列时给出明确提示
                bad = "姓名,联系电话\n张三,13800000000\n"
                r = c.post("/api/ipam/user-mappings/import", json={"csv": bad}, headers=ah)
                self.assertEqual(r.status_code, 400)
                self.assertIn("IP", r.json()["detail"])
                r = c.post("/api/ipam/ips/import", json={"subnet_id": sid, "csv": bad}, headers=ah)
                self.assertEqual(r.status_code, 400)
            finally:
                with db.session() as conn:
                    conn.execute("DELETE FROM ip_user_mappings WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_history WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_addresses WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_subnets WHERE network_name = ?", (net,))
                    if net_id:
                        conn.execute("DELETE FROM network_devices WHERE network_id = ?", (net_id,))
                        conn.execute("DELETE FROM networks WHERE id = ?", (net_id,))

    def test_sync_from_ledger_backfill_is_idempotent(self):
        """历史 IP 台账中的使用人信息可补齐到对应关系表，且不覆盖人工维护的内容。"""
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        s = uuid.uuid4().hex[:6]
        net = f"UTSYNC_{s}"
        o = uuid.uuid4().int % 200 + 10
        ip1, ip2 = f"10.92.{o}.10", f"10.92.{o}.11"
        net_id = None
        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            try:
                net_id = c.post("/api/networks", json={"name": net}, headers=ah).json()["id"]
                # 模拟历史数据：台账中已有使用人信息，但对应关系表没有记录
                with db.session() as conn:
                    conn.execute("DELETE FROM ip_user_mappings WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_addresses WHERE network_name = ?", (net,))
                    conn.execute(
                        """INSERT INTO ip_addresses(network_name, ip_address, status, mac_address, hostname, owner,
                           org, phone, source, assigned_at, created_at, updated_at)
                           VALUES (?,?, 'allocated', '00e0-fc92-0010', 'PC-A', '王五', '信息部', '13800000001',
                           'import', '2026-01-01 00:00:00', '2026-01-01 00:00:00', '2026-01-01 00:00:00')""",
                        (net, ip1),
                    )
                    conn.execute(
                        """INSERT INTO ip_addresses(network_name, ip_address, status, mac_address, hostname, owner,
                           org, phone, source, assigned_at, created_at, updated_at)
                           VALUES (?,?, 'allocated', '00e0-fc92-0011', 'PC-B', '赵六', '财务部', '13800000002',
                           'import', '2026-01-01 00:00:00', '2026-01-01 00:00:00', '2026-01-01 00:00:00')""",
                        (net, ip2),
                    )
                self.assertEqual(
                    c.get("/api/ipam/user-mappings", params={"network": net}, headers=ah).json()["total"], 0)

                r = c.post("/api/ipam/user-mappings/sync-from-ledger", json={"network": net}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["inserted"], 2)
                items = c.get("/api/ipam/user-mappings", params={"network": net}, headers=ah).json()["items"]
                by_ip = {x["ip_address"]: x for x in items}
                self.assertEqual(by_ip[ip1]["owner"], "王五")
                self.assertEqual(by_ip[ip1]["org"], "信息部")
                self.assertEqual(by_ip[ip1]["source"], "ledger")
                self.assertEqual(by_ip[ip2]["owner"], "赵六")

                # 重复同步幂等，不重复新增
                r = c.post("/api/ipam/user-mappings/sync-from-ledger", json={"network": net}, headers=ah)
                self.assertEqual(r.json()["inserted"], 0)
                self.assertEqual(r.json()["updated"], 0)

                # 人工维护的单位不会被台账旧值覆盖
                mid = by_ip[ip1]["id"]
                r = c.put(f"/api/ipam/user-mappings/{mid}", json={
                    "network_name": net, "ip_address": ip1, "owner": "王五", "org": "集团信息中心",
                    "phone": "13800000001", "note": "",
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                r = c.post("/api/ipam/user-mappings/sync-from-ledger", json={"network": net}, headers=ah)
                self.assertEqual(r.json()["inserted"], 0)
                after = c.get("/api/ipam/user-mappings", params={"network": net, "q": ip1}, headers=ah).json()["items"][0]
                self.assertEqual(after["org"], "集团信息中心")
            finally:
                with db.session() as conn:
                    conn.execute("DELETE FROM ip_user_mappings WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_history WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_addresses WHERE network_name = ?", (net,))
                    if net_id:
                        conn.execute("DELETE FROM network_devices WHERE network_id = ?", (net_id,))
                        conn.execute("DELETE FROM networks WHERE id = ?", (net_id,))

    def test_batch_operations_support_all_filtered_selection(self):
        """批量修改/删除支持 all_filtered（全选当前筛选条件下的全部匹配记录，不受分页限制）。"""
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        s = uuid.uuid4().hex[:6]
        net = f"UTBATCH_{s}"
        o = uuid.uuid4().int % 200 + 10
        net_id = None
        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            try:
                net_id = c.post("/api/networks", json={"name": net}, headers=ah).json()["id"]
                csv_text = (
                    "IP地址\t使用人\t所属部门\n"
                    f"10.90.{o}.2\t甲\t信息部\n"
                    f"10.90.{o}.3\t乙\t财务部\n"
                    f"10.90.{o}.4\t丙\t信息部\n"
                )
                r = c.post("/api/ipam/user-mappings/import", json={"csv": csv_text, "network": net}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["created"], 3)
                # 全选全部匹配 + 关键字筛选：只更新匹配的记录
                r = c.post("/api/ipam/user-mappings/batch", json={
                    "action": "update", "all_filtered": True, "network": net, "q": "信息部",
                    "fields": {"org": "新单位X"},
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["affected"], 2)
                items = c.get("/api/ipam/user-mappings", params={"network": net, "page_size": 100}, headers=ah).json()["items"]
                by_ip = {x["ip_address"]: x for x in items}
                self.assertEqual(by_ip[f"10.90.{o}.2"]["org"], "新单位X")
                self.assertEqual(by_ip[f"10.90.{o}.4"]["org"], "新单位X")
                self.assertEqual(by_ip[f"10.90.{o}.3"]["org"], "财务部")
                # 全选全部匹配 + 删除
                r = c.post("/api/ipam/user-mappings/batch", json={
                    "action": "delete", "all_filtered": True, "network": net, "q": "新单位X",
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["affected"], 2)
                left = c.get("/api/ipam/user-mappings", params={"network": net}, headers=ah).json()
                self.assertEqual(left["total"], 1)
                self.assertEqual(left["items"][0]["ip_address"], f"10.90.{o}.3")
            finally:
                with db.session() as conn:
                    conn.execute("DELETE FROM ip_user_mappings WHERE network_name = ?", (net,))
                    if net_id:
                        conn.execute("DELETE FROM network_devices WHERE network_id = ?", (net_id,))
                        conn.execute("DELETE FROM networks WHERE id = ?", (net_id,))

    def test_gateway_reserved_split_and_auto_infer_gateway(self):
        """网关与保留地址分开统计/颜色区分；未配置网关时按快照观测到的首个可用地址自动推断网关。"""
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        s = uuid.uuid4().hex[:6]
        net = f"UTGW_{s}"
        o = uuid.uuid4().int % 200 + 10
        gw = f"10.85.{o}.1"
        rsv = f"10.85.{o}.6"
        net_id = None
        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            try:
                net_id = c.post("/api/networks", json={"name": net}, headers=ah).json()["id"]
                r = c.post("/api/ipam/subnets", json={
                    "network_name": net, "cidr": f"10.85.{o}.0/29", "reserved_ranges": rsv,
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                sid = r.json()["id"]
                sub = next(x for x in c.get("/api/ipam/subnets", params={"network": net}, headers=ah).json()["subnets"]
                           if x["id"] == sid)
                self.assertEqual(sub["gateway"], 0)
                self.assertEqual(sub["reserved"], 3)  # 保留地址 + 网段网络/广播地址

                # 快照观测到首个可用地址 .1 → 自动推断为网关并保留，与保留地址分开显示
                with db.session() as conn:
                    conn.execute("DELETE FROM arp_table WHERE network_name = ?", (net,))
                    conn.execute(
                        """INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, interface, type)
                           VALUES (?,?,?,?,'GE0/0/1','Dynamic')""",
                        (net, gw, gw, "00e0-fc85-0001"),
                    )
                r = c.post("/api/ipam/reconcile", json={"network": net}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                sub = next(x for x in c.get("/api/ipam/subnets", params={"network": net}, headers=ah).json()["subnets"]
                           if x["id"] == sid)
                self.assertEqual(sub["gateway"], 1)
                self.assertEqual(sub["reserved"], 3)
                grid = c.get("/api/ipam/grid", params={"subnet_id": sid}, headers=ah).json()
                tiles = {t["ip_address"]: t["tile_state"] for t in grid["groups"][0]["ips"]}
                self.assertEqual(tiles[gw], "gateway")
                self.assertEqual(tiles[rsv], "reserved")
                self.assertEqual(grid["groups"][0]["counts"]["gateway"], 1)
                self.assertEqual(grid["groups"][0]["counts"]["reserved"], 3)
            finally:
                with db.session() as conn:
                    conn.execute("DELETE FROM arp_table WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_history WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_addresses WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_subnets WHERE network_name = ?", (net,))
                    if net_id:
                        conn.execute("DELETE FROM network_devices WHERE network_id = ?", (net_id,))
                        conn.execute("DELETE FROM networks WHERE id = ?", (net_id,))

    def test_import_is_reference_and_snapshot_determines_occupancy(self):
        """导入台账仅作参考登记；是否已分配/占用以设备快照观测为准。"""
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        s = uuid.uuid4().hex[:6]
        net = f"UTREF_{s}"
        o = uuid.uuid4().int % 200 + 10
        net_id = None
        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            try:
                net_id = c.post("/api/networks", json={"name": net}, headers=ah).json()["id"]
                r = c.post("/api/ipam/subnets", json={
                    "network_name": net, "cidr": f"10.86.{o}.0/29", "gateway": f"10.86.{o}.1",
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                sid = r.json()["id"]
                ip_a, ip_b, ip_c = f"10.86.{o}.2", f"10.86.{o}.3", f"10.86.{o}.4"
                csv_text = (
                    "IP地址,MAC地址,设备名称,使用人,所属部门\n"
                    f"{ip_a},00e0-fc86-0002,PC-A,张三,信息部\n"
                    f"{ip_b},00e0-fc86-0003,PC-B,李四,财务部\n"
                )
                r = c.post("/api/ipam/ips/import", json={"subnet_id": sid, "csv": csv_text}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["imported"], 2)

                # 导入后：两条都是“仅登记（参考）”，不计入已分配/占用
                grid = c.get("/api/ipam/grid", params={"subnet_id": sid}, headers=ah).json()
                tiles = {t["ip_address"]: t["tile_state"] for t in grid["groups"][0]["ips"]}
                self.assertEqual(tiles[ip_a], "registered")
                self.assertEqual(tiles[ip_b], "registered")
                sub = next(x for x in c.get("/api/ipam/subnets", params={"network": net}, headers=ah).json()["subnets"]
                           if x["id"] == sid)
                self.assertEqual(sub["allocated"], 0)
                self.assertEqual(sub["observed"], 0)
                self.assertEqual(sub["registered"], 2)

                # 设备快照观测到 A 和 C（C 未在导入表中登记）
                with db.session() as conn:
                    conn.execute("DELETE FROM arp_table WHERE network_name = ?", (net,))
                    for tip, mac in ((ip_a, "00e0-fc86-0002"), (ip_c, "00e0-fc86-0004")):
                        conn.execute(
                            """INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address, interface, type)
                               VALUES (?,?,?,?,'GE0/0/2','Dynamic')""",
                            (net, f"10.86.{o}.1", tip, mac),
                        )
                r = c.post("/api/ipam/reconcile", json={"network": net}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)

                grid = c.get("/api/ipam/grid", params={"subnet_id": sid}, headers=ah).json()
                tiles = {t["ip_address"]: t["tile_state"] for t in grid["groups"][0]["ips"]}
                self.assertEqual(tiles[ip_a], "allocated")     # 登记 + 快照观测到 → 占用
                self.assertEqual(tiles[ip_b], "registered")    # 仅登记未观测 → 不算占用
                self.assertEqual(tiles[ip_c], "observed")      # 快照观测到但未登记 → 未登记占用
                sub = next(x for x in c.get("/api/ipam/subnets", params={"network": net}, headers=ah).json()["subnets"]
                           if x["id"] == sid)
                self.assertEqual(sub["allocated"], 1)
                self.assertEqual(sub["registered"], 1)
                self.assertEqual(sub["observed"], 1)
                items = c.get("/api/ipam/ips", params={"subnet_id": sid}, headers=ah).json()["items"]
                by_ip = {x["ip_address"]: x for x in items}
                self.assertEqual(by_ip[ip_a]["status"], "registered")
                self.assertEqual(by_ip[ip_a]["owner"], "张三")
                self.assertTrue(by_ip[ip_a]["observed_mac"])
            finally:
                with db.session() as conn:
                    for table in ("arp_table", "mac_table", "device_assets", "lldp_neighbors"):
                        conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_user_mappings WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_history WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_addresses WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_subnets WHERE network_name = ?", (net,))
                    if net_id:
                        conn.execute("DELETE FROM network_devices WHERE network_id = ?", (net_id,))
                        conn.execute("DELETE FROM networks WHERE id = ?", (net_id,))

    def test_disabled_mac_and_mac_binding_anomalies(self):
        """1111-1111-1111 视为网络侧禁用；同 MAC 绑多 IP、同 IP 绑多 MAC 判为异常告警。"""
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        s = uuid.uuid4().hex[:6]
        net = f"UTDIS_{s}"
        o = uuid.uuid4().int % 150 + 20
        net_id = None
        gw, ip_dis1, ip_dis2, ip_dup1, ip_dup2, ip_multi = (
            f"10.89.{o}.1", f"10.89.{o}.2", f"10.89.{o}.3",
            f"10.89.{o}.4", f"10.89.{o}.5", f"10.89.{o}.6")
        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            try:
                net_id = c.post("/api/networks", json={"name": net}, headers=ah).json()["id"]
                r = c.post("/api/ipam/subnets", json={
                    "network_name": net, "cidr": f"10.89.{o}.0/29", "gateway": gw,
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                sid = r.json()["id"]
                with db.session() as conn:
                    conn.execute("DELETE FROM arp_table WHERE network_name = ?", (net,))
                    # 该网络已纳管的设备（gw）与设备资产，用于验证设备名展示
                    cur = conn.execute(
                        "INSERT INTO devices(name, ip, device_uid, vendor) VALUES (?,?,?,?)",
                        (f"UT-SW-{s}", gw, f"NP-UT-{s}", "huawei"))
                    conn.execute("INSERT INTO network_devices(network_id, device_id) VALUES (?,?)",
                                 (net_id, cur.lastrowid))
                    conn.execute(
                        "INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model) VALUES (?,?,?,?,?)",
                        (net, gw, f"UT-SW-{s}", "Huawei", "CE6881"))
                    rows = [
                        (gw, ip_dis1, "11:11:11:11:11:11"),
                        (gw, ip_dis2, "11:11:11:11:11:11"),
                        (gw, ip_dup1, "00:e0:fc:aa:00:01"),
                        (gw, ip_dup2, "00:e0:fc:aa:00:01"),
                        (gw, ip_multi, "00:e0:fc:bb:00:01"),
                        (gw, ip_multi, "00:e0:fc:bb:00:02"),
                        # 设备列表之外的历史残留设备（同一台交换机旧管理 IP）不应参与判定
                        ("172.31.7.30", ip_multi, "00:e0:fc:cc:00:09"),
                    ]
                    for dev, tip, mac in rows:
                        conn.execute(
                            "INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address) VALUES (?,?,?,?)",
                            (net, dev, tip, mac),
                        )
                r = c.post("/api/ipam/reconcile", json={"network": net}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)

                items = c.get("/api/ipam/ips", params={"subnet_id": sid}, headers=ah).json()["items"]
                by_ip = {x["ip_address"]: x for x in items}
                # 绑定占位 MAC → 已禁用，不计未登记占用
                for tip in (ip_dis1, ip_dis2):
                    self.assertEqual(by_ip[tip]["status"], "disabled")
                    self.assertEqual(by_ip[tip]["status_label"], "已禁用")
                    self.assertEqual(by_ip[tip]["ledger_status"], "observed")
                disabled_list = c.get("/api/ipam/ips", params={"subnet_id": sid, "status": "disabled"}, headers=ah).json()
                self.assertEqual({x["ip_address"] for x in disabled_list["items"]}, {ip_dis1, ip_dis2})
                conflicts = c.get("/api/ipam/conflicts", params={"network": net}, headers=ah).json()["items"]
                self.assertFalse(any(x["type"] == "unregistered" and x["ip_address"] in (ip_dis1, ip_dis2) for x in conflicts))
                # 占位 MAC 被多个 IP 共用不算异常
                self.assertFalse(any("1111-1111-1111" in x["message"] for x in conflicts))
                # 多个 IP 共用同一 MAC（含非占位，如多子网网关）一律视为正常，不告警
                self.assertFalse(any(x["type"].startswith("duplicate_mac") for x in conflicts))
                self.assertEqual(by_ip[ip_dup1]["observed_macs"], ["00e0-fcaa-0001"])
                self.assertEqual(by_ip[ip_dup2]["observed_macs"], ["00e0-fcaa-0001"])
                # 同一 IP 绑定多个 MAC → 异常
                multi = [x for x in conflicts if x["type"] == "multi_mac"]
                self.assertTrue(any(
                    x["ip_address"] == ip_multi
                    and "00e0-fcbb-0001" in x["message"] and "00e0-fcbb-0002" in x["message"]
                    and f"UT-SW-{s}" in x["message"] and "172.31.7.30" not in x["message"]
                    for x in multi))
                # 未在设备列表中的残留设备 ARP 不参与观测
                self.assertEqual(by_ip[ip_multi]["observed_macs"], ["00e0-fcbb-0001", "00e0-fcbb-0002"])
                grid = c.get("/api/ipam/grid", params={"subnet_id": sid}, headers=ah).json()
                tiles = {t["ip_address"]: t["tile_state"] for g in grid["groups"] for t in g["ips"]}
                self.assertEqual(tiles[ip_dis1], "disabled")
                self.assertEqual(tiles[ip_dup1], "observed")
                self.assertEqual(tiles[ip_dup2], "observed")
                self.assertEqual(tiles[ip_multi], "conflict")
                sub = next(x for x in c.get("/api/ipam/subnets", params={"network": net}, headers=ah).json()["subnets"]
                           if x["id"] == sid)
                self.assertEqual(sub["disabled"], 2)
                self.assertEqual(sub["observed"], 3)
                summ = c.get("/api/ipam/summary", headers=ah).json()
                self.assertGreaterEqual(summ.get("disabled", 0), 2)
            finally:
                with db.session() as conn:
                    for table in ("arp_table", "mac_table", "device_assets", "lldp_neighbors"):
                        conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_user_mappings WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_history WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_addresses WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_subnets WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM devices WHERE ip = ?", (gw,))
                    if net_id:
                        conn.execute("DELETE FROM network_devices WHERE network_id = ?", (net_id,))
                        conn.execute("DELETE FROM networks WHERE id = ?", (net_id,))

    def test_ipam_lifecycle_syncs_mapping_and_subnet_guard(self):
        """IP 台账生命周期操作与对应关系表双向同步；网关占用与网段重叠启用校验。"""
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.app import app

        s = uuid.uuid4().hex[:6]
        net = f"UTSYNC2_{s}"
        o = uuid.uuid4().int % 200 + 10
        net_id = None
        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            try:
                net_id = c.post("/api/networks", json={"name": net}, headers=ah).json()["id"]
                r = c.post("/api/ipam/subnets", json={
                    "network_name": net, "cidr": f"10.89.{o}.0/29", "gateway": f"10.89.{o}.1",
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                sid = r.json()["id"]
                ip = f"10.89.{o}.2"
                # 手工分配 → 自动生成对应关系
                r = c.post("/api/ipam/ips/allocate", json={
                    "network_name": net, "ip_address": ip, "mac_address": "00e0-fc89-0002",
                    "owner": "甲", "org": "信息部", "phone": "13800000011",
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                ip_id = r.json()["id"]
                m = c.get("/api/ipam/user-mappings", params={"network": net, "q": ip}, headers=ah).json()["items"]
                self.assertEqual(len(m), 1)
                self.assertEqual(m[0]["owner"], "甲")
                self.assertEqual(m[0]["org"], "信息部")
                self.assertEqual(m[0]["mac_address"], "00e0fc890002")
                # 编辑台账 → 同步对应关系
                r = c.put(f"/api/ipam/ips/{ip_id}", json={"owner": "乙", "org": "财务部", "phone": "13800000022"}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                m = c.get("/api/ipam/user-mappings", params={"network": net, "q": ip}, headers=ah).json()["items"]
                self.assertEqual(m[0]["owner"], "乙")
                self.assertEqual(m[0]["org"], "财务部")
                self.assertEqual(m[0]["phone"], "13800000022")
                # 解绑/绑定 MAC → 同步
                self.assertEqual(c.post(f"/api/ipam/ips/{ip_id}/unbind", headers=ah).status_code, 200)
                m = c.get("/api/ipam/user-mappings", params={"network": net, "q": ip}, headers=ah).json()["items"]
                self.assertEqual(m[0]["mac_address"], "")
                self.assertEqual(c.post(f"/api/ipam/ips/{ip_id}/bind", json={"mac_address": "00-e0-fc-89-00-03"}, headers=ah).status_code, 200)
                m = c.get("/api/ipam/user-mappings", params={"network": net, "q": ip}, headers=ah).json()["items"]
                self.assertEqual(m[0]["mac_address"], "00e0fc890003")
                # 清空使用人信息 → 对应关系移除
                r = c.put(f"/api/ipam/ips/{ip_id}", json={"owner": "", "org": "", "phone": ""}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(c.get("/api/ipam/user-mappings", params={"network": net, "q": ip}, headers=ah).json()["total"], 0)
                # 重新填写后释放 → 对应关系移除，不残留旧使用人
                r = c.put(f"/api/ipam/ips/{ip_id}", json={"owner": "丙", "org": "工程部"}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(c.get("/api/ipam/user-mappings", params={"network": net, "q": ip}, headers=ah).json()["total"], 1)
                self.assertEqual(c.post(f"/api/ipam/ips/{ip_id}/release", headers=ah).status_code, 200)
                self.assertEqual(c.get("/api/ipam/user-mappings", params={"network": net, "q": ip}, headers=ah).json()["total"], 0)

                # 网关地址已被台账分配占用时，禁止作为新网段网关
                occupied = f"10.88.{o}.1"
                r = c.post("/api/ipam/ips/import", json={
                    "subnet_id": sid,
                    "csv": f"IP地址,使用人,所属部门\n{occupied},占用测试,信息部\n",
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["imported"], 1)
                r = c.post("/api/ipam/subnets", json={
                    "network_name": net, "cidr": f"10.88.{o}.0/29", "gateway": occupied,
                }, headers=ah)
                self.assertEqual(r.status_code, 400)
                self.assertIn("网关", r.json()["detail"])

                # 禁用网段启用时校验与已启用网段重叠
                net2 = f"UTOVL_{s}"
                nid2 = c.post("/api/networks", json={"name": net2}, headers=ah).json()["id"]
                try:
                    r = c.post("/api/ipam/subnets", json={
                        "network_name": net2, "cidr": f"10.87.{o}.0/29", "enabled": False,
                    }, headers=ah)
                    self.assertEqual(r.status_code, 200, r.text)
                    bid = r.json()["id"]
                    r = c.post("/api/ipam/subnets", json={
                        "network_name": net2, "cidr": f"10.87.{o}.0/28", "enabled": True,
                    }, headers=ah)
                    self.assertEqual(r.status_code, 200, r.text)
                    r = c.put(f"/api/ipam/subnets/{bid}", json={"enabled": True}, headers=ah)
                    self.assertEqual(r.status_code, 400)
                    self.assertIn("重叠", r.json()["detail"])
                finally:
                    with db.session() as conn:
                        conn.execute("DELETE FROM ip_subnets WHERE network_name = ?", (net2,))
                        conn.execute("DELETE FROM network_devices WHERE network_id = ?", (nid2,))
                        conn.execute("DELETE FROM networks WHERE id = ?", (nid2,))
            finally:
                with db.session() as conn:
                    conn.execute("DELETE FROM ip_user_mappings WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_history WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_addresses WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_subnets WHERE network_name = ?", (net,))
                    if net_id:
                        conn.execute("DELETE FROM network_devices WHERE network_id = ?", (net_id,))
                        conn.execute("DELETE FROM networks WHERE id = ?", (net_id,))

    def test_ip_user_mapping_import_terminal_locate_and_device_alias(self):
        import uuid
        from fastapi.testclient import TestClient
        from netpivot import db
        from netpivot.core import topology
        from netpivot.app import app

        s = uuid.uuid4().hex[:6]
        net = f"UTMAP_{s}"
        o2 = uuid.uuid4().int % 200 + 10
        gw_ip = f"10.93.{o2}.1"
        sw_ip = f"10.93.{o2}.2"
        target_ip = f"10.93.{o2}.50"
        other_ip = f"10.93.{o2}.51"
        mac = "00e0-fc93-0050"
        dids: list[int] = []
        nid: int | None = None

        with TestClient(app) as c:
            ah = OpsFeatureTests._admin(c)
            try:
                nid = c.post("/api/networks", json={"name": net}, headers=ah).json()["id"]
                # 设备别名：新建、按别名搜索、修改
                r = c.post("/api/devices", json={
                    "name": "SW-REAL-1", "alias": "一楼接入交换机", "ip": sw_ip,
                    "vendor": "huawei", "device_type": "access", "network_ids": [nid],
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                sw_did = r.json()["id"]
                dids.append(sw_did)
                r = c.post("/api/devices", json={
                    "name": "GW-REAL-1", "alias": "核心机房网关", "ip": gw_ip,
                    "vendor": "huawei", "device_type": "core", "network_ids": [nid],
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                gw_did = r.json()["id"]
                dids.append(gw_did)
                found = c.get(f"/api/devices?q={'一楼接入'}", headers=ah).json()
                self.assertTrue(any(d["id"] == sw_did and d["alias"] == "一楼接入交换机" for d in found))
                r = c.put(f"/api/devices/{sw_did}", json={
                    "name": "SW-REAL-1", "alias": "二楼接入交换机", "ip": sw_ip,
                    "vendor": "huawei", "device_type": "access", "network_ids": [nid],
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)

                # 设备 CSV 导出包含别名
                exp = c.get(f"/api/assets/devices/export?network={net}", headers=ah)
                self.assertEqual(exp.status_code, 200, exp.text[:200])
                self.assertIn("alias", exp.text.splitlines()[0])
                self.assertIn("二楼接入交换机", exp.text)

                # 构造快照解析数据：网关 -> 接入交换机 -> 终端
                with db.session() as conn:
                    for table in ("device_assets", "lldp_neighbors", "arp_table", "mac_table", "interface_table"):
                        conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                    conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                    VALUES (?,?,'GW-REAL-1','Huawei','S5720')""", (net, gw_ip))
                    conn.execute("""INSERT INTO device_assets(network_name, device_ip, hostname, vendor, model)
                                    VALUES (?,?,'SW-REAL-1','Huawei','S5735')""", (net, sw_ip))
                    conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                                    remote_device_name, remote_interface, remote_ip)
                                    VALUES (?,?,'GigabitEthernet0/0/1','SW-REAL-1','GigabitEthernet0/0/24',?)""",
                                 (net, gw_ip, sw_ip))
                    conn.execute("""INSERT INTO lldp_neighbors(network_name, device_ip, local_interface,
                                    remote_device_name, remote_interface, remote_ip)
                                    VALUES (?,?,'GigabitEthernet0/0/24','GW-REAL-1','GigabitEthernet0/0/1',?)""",
                                 (net, sw_ip, gw_ip))
                    conn.execute("""INSERT INTO arp_table(network_name, device_ip, ip_address, mac_address,
                                    interface, type, vlan) VALUES (?,?,?,?,'GE0/0/2','Dynamic','10')""",
                                 (net, gw_ip, target_ip, mac))
                    conn.execute("""INSERT INTO mac_table(network_name, device_ip, mac_address, vlan, interface, type)
                                    VALUES (?,?,?,'10','GigabitEthernet0/0/10','dynamic')""",
                                 (net, sw_ip, mac))

                # 拓扑节点标签优先使用设备别名
                g = topology.build_graph(net)
                by_ip = {n["ip"]: n for n in g["nodes"]}
                self.assertEqual(by_ip[sw_ip]["label"], "二楼接入交换机")
                self.assertEqual(by_ip[gw_ip]["label"], "核心机房网关")

                # 导入 IP-使用者对应关系（中文表头 + 非法行）
                csv_text = (
                    "IP地址,MAC地址,使用人姓名,使用人单位,联系电话\n"
                    f"{target_ip},{mac},张三,信息部,13800000000\n"
                    f"{other_ip},,李四,财务部,\n"
                    "not-an-ip,,王五,人事部,\n"
                )
                r = c.post("/api/ipam/user-mappings/import", json={"csv": csv_text, "network": net}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                res = r.json()
                self.assertEqual(res["created"], 2)
                self.assertEqual(res["failed"], 1)
                self.assertGreaterEqual(len(res["errors"]), 1)

                # 再次导入同一 IP：更新非空字段
                r = c.post("/api/ipam/user-mappings/import", json={
                    "csv": f"ip,owner,org\n{target_ip},张三丰,信息部\n", "network": net,
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["created"], 0)
                self.assertEqual(r.json()["updated"], 1)
                # 乱码内容（如 GBK 文件被按 UTF-8 解码）应给出明确编码错误提示
                r = c.post("/api/ipam/user-mappings/import", json={
                    "csv": "IP\u5730\u5740,\u4f7f\u7528\u4eba\n\ufffd\ufffd,\ufffd\ufffd\n",
                }, headers=ah)
                self.assertEqual(r.status_code, 400)
                self.assertIn("\u4e71\u7801", r.json()["detail"])

                listed = c.get("/api/ipam/user-mappings?network=" + net + "&q=" + "张三丰", headers=ah).json()
                self.assertEqual(listed["total"], 1)
                self.assertEqual(listed["items"][0]["owner"], "张三丰")
                self.assertEqual(listed["items"][0]["org"], "信息部")

                exp_map = c.get("/api/ipam/user-mappings/export?network=" + net, headers=ah)
                self.assertEqual(exp_map.status_code, 200)
                self.assertIn("张三丰", exp_map.text)
                self.assertIn("使用人", exp_map.text.splitlines()[0])

                # 终端追踪：按 IP 定位，补充使用人与设备别名
                r = c.get("/api/analysis/terminal", params={"q": target_ip, "network": net}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                rows = r.json()["results"]
                self.assertTrue(rows)
                top = rows[0]
                self.assertEqual(top["type"], "L2_Access")
                self.assertTrue(top["is_edge"])
                self.assertEqual(top["owner"], "张三丰")
                self.assertEqual(top["org"], "信息部")
                self.assertEqual(top["user_phone"], "13800000000")
                self.assertEqual(top["user_source"], "mapping")
                self.assertEqual(top["switch_name"], "二楼接入交换机")

                # 按使用人姓名追踪到同一 IP
                r = c.get("/api/analysis/terminal", params={"q": "张三丰", "network": net}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                rows = r.json()["results"]
                self.assertTrue(rows)
                self.assertEqual(rows[0]["target_ip"], target_ip)
                self.assertEqual(rows[0]["owner"], "张三丰")
                self.assertEqual(rows[0]["switch_ip"], sw_ip)

                # 按单位检索
                r = c.get("/api/analysis/terminal", params={"q": "财务部", "network": net}, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                rows = r.json()["results"]
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["type"], "Mapping_Only")
                self.assertEqual(rows[0]["target_ip"], other_ip)
                self.assertEqual(rows[0]["owner"], "李四")

                # 手动新增/编辑/删除对应关系
                r = c.post("/api/ipam/user-mappings", json={
                    "network_name": net, "ip_address": f"10.93.{o2}.60", "owner": "赵六", "org": "运维部",
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                mid = r.json()["id"]
                r = c.put(f"/api/ipam/user-mappings/{mid}", json={
                    "network_name": net, "ip_address": f"10.93.{o2}.60", "owner": "赵六六", "org": "运维部",
                }, headers=ah)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["owner"], "赵六六")
                self.assertEqual(c.delete(f"/api/ipam/user-mappings/{mid}", headers=ah).status_code, 200)

                # 维护员只读权限：可查询、不可写入
                u = c.post("/api/auth/users", json={
                    "username": f"ut_map_{s}", "role": "maintainer", "enabled": True,
                }, headers=ah).json()
                mh = login_ready_user(c, u["user"]["username"], u["generated_password"])
                self.assertEqual(c.get("/api/ipam/user-mappings", headers=mh).status_code, 200)
                self.assertEqual(c.post("/api/ipam/user-mappings/import", json={"csv": "ip,owner\n1.1.1.1,测试\n"}, headers=mh).status_code, 403)
                for usr in c.get("/api/auth/users", headers=ah).json():
                    if usr["username"].startswith("ut_map_"):
                        c.delete(f"/api/auth/users/{usr['id']}", headers=ah)
            finally:
                with db.session() as conn:
                    for table in ("device_assets", "lldp_neighbors", "arp_table", "mac_table", "interface_table"):
                        conn.execute(f"DELETE FROM {table} WHERE network_name = ?", (net,))
                    conn.execute("DELETE FROM ip_user_mappings WHERE network_name = ?", (net,))
                    for did in dids:
                        conn.execute("DELETE FROM network_devices WHERE device_id = ?", (did,))
                        conn.execute("DELETE FROM devices WHERE id = ?", (did,))
                    if nid:
                        conn.execute("DELETE FROM network_devices WHERE network_id = ?", (nid,))
                        conn.execute("DELETE FROM networks WHERE id = ?", (nid,))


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
