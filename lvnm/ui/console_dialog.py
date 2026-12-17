import logging
from typing import Any, Callable, Optional

from PySide6.QtCore import Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QDialog, QPushButton, QTextEdit, QVBoxLayout

from services.task_queue import TaskQueue

logger = logging.getLogger(__name__)


class ConsoleDialog(QDialog):
    """基于 TaskQueue 的旧 QtWidgets 控制台对话框，供未迁移页面复用。"""

    finished_all = Signal()
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(self.tr("Console Output"))
        self.resize(700, 450)

        layout = QVBoxLayout(self)
        self.console = QTextEdit()
        self.console.setReadOnly(True)
        self.console.setStyleSheet("background-color: #1e1e1e; color: #dcdcdc; font-family: monospace;")
        layout.addWidget(self.console)

        self.close_btn = QPushButton(self.tr("Close"))
        self.close_btn.setEnabled(False)
        self.close_btn.clicked.connect(self.accept)
        layout.addWidget(self.close_btn)

        self.queue = TaskQueue(self)
        self.queue.output.connect(self._append_line)
        self.queue.finished_all.connect(self._on_finished_all)
        self.queue.failed.connect(self._on_failed)
        self.queue.running_changed.connect(self._on_running_changed)

    @property
    def completed_successfully(self) -> bool:
        return self.queue.completed_successfully

    @completed_successfully.setter
    def completed_successfully(self, value: bool) -> None:
        self.queue.completed_successfully = value

    def _append_line(self, text: str) -> None:
        self.console.append(text)
        sb = self.console.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _on_running_changed(self, running: bool) -> None:
        if not running:
            self.close_btn.setEnabled(True)

    def _on_finished_all(self) -> None:
        self.close_btn.setEnabled(True)
        self.finished_all.emit()

    def _on_failed(self, error_message: str) -> None:
        self.close_btn.setEnabled(True)
        self.failed.emit(error_message)

    def add_task(
        self,
        cmd: Any,
        env: dict[str, Any],
        description: str,
        on_finished_callback: Optional[Callable[[], None]] = None,
    ) -> None:
        """向内置任务队列添加一项任务。"""
        self.queue.add_task(cmd, env, description, on_finished_callback=on_finished_callback)

    def start_queue(self) -> None:
        """启动队列并在空队列时立即允许关闭。"""
        self.queue.start_queue()
        if not self.queue.running:
            self.close_btn.setEnabled(True)

    def set_header_info(self, prefix_path: Any, runner_path: Any) -> None:
        """在控制台头部输出环境摘要。"""
        self.queue.set_header_info(prefix_path, runner_path)
        self.console.moveCursor(QTextCursor.End)
