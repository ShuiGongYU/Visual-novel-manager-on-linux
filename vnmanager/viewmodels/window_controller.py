import logging
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Property, QObject, QSettings, QTimer, Signal, Slot

from core import config
from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)


class WindowController(QObject):
    """负责主窗口尺寸记忆与退出阶段关键后台线程等待协调。"""

    DEFAULT_WIDTH = 1200
    DEFAULT_HEIGHT = 800

    forceCloseChanged = Signal()
    criticalThreadsFinished = Signal()
    environmentTabChanged = Signal()

    def __init__(
        self,
        settings_file: Optional[Path | str] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        path = Path(settings_file) if settings_file is not None else config.UI_SETTINGS
        self._settings = QSettings(str(path), QSettings.Format.IniFormat)
        self._force_close = False
        self._waiting_critical = False
        self._wait_timer: Optional[QTimer] = None

    @staticmethod
    def _parse_positive_int(raw: Any, default: int) -> int:
        if isinstance(raw, bool):
            return default
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return default
        return value if value > 0 else default

    @staticmethod
    def _parse_bool(raw: Any, default: bool = False) -> bool:
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, str):
            lowered = raw.strip().lower()
            if lowered in ("true", "1", "yes"):
                return True
            if lowered in ("false", "0", "no", ""):
                return False
            return default
        if isinstance(raw, (int, float)):
            return bool(raw)
        return default

    def get_force_close(self) -> bool:
        return self._force_close

    def set_force_close(self, value: bool) -> None:
        next_val = bool(value)
        if next_val == self._force_close:
            return
        self._force_close = next_val
        if self._force_close:
            self.cancelWait()
        self.forceCloseChanged.emit()

    forceClose = Property(bool, get_force_close, set_force_close, notify=forceCloseChanged)

    def get_environment_tab(self) -> str:
        raw = str(self._settings.value("qml/environmentTab", "prefixes") or "").strip()
        return raw if raw in ("prefixes", "runners") else "prefixes"

    def set_environment_tab(self, tab: str) -> None:
        clean = (tab or "").strip()
        if clean not in ("prefixes", "runners"):
            return
        if clean == self.get_environment_tab():
            return
        self._settings.setValue("qml/environmentTab", clean)
        self._settings.sync()
        self.environmentTabChanged.emit()

    environmentTab = Property(
        str,
        get_environment_tab,
        set_environment_tab,
        notify=environmentTabChanged,
    )

    @Slot(result="QVariantMap")
    def restoreGeometry(self) -> dict[str, Any]:
        width = self._parse_positive_int(
            self._settings.value("qml/width", self.DEFAULT_WIDTH),
            self.DEFAULT_WIDTH,
        )
        height = self._parse_positive_int(
            self._settings.value("qml/height", self.DEFAULT_HEIGHT),
            self.DEFAULT_HEIGHT,
        )
        maximized = self._parse_bool(self._settings.value("qml/maximized", False), False)
        return {
            "width": width,
            "height": height,
            "maximized": maximized,
        }

    @Slot(int, int, bool)
    def saveGeometry(self, width: int, height: int, maximized: bool) -> None:
        if width > 0:
            self._settings.setValue("qml/width", int(width))
        if height > 0:
            self._settings.setValue("qml/height", int(height))
        self._settings.setValue("qml/maximized", bool(maximized))
        # 退出兜底可能走 os._exit，需要立刻同步到磁盘
        self._settings.sync()

    @Slot(result=bool)
    def hasRunningCritical(self) -> bool:
        return ManagedThread.has_running_critical()

    @Slot()
    def cancelWait(self) -> None:
        self._waiting_critical = False
        if self._wait_timer is not None:
            self._wait_timer.stop()
            self._wait_timer.deleteLater()
            self._wait_timer = None

    def _check_critical_finished(self) -> None:
        if not self._waiting_critical:
            return
        if self._force_close:
            self.cancelWait()
            return
        if ManagedThread.has_running_critical():
            return
        self.cancelWait()
        self.criticalThreadsFinished.emit()

    @Slot()
    def waitForCritical(self) -> None:
        if not ManagedThread.has_running_critical():
            self.cancelWait()
            self.criticalThreadsFinished.emit()
            return

        self.cancelWait()
        self._waiting_critical = True

        timer = QTimer(self)
        timer.setInterval(100)
        timer.timeout.connect(self._check_critical_finished)
        self._wait_timer = timer

        for thread in ManagedThread.running_critical():
            try:
                thread.finished.connect(self._check_critical_finished)
            except (TypeError, RuntimeError):
                logger.debug("连接关键线程 finished 信号失败: %r", thread)

        timer.start()
