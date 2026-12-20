"""极简 SNMP v2c 客户端（纯标准库 BER 编解码，仅实现 GET 查询）。"""
from __future__ import annotations

import socket
import time
from typing import Any


def _encode_len(n: int) -> bytes:
    if n < 0x80:
        return bytes([n])
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(raw)]) + raw


def _tlv(tag: int, content: bytes) -> bytes:
    return bytes([tag]) + _encode_len(len(content)) + content


def _encode_int(n: int) -> bytes:
    if n == 0:
        return _tlv(0x02, b"\x00")
    length = max(1, (n.bit_length() + 8) // 8)
    return _tlv(0x02, n.to_bytes(length, "big", signed=True))


def _encode_oid(oid: str) -> bytes:
    parts = [int(x) for x in str(oid).strip(".").split(".")]
    if len(parts) < 2:
        raise ValueError("OID 格式不正确")
    out = bytearray([40 * parts[0] + parts[1]])
    for arc in parts[2:]:
        if arc < 0:
            raise ValueError("OID 不能包含负数")
        if arc == 0:
            out.append(0)
            continue
        chunks: list[int] = []
        while arc:
            chunks.append(arc & 0x7F)
            arc >>= 7
        for i in range(len(chunks) - 1, 0, -1):
            out.append(0x80 | chunks[i])
        out.append(chunks[0])
    return _tlv(0x06, bytes(out))


def _read_tlv(data: bytes, pos: int) -> tuple[int, bytes, int]:
    if pos >= len(data):
        raise ValueError("BER 数据不完整")
    tag = data[pos]
    pos += 1
    if pos >= len(data):
        raise ValueError("BER 数据不完整")
    length = data[pos]
    pos += 1
    if length & 0x80:
        n = length & 0x7F
        if n == 0 or pos + n > len(data):
            raise ValueError("BER 长度字段非法")
        length = int.from_bytes(data[pos:pos + n], "big")
        pos += n
    if pos + length > len(data):
        raise ValueError("BER 内容越界")
    return tag, data[pos:pos + length], pos + length


def _decode_oid(content: bytes) -> str:
    if not content:
        return ""
    arcs = [content[0] // 40, content[0] % 40]
    val = 0
    for b in content[1:]:
        val = (val << 7) | (b & 0x7F)
        if not (b & 0x80):
            arcs.append(val)
            val = 0
    return ".".join(str(a) for a in arcs)


def _decode_value(tag: int, content: bytes) -> tuple[str, Any]:
    if tag == 0x02:
        return "int", int.from_bytes(content, "big", signed=True)
    if tag in (0x41, 0x42, 0x43, 0x46):
        return "num", int.from_bytes(content, "big", signed=False)
    if tag == 0x04:
        try:
            return "str", content.decode("utf-8").rstrip("\x00")
        except UnicodeDecodeError:
            return "str", content.decode("latin-1", errors="replace").rstrip("\x00")
    if tag == 0x06:
        return "oid", _decode_oid(content)
    if tag == 0x05:
        return "null", None
    if tag in (0x80, 0x81, 0x82):
        return "error", "noSuchObject/noSuchInstance/endOfMibView"
    return "raw", content.hex()


def build_get_request(community: str, oids: list[str], request_id: int = 1) -> bytes:
    vbs = b"".join(_tlv(0x30, _encode_oid(o) + _tlv(0x05, b"")) for o in oids)
    pdu = _tlv(0xA0, _encode_int(request_id) + _encode_int(0) + _encode_int(0) + _tlv(0x30, vbs))
    return _tlv(0x30, _encode_int(1) + _tlv(0x04, community.encode("utf-8")) + pdu)


def parse_response(data: bytes) -> tuple[int, list[tuple[str, str, Any]]]:
    """解析 SNMP 响应，返回 (error_status, [(oid, value_type, value)])。"""
    tag, msg, _ = _read_tlv(data, 0)
    if tag != 0x30:
        raise ValueError("SNMP 报文格式错误")
    pos = 0
    _, _ver, pos = _read_tlv(msg, pos)
    _, _community, pos = _read_tlv(msg, pos)
    tag, pdu, pos = _read_tlv(msg, pos)
    if tag != 0xA2:
        raise ValueError("不是 SNMP GetResponse 报文")
    p = 0
    _, _req, p = _read_tlv(pdu, p)
    _, err_raw, p = _read_tlv(pdu, p)
    _, _err_idx, p = _read_tlv(pdu, p)
    _, vbs, p = _read_tlv(pdu, p)
    error_status = int.from_bytes(err_raw, "big", signed=True) if err_raw else 0
    out: list[tuple[str, str, Any]] = []
    q = 0
    while q < len(vbs):
        _, vb, q = _read_tlv(vbs, q)
        r = 0
        _, oid_c, r = _read_tlv(vb, r)
        vtag, vc, r = _read_tlv(vb, r)
        kind, val = _decode_value(vtag, vc)
        out.append((_decode_oid(oid_c), kind, val))
    return error_status, out


def get(host: str, community: str, oids: list[str], *, port: int = 161, timeout: float = 2.0,
        retries: int = 1) -> dict[str, Any]:
    """执行一次 SNMP v2c GET，返回 {ok, values: {oid: {type, value}}, error, latency_ms}。"""
    started = time.time()
    try:
        req = build_get_request(community, oids, request_id=int(started * 1000) & 0x7FFFFFFF)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "values": {}, "error": f"构造请求失败: {exc}", "latency_ms": 0}
    last_err = ""
    for _ in range(max(0, retries) + 1):
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(float(timeout))
            sock.sendto(req, (host, int(port)))
            data, _addr = sock.recvfrom(65535)
            err, items = parse_response(data)
            if err:
                return {"ok": False, "values": {}, "error": f"设备返回 SNMP 错误码 {err}",
                        "latency_ms": round((time.time() - started) * 1000, 1)}
            values = {oid: {"type": kind, "value": val} for oid, kind, val in items}
            return {"ok": True, "values": values, "error": "",
                    "latency_ms": round((time.time() - started) * 1000, 1)}
        except socket.timeout:
            last_err = "SNMP 请求超时"
        except OSError as exc:
            last_err = f"SNMP 网络错误: {exc}"
        except Exception as exc:  # noqa: BLE001
            last_err = f"SNMP 解析失败: {exc}"
        finally:
            try:
                if sock is not None:
                    sock.close()
            except OSError:
                pass
    return {"ok": False, "values": {}, "error": last_err or "SNMP 查询失败",
            "latency_ms": round((time.time() - started) * 1000, 1)}
