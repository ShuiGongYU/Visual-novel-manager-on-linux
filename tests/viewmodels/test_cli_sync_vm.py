from PySide6.QtCore import QObject, QTimer

import cli_controller as cli_controller_mod
from services.pregame_sync_pipeline import SavedataSyncStep
from services.savedata_sync_service import SavedataSyncService
from viewmodels.cli_sync_vm import CliSyncModel


class _SyncFakeStep:
    def __init__(self, label: str, outcome: str = "success", error: str = "network fail"):
        self.label = label
        self._outcome = outcome
        self._error = error

    def start(self, on_success, on_failure, on_cancelled=None):
        if self._outcome == "success":
            on_success()
        elif self._outcome == "failure":
            on_failure(self._error)
        elif self._outcome == "cancelled" and on_cancelled is not None:
            on_cancelled()


def test_cli_sync_empty_steps_returns_true_immediately(qapp):
    vm = CliSyncModel()
    finished = []
    vm.finished.connect(lambda: finished.append(True))

    assert vm.run([], "CLANNAD") is True
    assert vm.active is False
    assert vm.statusText == ""
    assert finished == []


def test_cli_sync_success_transitions_active_status_and_finished(qapp):
    vm = CliSyncModel()
    statuses = []
    actives = []
    finished = []
    vm.statusTextChanged.connect(lambda: statuses.append(vm.statusText))
    vm.activeChanged.connect(lambda: actives.append(vm.active))
    vm.finished.connect(lambda: finished.append(True))

    result = vm.run([_SyncFakeStep("Step 1"), _SyncFakeStep("Step 2")], "CLANNAD")
    assert result is True
    assert actives == [True, False]
    assert "Step 1" in statuses
    assert "Step 2" in statuses
    assert statuses[-1] == ""
    assert finished == [True]


def test_cli_sync_failure_proceed_cancel_and_stale_request_ignored(qapp):
    for proceed in (True, False):
        vm = CliSyncModel()
        prompts = []

        def on_prompt(rid, msg):
            prompts.append((rid, msg))
            # 过期或不存在的 requestId 与重复回答应被忽略
            vm.answerFailure("stale-id", not proceed)
            QTimer.singleShot(
                0,
                lambda r=rid, p=proceed: (
                    vm.answerFailure(r, p),
                    vm.answerFailure(r, not p),
                ),
            )

        vm.failurePrompt.connect(on_prompt)
        result = vm.run([_SyncFakeStep("Syncing save...", outcome="failure", error="timeout")], "GameA")
        assert result is proceed
        assert len(prompts) == 1
        assert prompts[0][1] == "timeout"
        assert vm.active is False


def test_cli_sync_conflict_four_resolutions_and_stale_ignored(qapp, monkeypatch):
    class _FakeSavedataSync(QObject):
        from PySide6.QtCore import Signal

        gdrive_sync_succeeded = Signal(str, dict)
        gdrive_sync_failed = Signal(str, str)

        def __init__(self):
            super().__init__()
            self.calls = []

        def start_gdrive_sync(self, name, game_data, conflict_resolution="defer"):
            self.calls.append((name, conflict_resolution))
            res = {"deferred_conflicts": [{"rel_path": "save01.dat", "local_mtime": 100, "remote_mtime": 50}]}
            if conflict_resolution in ("prefer_local", "prefer_remote"):
                res = {"deferred_conflicts": []}
            QTimer.singleShot(0, lambda n=name, payload=res: self.gdrive_sync_succeeded.emit(n, payload))

    expected = {
        "prefer_local": True,
        "prefer_remote": True,
        "defer": True,
        "cancel": False,
    }
    for resolution, want_proceed in expected.items():
        fake_svc = _FakeSavedataSync()
        monkeypatch.setattr(SavedataSyncService, "get_instance", classmethod(lambda cls, s=fake_svc: s))

        vm = CliSyncModel()
        conflicts_seen = []

        def on_conflict(rid, game_name, conflicts):
            conflicts_seen.append((rid, game_name, conflicts))
            vm.answerConflict("stale-conflict-id", "cancel")
            QTimer.singleShot(
                0,
                lambda r=rid, ans=resolution: (
                    vm.answerConflict(r, ans),
                    vm.answerConflict(r, "cancel"),
                ),
            )

        vm.conflictPrompt.connect(on_conflict)
        step = SavedataSyncStep("GameA", {"name": "GameA"}, "Syncing save data...")
        result = vm.run([step], "GameA")

        assert result is want_proceed
        assert len(conflicts_seen) == 1
        assert conflicts_seen[0][1] == "GameA"
        if resolution in ("prefer_local", "prefer_remote"):
            assert fake_svc.calls == [("GameA", "defer"), ("GameA", resolution)]
        else:
            assert fake_svc.calls == [("GameA", "defer")]


def test_cli_controller_reuses_single_lazy_qml_engine(qapp, monkeypatch):
    import app as app_mod

    class _DummyWindow(cli_controller_mod.QQuickWindow):
        pass

    class _DummyEngine:
        def __init__(self, win):
            self._win = win

        def setParent(self, _parent):
            pass

        def load(self, _url):
            pass

        def rootObjects(self):
            return [self._win]

    created = []
    win = _DummyWindow()

    def _fake_create_engine(app, settings=None, persist_theme=True, singletons=None):
        created.append((app, singletons))
        return _DummyEngine(win), None

    monkeypatch.setattr(app_mod, "create_qml_engine", _fake_create_engine)

    ctrl = cli_controller_mod.CliController()
    assert ctrl._run_sync_pipeline_blocking([], "CLANNAD") is True
    assert created == []

    assert ctrl._run_sync_pipeline_blocking([_SyncFakeStep("Step 1")], "CLANNAD") is True
    assert ctrl._run_sync_pipeline_blocking([_SyncFakeStep("Step 2")], "CLANNAD") is True
    assert len(created) == 1
    assert "CliSync" in created[0][1]
