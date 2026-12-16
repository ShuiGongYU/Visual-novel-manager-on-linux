import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtTest import QTest

from services.managed_thread import ManagedThread
from viewmodels.window_controller import WindowController


def _wait_until(predicate, timeout_ms: int = 1000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


class _FakeCriticalThread(QObject):
    finished = Signal()


def test_window_controller_geometry_roundtrip_in_tmp_ini(qapp, tmp_path):
    ini_path = tmp_path / "ui.ini"
    ctrl = WindowController(settings_file=ini_path)

    # 初始默认值
    assert ctrl.restoreGeometry() == {"width": 1200, "height": 800, "maximized": False}

    ctrl.saveGeometry(1440, 900, True)
    assert ini_path.is_file()

    reloaded = WindowController(settings_file=ini_path)
    assert reloaded.restoreGeometry() == {"width": 1440, "height": 900, "maximized": True}

    ctrl.saveGeometry(1024, 720, False)
    reloaded2 = WindowController(settings_file=ini_path)
    assert reloaded2.restoreGeometry() == {"width": 1024, "height": 720, "maximized": False}


def test_window_controller_critical_threads_wait(qapp, tmp_path, monkeypatch):
    ctrl = WindowController(settings_file=tmp_path / "ui.ini")
    fake_thread = _FakeCriticalThread()
    running = [fake_thread]

    monkeypatch.setattr(ManagedThread, "has_running_critical", classmethod(lambda cls: bool(running)))
    monkeypatch.setattr(ManagedThread, "running_critical", classmethod(lambda cls: list(running)))

    assert ctrl.hasRunningCritical() is True

    finished_calls = []
    ctrl.criticalThreadsFinished.connect(lambda: finished_calls.append(True))

    ctrl.waitForCritical()
    qapp.processEvents()
    assert finished_calls == []

    # 模拟关键线程结束
    running.clear()
    fake_thread.finished.emit()
    assert _wait_until(lambda: len(finished_calls) == 1)

    # 无关键线程时 waitForCritical 应直接发出完成信号
    ctrl.waitForCritical()
    assert len(finished_calls) == 2
