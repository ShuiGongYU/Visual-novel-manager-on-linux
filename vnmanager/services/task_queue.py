import inspect
import logging
import shlex
import threading
from typing import Any, Callable, Optional

from PySide6.QtCore import QCoreApplication, QObject, QProcess, QProcessEnvironment, Signal, Slot

from core.execution_manager import ExecutionManager

logger = logging.getLogger(__name__)


class _SubTaskQueue:
    """延迟任务展开时收集子任务的轻量队列代理。"""

    def __init__(self, parent_queue: "TaskQueue") -> None:
        self._parent = parent_queue
        self._tasks: list[dict[str, Any]] = []

    @property
    def output(self) -> Any:
        return self._parent.output

    def set_header_info(self, prefix_path: Any, runner_path: Any) -> None:
        self._parent.set_header_info(prefix_path, runner_path)

    def add_task(
        self,
        cmd: Any,
        env: dict[str, Any],
        description: str,
        on_finished_callback: Optional[Callable[[], None]] = None,
    ) -> None:
        self._tasks.append(
            {
                "kind": "task",
                "cmd": cmd,
                "env": dict(env or {}),
                "desc": description,
                "callback": on_finished_callback,
            }
        )

    def add_lazy_task(
        self,
        builder: Callable[[Any], None],
        description: str = "",
        on_finished_callback: Optional[Callable[[], None]] = None,
    ) -> None:
        self._tasks.append(
            {
                "kind": "lazy",
                "builder": builder,
                "desc": description,
                "callback": on_finished_callback,
            }
        )


class TaskQueue(QObject):
    """串行执行外部命令与可调用任务的无界面队列服务。"""

    output = Signal(str)
    finished_all = Signal()
    failed = Signal(str)
    cancelled = Signal()
    running_changed = Signal(bool)
    _task_finished = Signal(int, bool, str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._queue: list[dict[str, Any]] = []
        self._current_callback: Optional[Callable[[], None]] = None
        self._completed_successfully = False
        self._running = False
        self._had_error = False
        self._cancelled = False
        self._current_task_id = 0
        self._current_cancel_event: Optional[threading.Event] = None

        self._process = QProcess(self)
        self._process.readyReadStandardOutput.connect(self._handle_stdout)
        self._process.readyReadStandardError.connect(self._handle_stderr)
        self._process.finished.connect(self._on_process_finished)
        self._process.errorOccurred.connect(self._on_process_error)
        self._task_finished.connect(self._on_callable_finished)

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("TaskQueue", text)

    @property
    def completed_successfully(self) -> bool:
        return self._completed_successfully

    @completed_successfully.setter
    def completed_successfully(self, value: bool) -> None:
        self._completed_successfully = bool(value)

    @property
    def running(self) -> bool:
        return self._running

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled

    def _set_running(self, running: bool) -> None:
        val = bool(running)
        if val == self._running:
            return
        self._running = val
        self.running_changed.emit(val)

    def set_header_info(self, prefix_path: Any, runner_path: Any) -> None:
        """发出纯文本环境头信息三行。"""
        self.output.emit("[ENVIRONMENT]")
        self.output.emit(f"Prefix: {prefix_path}")
        self.output.emit(f"Runner: {runner_path}")

    def add_task(
        self,
        cmd: Any,
        env: dict[str, Any],
        description: str,
        on_finished_callback: Optional[Callable[[], None]] = None,
    ) -> None:
        """向队列尾部追加命令列表或可调用任务。"""
        self._queue.append(
            {
                "kind": "task",
                "cmd": cmd,
                "env": dict(env or {}),
                "desc": description,
                "callback": on_finished_callback,
            }
        )

    def insert_front(
        self,
        cmd: Any,
        env: dict[str, Any],
        description: str,
        on_finished_callback: Optional[Callable[[], None]] = None,
    ) -> None:
        """向队列最前端插入命令列表或可调用任务。"""
        self._queue.insert(
            0,
            {
                "kind": "task",
                "cmd": cmd,
                "env": dict(env or {}),
                "desc": description,
                "callback": on_finished_callback,
            },
        )

    def add_lazy_task(
        self,
        builder: Callable[[Any], None],
        description: str = "",
        on_finished_callback: Optional[Callable[[], None]] = None,
    ) -> None:
        """向队列尾部追加延迟展开节点，执行时在主线程动态构建子任务并插至队首。"""
        self._queue.append(
            {
                "kind": "lazy",
                "builder": builder,
                "desc": description,
                "callback": on_finished_callback,
            }
        )

    def start_queue(self) -> None:
        """开始执行队列中的任务。"""
        self._completed_successfully = False
        self._cancelled = False
        self._current_cancel_event = None
        if not self._queue:
            self.output.emit(self._tr("\n[Done] No tasks to execute."))
            self._completed_successfully = True
            self._set_running(False)
            return
        self._set_running(True)
        self._run_next()

    @Slot()
    def cancel(self) -> None:
        """取消当前执行与剩余队列任务。"""
        if self._cancelled:
            return
        if not self._running:
            self._queue.clear()
            return

        self._cancelled = True
        self._current_task_id += 1
        self._queue.clear()
        self._current_callback = None

        if self._current_cancel_event is not None:
            self._current_cancel_event.set()
            self._current_cancel_event = None

        if self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.terminate()
            if not self._process.waitForFinished(300):
                self._process.kill()
                self._process.waitForFinished(200)

        self._completed_successfully = False
        self._set_running(False)
        self.output.emit(self._tr("\n[CANCELLED] Task queue cancelled."))
        self.cancelled.emit()
        self.failed.emit(self._tr("Task queue cancelled."))

    def _invoke_callable(self, cmd: Callable[..., Any], cancel_event: threading.Event) -> Any:
        try:
            sig = inspect.signature(cmd)
        except (TypeError, ValueError):
            return cmd(logger=self.output.emit)

        params = sig.parameters
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        kwargs: dict[str, Any] = {}
        if has_var_kw or "logger" in params:
            kwargs["logger"] = self.output.emit
        if has_var_kw or "cancel_event" in params:
            kwargs["cancel_event"] = cancel_event

        if kwargs:
            # 处理仅剩单个位置参数但未命名为 logger 的罕见签名
            if "logger" not in kwargs and not has_var_kw:
                positional = [
                    p
                    for p in params.values()
                    if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
                    and p.name != "cancel_event"
                ]
                if positional:
                    return cmd(self.output.emit, **kwargs)
            return cmd(**kwargs)

        positional = [
            p
            for p in params.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        if len(positional) >= 2:
            return cmd(self.output.emit, cancel_event)
        if len(positional) == 1:
            return cmd(self.output.emit)
        return cmd()

    def _run_next(self) -> None:
        while True:
            if self._cancelled:
                return
            if not self._queue:
                self.output.emit(self._tr("\n--- All tasks completed successfully ---"))
                self._completed_successfully = True
                self._set_running(False)
                self.finished_all.emit()
                return

            task = self._queue.pop(0)
            if task.get("kind") == "lazy":
                if task["desc"]:
                    self.output.emit(self._tr("\n>>> {}...").format(task["desc"]))
                sub_queue = _SubTaskQueue(self)
                try:
                    task["builder"](sub_queue)
                    if task.get("callback"):
                        task["callback"]()
                except Exception as exc:
                    self._abort_queue(str(exc))
                    return
                if sub_queue._tasks:
                    self._queue = sub_queue._tasks + self._queue
                continue
            break

        self._current_callback = task["callback"]
        self.output.emit(self._tr("\n>>> {}...").format(task["desc"]))
        cmd = task["cmd"]

        try:
            if isinstance(cmd, list):
                if not cmd:
                    raise ValueError("Empty command list")
                self.output.emit(f"$ {shlex.join(str(part) for part in cmd)}")
                qenv = QProcessEnvironment()
                final_env = ExecutionManager._get_verbosity_env(task["env"])
                for k, v in final_env.items():
                    qenv.insert(str(k), str(v))
                self._had_error = False
                self._current_cancel_event = None
                self._process.setProcessEnvironment(qenv)
                self._process.start(str(cmd[0]), [str(part) for part in cmd[1:]])
            elif callable(cmd):
                self._current_task_id += 1
                task_id = self._current_task_id
                cancel_event = threading.Event()
                self._current_cancel_event = cancel_event

                def _worker() -> None:
                    try:
                        self._invoke_callable(cmd, cancel_event)
                    except Exception as exc:
                        if not cancel_event.is_set():
                            self._task_finished.emit(task_id, False, str(exc))
                        return
                    if not cancel_event.is_set():
                        self._task_finished.emit(task_id, True, "")

                threading.Thread(target=_worker, daemon=True).start()
            else:
                raise TypeError(f"Unsupported task command: {type(cmd).__name__}")
        except Exception as exc:
            self._abort_queue(str(exc))

    def _on_process_finished(
        self,
        exit_code: int = 0,
        exit_status: QProcess.ExitStatus = QProcess.ExitStatus.NormalExit,
    ) -> None:
        self._handle_stdout()
        self._handle_stderr()

        if self._cancelled:
            self._had_error = False
            return

        if self._had_error:
            self._had_error = False
            return

        if exit_status != QProcess.ExitStatus.NormalExit or exit_code != 0:
            self._abort_queue(self._tr("Process exited with code {}.").format(exit_code))
            return

        if self._current_callback:
            try:
                self._current_callback()
            except Exception as exc:
                self._abort_queue(str(exc))
                return
        self._run_next()

    @Slot(int, bool, str)
    def _on_callable_finished(self, task_id: int, success: bool, error_message: str) -> None:
        if self._cancelled or task_id != self._current_task_id:
            return
        self._current_cancel_event = None
        if not success:
            self._abort_queue(error_message)
            return
        if self._current_callback:
            try:
                self._current_callback()
            except Exception as exc:
                self._abort_queue(str(exc))
                return
        self._run_next()

    def _abort_queue(self, error_message: str) -> None:
        self._queue.clear()
        self._current_callback = None
        self._current_cancel_event = None
        self._completed_successfully = False
        self._set_running(False)
        self.output.emit(self._tr("\n[ERROR] {}").format(error_message))
        self.output.emit(self._tr("\nTask queue aborted due to error."))
        self.failed.emit(error_message)
        logger.error("Console task queue aborted: %s", error_message)

    def _on_process_error(self, error: QProcess.ProcessError) -> None:
        if self._cancelled:
            return
        self._had_error = True
        error_msg = self._process.errorString()
        exit_code = self._process.exitCode()
        exit_status = self._process.exitStatus()
        self.output.emit(
            self._tr("\n[FATAL ERROR] Could not start process: {}").format(error_msg)
        )
        logger.error(
            "console tasks ERROR: %s | exitCode=%s | exitStatus=%s | errorCode=%s",
            error_msg,
            exit_code,
            exit_status,
            error,
        )
        self._abort_queue(error_msg)

    def _handle_stdout(self) -> None:
        data = self._process.readAllStandardOutput().data().decode(errors="replace").strip()
        if data:
            self.output.emit(data)

    def _handle_stderr(self) -> None:
        data = self._process.readAllStandardError().data().decode(errors="replace").strip()
        if data:
            self.output.emit(data)
