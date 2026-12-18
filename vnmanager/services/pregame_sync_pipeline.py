import logging
from typing import Callable, List, Optional, Protocol
from PySide6.QtCore import QObject, Signal
from services.savedata_sync_service import SavedataSyncService
from services.tracking_sync_service import TrackingSyncService

logger = logging.getLogger(__name__)


class SyncStep(Protocol):
    """
    A single pre-launch sync step.

    Implementations own all manager-specific wiring (which signals to listen
    to, how to tell "this" sync apart from an unrelated one). `start()` must
    call exactly one of on_success/on_failure, exactly once.
    """
    label: str

    def start(self, on_success: Callable[[], None], on_failure: Callable[[str], None], on_cancelled: Callable[[str], None]) -> None:
        ...


class SavedataSyncStep:
    """Syncs a game's configured savedata sources with Google Drive before launch."""

    def __init__(self, name: str, game_data: dict, label: str, conflict_prompt=None):
        self.name = name
        self.game_data = game_data
        self.label = label
        self.conflict_prompt = conflict_prompt
        self._on_success = None
        self._on_failure = None
        self._on_cancelled = None

    def start(self, on_success, on_failure, on_cancelled=None):
        self._on_success = on_success
        self._on_failure = on_failure
        self._on_cancelled = on_cancelled
        self._run_sync(conflict_resolution="defer")

    def _run_sync(self, conflict_resolution):
        service = SavedataSyncService.get_instance()
        service.gdrive_sync_succeeded.connect(self._handle_succeeded)
        service.gdrive_sync_failed.connect(self._handle_failed)
        service.start_gdrive_sync(self.name, self.game_data, conflict_resolution=conflict_resolution)

    def _handle_succeeded(self, name, result):
        if name != self.name:
            return  # Some other game's background sync finishing
        self._disconnect()

        deferred = result.get("deferred_conflicts") or []
        if deferred and self.conflict_prompt is not None:
            answered = False

            def respond(resolution: str) -> None:
                nonlocal answered
                if answered:
                    return
                answered = True
                if resolution == "cancel":
                    if self._on_cancelled is not None:
                        self._on_cancelled()
                    return
                if resolution in ("prefer_local", "prefer_remote"):
                    self._run_sync(conflict_resolution=resolution)
                    return
                # resolution == "defer": Launch without syncing these
                self._on_success()

            self.conflict_prompt(deferred, respond)
            return

        self._on_success()

    def _handle_failed(self, name, error_message):
        if name != self.name:
            return
        self._disconnect()
        self._on_failure(error_message)

    def _disconnect(self):
        service = SavedataSyncService.get_instance()
        service.gdrive_sync_succeeded.disconnect(self._handle_succeeded)
        service.gdrive_sync_failed.disconnect(self._handle_failed)


class TrackingSyncStep:
    """Syncs a game's time-tracking log with Google Drive before launch."""

    def __init__(self, game, label: str):
        self.game = game
        self.label = label
        self._on_success = None
        self._on_failure = None

    def start(self, on_success, on_failure, on_cancelled=None):
        self._on_success = on_success
        self._on_failure = on_failure
        service = TrackingSyncService.get_instance()
        service.gdrive_sync_succeeded.connect(self._handle_succeeded)
        service.gdrive_sync_failed.connect(self._handle_failed)
        service.start_gdrive_sync(self.game)

    def _handle_succeeded(self, game, result):
        if game != self.game:
            return
        self._disconnect()
        self._on_success()

    def _handle_failed(self, game, error_message):
        if game != self.game:
            return
        self._disconnect()
        self._on_failure(error_message)

    def _disconnect(self):
        service = TrackingSyncService.get_instance()
        service.gdrive_sync_succeeded.disconnect(self._handle_succeeded)
        service.gdrive_sync_failed.disconnect(self._handle_failed)


class PreLaunchSyncPipeline(QObject):
    """按顺序执行启动前同步步骤，通过信号通知 UI 进度，不再直接弹窗。"""

    started = Signal()
    step_changed = Signal(str)
    progress_closed = Signal()
    # True -> 继续启动游戏；False -> 取消
    finished = Signal(bool)

    def __init__(self, steps: List[SyncStep], parent=None):
        super().__init__(parent)
        self._steps = steps
        self._failure_handler: Optional[Callable[[str, Callable[[bool], None]], None]] = None
        self._index = 0

    def set_failure_handler(self, handler: Callable[[str, Callable[[bool], None]], None]):
        self._failure_handler = handler

    def start(self):
        if not self._steps:
            self.finished.emit(True)
            return
        self.started.emit()
        self._run_next()

    def _run_next(self):
        if self._index >= len(self._steps):
            self.progress_closed.emit()
            self.finished.emit(True)
            return

        step = self._steps[self._index]
        logger.debug(f"Pre-launch sync step {self._index + 1}/{len(self._steps)}: {step.label}")
        self.step_changed.emit(step.label)
        step.start(on_success=self._on_step_succeeded, on_failure=self._on_step_failed, on_cancelled=self._on_step_cancelled)

    def _on_step_succeeded(self):
        self._index += 1
        self._run_next()

    def _on_step_failed(self, error_message: str):
        self.progress_closed.emit()
        if self._failure_handler is None:
            self.finished.emit(False)
            return

        responded = False

        def respond(proceed: bool) -> None:
            nonlocal responded
            if responded:
                return
            responded = True
            self.finished.emit(bool(proceed))

        self._failure_handler(error_message, respond)

    def _on_step_cancelled(self):
        self.progress_closed.emit()
        self.finished.emit(False)