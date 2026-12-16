import time

from services.managed_thread import ManagedThread


class _InterruptibleWorker(ManagedThread):
    def run(self):
        while not self.isInterruptionRequested():
            time.sleep(0.01)


class _StubbornWorker(ManagedThread):
    def __init__(self, duration_s: float = 0.4, **kwargs):
        super().__init__(**kwargs)
        self._duration_s = duration_s

    def run(self):
        # 故意忽略中断，用于测试超时返回
        time.sleep(self._duration_s)


def test_register_and_auto_unregister(qapp):
    worker = _InterruptibleWorker()
    assert worker in ManagedThread._registry

    worker.start()
    assert ManagedThread.shutdown_all(timeout_ms=2000) == []
    qapp.processEvents()
    assert worker not in ManagedThread._registry


def test_shutdown_all_stops_interruptible_thread(qapp):
    worker = _InterruptibleWorker()
    worker.start()
    time.sleep(0.03)

    remaining = ManagedThread.shutdown_all(timeout_ms=2000)
    assert remaining == []
    assert not worker.isRunning()
    qapp.processEvents()


def test_shutdown_all_returns_remaining_on_timeout(qapp):
    worker = _StubbornWorker(duration_s=0.35)
    worker.start()
    time.sleep(0.02)

    remaining = ManagedThread.shutdown_all(timeout_ms=50)
    assert worker in remaining

    # 清理：等顽固线程自然结束，避免影响后续测试
    worker.wait(1000)
    qapp.processEvents()


def test_running_critical_query(qapp):
    normal = _InterruptibleWorker(critical_on_exit=False)
    critical = _InterruptibleWorker(critical_on_exit=True)

    normal.start()
    critical.start()
    time.sleep(0.02)

    running = ManagedThread.running_critical()
    assert critical in running
    assert normal not in running
    assert ManagedThread.has_running_critical() is True

    assert ManagedThread.shutdown_all(timeout_ms=2000) == []
    qapp.processEvents()
    assert ManagedThread.has_running_critical() is False
