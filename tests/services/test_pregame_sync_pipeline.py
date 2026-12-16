from services.pregame_sync_pipeline import PreLaunchSyncPipeline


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

        def handler(msg):
            seen_errors.append(msg)
            return handler_ret

        pipeline.set_failure_handler(handler)
        pipeline.finished.connect(results.append)
        pipeline.start()

        assert seen_errors == ["net fail"]
        assert results == [handler_ret]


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
