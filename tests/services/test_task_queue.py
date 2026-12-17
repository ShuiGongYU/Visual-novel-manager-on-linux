import sys
import time

from PySide6.QtTest import QTest

from services.task_queue import TaskQueue
from ui.console_dialog import ConsoleDialog


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def test_task_queue_commands_callables_and_empty(qapp):
    # 空队列直接完成
    empty_q = TaskQueue()
    empty_lines = []
    empty_finished = []
    empty_q.output.connect(empty_lines.append)
    empty_q.finished_all.connect(lambda: empty_finished.append(True))
    empty_q.start_queue()
    assert empty_q.completed_successfully is True
    assert empty_q.running is False
    assert empty_finished == []
    assert any("No tasks to execute" in line for line in empty_lines)

    # 混合命令任务 + 可调用任务 + 回调
    q = TaskQueue()
    lines = []
    done = []
    cb_order = []
    q.output.connect(lines.append)
    q.finished_all.connect(lambda: done.append(True))

    q.set_header_info("/tmp/pfx", "/tmp/runner")
    q.add_task(
        [sys.executable, "-c", "print('cmd_ok')"],
        {},
        "Run python command",
        on_finished_callback=lambda: cb_order.append("cmd_cb"),
    )

    def _callable_task(logger):
        logger("callable_line")

    q.add_task(
        _callable_task,
        {},
        "Run callable",
        on_finished_callback=lambda: cb_order.append("callable_cb"),
    )

    q.start_queue()
    assert _wait_until(lambda: done == [True])
    assert q.completed_successfully is True
    assert q.running is False
    assert cb_order == ["cmd_cb", "callable_cb"]
    joined = "\n".join(lines)
    assert "[ENVIRONMENT]\nPrefix: /tmp/pfx\nRunner: /tmp/runner" in joined
    assert "cmd_ok" in joined
    assert "callable_line" in joined


def test_task_queue_abort_on_command_failure_and_callback_error(qapp):
    # 命令非 0 退出应中止剩余任务
    q = TaskQueue()
    failed = []
    ran_second = []
    q.failed.connect(failed.append)
    q.add_task([sys.executable, "-c", "import sys; sys.exit(2)"], {}, "Fail command")
    q.add_task(lambda logger: ran_second.append(True), {}, "Should not run")
    q.start_queue()

    assert _wait_until(lambda: len(failed) == 1)
    assert q.completed_successfully is False
    assert q.running is False
    assert ran_second == []

    # 回调抛异常也中止队列
    q2 = TaskQueue()
    failed2 = []
    ran_next = []
    q2.failed.connect(failed2.append)

    def _bad_cb():
        raise RuntimeError("callback boom")

    q2.add_task(lambda logger: logger("step1"), {}, "Step 1", on_finished_callback=_bad_cb)
    q2.add_task(lambda logger: ran_next.append(True), {}, "Step 2")
    q2.start_queue()

    assert _wait_until(lambda: len(failed2) == 1)
    assert "callback boom" in failed2[0]
    assert q2.completed_successfully is False
    assert ran_next == []


def test_console_dialog_wrapper_preserves_legacy_interface(qapp):
    dlg = ConsoleDialog()
    finished = []
    dlg.finished_all.connect(lambda: finished.append(True))
    dlg.set_header_info("/pfx", "/runner")
    dlg.add_task(lambda logger: logger("wrapped_ok"), {}, "Callable task")
    dlg.start_queue()

    assert _wait_until(lambda: finished == [True])
    assert dlg.completed_successfully is True
    assert dlg.close_btn.isEnabled() is True
    plain = dlg.console.toPlainText()
    assert "[ENVIRONMENT]" in plain
    assert "wrapped_ok" in plain
    dlg.close()
