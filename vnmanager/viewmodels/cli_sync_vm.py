import uuid
from typing import Any, Callable, Optional, Sequence

from PySide6.QtCore import QEventLoop, QObject, Property, Signal, Slot

from services.pregame_sync_pipeline import PreLaunchSyncPipeline


class CliSyncModel(QObject):
    """CLI 启动前同步状态与弹窗桥接模型，通过嵌套事件循环阻塞到同步结束。"""

    statusTextChanged = Signal()
    activeChanged = Signal()
    failurePrompt = Signal(str, str)
    conflictPrompt = Signal(str, str, list)
    finished = Signal()

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._status_text = ""
        self._active = False
        self._failure_requests: dict[str, Callable[[bool], None]] = {}
        self._conflict_requests: dict[str, Callable[[str], None]] = {}

    def get_status_text(self) -> str:
        return self._status_text

    def _set_status_text(self, value: str) -> None:
        text = str(value)
        if text == self._status_text:
            return
        self._status_text = text
        self.statusTextChanged.emit()

    statusText = Property(str, get_status_text, notify=statusTextChanged)

    def get_active(self) -> bool:
        return self._active

    def _set_active(self, value: bool) -> None:
        flag = bool(value)
        if flag == self._active:
            return
        self._active = flag
        self.activeChanged.emit()

    active = Property(bool, get_active, notify=activeChanged)

    def request_conflict(
        self,
        game_name: str,
        conflicts: list,
        respond: Callable[[str], None],
    ) -> None:
        request_id = uuid.uuid4().hex
        self._conflict_requests[request_id] = respond
        self.conflictPrompt.emit(request_id, str(game_name), list(conflicts))

    def _request_failure(
        self,
        error_message: str,
        respond: Callable[[bool], None],
    ) -> None:
        request_id = uuid.uuid4().hex
        self._failure_requests[request_id] = respond
        self.failurePrompt.emit(request_id, str(error_message))

    @Slot(str, bool)
    def answerFailure(self, request_id: str, proceed: bool) -> None:
        respond = self._failure_requests.pop(request_id, None)
        if respond is None:
            return
        respond(bool(proceed))

    @Slot(str, str)
    def answerConflict(self, request_id: str, resolution: str) -> None:
        respond = self._conflict_requests.pop(request_id, None)
        if respond is None:
            return
        respond(str(resolution))

    def run(self, steps: Sequence[Any], game_name: str = "") -> bool:
        step_list = list(steps)
        if not step_list:
            return True

        for step in step_list:
            if hasattr(step, "conflict_prompt") and getattr(step, "conflict_prompt") is None:
                setattr(
                    step,
                    "conflict_prompt",
                    lambda conflicts, respond, gname=game_name: self.request_conflict(
                        gname, conflicts, respond
                    ),
                )

        self._failure_requests.clear()
        self._conflict_requests.clear()
        self._set_status_text("")

        pipeline = PreLaunchSyncPipeline(step_list)
        loop = QEventLoop()
        outcome = {"proceed": True, "done": False}

        def on_started() -> None:
            self._set_active(True)

        def on_finished(proceed: bool) -> None:
            if outcome["done"]:
                return
            outcome["done"] = True
            outcome["proceed"] = bool(proceed)
            self._failure_requests.clear()
            self._conflict_requests.clear()
            self._set_status_text("")
            self._set_active(False)
            self.finished.emit()
            if loop.isRunning():
                loop.quit()

        pipeline.started.connect(on_started)
        pipeline.step_changed.connect(self._set_status_text)
        pipeline.set_failure_handler(self._request_failure)
        pipeline.finished.connect(on_finished)

        try:
            pipeline.start()
            if not outcome["done"]:
                loop.exec()
        finally:
            try:
                pipeline.started.disconnect(on_started)
            except (TypeError, RuntimeError):
                pass
            try:
                pipeline.step_changed.disconnect(self._set_status_text)
            except (TypeError, RuntimeError):
                pass
            try:
                pipeline.finished.disconnect(on_finished)
            except (TypeError, RuntimeError):
                pass

        return outcome["proceed"]
