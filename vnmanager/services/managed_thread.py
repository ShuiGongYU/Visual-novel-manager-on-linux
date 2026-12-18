import threading
import time

from PySide6.QtCore import QThread


class ManagedThread(QThread):
    """统一托管的后台线程基类，负责退出时的中断通知与等待回收。"""

    critical_on_exit: bool = False
    _lock = threading.Lock()
    _registry: set["ManagedThread"] = set()

    def __init__(self, *args, critical_on_exit: bool | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        if critical_on_exit is not None:
            self.critical_on_exit = critical_on_exit
        with ManagedThread._lock:
            ManagedThread._registry.add(self)
        self.finished.connect(self._unregister)

    def _unregister(self):
        with ManagedThread._lock:
            ManagedThread._registry.discard(self)

    @classmethod
    def running_critical(cls) -> list["ManagedThread"]:
        with cls._lock:
            snapshot = list(cls._registry)
        return [t for t in snapshot if t.critical_on_exit and t.isRunning()]

    @classmethod
    def has_running_critical(cls) -> bool:
        return bool(cls.running_critical())

    @classmethod
    def shutdown_all(cls, timeout_ms: int = 3000) -> list["ManagedThread"]:
        """请求所有仍在运行的托管线程中断，并在总时限内依次等待结束。"""
        with cls._lock:
            running = [t for t in cls._registry if t.isRunning()]

        for thread in running:
            thread.requestInterruption()

        deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
        for thread in running:
            if not thread.isRunning():
                continue
            remaining_ms = int((deadline - time.monotonic()) * 1000)
            if remaining_ms > 0:
                thread.wait(remaining_ms)

        return [t for t in running if t.isRunning()]
