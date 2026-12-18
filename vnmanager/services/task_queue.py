import logging
import shlex
import threading
from typing import Any, Callable, Optional

from PySide6.QtCore import QCoreApplication, QObject, QProcess, QProcessEnvironment, Signal, Slot

from core.execution_manager import ExecutionManager

logger = logging.getLogger(__name__)


class TaskQueue(QObject):
    """串行执行外部命令与可调用任务的无界面队列服务。"""

    output = Signal(str)
    finished_all = Signal()
    failed = Signal(str)
    running_changed = Signal(bool)
    _task_finished = Signal(bool, str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._queue: list[dict[str, Any]] = []
        self._current_callback: Optional[Callable[[], None]] = None
        self._completed_successfully = False
        self._running = False
        self._had_error = False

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
                "cmd": cmd,
                "env": dict(env or {}),
                "desc": description,
                "callback": on_finished_callback,
            }
        )

    def start_queue(self) -> None:
        """开始执行队列中的任务。"""
        self._completed_successfully = False
        if not self._queue:
            self.output.emit(self._tr("\n[Done] No tasks to execute."))
            self._completed_successfully = True
            self._set_running(False)
            return
        self._set_running(True)
        self._run_next()

    def _run_next(self) -> None:
        if not self._queue:
            self.output.emit(self._tr("\n--- All tasks completed successfully ---"))
            self._completed_successfully = True
            self._set_running(False)
            self.finished_all.emit()
            return

        task = self._queue.pop(0)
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
                self._process.setProcessEnvironment(qenv)
                self._process.start(str(cmd[0]), [str(part) for part in cmd[1:]])
            elif callable(cmd):
                def _worker() -> None:
                    try:
                        cmd(logger=self.output.emit)
                    except Exception as exc:
                        self._task_finished.emit(False, str(exc))
                        return
                    self._task_finished.emit(True, "")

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

    @Slot(bool, str)
    def _on_callable_finished(self, success: bool, error_message: str) -> None:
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
        self._completed_successfully = False
        self._set_running(False)
        self.output.emit(self._tr("\n[ERROR] {}").format(error_message))
        self.output.emit(self._tr("\nTask queue aborted due to error."))
        self.failed.emit(error_message)
        logger.error("Console task queue aborted: %s", error_message)

    def _on_process_error(self, error: QProcess.ProcessError) -> None:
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
