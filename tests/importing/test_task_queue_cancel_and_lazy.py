import sys
import threading
import time

from PySide6.QtCore import QCoreApplication

from services.task_queue import TaskQueue
from viewmodels.console_vm import ConsoleSession


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


def test_task_queue_cancel_terminates_process_and_clears_remaining(qapp):
    q = TaskQueue()
    lines = []
    cancelled = []
    failed = []
    ran_second = []

    q.output.connect(lines.append)
    q.cancelled.connect(lambda: cancelled.append(True))
    q.failed.connect(failed.append)

    q.add_task(
        [sys.executable, "-c", "import time; print('started', flush=True); time.sleep(10)"],
        {},
        "Long process",
    )
    q.add_task(lambda logger: ran_second.append(True), {}, "Should not run")

    q.start_queue()
    assert _wait_until(lambda: q.running is True and any("started" in line for line in lines))

    q.cancel()
    assert q.running is False
    assert q.completed_successfully is False
    assert cancelled == [True]
    assert len(failed) == 1
    assert ran_second == []
    assert any("CANCELLED" in line for line in lines)


def test_task_queue_cancel_sets_callable_event_and_skips_callbacks(qapp):
    q = TaskQueue()
    started_event = threading.Event()
    observed_cancel_event = []
    callback_called = []
    ran_second = []
    cancelled = []

    q.cancelled.connect(lambda: cancelled.append(True))

    def _cancellable_worker(logger, cancel_event=None):
        observed_cancel_event.append(cancel_event)
        logger("worker working")
        started_event.set()
        cancel_event.wait(timeout=5.0)

    q.add_task(
        _cancellable_worker,
        {},
        "Cancellable callable",
        on_finished_callback=lambda: callback_called.append(True),
    )
    q.add_task(lambda logger: ran_second.append(True), {}, "Trailing task")

    q.start_queue()
    assert _wait_until(lambda: started_event.is_set())

    q.cancel()
    assert q.running is False
    assert cancelled == [True]
    assert len(observed_cancel_event) == 1
    assert observed_cancel_event[0].is_set() is True

    # 等待工作线程退出后确认不会触发回调或后续任务
    time.sleep(0.08)
    QCoreApplication.processEvents()
    assert callback_called == []
    assert ran_second == []


def test_console_session_cancel_emits_finished_false_and_allows_close(qapp):
    session = ConsoleSession()
    finished_results = []
    session.finished.connect(finished_results.append)

    q = session.begin("Import Job")
    q.add_task(
        [sys.executable, "-c", "import time; time.sleep(10)"],
        {},
        "Wait forever",
    )
    session.start()
    assert _wait_until(lambda: session.running is True)

    # 运行中不允许关闭
    session.close()
    assert session.visible is True

    session.cancel()
    assert session.running is False
    assert session.succeeded is False
    assert finished_results == [False]

    session.close()
    assert session.visible is False


def test_task_queue_lazy_task_expands_at_front_and_keeps_legacy_callable_compat(qapp):
    q = TaskQueue()
    execution_order = []
    done = []
    q.finished_all.connect(lambda: done.append(True))

    def _step1_legacy(logger):
        execution_order.append("step1")
        logger("legacy logger only")

    def _expand_dynamic(sub_queue):
        execution_order.append("expand")
        sub_queue.add_task(
            lambda logger: execution_order.append("dynamic_a"),
            {},
            "Dynamic A",
        )
        sub_queue.add_task(
            lambda logger, cancel_event=None: execution_order.append(
                f"dynamic_b:{cancel_event is not None}"
            ),
            {},
            "Dynamic B",
        )

    q.add_task(_step1_legacy, {}, "Step 1")
    q.add_lazy_task(_expand_dynamic, "Expand dynamic tasks")
    q.add_task(lambda logger: execution_order.append("final"), {}, "Final step")

    q.start_queue()
    assert _wait_until(lambda: done == [True])
    assert q.completed_successfully is True
    assert execution_order == ["step1", "expand", "dynamic_a", "dynamic_b:True", "final"]


def test_task_queue_lazy_builder_error_aborts_queue(qapp):
    q = TaskQueue()
    failed = []
    ran_after = []
    q.failed.connect(failed.append)

    def _broken_builder(_sub_queue):
        raise RuntimeError("builder exploded")

    q.add_lazy_task(_broken_builder, "Broken builder")
    q.add_task(lambda logger: ran_after.append(True), {}, "Should not run")

    q.start_queue()
    assert _wait_until(lambda: len(failed) == 1)
    assert "builder exploded" in failed[0]
    assert q.completed_successfully is False
    assert ran_after == []
