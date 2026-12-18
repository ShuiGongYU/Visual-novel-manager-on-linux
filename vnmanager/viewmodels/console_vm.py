from typing import Optional

from PySide6.QtCore import Property, QObject, Signal, Slot

from services.task_queue import TaskQueue


class ConsoleSession(QObject):
    """全局控制台会话视图模型，同一时间仅承载一个 TaskQueue 并供 ConsoleSheet 展示。"""

    titleChanged = Signal()
    textChanged = Signal()
    runningChanged = Signal()
    succeededChanged = Signal()
    visibleChanged = Signal()
    finished = Signal(bool)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._title = ""
        self._lines: list[str] = []
        self._text = ""
        self._running = False
        self._succeeded = False
        self._visible = False
        self._finished_emitted = False
        self._queue: Optional[TaskQueue] = None

    def get_title(self) -> str:
        return self._title

    title = Property(str, get_title, notify=titleChanged)

    def get_text(self) -> str:
        return self._text

    text = Property(str, get_text, notify=textChanged)

    def get_running(self) -> bool:
        return self._running

    running = Property(bool, get_running, notify=runningChanged)

    def get_succeeded(self) -> bool:
        return self._succeeded

    succeeded = Property(bool, get_succeeded, notify=succeededChanged)

    def get_visible(self) -> bool:
        return self._visible

    visible = Property(bool, get_visible, notify=visibleChanged)

    def _set_running(self, value: bool) -> None:
        val = bool(value)
        if val == self._running:
            return
        self._running = val
        self.runningChanged.emit()

    def _set_succeeded(self, value: bool) -> None:
        val = bool(value)
        if val == self._succeeded:
            return
        self._succeeded = val
        self.succeededChanged.emit()

    def _set_visible(self, value: bool) -> None:
        val = bool(value)
        if val == self._visible:
            return
        self._visible = val
        self.visibleChanged.emit()

    def begin(self, title: str, *, show: bool = True) -> TaskQueue:
        """重置会话状态、按需打开控制台并返回可填入任务的 TaskQueue。"""
        if self._queue is not None:
            self._queue.deleteLater()
            self._queue = None

        self._title = title or ""
        self.titleChanged.emit()
        self._lines = []
        if self._text != "":
            self._text = ""
            self.textChanged.emit()
        self._set_running(False)
        self._set_succeeded(False)
        self._finished_emitted = False

        queue = TaskQueue(self)
        queue.output.connect(self._on_output)
        queue.running_changed.connect(self._set_running)
        queue.finished_all.connect(self._on_finished_all)
        queue.failed.connect(self._on_failed)
        queue.cancelled.connect(self._on_cancelled)
        self._queue = queue

        if show:
            self._set_visible(True)
        return queue

    @Slot()
    def start(self) -> None:
        """启动当前会话的任务队列。"""
        if self._queue is None:
            return
        self._finished_emitted = False
        self._set_visible(True)
        self._queue.start_queue()
        if not self._queue.running and self._queue.completed_successfully and not self._finished_emitted:
            # 空队列不会触发 finished_all，需同步补全会话结束状态
            self._finished_emitted = True
            self._set_succeeded(True)
            self.finished.emit(True)

    @Slot()
    def cancel(self) -> None:
        """取消当前运行中的任务队列。"""
        if self._running and self._queue is not None:
            self._queue.cancel()

    @Slot()
    def cancelAndHide(self) -> None:
        """在未启动队列前由调用方取消并关闭。"""
        if self._running:
            return
        self._set_visible(False)

    @Slot()
    def close(self) -> None:
        """关闭控制台面板；任务执行期间禁止关闭。"""
        if self._running:
            return
        self._set_visible(False)

    def _on_output(self, line: str) -> None:
        self._lines.append(line)
        self._text = "\n".join(self._lines)
        self.textChanged.emit()

    def _on_finished_all(self) -> None:
        self._set_running(False)
        self._set_succeeded(True)
        if not self._finished_emitted:
            self._finished_emitted = True
            self.finished.emit(True)

    def _on_failed(self, _error: str) -> None:
        self._set_running(False)
        self._set_succeeded(False)
        if not self._finished_emitted:
            self._finished_emitted = True
            self.finished.emit(False)

    def _on_cancelled(self) -> None:
        self._set_running(False)
        self._set_succeeded(False)
        if not self._finished_emitted:
            self._finished_emitted = True
            self.finished.emit(False)
