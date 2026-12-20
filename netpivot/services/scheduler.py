"""定时任务调度：检查 backup_tasks 并按 daily / interval 触发采集。"""
from __future__ import annotations

import datetime
import threading
import time
from typing import Any

from .. import db
from . import collector
from .tasks import task_manager


def _should_run(task: dict[str, Any], now: datetime.datetime) -> bool:
    if not task.get("enabled", 1):
        return False
    btype = task.get("backup_type") or "manual"
    last_run = task.get("last_run") or ""
    last_dt = None
    if last_run:
        try:
            last_dt = datetime.datetime.strptime(last_run[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            last_dt = None
    if btype == "daily":
        st = task.get("schedule_time") or ""
        try:
            t = datetime.datetime.strptime(st, "%H:%M:%S").time()
        except ValueError:
            try:
                t = datetime.datetime.strptime(st, "%H:%M").time()
            except ValueError:
                return False
        if now.hour == t.hour and now.minute == t.minute:
            return not (last_dt and last_dt.date() == now.date())
        return False
    if btype == "interval":
        minutes = int(task.get("interval_minutes") or 0)
        if minutes <= 0:
            return False
        if last_dt is None:
            return True
        return (now - last_dt).total_seconds() / 60 >= minutes
    return False


class Scheduler:
    def __init__(self, interval_seconds: int = 30) -> None:
        self.interval = interval_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._running_tasks: set[int] = set()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="netpivot-scheduler")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.check_once()
            except Exception:
                pass
            try:
                from . import reports

                reports.maybe_run_scheduled()
            except Exception:
                pass
            self._stop.wait(self.interval)

    def check_once(self) -> None:
        now = datetime.datetime.now()
        tasks = db.query("SELECT * FROM backup_tasks")
        for t in tasks:
            if t["id"] in self._running_tasks:
                continue
            if not _should_run(t, now):
                continue
            self._running_tasks.add(t["id"])
            net = t.get("network_name") or ""
            task_ips = collector.parse_device_ips(t.get("device_ips") or "") or None
            task = task_manager.create("collect", f"定时采集: {net}", {"network": net, "profile": t.get("command_profile") or "full_snapshot", "ips": task_ips})

            def _run(tid=t, net=net, task_id=task.id, ips=task_ips):
                try:
                    profile = tid.get("command_profile") or "full_snapshot"
                    res = collector.run_collection(task_id, net, profile, ips)
                    return res
                finally:
                    now2 = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    try:
                        with db.session() as conn:
                            conn.execute("UPDATE backup_tasks SET last_run = ? WHERE id = ?", (now2, tid["id"]))
                    except Exception:
                        pass
                    self._running_tasks.discard(tid["id"])

            task_manager.run_async(task.id, _run)


scheduler = Scheduler()
