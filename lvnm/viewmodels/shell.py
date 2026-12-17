from typing import Optional

from PySide6.QtCore import QCoreApplication, QSettings, QUrl
from PySide6.QtQuick import QQuickWindow
from PySide6.QtWidgets import QWidget

from app import QML_DIR, create_qml_engine
from core import config
from core.platform_profile import CURRENT_PLATFORM, Feature, PlatformProfile
from core.settings_manager import SettingsManager
from core.timetracker.log_manager import LogManager
from viewmodels.console_vm import ConsoleSession
from viewmodels.env_var_manager_vm import EnvVarManagerModel
from viewmodels.game_editor_vm import GameEditorViewModel
from viewmodels.game_logs_vm import GameLogs
from viewmodels.import_vm import ImportViewModel
from viewmodels.legacy_bridge import LegacyBridge
from viewmodels.library_vm import LibraryViewModel
from viewmodels.navigation import NavigationModel, PageSpec
from viewmodels.prefix_editor_vm import PrefixEditorModel
from viewmodels.prefixes_vm import PrefixesViewModel
from viewmodels.runners_vm import RunnersViewModel
from viewmodels.stats_vm import StatsViewModel
from viewmodels.tracking_entries_vm import TrackingEntriesViewModel
from viewmodels.window_controller import WindowController


def build_page_specs(
    platform: PlatformProfile = CURRENT_PLATFORM,
    bridge: Optional[LegacyBridge] = None,
) -> list[PageSpec]:
    """构建主侧栏与设置窗口的页面注册表。"""

    def _get_theme_manager():
        if bridge is not None:
            return bridge.theme_manager
        from ui.theme_manager import ThemeManager

        return ThemeManager(QSettings(str(config.UI_SETTINGS), QSettings.Format.IniFormat))

    def _create_game_tab() -> QWidget:
        from ui.game_tab import GameTab

        return GameTab(platform=platform)

    def _create_settings_tab() -> QWidget:
        from ui.settings_tab import SettingsTab

        return SettingsTab(_get_theme_manager(), platform=platform)

    def _create_timetracker_tab() -> QWidget:
        from ui.timetracker_tab import TimetrackerTab

        return TimetrackerTab(platform=platform)

    def _create_savedata_tab() -> QWidget:
        from ui.savedata_tab import SavedataTab

        return SavedataTab(platform=platform)

    def _create_emulation_tab() -> QWidget:
        from ui.emulation_tab import EmulationTab

        return EmulationTab()

    def _create_system_info_tab() -> QWidget:
        from ui.system_info_tab import SystemInfoTab

        return SystemInfoTab(platform=platform)

    def _create_about_tab() -> QWidget:
        from ui.about_tab import AboutTab

        return AboutTab(platform=platform)

    return [
        PageSpec(
            page_id="library",
            title="All Games",
            icon="gamepad-2",
            section="library",
            qml="pages/LibraryPage.qml",
            legacy_factory=_create_game_tab,
        ),
        PageSpec(
            page_id="prefixes",
            title="Prefixes",
            icon="layers",
            section="manage",
            qml="pages/PrefixesPage.qml",
            feature=Feature.PREFIXES,
        ),
        PageSpec(
            page_id="runners",
            title="Runners",
            icon="cpu",
            section="manage",
            qml="pages/RunnersPage.qml",
            feature=Feature.RUNNERS,
        ),
        PageSpec(
            page_id="statistics",
            title="Statistics",
            icon="chart-column",
            section="manage",
            qml="pages/StatisticsPage.qml",
        ),
        PageSpec(
            page_id="settings.general",
            title="General",
            icon="settings",
            section="settings",
            legacy_factory=_create_settings_tab,
        ),
        PageSpec(
            page_id="settings.timetracker",
            title="Timetracker",
            icon="clock",
            section="settings",
            legacy_factory=_create_timetracker_tab,
        ),
        PageSpec(
            page_id="settings.savedata",
            title="Savedata",
            icon="cloud",
            section="settings",
            legacy_factory=_create_savedata_tab,
        ),
        PageSpec(
            page_id="settings.emulation",
            title="Emulation",
            icon="gamepad",
            section="settings",
            legacy_factory=_create_emulation_tab,
            feature=Feature.EMULATION,
        ),
        PageSpec(
            page_id="settings.system_info",
            title="System Info",
            icon="monitor",
            section="settings",
            legacy_factory=_create_system_info_tab,
        ),
        PageSpec(
            page_id="settings.about",
            title="About",
            icon="info",
            section="settings",
            legacy_factory=_create_about_tab,
        ),
    ]


def create_main_window(
    app: QCoreApplication,
    settings: Optional[SettingsManager] = None,
    platform: PlatformProfile = CURRENT_PLATFORM,
) -> QQuickWindow:
    """组装导航模型、旧页面桥接与窗口控制器并加载 QML 主窗口。"""
    bridge = LegacyBridge(platform=platform)
    specs = build_page_specs(platform, bridge=bridge)
    bridge.set_specs(specs)

    main_nav = NavigationModel(specs, platform, {"library", "manage"}, bridge=bridge)
    settings_nav = NavigationModel(specs, platform, {"settings"}, bridge=bridge)
    console = ConsoleSession()
    env_var_manager = EnvVarManagerModel()
    # game_editor 稍后创建，闭包在调用时再取
    prefix_editor = PrefixEditorModel(
        console=console,
        before_mutation=lambda: game_editor.flush(),
        games_changed=bridge.legacyGamesChanged.emit,
    )
    prefixes_vm = PrefixesViewModel(
        before_mutation=lambda: game_editor.flush(),
        games_changed=bridge.legacyGamesChanged.emit,
    )
    runners_vm = RunnersViewModel(console=console)
    log_manager = LogManager()
    tracking_entries_vm = TrackingEntriesViewModel(log_manager=log_manager)
    stats_vm = StatsViewModel(
        log_manager=log_manager,
        on_refresh_entries=tracking_entries_vm.refreshApps,
    )
    game_import = ImportViewModel(console=console)
    game_logs = GameLogs()
    library_vm = LibraryViewModel(bridge=bridge, platform=platform)
    game_editor = GameEditorViewModel(
        bridge=bridge,
        platform=platform,
        console=console,
        env_var_manager=env_var_manager,
        prefix_editor=prefix_editor,
    )
    window_ctrl = WindowController()

    game_editor.saved.connect(library_vm.onGameSaved)
    game_editor.saved.connect(lambda *_: prefixes_vm.refresh())
    game_editor.deleted.connect(library_vm.onGameDeleted)
    game_editor.deleted.connect(lambda *_: prefixes_vm.refresh())
    game_editor.trackingStopped.connect(library_vm.clearSessionStats)
    library_vm.gameDeleted.connect(
        lambda name: game_editor.close() if game_editor.originalName == name else None
    )
    game_import.importFinished.connect(library_vm.refresh)
    game_import.importFinished.connect(prefixes_vm.refresh)
    game_import.importFinished.connect(runners_vm.refresh)
    bridge.legacyGamesChanged.connect(prefixes_vm.refresh)
    prefix_editor.prefixesChanged.connect(prefixes_vm.refresh)
    prefix_editor.prefixesChanged.connect(runners_vm.refresh)
    prefix_editor.prefixRenamed.connect(prefixes_vm.select)
    prefix_editor.prefixCreated.connect(
        lambda name: (prefixes_vm.refresh(), prefixes_vm.select(name))
    )
    prefixes_vm.prefixesMutated.connect(runners_vm.refresh)
    tracking_entries_vm.changed.connect(stats_vm.refresh)
    main_nav.currentPageIdChanged.connect(
        lambda: stats_vm.refresh() if main_nav.currentPageId == "statistics" else None
    )

    singletons = {
        "NavigationModel": main_nav,
        "SettingsNavigationModel": settings_nav,
        "Console": console,
        "EnvVarManager": env_var_manager,
        "Prefixes": prefixes_vm,
        "PrefixEditor": prefix_editor,
        "Runners": runners_vm,
        "Stats": stats_vm,
        "TrackingEntries": tracking_entries_vm,
        "GameImport": game_import,
        "GameLogs": game_logs,
        "LibraryViewModel": library_vm,
        "GameEditor": game_editor,
        "WindowController": window_ctrl,
        "LegacyBridge": bridge,
    }
    engine, _ = create_qml_engine(app, settings=settings, singletons=singletons)
    # 引擎与应用同生命周期，其子对象单例在引擎析构时按顺序清理
    engine.setParent(app)
    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))

    roots = engine.rootObjects()
    if not roots or not isinstance(roots[0], QQuickWindow):
        raise RuntimeError("加载 Main.qml 失败，未创建主窗口实例")
    return roots[0]
