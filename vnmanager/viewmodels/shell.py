from typing import Optional

from PySide6.QtCore import QCoreApplication, QTimer, QUrl
from PySide6.QtQuick import QQuickWindow

from app import QML_DIR, create_qml_engine
from core.config import QT_TRANSLATE_NOOP
from core.importing.repositories import ScanResultRepository
from core.platform_profile import CURRENT_PLATFORM, Feature, PlatformProfile
from core.settings_manager import SettingsManager
from core.timetracker.log_manager import LogManager
from services.game_process_manager import GameProcessManager
from services.memory_reclaimer import MemoryReclaimer
from viewmodels.about_vm import AboutModel
from viewmodels.accounts_vm import AccountsModel
from viewmodels.app_settings_vm import AppSettingsModel
from viewmodels.auto_match_vm import AutoMatchViewModel
from viewmodels.collection_sync_vm import CollectionSyncModel
from viewmodels.comment_publish_vm import CommentPublishModel
from viewmodels.habits_vm import HabitsViewModel
from viewmodels.profile_vm import ProfileViewModel
from viewmodels.record_pull_vm import RecordPullModel
from viewmodels.collections_vm import CollectionsViewModel
from viewmodels.console_vm import ConsoleSession
from viewmodels.diagnostics_vm import DiagnosticsModel
from viewmodels.env_var_manager_vm import EnvVarManagerModel
from viewmodels.game_detail_vm import GameDetailViewModel
from viewmodels.game_reviews_vm import GameReviewsViewModel
from viewmodels.game_editor_vm import GameEditorViewModel
from viewmodels.game_events import GameEvents
from viewmodels.game_logs_vm import GameLogs
from viewmodels.game_screenshots_vm import GameScreenshots
from viewmodels.gdrive_auth_vm import GdriveAuthModel
from viewmodels.import_center_vm import ImportCenterViewModel
from viewmodels.library_sources_vm import LibrarySourcesViewModel
from viewmodels.library_vm import LibraryViewModel
from viewmodels.metadata_settings_vm import MetadataSettingsViewModel
from viewmodels.navigation import NavigationModel, PageSpec
from viewmodels.prefix_editor_vm import PrefixEditorModel
from viewmodels.prefixes_vm import PrefixesViewModel
from viewmodels.runners_vm import RunnersViewModel
from viewmodels.savedata_management_vm import SavedataManagementModel
from viewmodels.scan_result_vm import ScanResultViewModel
from viewmodels.stats_vm import StatsViewModel
from viewmodels.system_info_vm import SystemInfoModel
from viewmodels.tracking_entries_vm import TrackingEntriesViewModel
from viewmodels.window_controller import WindowController


def build_page_specs(platform: PlatformProfile = CURRENT_PLATFORM) -> list[PageSpec]:
    """构建主侧栏与设置窗口的页面注册表。"""
    return [
        PageSpec(
            page_id="library",
            title=QT_TRANSLATE_NOOP("NavigationModel", "All Games"),
            icon="gamepad-2",
            section="library",
            qml="pages/LibraryPage.qml",
        ),
        PageSpec(
            page_id="collections",
            title=QT_TRANSLATE_NOOP("NavigationModel", "Collections"),
            icon="heart",
            section="library",
            qml="pages/CollectionsPage.qml",
        ),
        PageSpec(
            page_id="environment",
            title=QT_TRANSLATE_NOOP("NavigationModel", "Environment"),
            icon="layers",
            section="manage",
            qml="pages/EnvironmentPage.qml",
            features=(Feature.PREFIXES, Feature.RUNNERS),
        ),
        PageSpec(
            page_id="statistics",
            title=QT_TRANSLATE_NOOP("NavigationModel", "Statistics"),
            icon="chart-column",
            section="manage",
            qml="pages/StatisticsPage.qml",
        ),
        PageSpec(
            page_id="settings",
            title=QT_TRANSLATE_NOOP("NavigationModel", "Settings"),
            icon="settings",
            section="manage",
            qml="pages/SettingsPage.qml",
        ),
        PageSpec(
            page_id="settings.general",
            title=QT_TRANSLATE_NOOP("NavigationModel", "General"),
            icon="settings",
            section="settings",
            qml="pages/settings/GeneralPage.qml",
        ),
        PageSpec(
            page_id="settings.metadata",
            title=QT_TRANSLATE_NOOP("NavigationModel", "Metadata"),
            icon="search",
            section="settings",
            qml="pages/settings/MetadataPage.qml",
        ),
        PageSpec(
            page_id="settings.sources",
            title=QT_TRANSLATE_NOOP("NavigationModel", "Library Sources"),
            icon="folder",
            section="settings",
            qml="pages/settings/LibrarySourcesPage.qml",
        ),
        PageSpec(
            page_id="settings.timetracker",
            title=QT_TRANSLATE_NOOP("NavigationModel", "Timetracker"),
            icon="clock",
            section="settings",
            qml="pages/settings/TimetrackerPage.qml",
        ),
        PageSpec(
            page_id="settings.savedata",
            title=QT_TRANSLATE_NOOP("NavigationModel", "Savedata"),
            icon="cloud",
            section="settings",
            qml="pages/settings/SavedataPage.qml",
        ),
        PageSpec(
            page_id="settings.emulation",
            title=QT_TRANSLATE_NOOP("NavigationModel", "Emulation"),
            icon="gamepad",
            section="settings",
            qml="pages/settings/EmulationPage.qml",
            feature=Feature.EMULATION,
        ),
        PageSpec(
            page_id="settings.system_info",
            title=QT_TRANSLATE_NOOP("NavigationModel", "System Info"),
            icon="monitor",
            section="settings",
            qml="pages/settings/SystemInfoPage.qml",
        ),
        PageSpec(
            page_id="settings.about",
            title=QT_TRANSLATE_NOOP("NavigationModel", "About"),
            icon="info",
            section="settings",
            qml="pages/settings/AboutPage.qml",
        ),
    ]


def create_main_window(
    app: QCoreApplication,
    settings: Optional[SettingsManager] = None,
    platform: PlatformProfile = CURRENT_PLATFORM,
) -> QQuickWindow:
    """组装导航模型与窗口控制器并加载 QML 主窗口。"""
    events = GameEvents()
    specs = build_page_specs(platform)

    main_nav = NavigationModel(specs, platform, {"library", "manage"})
    settings_nav = NavigationModel(specs, platform, {"settings"})
    console = ConsoleSession()
    env_var_manager = EnvVarManagerModel()
    # game_editor 稍后创建，闭包在调用时再取
    prefix_editor = PrefixEditorModel(
        console=console,
        env_var_manager=env_var_manager,
        before_mutation=lambda: game_editor.flush(),
        games_changed=events.gamesChanged.emit,
    )
    prefixes_vm = PrefixesViewModel(
        console=console,
        before_mutation=lambda: game_editor.flush(),
        games_changed=events.gamesChanged.emit,
    )
    runners_vm = RunnersViewModel(console=console)
    runners_vm.runnersMutated.connect(prefixes_vm.refresh)
    app_settings = AppSettingsModel(platform=platform, env_var_manager=env_var_manager)
    metadata_settings = MetadataSettingsViewModel(settings=settings)
    accounts_vm = AccountsModel()
    accounts_vm.ensure_bangumi_profile()
    collection_sync_vm = CollectionSyncModel()
    comment_publish_vm = CommentPublishModel()
    record_pull_vm = RecordPullModel(is_game_busy=comment_publish_vm.isGameBusy)
    gdrive_auth = GdriveAuthModel()
    system_info = SystemInfoModel(platform=platform)
    about = AboutModel(platform=platform)
    savedata_management = SavedataManagementModel(
        platform=platform,
        before_mutation=lambda: game_editor.flush(),
        games_changed=events.gamesChanged.emit,
    )
    log_manager = LogManager()
    tracking_entries_vm = TrackingEntriesViewModel(log_manager=log_manager)
    import_center = ImportCenterViewModel()
    auto_match_vm = AutoMatchViewModel()
    library_sources = LibrarySourcesViewModel()
    scan_result = ScanResultViewModel()
    game_logs = GameLogs()
    diagnostics = DiagnosticsModel()
    game_screenshots = GameScreenshots(settings=settings)
    library_vm = LibraryViewModel(events=events, platform=platform)
    collections_vm = CollectionsViewModel(game_list_model=library_vm._list_model)
    stats_vm = StatsViewModel(
        log_manager=log_manager,
        entries=tracking_entries_vm,
        game_list_model=library_vm._list_model,
    )
    profile_vm = ProfileViewModel(
        game_list_model=library_vm._list_model,
        events=events,
    )
    habits_vm = HabitsViewModel(
        stats_vm=stats_vm,
        profile_vm=profile_vm,
    )
    game_detail = GameDetailViewModel(settings=settings)
    game_reviews = GameReviewsViewModel()
    game_editor = GameEditorViewModel(
        events=events,
        platform=platform,
        console=console,
        env_var_manager=env_var_manager,
        prefix_editor=prefix_editor,
    )
    window_ctrl = WindowController()

    collection_sync_vm.syncCompleted.connect(lambda *_: (library_vm.refresh(), game_detail.refresh()))
    comment_publish_vm.localStatusUpdated.connect(lambda *_: (library_vm.refresh(), game_detail.refresh()))
    record_pull_vm.recordsApplied.connect(lambda: (library_vm.refresh(), game_detail.refresh()))
    auto_match_vm.recordsPullRequested.connect(record_pull_vm.pullForImported)
    game_detail.manualMatchApplied.connect(record_pull_vm.pullForManualMatch)
    library_vm.gameStatusChanged.connect(comment_publish_vm.syncStatus)
    game_detail.myRatingChanged.connect(comment_publish_vm.syncRating)
    library_vm.foldersChanged.connect(collections_vm.refresh)
    collections_vm.foldersChanged.connect(library_vm.syncFolders)
    metadata_settings.changed.connect(accounts_vm.refresh)
    metadata_settings.changed.connect(game_detail.refresh)
    metadata_settings.changed.connect(library_vm.refresh)
    game_editor.savedataManagementRequested.connect(savedata_management.requestWindow)
    gdrive_auth.loggedIn.connect(app_settings.refreshGdrive)
    game_editor.saved.connect(library_vm.onGameSaved)
    game_editor.saved.connect(collections_vm.onGameSaved)
    game_editor.saved.connect(lambda *_: prefixes_vm.refresh())
    game_editor.modeChanged.connect(
        lambda: collections_vm.clearPendingNewGameCollection() if game_editor.mode == "" else None
    )
    game_editor.deleted.connect(library_vm.onGameDeleted)
    game_editor.deleted.connect(lambda *_: prefixes_vm.refresh())
    game_editor.trackingStopped.connect(library_vm.clearSessionStats)
    library_vm.gameDeleted.connect(
        lambda name: game_editor.close() if game_editor.originalName == name else None
    )
    def _on_import_finished(game_name: str) -> None:
        library_vm.refresh()
        prefixes_vm.refresh()
        runners_vm.refresh()
        if game_name:
            library_vm.set_selected_name(game_name)

    def _on_source_scan_completed(source_id: str) -> None:
        library_vm.refresh()
        if not library_sources.last_scan_auto_import:
            return
        if not library_sources.last_scan_is_startup:
            scan_result.openForSource(source_id)
            return
        result = ScanResultRepository.get_result(source_id)
        if result is not None and (result.success_count > 0 or result.conflict_count > 0):
            scan_result.openForSource(source_id)

    import_center.importFinished.connect(_on_import_finished)
    import_center.sourcesChanged.connect(library_sources.refresh)
    import_center.sourcesChanged.connect(library_vm.refresh)
    library_sources.previewReady.connect(import_center.loadPreviewFromSource)
    library_sources.scanCompleted.connect(_on_source_scan_completed)
    scan_result.itemResolved.connect(library_vm.refresh)
    scan_result.itemResolved.connect(library_sources.refresh)
    GameProcessManager.get_instance().gamesChanged.connect(events.gamesChanged)
    events.gamesChanged.connect(prefixes_vm.refresh)
    prefix_editor.prefixesChanged.connect(prefixes_vm.refresh)
    prefix_editor.prefixesChanged.connect(runners_vm.refresh)
    prefix_editor.prefixesChanged.connect(library_sources.refresh)
    prefix_editor.prefixRenamed.connect(prefixes_vm.select)
    prefix_editor.prefixCreated.connect(
        lambda name: (prefixes_vm.refresh(), prefixes_vm.select(name))
    )
    prefixes_vm.prefixesMutated.connect(runners_vm.refresh)
    prefixes_vm.prefixesMutated.connect(library_sources.refresh)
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
        "AppSettings": app_settings,
        "MetadataSettings": metadata_settings,
        "Accounts": accounts_vm,
        "CollectionSync": collection_sync_vm,
        "CommentPublish": comment_publish_vm,
        "RecordPull": record_pull_vm,
        "GdriveAuth": gdrive_auth,
        "SystemInfo": system_info,
        "About": about,
        "SavedataManagement": savedata_management,
        "Stats": stats_vm,
        "Profile": profile_vm,
        "Habits": habits_vm,
        "TrackingEntries": tracking_entries_vm,
        "ImportCenter": import_center,
        "AutoMatch": auto_match_vm,
        "LibrarySources": library_sources,
        "ScanResult": scan_result,
        "GameLogs": game_logs,
        "Diagnostics": diagnostics,
        "GameScreenshots": game_screenshots,
        "LibraryViewModel": library_vm,
        "Collections": collections_vm,
        "GameDetail": game_detail,
        "GameReviews": game_reviews,
        "GameEditor": game_editor,
        "WindowController": window_ctrl,
    }
    engine, _ = create_qml_engine(app, settings=settings, singletons=singletons)
    # 由 app 持有引擎，退出时 launcher 在 app 析构前销毁它
    engine.setParent(app)
    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))

    roots = engine.rootObjects()
    if not roots or not isinstance(roots[0], QQuickWindow):
        raise RuntimeError("加载 Main.qml 失败，未创建主窗口实例")
    reclaimer = MemoryReclaimer(engine, parent=engine, window=roots[0])
    roots[0].pagesReleased.connect(reclaimer.request)
    GameProcessManager.get_instance().game_started.connect(reclaimer.request)
    QTimer.singleShot(0, library_sources.scanStartupSources)
    return roots[0]
