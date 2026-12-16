from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtTest import QTest

from services.pregame_sync_pipeline import PreLaunchSyncPipeline, SavedataSyncStep
from services.savedata_sync_service import SavedataSyncService


class _FakeStep:
    def __init__(self, label: str, outcome: str = "success", error: str = "sync error"):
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


def test_pipeline_empty_steps(qapp):
    pipeline = PreLaunchSyncPipeline([])
    events = []
    pipeline.started.connect(lambda: events.append("started"))
    pipeline.finished.connect(lambda ok: events.append(("finished", ok)))

    pipeline.start()
    assert events == [("finished", True)]


def test_pipeline_all_steps_succeed(qapp):
    steps = [_FakeStep("Step 1"), _FakeStep("Step 2")]
    pipeline = PreLaunchSyncPipeline(steps)
    events = []
    pipeline.started.connect(lambda: events.append("started"))
    pipeline.step_changed.connect(lambda lbl: events.append(("step", lbl)))
    pipeline.progress_closed.connect(lambda: events.append("closed"))
    pipeline.finished.connect(lambda ok: events.append(("finished", ok)))

    pipeline.start()
    assert events == [
        "started",
        ("step", "Step 1"),
        ("step", "Step 2"),
        "closed",
        ("finished", True),
    ]


def test_pipeline_failure_with_handler_true_and_false(qapp):
    for handler_ret in (True, False):
        pipeline = PreLaunchSyncPipeline([_FakeStep("Step 1", outcome="failure", error="net fail")])
        seen_errors = []
        results = []

        def handler(msg, respond):
            seen_errors.append(msg)
            respond(handler_ret)

        pipeline.set_failure_handler(handler)
        pipeline.finished.connect(results.append)
        pipeline.start()

        assert seen_errors == ["net fail"]
        assert results == [handler_ret]


def test_pipeline_failure_async_delayed_respond(qapp):
    pipeline = PreLaunchSyncPipeline([_FakeStep("Step 1", outcome="failure", error="timeout")])
    pending = {}
    results = []

    def handler(msg, respond):
        pending["msg"] = msg
        pending["respond"] = respond

    pipeline.set_failure_handler(handler)
    pipeline.finished.connect(results.append)
    pipeline.start()

    assert pending["msg"] == "timeout"
    assert results == []

    QTimer.singleShot(0, lambda: pending["respond"](True))
    QTest.qWait(30)
    assert results == [True]

    # 重复调用 respond 应被忽略
    pending["respond"](False)
    assert results == [True]


def test_pipeline_failure_without_handler_returns_false(qapp):
    pipeline = PreLaunchSyncPipeline([_FakeStep("Step 1", outcome="failure")])
    results = []
    pipeline.finished.connect(results.append)

    pipeline.start()
    assert results == [False]


def test_pipeline_cancelled_returns_false(qapp):
    pipeline = PreLaunchSyncPipeline([_FakeStep("Step 1", outcome="cancelled")])
    events = []
    pipeline.progress_closed.connect(lambda: events.append("closed"))
    pipeline.finished.connect(lambda ok: events.append(("finished", ok)))

    pipeline.start()
    assert events == ["closed", ("finished", False)]


def test_savedata_step_async_conflict_respond(qapp, monkeypatch):
    class _FakeSyncService(QObject):
        gdrive_sync_succeeded = Signal(str, dict)
        gdrive_sync_failed = Signal(str, str)

        def __init__(self):
            super().__init__()
            self.calls = []

        def start_gdrive_sync(self, name, game_data, conflict_resolution="defer"):
            self.calls.append((name, conflict_resolution))

    fake_svc = _FakeSyncService()
    monkeypatch.setattr(SavedataSyncService, "get_instance", classmethod(lambda cls: fake_svc))

    pending = {}
    outcomes = []
    step = SavedataSyncStep(
        "GameA",
        {"name": "GameA"},
        "Syncing...",
        conflict_prompt=lambda conflicts, respond: pending.update(
            {"conflicts": conflicts, "respond": respond}
        ),
    )
    step.start(
        on_success=lambda: outcomes.append("success"),
        on_failure=lambda err: outcomes.append(("failure", err)),
        on_cancelled=lambda: outcomes.append("cancelled"),
    )
    assert fake_svc.calls == [("GameA", "defer")]

    fake_svc.gdrive_sync_succeeded.emit("GameA", {"deferred_conflicts": [{"rel_path": "a.sav"}]})
    assert len(pending["conflicts"]) == 1
    assert outcomes == []

    # 延后选择 prefer_local 重新同步后成功
    QTimer.singleShot(0, lambda: pending["respond"]("prefer_local"))
    QTest.qWait(30)
    assert fake_svc.calls == [("GameA", "defer"), ("GameA", "prefer_local")]

    fake_svc.gdrive_sync_succeeded.emit("GameA", {"deferred_conflicts": []})
    assert outcomes == ["success"]
