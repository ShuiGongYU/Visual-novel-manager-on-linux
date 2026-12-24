from PySide6.QtCore import QObject, Signal

from services.metadata.auto_match_service import AutoMatchService
from viewmodels.auto_match_vm import AutoMatchViewModel


class _FakeAutoMatchService(QObject):
    runningChanged = Signal(bool)
    progress = Signal(int, int)
    matched = Signal(str, str)
    skipped = Signal(str)
    finished = Signal()
    batchRecordsPullRequested = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.cancel_calls = 0
        self.complete_calls = 0
        self.complete_result = 0

    def cancel(self) -> None:
        self.cancel_calls += 1

    def complete_library_source(self, source: str) -> int:
        assert source == "bangumi"
        self.complete_calls += 1
        return self.complete_result


def test_auto_match_vm_aggregates_progress_and_summary(qapp):
    svc = _FakeAutoMatchService()
    vm = AutoMatchViewModel(service=svc)

    assert vm.running is False
    assert vm.resultVisible is False

    svc.runningChanged.emit(True)
    assert vm.running is True
    assert vm.resultVisible is False

    svc.progress.emit(1, 3)
    svc.matched.emit("Game1", "v1")
    svc.progress.emit(2, 3)
    svc.skipped.emit("Game2")
    svc.progress.emit(3, 3)
    svc.matched.emit("Game3", "v3")
    svc.finished.emit()

    assert vm.running is False
    assert vm.resultVisible is True
    assert vm.current == 3
    assert vm.total == 3
    assert vm.matchedCount == 2
    assert vm.skippedCount == 1
    assert "2" in vm.summaryText and "1" in vm.summaryText

    vm.cancel()
    assert svc.cancel_calls == 1

    vm.dismiss()
    assert vm.resultVisible is False


def test_auto_match_vm_complete_library_source_returns_count_and_skips_when_running(qapp):
    svc = _FakeAutoMatchService()
    vm = AutoMatchViewModel(service=svc)

    svc.complete_result = 0
    assert vm.completeLibrarySource("bangumi") == 0
    assert svc.complete_calls == 1

    svc.complete_result = 4
    assert vm.completeLibrarySource("bangumi") == 4
    assert svc.complete_calls == 2

    svc.runningChanged.emit(True)
    assert vm.completeLibrarySource("bangumi") == 0
    assert svc.complete_calls == 2
