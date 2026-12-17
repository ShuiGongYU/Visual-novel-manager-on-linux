import logging
from pathlib import Path
from typing import Optional, Sequence

from PySide6.QtCore import QCoreApplication, QObject, QSettings, Qt, Signal, Slot
from PySide6.QtWidgets import QWidget

from core import config
from core.platform_profile import CURRENT_PLATFORM, Feature, PlatformProfile
from ui.theme_manager import ThemeManager
from viewmodels.navigation import PageSpec

logger = logging.getLogger(__name__)


class LegacyBridge(QObject):
    """按页面 ID 打开并复用尚未迁移的旧 QtWidgets 窗口，并提供过渡期对话框入口。"""

    legacyGamesChanged = Signal()

    def __init__(
        self,
        specs: Optional[Sequence[PageSpec]] = None,
        settings_file: Optional[Path | str] = None,
        platform: PlatformProfile = CURRENT_PLATFORM,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._specs: dict[str, PageSpec] = {}
        if specs is not None:
            self.set_specs(specs)
        self._settings_file = settings_file
        self._platform = platform
        self._windows: dict[str, QWidget] = {}
        self._theme_manager: Optional[ThemeManager] = None
        self._theme_initialized = False

    def set_specs(self, specs: Sequence[PageSpec]) -> None:
        self._specs = {spec.page_id: spec for spec in specs}

    @property
    def windows(self) -> dict[str, QWidget]:
        return self._windows

    @property
    def theme_manager(self) -> ThemeManager:
        if self._theme_manager is None:
            path = str(self._settings_file if self._settings_file is not None else config.UI_SETTINGS)
            qsettings = QSettings(path, QSettings.Format.IniFormat)
            self._theme_manager = ThemeManager(qsettings)
        return self._theme_manager

    def _ensure_theme(self) -> None:
        tm = self.theme_manager
        if not self._theme_initialized:
            tm.update_theme()
            self._theme_initialized = True

    @Slot(str)
    def open(self, page_id: str) -> Optional[QWidget]:
        existing = self._windows.get(page_id)
        if existing is not None:
            existing.showNormal()
            existing.raise_()
            existing.activateWindow()
            return existing

        spec = self._specs.get(page_id)
        if spec is None or spec.legacy_factory is None:
            logger.warning("未找到旧页面工厂: %r", page_id)
            return None

        self._ensure_theme()
        widget = spec.legacy_factory()
        if widget is None:
            logger.warning("旧页面工厂返回空对象: %r", page_id)
            return None

        widget.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        widget.setWindowTitle(QCoreApplication.translate("Navigation", spec.title))
        widget.resize(1000, 700)

        windows = self._windows
        windows[page_id] = widget
        # 通过字典引用移除，避免销毁回调阶段访问已失效的桥接器包装对象
        widget.destroyed.connect(lambda _obj=None, pid=page_id, wmap=windows: wmap.pop(pid, None))

        widget.show()
        if hasattr(widget, "refresh_active_tab"):
            widget.refresh_active_tab()
        return widget

    @Slot(result=str)
    def open_create_prefix(self) -> str:
        if not self._platform.supports(Feature.PREFIXES):
            return ""
        self._ensure_theme()
        from ui.prefix_tab import PrefixTab

        created = PrefixTab.create_new_prefix_flow(None)
        return str(created or "")

    @Slot()
    def open_savedata_management(self) -> None:
        self._ensure_theme()
        from ui.savedata_management_dialog import SavedataManagementDialog

        dialog = SavedataManagementDialog(None, platform=self._platform)
        dialog.exec()

    @Slot()
    def close_all(self) -> None:
        for widget in list(self._windows.values()):
            widget.close()
