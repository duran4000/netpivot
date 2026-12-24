"""定时任务调度：检查 backup_tasks 并按 daily / interval 触发采集。"""
from __future__ import annotations

import datetime
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .. import db
from . import collector
from .tasks import task_manager

logger = logging.getLogger("netpivot.scheduler")


def _should_run(task: dict[str, Any], now: datetime.datetime,
                seen_at: datetime.datetime | None = None) -> bool:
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
        if now.time() < t:
            return False
        if last_dt and last_dt.date() == now.date():
            return False
        # 补跑：当天计划时间已过且今日尚未运行（进程休眠/重启/错过整点也能执行）
        # 例外：从未运行过且今天在计划时间之后才首次出现的任务，等到明天再跑，避免新建后立即触发
        if last_dt is None and seen_at is not None and seen_at.date() == now.date() and seen_at.time() > t:
            return False
        return True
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
        # 记录每个定时任务首次被调度器看到的时间（用于判断“新建任务当天不立即补跑”）
        self._seen_at: dict[int, datetime.datetime] = {}
        # 周期任务放入独立线程池执行，避免主动探测/SNMP/清理等耗时任务阻塞调度循环
        self._executor: ThreadPoolExecutor | None = None
        self._running_periodic: set[str] = set()
        self._periodic_lock = threading.Lock()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        if self._executor is None:
            self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="netpivot-job")
        self._thread = threading.Thread(target=self._loop, daemon=True, name="netpivot-scheduler")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        executor = self._executor
        self._executor = None
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.check_once()
            except Exception:  # noqa: BLE001
                logger.exception("定时采集调度检查失败")
            for label, fn in self._periodic_jobs():
                self._dispatch_periodic(label, fn)
            self._stop.wait(self.interval)

    def _dispatch_periodic(self, label: str, fn) -> None:
        with self._periodic_lock:
            if label in self._running_periodic:
                return
            self._running_periodic.add(label)
        executor = self._executor
        if executor is None:
            with self._periodic_lock:
                self._running_periodic.discard(label)
            return
        try:
            executor.submit(self._run_periodic, label, fn)
        except RuntimeError:
            with self._periodic_lock:
                self._running_periodic.discard(label)

    def _run_periodic(self, label: str, fn) -> None:
        try:
            fn()
        except Exception:  # noqa: BLE001
            logger.exception("定时任务执行失败: %s", label)
        finally:
            with self._periodic_lock:
                self._running_periodic.discard(label)

    def _periodic_jobs(self):
        from . import asset_ops, observability, reports, retention

        def lifecycle_daily():
            today = datetime.datetime.now().strftime("%Y-%m-%d")
            if db.get_setting("asset_alert_last_date", "") == today:
                return
            db.set_setting("asset_alert_last_date", today)
            asset_ops.check_lifecycle_alerts()

        return [
            ("巡检报告", reports.maybe_run_scheduled),
            ("主动探测", observability.maybe_run_probes),
            ("SNMP 采集", observability.maybe_run_snmp),
            ("数据保留清理", retention.maybe_run_scheduled),
            ("资产生命周期提醒", lifecycle_daily),
        ]

    def check_once(self) -> None:
        now = datetime.datetime.now()
        tasks = db.query("SELECT * FROM backup_tasks")
        live_ids = {t["id"] for t in tasks}
        for stale in [tid for tid in self._seen_at if tid not in live_ids]:
            self._seen_at.pop(stale, None)
        for t in tasks:
            first_seen = self._seen_at.get(t["id"])
            if first_seen is None:
                first_seen = now
                self._seen_at[t["id"]] = now
            if t["id"] in self._running_tasks:
                continue
            if not _should_run(t, now, seen_at=first_seen):
                continue
            self._running_tasks.add(t["id"])
            net = t.get("network_name") or ""
            task_ips = collector.parse_device_ips(t.get("device_ips") or "") or None
            task = task_manager.create("collect", f"定时采集: {net}", {"network": net, "profile": t.get("command_profile") or "full_snapshot", "ips": task_ips})

            def _run(tid=t, net=net, task_id=task.id, ips=task_ips):
                try:
                    profile = tid.get("command_profile") or "full_snapshot"
                    res = collector.run_collection(task_id, net, profile, ips, backup_task_id=int(tid["id"]))
                    return res
                finally:
                    now2 = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    try:
                        with db.session() as conn:
                            conn.execute("UPDATE backup_tasks SET last_run = ? WHERE id = ?", (now2, tid["id"]))
                    except Exception:  # noqa: BLE001
                        logger.exception("更新定时任务 last_run 失败: %s", tid.get("id"))
                    self._running_tasks.discard(tid["id"])

            task_manager.run_async(task.id, _run)


scheduler = Scheduler()
