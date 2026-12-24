"""详情页游戏截图视图模型（注册为 QML 单例 GameScreenshots）。"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, QUrl, Signal, Slot

from core import config
from core.game_manager import GameManager
from core.screenshot_storage import list_screenshots, resolve_save_dir
from core.settings_manager import SettingsManager
from services.desktop_service import DesktopService
from services.game_process_manager import GameProcessManager
from services.managed_thread import ManagedThread
from services.screenshot_service import CaptureResult, ScreenshotService
from services.settings_service import SettingsService

logger = logging.getLogger(__name__)


class _CaptureWorker(ManagedThread):
    completed = Signal(int, object)

    def __init__(
        self,
        service: ScreenshotService,
        generation: int,
        game_name: str,
        preferred_location: str,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._generation = generation
        self._game_name = game_name
        self._preferred_location = preferred_location

    def run(self) -> None:
        try:
            result = self._service.capture(self._game_name, self._preferred_location)
        except Exception as exc:
            logger.exception("后台截图异常")
            result = CaptureResult(ok=False, error=str(exc))
        self.completed.emit(self._generation, result)


class GameScreenshots(QObject):
    """管理当前详情页游戏的截图列表、后台截图、回收站删除与目录打开。"""

    itemsChanged = Signal()
    canCaptureChanged = Signal()
    capturingChanged = Signal()
    captured = Signal(str)
    captureFailed = Signal(str)
    notice = Signal(str)

    def __init__(
        self,
        *,
        settings: Optional[SettingsManager] = None,
        service: Optional[ScreenshotService] = None,
        process_manager: Optional[GameProcessManager] = None,
        folder_opener: Callable[[str], Any] = DesktopService.browse_files,
        base_dir: Optional[Path] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._settings_override = settings
        self._process_mgr = process_manager or GameProcessManager.get_instance()
        self._service = service or ScreenshotService(process_manager=self._process_mgr, base_dir=base_dir)
        self._folder_opener = folder_opener
        self._base_dir = base_dir

        self._game_name = ""
        self._game_path = ""
        self._items: list[dict[str, str]] = []
        self._can_capture = False
        self._capturing = False
        self._generation = 0
        self._workers: set[_CaptureWorker] = set()

        self._process_mgr.game_started.connect(self._on_process_state_changed)
        self._process_mgr.game_stopped.connect(self._on_process_state_changed)
        GameManager.game_renamed.subscribe(self._on_game_renamed)

    @property
    def _settings(self) -> SettingsManager:
        return self._settings_override if self._settings_override is not None else SettingsManager()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("GameScreenshots", text)

    def get_items(self) -> list[dict[str, str]]:
        return list(self._items)

    items = Property("QVariantList", get_items, notify=itemsChanged)

    def get_can_capture(self) -> bool:
        return self._can_capture

    canCapture = Property(bool, get_can_capture, notify=canCaptureChanged)

    def get_capturing(self) -> bool:
        return self._capturing

    capturing = Property(bool, get_capturing, notify=capturingChanged)

    def _set_capturing(self, value: bool) -> None:
        next_val = bool(value)
        if next_val != self._capturing:
            self._capturing = next_val
            self.capturingChanged.emit()

    def _refresh_can_capture(self) -> None:
        next_val = bool(self._game_name and self._process_mgr.is_game_running(self._game_name))
        if next_val != self._can_capture:
            self._can_capture = next_val
            self.canCaptureChanged.emit()

    def _reload_items(self) -> None:
        if not self._game_name:
            next_items: list[dict[str, str]] = []
        else:
            raw_items = list_screenshots(self._game_name, self._game_path, base_dir=self._base_dir)
            next_items = [
                {
                    "path": item["path"],
                    "url": QUrl.fromLocalFile(item["path"]).toString(),
                    "name": item["name"],
                    "takenAt": item["taken_at"],
                    "location": item["location"],
                }
                for item in raw_items
            ]
        self._items = next_items
        self.itemsChanged.emit()

    def _preferred_location(self) -> str:
        try:
            return str(SettingsService.read(self._settings, config.USER_CONF_SCREENSHOT_LOCATION))
        except ValueError:
            return "app"

    @Slot(str)
    def open(self, gameName: str) -> None:
        name = str(gameName or "")
        self._generation += 1
        self._set_capturing(False)
        self._game_name = name
        card = GameManager.get_game(name) if name else None
        self._game_path = str(card.path or "") if card is not None else ""
        self._refresh_can_capture()
        self._reload_items()

    @Slot()
    def close(self) -> None:
        self._generation += 1
        self._game_name = ""
        self._game_path = ""
        self._set_capturing(False)
        self._refresh_can_capture()
        self._reload_items()

    @Slot()
    def capture(self) -> None:
        if not self._game_name:
            self.captureFailed.emit(self._tr("No game is selected."))
            return
        if not self._process_mgr.is_game_running(self._game_name):
            self.captureFailed.emit(self._tr("Start the game before taking a screenshot."))
            self._refresh_can_capture()
            return
        if self._capturing:
            return

        self._set_capturing(True)
        generation = self._generation
        preferred = self._preferred_location()

        worker = _CaptureWorker(self._service, generation, self._game_name, preferred, self)
        self._workers.add(worker)
        worker.completed.connect(self._on_capture_completed)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        worker.start()

    def _cleanup_worker(self, worker: _CaptureWorker) -> None:
        self._workers.discard(worker)
        worker.deleteLater()

    def _on_capture_completed(self, generation: int, result: CaptureResult) -> None:
        # 切换游戏或关闭页面后丢弃迟到的截图结果
        if generation != self._generation:
            return
        self._set_capturing(False)
        if result.notice:
            self.notice.emit(result.notice)
        if result.ok:
            self._reload_items()
            self.captured.emit(result.path)
        else:
            self.captureFailed.emit(result.error or self._tr("Failed to capture screenshot."))

    @Slot(str, result=bool)
    def remove(self, path: str) -> bool:
        if not self._game_name:
            return False
        removed = self._service.move_to_trash(
            str(path or ""),
            self._game_name,
            self._game_path,
            base_dir=self._base_dir,
        )
        if removed:
            self._reload_items()
        return removed

    @Slot()
    def openFolder(self) -> None:
        if not self._game_name:
            return
        target_dir, _location, used_fallback = resolve_save_dir(
            self._game_name,
            self._game_path,
            self._preferred_location(),
            base_dir=self._base_dir,
        )
        if used_fallback:
            self.notice.emit(
                self._tr("The game folder is not writable; opened the app data folder instead.")
            )
        try:
            self._folder_opener(str(target_dir))
        except Exception as exc:
            self.captureFailed.emit(
                self._tr("Could not open screenshots folder: %1").replace("%1", str(exc))
            )

    def _on_process_state_changed(self, game_name: str) -> None:
        if game_name == self._game_name:
            self._refresh_can_capture()

    def _on_game_renamed(self, old_name: str, new_name: str) -> None:
        if self._game_name == old_name:
            self._game_name = new_name
            card = GameManager.get_game(new_name)
            self._game_path = str(card.path or "") if card is not None else self._game_path
            self._refresh_can_capture()
            self._reload_items()
