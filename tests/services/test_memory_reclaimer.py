from PySide6.QtCore import Qt
from PySide6.QtQml import QQmlEngine
from PySide6.QtTest import QTest

from services import memory_reclaimer
from services.memory_reclaimer import MemoryReclaimer


def test_requests_are_merged_and_only_inactive_state_triggers(qapp, monkeypatch):
    calls = []
    monkeypatch.setattr(memory_reclaimer, "release_free_memory", lambda: calls.append(True))
    engine = QQmlEngine()
    reclaimer = MemoryReclaimer(engine)
    reclaimer._timer.setInterval(20)

    reclaimer._on_application_state_changed(Qt.ApplicationState.ApplicationActive)
    QTest.qWait(60)
    assert calls == []

    reclaimer.request()
    reclaimer.request()
    reclaimer._on_application_state_changed(Qt.ApplicationState.ApplicationInactive)
    QTest.qWait(80)
    assert calls == [True]
