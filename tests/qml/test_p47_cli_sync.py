import time

from PySide6.QtCore import QMetaObject, QObject, QTimer, Signal
from PySide6.QtTest import QTest

from app import QML_DIR
from services.pregame_sync_pipeline import SavedataSyncStep
from services.savedata_sync_service import SavedataSyncService


def _wait_until(predicate, timeout_ms: int = 1500) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


class _AsyncFailStep:
    def __init__(self, label: str, error: str):
        self.label = label
        self._error = error

    def start(self, on_success, on_failure, on_cancelled=None):
        QTimer.singleShot(0, lambda: on_failure(self._error))


class _FakeSavedataSync(QObject):
    gdrive_sync_succeeded = Signal(str, dict)
    gdrive_sync_failed = Signal(str, str)

    def start_gdrive_sync(self, name, game_data, conflict_resolution="defer"):
        QTimer.singleShot(
            0,
            lambda n=name: self.gdrive_sync_succeeded.emit(
                n,
                {
                    "deferred_conflicts": [
                        {"rel_path": "save01.dat", "local_mtime": 1000, "remote_mtime": 500}
                    ]
                },
            ),
        )


def test_cli_sync_window_smoke_close_guard_failure_and_conflict_dialogs(
    qapp, qml_engine, qml_create, shell_fakes, monkeypatch
):
    vm = shell_fakes["cli_sync"]
    warnings = []
    errors = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        win = qml_create(QML_DIR / "CliSyncWindow.qml")
        assert win.property("visible") is False

        # 失败流程：窗口在同步开始时显示，同步中拦截关闭，点击 Cancel 后结束并隐藏
        def _handle_failure(rid, _msg):
            def _drive():
                try:
                    assert _wait_until(lambda: win.property("visible") is True)
                    assert QTest.qWaitForWindowExposed(win)
                    win.requestActivate()
                    QTest.qWaitForWindowActive(win)

                    win.close()
                    assert win.property("visible") is True

                    failure_dlg = win.findChild(QObject, "cliSyncFailureDialog")
                    assert failure_dlg is not None
                    assert _wait_until(lambda: failure_dlg.property("opened") is True)

                    cancel_btn = failure_dlg.findChild(QObject, "confirmCancelButton")
                    assert cancel_btn is not None
                    QMetaObject.invokeMethod(cancel_btn, "click")
                except Exception as exc:
                    errors.append(exc)
                    vm.answerFailure(rid, False)

            QTimer.singleShot(0, _drive)

        fconn = vm.failurePrompt.connect(_handle_failure)
        try:
            proceed = vm.run([_AsyncFailStep("Syncing save data...", "Connection lost")], "CLANNAD")
        finally:
            vm.failurePrompt.disconnect(fconn)

        assert not errors, repr(errors)
        assert proceed is False
        assert vm.active is False
        assert _wait_until(lambda: win.property("visible") is False)

        # 冲突流程：弹出 SavedataConflictDialog，点击 Sync Without These 完成并隐藏
        fake_svc = _FakeSavedataSync()
        monkeypatch.setattr(SavedataSyncService, "get_instance", classmethod(lambda cls: fake_svc))

        def _handle_conflict(rid, _game, _conflicts):
            def _drive():
                try:
                    assert _wait_until(lambda: win.property("visible") is True)
                    conflict_dlg = win.findChild(QObject, "savedataConflictDialog")
                    assert conflict_dlg is not None
                    assert _wait_until(lambda: conflict_dlg.property("opened") is True)

                    target_btn = next(
                        (
                            child
                            for child in conflict_dlg.findChildren(QObject)
                            if child.property("text") == "Sync Without These"
                        ),
                        None,
                    )
                    assert target_btn is not None
                    QMetaObject.invokeMethod(target_btn, "click")
                except Exception as exc:
                    errors.append(exc)
                    vm.answerConflict(rid, "cancel")

            QTimer.singleShot(0, _drive)

        cconn = vm.conflictPrompt.connect(_handle_conflict)
        try:
            step = SavedataSyncStep("CLANNAD", {"name": "CLANNAD"}, "Syncing save data with Google Drive...")
            proceed_conflict = vm.run([step], "CLANNAD")
        finally:
            vm.conflictPrompt.disconnect(cconn)

        assert not errors, repr(errors)
        assert proceed_conflict is True
        assert vm.active is False
        assert _wait_until(lambda: win.property("visible") is False)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)
