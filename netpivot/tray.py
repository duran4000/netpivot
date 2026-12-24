"""NetPivot 系统托盘 + Watchdog 守护进程。

功能：
- 托盘图标（字母 N），提供打开界面、重启服务、打开数据/日志目录、开机自启动开关、退出；
- Watchdog：拉起并监控 FastAPI 服务子进程，进程退出或健康检查连续失败时自动重启；
- 开机自启动：写入当前用户注册表 Run 项（HKCU），支持托盘菜单或命令行开关。

启动：
    pythonw -m netpivot.tray
    python -m netpivot.tray --host 127.0.0.1 --port 8800
"""
from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

from . import config, tray_auth

LOG_DIR = config.DATA_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
TRAY_LOG = LOG_DIR / "tray.log"
SERVER_LOG = LOG_DIR / "server.log"
ICON_PATH = config.DATA_DIR / "netpivot.ico"

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "NetPivot"
TRAY_CONFIG_PATH = config.DATA_DIR / "tray_config.json"

logger = logging.getLogger("netpivot.tray")


# ================= 日志 =================
def setup_logging(verbose: bool = False) -> None:
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if logger.handlers:
        return
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    fh = logging.FileHandler(TRAY_LOG, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    if verbose:
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        logger.addHandler(sh)


# ================= 开机自启动（HKCU Run） =================
def launcher_path() -> Path:
    """自启动入口脚本路径（项目根目录 netpivot_tray.py）。"""
    return config.BASE_DIR / "netpivot_tray.py"


def python_launcher_exe() -> Path:
    """优先使用 pythonw.exe，避免开机自启动时弹出控制台窗口。"""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        return exe
    cand = exe.with_name("pythonw.exe")
    return cand if cand.exists() else exe


def autostart_command(host: str = "", port: int | None = None,
                      extra_hosts: list[str] | None = None) -> str:
    cmd = f'"{python_launcher_exe()}" "{launcher_path()}" --autostart'
    if host:
        cmd += f' --host {host}'
    if port:
        cmd += f' --port {int(port)}'
    for extra in extra_hosts or []:
        if extra:
            cmd += f' --extra-host {extra}'
    return cmd


def is_autostart_enabled() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, VALUE_NAME)
            return True
    except Exception:
        return False


def get_autostart_command() -> str:
    if os.name != "nt":
        return ""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return str(val)
    except Exception:
        return ""


def install_autostart(host: str = "", port: int | None = None,
                      extra_hosts: list[str] | None = None) -> str:
    if os.name != "nt":
        raise RuntimeError("开机自启动仅支持 Windows")
    import winreg

    cmd = autostart_command(host, port, extra_hosts)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, cmd)
    logger.info("已开启开机自启动: %s", cmd)
    return cmd


def uninstall_autostart() -> None:
    if os.name != "nt":
        return
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE_NAME)
    except FileNotFoundError:
        pass
    logger.info("已关闭开机自启动")


# ================= 额外监听地址（托盘菜单可配置） =================
def load_extra_hosts() -> list[str]:
    """读取 data/tray_config.json 中配置的额外监听地址（重启服务后生效）。"""
    try:
        data = json.loads(TRAY_CONFIG_PATH.read_text(encoding="utf-8"))
        items = data.get("extra_hosts") if isinstance(data, dict) else None
        return [str(x).strip() for x in (items or []) if str(x).strip()]
    except Exception:  # noqa: BLE001
        return []


def save_extra_hosts(hosts: list[str]) -> list[str]:
    cleaned: list[str] = []
    for h in hosts:
        h = (h or "").strip()
        if h and h not in cleaned:
            cleaned.append(h)
    try:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        TRAY_CONFIG_PATH.write_text(
            json.dumps({"extra_hosts": cleaned}, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        logger.warning("保存监听地址配置失败: %s", exc)
    return cleaned


def valid_listen_host(value: str) -> bool:
    import ipaddress

    text = (value or "").strip()
    if not text:
        return False
    try:
        ipaddress.ip_address(text)
        return True
    except ValueError:
        return False


# ================= 单实例互斥 =================
_MUTEX_HANDLE: Any = None


def acquire_single_instance() -> bool:
    """使用 Windows 命名互斥量保证只运行一个托盘实例。"""
    global _MUTEX_HANDLE
    if os.name != "nt":
        return True
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, "Local\\NetPivotTrayMutex")
    if not handle:
        return True
    _MUTEX_HANDLE = handle  # 保持引用，防止被回收
    ERROR_ALREADY_EXISTS = 183
    return kernel32.GetLastError() != ERROR_ALREADY_EXISTS


# ================= Watchdog 服务监督 =================
class ServerSupervisor:
    """负责启动 FastAPI 子进程并在异常时自动重启。"""

    def __init__(self, host: str = "127.0.0.1", port: int = 8800,
                 check_interval: float = 8.0, health_fail_threshold: int = 3,
                 extra_hosts: list[str] | None = None) -> None:
        self.host = host
        self.port = port
        self.cli_extra_hosts = [h for h in (extra_hosts or []) if h]
        self.check_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
        self.check_interval = check_interval
        self.health_fail_threshold = health_fail_threshold
        self.proc: subprocess.Popen | None = None
        self._log_fp = None
        self._stopping = False
        self._fail_count = 0
        self._last_restart_at = 0.0
        self._restart_burst = 0
        self.last_healthy = False
        self.last_error = ""
        self.restart_count = 0
        self.started_at = 0.0
        self._lock = threading.RLock()

    def effective_extra_hosts(self) -> list[str]:
        """命令行参数 + 托盘配置文件中配置的额外监听地址（每次启动服务时重新读取）。"""
        out: list[str] = []
        for h in list(self.cli_extra_hosts) + load_extra_hosts():
            h = (h or "").strip()
            if h and h != self.host and h not in out:
                out.append(h)
        return out

    # ---- 健康检查 ----
    def is_healthy(self) -> bool:
        url = f"http://{self.check_host}:{self.port}/api/health"
        try:
            with urllib.request.urlopen(url, timeout=2.5) as resp:
                if resp.status != 200:
                    return False
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                return bool(data.get("ok"))
        except Exception:
            return False

    @property
    def pid(self) -> int | None:
        return self.proc.pid if self.proc and self.proc.poll() is None else None

    # ---- 启动 / 停止 ----
    def start(self) -> None:
        with self._lock:
            self._stopping = False
            if self.is_healthy():
                logger.info("检测到已有 NetPivot 服务在 %s:%s 运行，进入监控模式", self.host, self.port)
                self.last_healthy = True
                return
            self._spawn()

    def _spawn(self) -> None:
        config.ensure_dirs()
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env["NETPIVOT_HOST"] = self.host
        env["NETPIVOT_PORT"] = str(self.port)
        cmd = [sys.executable, "-m", "netpivot", "--host", self.host, "--port", str(self.port)]
        for extra in self.effective_extra_hosts():
            cmd.extend(["--extra-host", extra])
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            self._log_fp = open(SERVER_LOG, "ab", buffering=0)
            self.proc = subprocess.Popen(
                cmd, cwd=str(config.BASE_DIR), stdout=self._log_fp, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, env=env, creationflags=creationflags,
            )
            self.started_at = time.time()
            self.last_healthy = False
            self.last_error = ""
            logger.info("NetPivot 服务进程已启动 pid=%s (%s:%s)", self.proc.pid, self.host, self.port)
        except Exception as exc:  # noqa: BLE001
            self.last_error = str(exc)
            logger.error("启动服务进程失败: %s", exc)

    def _stop_proc(self) -> None:
        proc = self.proc
        self.proc = None
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=3)
            except Exception as exc:  # noqa: BLE001
                logger.warning("停止旧服务进程异常: %s", exc)
        try:
            if self._log_fp:
                self._log_fp.close()
        except Exception:
            pass
        self._log_fp = None

    def stop(self) -> None:
        with self._lock:
            self._stopping = True
            self._stop_proc()
            logger.info("Watchdog 已停止")

    def restart(self, reason: str = "手动重启") -> None:
        with self._lock:
            if self._stopping:
                return
            logger.info("准备重启服务：%s", reason)
            self._stop_proc()
            now = time.time()
            if now - self._last_restart_at < 30:
                self._restart_burst += 1
            else:
                self._restart_burst = 0
            self._last_restart_at = now
            delay = min(1.5 * (1 + self._restart_burst), 15)
            time.sleep(delay)
            self._spawn()
            self.restart_count += 1
            self._fail_count = 0

    # ---- 周期检查（由 watchdog 线程调用） ----
    def check(self) -> None:
        if self._stopping:
            return
        with self._lock:
            if self._stopping:
                return
            if self.proc is not None:
                rc = self.proc.poll()
                if rc is not None:
                    logger.warning("服务进程已退出 (exit=%s)，准备拉起", rc)
                    self.last_healthy = False
                    self.proc = None
                    try:
                        if self._log_fp:
                            self._log_fp.close()
                    except Exception:
                        pass
                    self._log_fp = None
                    self.restart(reason=f"进程退出 exit={rc}")
                    return
            healthy = self.is_healthy()
            self.last_healthy = healthy
            if healthy:
                self._fail_count = 0
                return
            self._fail_count += 1
            if self._fail_count >= self.health_fail_threshold:
                logger.warning("健康检查连续 %s 次失败，准备重启服务", self._fail_count)
                self.restart(reason="健康检查失败")


# ================= 托盘图标绘制 =================
def _load_font(size: int):
    from PIL import ImageFont

    font_candidates = [
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
    ]
    for fp in font_candidates:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def make_icon_image(size: int = 256):
    """绘制蓝色渐变圆角方块 + 白色字母 N 的图标。"""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # 纵向渐变背景
    radius = int(size * 0.22)
    for y in range(size):
        t = y / max(size - 1, 1)
        r = int(37 + (56 - 37) * t)    # #2563eb -> #38bdf8
        g = int(99 + (189 - 99) * t)
        b = int(235 + (248 - 235) * t)
        draw.line([(0, y), (size, y)], fill=(r, g, b, 255))
    # 圆角蒙版
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    img.putalpha(mask)
    # 字母 N
    draw = ImageDraw.Draw(img)
    font = _load_font(int(size * 0.64))
    try:
        draw.text((size / 2, size / 2 - size * 0.02), "N", font=font, fill=(255, 255, 255, 255), anchor="mm")
    except Exception:
        bbox = draw.textbbox((0, 0), "N", font=font)
        w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text(((size - w) / 2 - bbox[0], (size - h) / 2 - bbox[1] - size * 0.02), "N", font=font, fill=(255, 255, 255, 255))
    return img


def ensure_icon_file() -> Path:
    try:
        img = make_icon_image(256)
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        img.save(ICON_PATH, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    except Exception as exc:  # noqa: BLE001
        logger.warning("生成 ico 文件失败: %s", exc)
    return ICON_PATH


# ================= 托盘应用 =================
def _message_box(text: str, title: str = "NetPivot") -> None:
    if os.name == "nt":
        try:
            ctypes.windll.user32.MessageBoxW(0, text, title, 0x40)
        except Exception:
            pass


def _ask_text(prompt: str, title: str = "NetPivot") -> str | None:
    """弹出输入框（tkinter），取消或不可用时返回 None。"""
    try:
        import tkinter as tk
        from tkinter import simpledialog

        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:  # noqa: BLE001
            pass
        value = simpledialog.askstring(title, prompt, parent=root)
        root.destroy()
        return value
    except Exception as exc:  # noqa: BLE001
        logger.warning("打开输入对话框失败: %s", exc)
        _message_box("无法打开输入框，可手动编辑 data/tray_config.json 的 extra_hosts 后重启服务")
        return None


def run_tray(host: str, port: int, interval: float, extra_hosts: list[str] | None = None) -> int:
    if not acquire_single_instance():
        logger.info("已有 NetPivot 托盘实例在运行，本次启动退出")
        _message_box("NetPivot 已在系统托盘运行。\n可在任务栏通知区域找到它。")
        return 0

    try:
        import pystray
        from pystray import Menu, MenuItem
    except ImportError as exc:
        logger.error("缺少托盘依赖 pystray/Pillow: %s（请执行 pip install pystray Pillow）", exc)
        _message_box("缺少托盘依赖，请执行：pip install pystray Pillow")
        return 1

    ensure_icon_file()
    supervisor = ServerSupervisor(host=host, port=port, check_interval=interval,
                                  extra_hosts=extra_hosts)
    supervisor.start()
    stop_event = threading.Event()
    state: dict[str, Any] = {"icon": None}

    def watchdog_loop() -> None:
        logger.info("Watchdog 线程已启动（检查间隔 %ss）", interval)
        # 启动初期给服务一点启动时间
        while not stop_event.wait(interval):
            try:
                supervisor.check()
            except Exception as exc:  # noqa: BLE001
                logger.error("Watchdog 检查异常: %s", exc)
        logger.info("Watchdog 线程退出")

    def open_web(icon=None, item=None) -> None:
        webbrowser.open(f"http://{supervisor.check_host}:{port}")

    def open_collect(icon=None, item=None) -> None:
        webbrowser.open(f"http://{supervisor.check_host}:{port}/collect")

    def tray_request(path: str, method: str = "GET", payload: dict | None = None, timeout: float = 15) -> dict:
        url = f"http://{supervisor.check_host}:{port}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url, data=data, method=method,
            headers={"Content-Type": "application/json", "X-NetPivot-Tray": tray_auth.read_token()},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="ignore"))

    def start_collect(network: str | None = None):
        def handler(icon=None, item=None) -> None:
            def work() -> None:
                try:
                    payload = {"network": network} if network else {}
                    res = tray_request("/api/tray/collect", "POST", payload)
                    count = int(res.get("count") or 0)
                    msg = f"已开始采集：{network}" if network else f"已开始采集 {count} 个网络"
                    if icon:
                        icon.notify(msg, "NetPivot")
                except Exception as exc:  # noqa: BLE001
                    logger.error("托盘触发采集失败: %s", exc)
                    if icon:
                        icon.notify(f"采集启动失败：{exc}", "NetPivot")
            threading.Thread(target=work, daemon=True).start()
        return handler

    def restart_service(icon=None, item=None) -> None:
        threading.Thread(target=supervisor.restart, args=("托盘菜单手动重启",), daemon=True).start()
        if icon:
            icon.notify("正在重启 NetPivot 服务…", "NetPivot")

    def open_data_dir(icon=None, item=None) -> None:
        try:
            os.startfile(str(config.DATA_DIR))
        except Exception as exc:  # noqa: BLE001
            logger.warning("打开数据目录失败: %s", exc)

    def open_log_dir(icon=None, item=None) -> None:
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(LOG_DIR))
        except Exception as exc:  # noqa: BLE001
            logger.warning("打开日志目录失败: %s", exc)

    def toggle_autostart(icon=None, item=None) -> None:
        try:
            if is_autostart_enabled():
                uninstall_autostart()
                msg = "已关闭开机自启动"
            else:
                install_autostart()
                msg = "已开启开机自启动"
            if icon:
                icon.notify(msg, "NetPivot")
                icon.update_menu()
        except Exception as exc:  # noqa: BLE001
            logger.error("切换开机自启动失败: %s", exc)
            if icon:
                icon.notify(f"操作失败: {exc}", "NetPivot")

    def quit_app(icon=None, item=None) -> None:
        logger.info("收到退出请求")
        stop_event.set()
        supervisor.stop()
        if icon:
            icon.stop()

    def status_text(item=None) -> str:
        if supervisor.last_healthy:
            return f"● 服务运行中  {supervisor.check_host}:{port}  (PID {supervisor.pid or '外部'})"
        if supervisor.pid:
            return f"◌ 服务启动/恢复中…  PID {supervisor.pid}"
        return "○ 服务未运行（Watchdog 守护中）"

    def collect_menu_items():
        """每次展开子菜单时重新拉取网络列表，新增网络无需重启托盘。"""
        yield MenuItem("全部网络", start_collect(None))
        try:
            names = list((tray_request("/api/tray/networks", timeout=3) or {}).get("networks") or [])
        except Exception:  # noqa: BLE001
            names = []
        for name in names:
            yield MenuItem(name, start_collect(name))

    def add_listen_host(icon=None, item=None) -> None:
        value = _ask_text("新增监听 IP 地址（例如 10.29.219.207）：\n保存后点击「重启服务」即可生效。")
        if value is None:
            return
        target = value.strip()
        if not valid_listen_host(target):
            _message_box("请输入合法的 IP 地址，例如 10.29.219.207")
            return
        if target == supervisor.host or target in supervisor.effective_extra_hosts():
            _message_box(f"{target} 已在监听地址中")
            return
        hosts = load_extra_hosts()
        if target not in hosts:
            hosts.append(target)
        save_extra_hosts(hosts)
        if icon:
            icon.notify(f"已添加监听地址 {target}，请点击「重启服务」生效", "NetPivot")
            icon.update_menu()

    def remove_listen_host(host: str):
        def handler(icon=None, item=None) -> None:
            hosts = [h for h in load_extra_hosts() if h != host]
            save_extra_hosts(hosts)
            if icon:
                icon.notify(f"已移除监听地址 {host}，请点击「重启服务」生效", "NetPivot")
                icon.update_menu()
        return handler

    def listen_menu_items():
        yield MenuItem(f"主地址 {supervisor.host}:{port}", lambda icon, item: None, enabled=False)
        yield MenuItem("自动：本机 Tailscale 地址", lambda icon, item: None, enabled=False)
        extras = supervisor.effective_extra_hosts()
        for h in extras:
            if h in load_extra_hosts():
                yield MenuItem(f"移除 {h}", remove_listen_host(h))
            else:
                yield MenuItem(f"{h}（启动参数）", lambda icon, item: None, enabled=False)
        if not extras:
            yield MenuItem("（暂无额外监听地址）", lambda icon, item: None, enabled=False)
        yield Menu.SEPARATOR
        yield MenuItem("新增监听 IP…", add_listen_host)

    menu = Menu(
        MenuItem(status_text, lambda icon, item: None, enabled=False),
        Menu.SEPARATOR,
        MenuItem("打开 NetPivot 界面", open_web, default=True),
        MenuItem("采集快照", Menu(collect_menu_items)),
        MenuItem("打开采集中心", open_collect),
        MenuItem("重启服务", restart_service),
        MenuItem("监听地址（新增 / 移除）", Menu(listen_menu_items)),
        Menu.SEPARATOR,
        MenuItem("打开数据目录", open_data_dir),
        MenuItem("打开日志目录", open_log_dir),
        MenuItem(lambda item: is_autostart_enabled() and "开机自启动 ✓" or "开机自启动", toggle_autostart,
                 checked=lambda item: is_autostart_enabled()),
        Menu.SEPARATOR,
        MenuItem("退出", quit_app),
    )

    image = make_icon_image(64)
    icon = pystray.Icon("NetPivot", image, f"NetPivot ({supervisor.check_host}:{port})", menu)
    state["icon"] = icon

    def on_setup(icon_) -> None:
        icon_.visible = True
        threading.Thread(target=watchdog_loop, daemon=True, name="netpivot-watchdog").start()
        try:
            icon_.notify(f"服务已启动：http://{supervisor.check_host}:{port}", "NetPivot")
        except Exception:
            pass

    logger.info("托盘图标已创建，启动服务监督 (%s:%s)", host, port)
    try:
        icon.run(setup=on_setup)
    finally:
        stop_event.set()
        supervisor.stop()
        logger.info("NetPivot 托盘已退出")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NetPivot 系统托盘 + Watchdog")
    parser.add_argument("--host", default=os.environ.get("NETPIVOT_HOST", "127.0.0.1"))
    parser.add_argument("--extra-host", action="append", default=[],
                        help="额外监听地址（可多次指定，例如局域网 IP 10.29.219.207）")
    parser.add_argument("--port", type=int, default=int(os.environ.get("NETPIVOT_PORT", "8800")))
    parser.add_argument("--interval", type=float, default=8.0, help="Watchdog 健康检查间隔（秒）")
    parser.add_argument("--autostart", action="store_true", help="由开机自启动拉起（不以控制台方式显示）")
    parser.add_argument("--install-autostart", action="store_true", help="安装开机自启动后退出")
    parser.add_argument("--uninstall-autostart", action="store_true", help="移除开机自启动后退出")
    parser.add_argument("--status", action="store_true", help="查看开机自启动状态后退出")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    try:
        os.chdir(config.BASE_DIR)
    except Exception:
        pass
    setup_logging(verbose=args.verbose and not args.autostart)

    if args.install_autostart:
        cmd = install_autostart(args.host, args.port, args.extra_host)
        print(f"已开启开机自启动: {cmd}")
        return 0
    if args.uninstall_autostart:
        uninstall_autostart()
        print("已关闭开机自启动")
        return 0
    if args.status:
        enabled = is_autostart_enabled()
        print(f"开机自启动: {'已开启' if enabled else '未开启'}")
        if enabled:
            print(f"命令: {get_autostart_command()}")
        return 0

    # 双击直接启动（非自启动）时默认开启自启动开关？保持显式：仅通过菜单/CLI 控制
    return run_tray(host=args.host, port=args.port, interval=args.interval,
                    extra_hosts=args.extra_host)


if __name__ == "__main__":
    sys.exit(main())
