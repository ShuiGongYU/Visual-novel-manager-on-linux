import logging
from pathlib import Path
from typing import Optional, Sequence

from PySide6.QtCore import QCoreApplication, QObject, QSettings, Qt, Signal, Slot
from PySide6.QtWidgets import QDialog, QWidget

from core import config
from core.game_manager import GameManager
from core.platform_profile import CURRENT_PLATFORM, Feature, PlatformProfile
from core.prefix_manager import PrefixManager
from core.settings_manager import SettingsManager
from services.game_process_manager import GameProcessManager
from ui.theme_manager import ThemeManager
from viewmodels.navigation import PageSpec

logger = logging.getLogger(__name__)


class LegacyBridge(QObject):
    """按页面 ID 打开并复用尚未迁移的旧 QtWidgets 窗口，并提供过渡期对话框入口。"""

    legacyGamesChanged = Signal()
    trackingStopped = Signal(str)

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
        self._log_dialogs: dict[str, QWidget] = {}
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

    def _open_legacy_game_tab(self) -> Optional[QWidget]:
        tab = self.open("library")
        if tab is None:
            return None
        if not getattr(tab, "_lvnm_qml_hooked", False):
            setattr(tab, "_lvnm_qml_hooked", True)
            if hasattr(tab, "sidebar") and hasattr(tab.sidebar, "on_saved"):
                orig_saved = tab.sidebar.on_saved

                def _wrapped_saved(*args, **kwargs):
                    orig_saved(*args, **kwargs)
                    self.legacyGamesChanged.emit()

                tab.sidebar.on_saved = _wrapped_saved
            if hasattr(tab, "refresh_list"):
                orig_refresh = tab.refresh_list

                def _wrapped_refresh(*args, **kwargs):
                    orig_refresh(*args, **kwargs)
                    self.legacyGamesChanged.emit()

                tab.refresh_list = _wrapped_refresh
        return tab

    @Slot()
    def open_import_game(self) -> None:
        tab = self._open_legacy_game_tab()
        if tab is not None and hasattr(tab, "on_import_game_clicked"):
            tab.on_import_game_clicked()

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

    def open_env_var_manager(
        self, current_vars: list[dict]
    ) -> Optional[tuple[list[dict], dict]]:
        self._ensure_theme()
        from ui.env_var_manager_dialog import EnvVarManagerDialog

        dialog = EnvVarManagerDialog(current_vars, None)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            return dialog.get_vars(), dialog.get_global_states()
        return None

    @Slot(str)
    def open_manual_tracking(self, name: str) -> None:
        card = GameManager.get_game(name)
        if card is None:
            return
        timetracker_settings = SettingsManager().get(config.USER_CONF_TIMETRACKER, {})
        process_mgr = GameProcessManager.get_instance()
        tracker = process_mgr.get_tracker(name)
        if not tracker or not tracker.tracker:
            logger.warning("No active tracker found for %s. Creating one.", name)
            tracker = process_mgr.start_timetracker(name, card, timetracker_settings)
        if not tracker or not tracker.tracker:
            return

        self._ensure_theme()
        from ui.timetracker_dialog import TimetrackerDialog

        dialog = TimetrackerDialog(tracker.tracker, None, platform=self._platform)
        result = dialog.exec()
        if result == QDialog.DialogCode.Accepted:
            selection = dialog.get_selection()
            if selection:
                title, wid = selection
                process_mgr.start_manual_tracking(name, wid, title)
        elif result == 2:
            process_mgr.stop_tracking(name)
            self.trackingStopped.emit(name)

    @Slot(str)
    def open_image_management(self, name: str) -> None:
        card = GameManager.get_game(name)
        if card is None:
            return
        self._ensure_theme()
        from ui.image_management_dialog import ImageManagementDialog

        dialog = ImageManagementDialog(card, None)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.image_updates:
            GameManager.update_game(name, dialog.image_updates)
            self.legacyGamesChanged.emit()

    @Slot(str)
    def open_advanced_settings(self, name: str) -> None:
        card = GameManager.get_game(name)
        if card is None:
            return
        self._ensure_theme()
        from ui.advanced_settings_dialog import AdvancedSettingsDialog

        prefix_type = PrefixManager.get_all_prefixes().get(card.prefix, {}).get("type", "wine")
        dialog = AdvancedSettingsDialog(prefix_type, card, None, platform=self._platform)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            GameManager.update_game(name, card.to_dict())
            self.legacyGamesChanged.emit()

    @Slot(str)
    def show_logs(self, name: str) -> None:
        existing = self._log_dialogs.get(name)
        if existing is not None:
            existing.showNormal()
            existing.raise_()
            existing.activateWindow()
            return
        self._ensure_theme()
        from ui.game_list_item import LogViewerDialog

        dialog = LogViewerDialog(name)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dialogs = self._log_dialogs
        dialogs[name] = dialog
        dialog.destroyed.connect(lambda _obj=None, gname=name, dmap=dialogs: dmap.pop(gname, None))
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    @Slot()
    def close_all(self) -> None:
        for widget in list(self._windows.values()):
            widget.close()
        for dialog in list(self._log_dialogs.values()):
            dialog.close()
