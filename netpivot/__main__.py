"""启动 NetPivot: python -m netpivot [--host 0.0.0.0] [--port 8800]

默认同时监听 127.0.0.1 与本机 Tailscale 地址（100.64.0.0/28 网段内），可通过 --no-auto-tailscale 关闭。
"""
from __future__ import annotations

import argparse
import ipaddress
import os
import re
import socket
import subprocess
import sys

TAILSCALE_CIDR = os.environ.get("NETPIVOT_TAILSCALE_CIDR", "100.64.0.0/28")

# pythonw / 托盘无控制台启动时 sys.stdout 与 sys.stderr 为 None，直接 print 会抛异常退出进程
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = sys.stdout


def detect_tailscale_ips(cidr: str = TAILSCALE_CIDR) -> list[str]:
    """探测本机位于指定 Tailscale 网段内的 IPv4 地址。"""
    try:
        net = ipaddress.ip_network(cidr, strict=False)
    except ValueError:
        return []
    candidates: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            candidates.add(info[4][0])
    except OSError:
        pass
    if os.name != "nt":
        try:
            out = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True,
                                 text=True, timeout=2).stdout
            candidates.update(re.findall(r"inet (\d+\.\d+\.\d+\.\d+)/", out))
        except Exception:  # noqa: BLE001
            pass
    result: list[str] = []
    for ip in candidates:
        try:
            if ipaddress.ip_address(ip) in net and ip not in result:
                result.append(ip)
        except ValueError:
            continue
    return sorted(result, key=lambda x: ipaddress.ip_address(x))


def bind_socket(host: str, port: int) -> socket.socket:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        sock.listen(2048)
        sock.setblocking(False)
    except BaseException:
        sock.close()
        raise
    return sock


def main() -> None:
    parser = argparse.ArgumentParser(description="NetPivot 网络拓扑与运维管理平台")
    parser.add_argument("--host", default=os.environ.get("NETPIVOT_HOST", "127.0.0.1"),
                        help="主监听地址，默认 127.0.0.1；设为 0.0.0.0 表示全部网卡")
    parser.add_argument("--extra-host", action="append", default=[],
                        help="额外监听地址（可多次指定，也可用环境变量 NETPIVOT_EXTRA_HOSTS 逗号分隔）")
    parser.add_argument("--no-auto-tailscale", action="store_true",
                        help="不自动监听本机 100.64.0.0/28 网段内的 Tailscale 地址")
    parser.add_argument("--port", type=int, default=int(os.environ.get("NETPIVOT_PORT", "8800")))
    parser.add_argument("--reload", action="store_true", help="开发模式自动重载（仅监听主地址）")
    parser.add_argument("--ssl-certfile", default=os.environ.get("NETPIVOT_SSL_CERT", ""),
                        help="HTTPS 证书文件（PEM），与 --ssl-keyfile 同时提供后启用 TLS")
    parser.add_argument("--ssl-keyfile", default=os.environ.get("NETPIVOT_SSL_KEY", ""),
                        help="HTTPS 私钥文件（PEM）")
    parser.add_argument("--forwarded-allow-ips", default=os.environ.get("NETPIVOT_FORWARDED_ALLOW_IPS", "127.0.0.1"),
                        help="信任的反向代理地址（uvicorn 解析 X-Forwarded-* 用），公网经 Nginx 反代时设置")
    parser.add_argument("--no-proxy-headers", action="store_true", help="关闭 uvicorn 代理头解析")
    args = parser.parse_args()

    import uvicorn

    ssl_cert = (args.ssl_certfile or "").strip()
    ssl_key = (args.ssl_keyfile or "").strip()
    if bool(ssl_cert) != bool(ssl_key):
        parser.error("启用 HTTPS 需同时提供 --ssl-certfile 与 --ssl-keyfile")
    if ssl_cert and (not os.path.exists(ssl_cert) or not os.path.exists(ssl_key)):
        parser.error("指定的证书或私钥文件不存在")

    env_extra = [x.strip() for x in os.environ.get("NETPIVOT_EXTRA_HOSTS", "").split(",") if x.strip()]
    hosts: list[str] = []
    for h in [args.host] + args.extra_host + env_extra:
        h = (h or "").strip()
        if h and h not in hosts:
            hosts.append(h)
    auto_ts = (not args.no_auto_tailscale) and os.environ.get("NETPIVOT_NO_AUTO_TAILSCALE", "").lower() not in ("1", "true", "yes")
    primary = hosts[0] if hosts else "127.0.0.1"
    if auto_ts and primary not in ("0.0.0.0", "::"):
        for ip in detect_tailscale_ips():
            if ip not in hosts:
                hosts.append(ip)

    common = dict(
        log_level="info", ssl_certfile=ssl_cert or None, ssl_keyfile=ssl_key or None,
        proxy_headers=not args.no_proxy_headers, forwarded_allow_ips=args.forwarded_allow_ips,
    )

    if args.reload or len(hosts) <= 1:
        if args.reload and len(hosts) > 1:
            print(f"[netpivot] reload 模式仅监听主地址 {primary}:{args.port}", file=sys.stderr)
        uvicorn.run("netpivot.app:app", host=primary, port=args.port, reload=args.reload, **common)
        return

    # 多地址监听：同一进程同时绑定 127.0.0.1 与 Tailscale 地址，共享同一 FastAPI 应用
    sockets: list[socket.socket] = []
    bound: list[str] = []
    for idx, host in enumerate(hosts):
        try:
            sockets.append(bind_socket(host, args.port))
            bound.append(host)
        except OSError as exc:
            if idx == 0:
                for s in sockets:
                    s.close()
                print(f"[netpivot] 绑定 {host}:{args.port} 失败: {exc}", file=sys.stderr)
                raise SystemExit(1) from exc
            print(f"[netpivot] 跳过监听 {host}:{args.port}（{exc}）", file=sys.stderr)
    print(f"[netpivot] 正在监听: {', '.join(f'http://{h}:{args.port}' for h in bound)}", flush=True)
    config = uvicorn.Config("netpivot.app:app", host=bound[0], port=args.port, **common)
    server = uvicorn.Server(config)
    server.run(sockets=sockets)


if __name__ == "__main__":
    main()
