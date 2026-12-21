"""后台任务管理：日志、进度、状态与结果。"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Task:
    id: str
    type: str
    title: str
    status: str = "running"  # running / success / failed
    progress: int = 0
    message: str = ""
    logs: list[dict[str, Any]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    result: Any = None
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self, with_logs: bool = True) -> dict[str, Any]:
        d = {
            "id": self.id, "type": self.type, "title": self.title, "status": self.status,
            "progress": self.progress, "message": self.message,
            "created_at": self.created_at, "finished_at": self.finished_at,
            "result": self.result, "meta": self.meta,
            "log_count": len(self.logs),
        }
        if with_logs:
            d["logs"] = self.logs[-2000:]
        return d


class TaskManager:
    def __init__(self) -> None:
        self._tasks: dict[str, Task] = {}
        self._order: list[str] = []
        self._lock = threading.Lock()

    def create(self, task_type: str, title: str, meta: dict | None = None) -> Task:
        tid = uuid.uuid4().hex[:12]
        task = Task(id=tid, type=task_type, title=title, meta=meta or {})
        with self._lock:
            self._tasks[tid] = task
            self._order.append(tid)
            # 保留最近 100 个任务
            while len(self._order) > 100:
                old = self._order.pop(0)
                self._tasks.pop(old, None)
        return task

    def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    def list(self, limit: int = 30) -> list[dict]:
        with self._lock:
            ids = list(reversed(self._order))[:limit]
        return [self._tasks[i].to_dict(with_logs=False) for i in ids if i in self._tasks]

    def log(self, task_id: str, text: str, level: str = "info") -> None:
        t = self._tasks.get(task_id)
        if not t:
            return
        t.logs.append({"ts": time.time(), "level": level, "text": text})
        if len(t.logs) > 5000:
            t.logs = t.logs[-4000:]

    def progress(self, task_id: str, value: int) -> None:
        t = self._tasks.get(task_id)
        if t:
            t.progress = max(0, min(100, int(value)))

    def finish(self, task_id: str, success: bool, message: str = "", result: Any = None) -> None:
        t = self._tasks.get(task_id)
        if not t:
            return
        t.status = "success" if success else "failed"
        # 任务已结束（无论成败）进度条都归位到 100，避免失败/无设备时一直停在 0
        t.progress = 100
        t.message = message
        t.result = result
        t.finished_at = time.time()

    def run_async(self, task_id: str, fn: Callable[[], Any], on_success: Callable[[Any], None] | None = None,
                  on_fail: Callable[[Exception], None] | None = None) -> None:
        def _runner():
            t = self._tasks.get(task_id)
            try:
                result = fn()
                if isinstance(result, dict) and "success" in result and "message" in result:
                    ok = bool(result["success"])
                    self.finish(task_id, ok, result["message"], result)
                else:
                    self.finish(task_id, True, "完成", result)
                if on_success:
                    on_success(result)
            except Exception as exc:  # noqa: BLE001
                self.log(task_id, f"任务失败: {exc}", "error")
                self.finish(task_id, False, str(exc))
                if on_fail:
                    on_fail(exc)
        th = threading.Thread(target=_runner, daemon=True, name=f"task-{task_id}")
        th.start()


task_manager = TaskManager()
