from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QObject, Property, QUrl, Signal, Slot
from PySide6.QtQml import QQmlComponent, QQmlExpression, qmlContext
from PySide6.QtQuick import QQuickWindow

from app import create_qml_engine
from core import config
from core.importing.repositories import ScanResultRepository
from core.timetracker.log_manager import LogManager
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
from viewmodels.metadata_settings_vm import MetadataSettingsViewModel
from viewmodels.cli_sync_vm import CliSyncModel
from viewmodels.console_vm import ConsoleSession
from viewmodels.diagnostics_vm import DiagnosticsModel
from viewmodels.env_var_manager_vm import EnvVarManagerModel
from core.metadata.bangumi_reviews import ReviewsPage
from viewmodels.game_detail_vm import GameDetailViewModel
from viewmodels.game_reviews_vm import GameReviewsViewModel
from viewmodels.game_screenshots_vm import GameScreenshots
from viewmodels.game_editor_vm import GameEditorViewModel
from viewmodels.game_events import GameEvents
from viewmodels.game_logs_vm import GameLogs
from viewmodels.gdrive_auth_vm import GdriveAuthModel
from viewmodels.import_center_vm import ImportCenterViewModel
from viewmodels.language_manager import LanguageManager
from viewmodels.library_sources_vm import LibrarySourcesViewModel
from viewmodels.library_vm import LibraryViewModel
from viewmodels.navigation import NavigationModel, PageSpec
from viewmodels.prefix_editor_vm import PrefixEditorModel
from viewmodels.prefixes_vm import PrefixesViewModel
from viewmodels.runners_vm import RunnersViewModel
from viewmodels.savedata_management_vm import SavedataManagementModel
from viewmodels.scan_result_vm import ScanResultViewModel
from viewmodels.stats_vm import StatsViewModel
from viewmodels.system_info_vm import SystemInfoModel
from viewmodels.tracking_entries_vm import TrackingEntriesViewModel


class FakeAuthWorker(QObject):
    """Google Drive 登录线程替身：不联网，由测试手动发信号。"""

    device_code_ready = Signal(dict)
    login_success = Signal(dict)
    login_failed = Signal(str)
    login_timeout = Signal()
    finished = Signal()

    def __init__(self, client_id: str = "", client_secret: str = ""):
        super().__init__()
        self.started = False
        self.cancelled = False

    def start(self) -> None:
        self.started = True

    def cancel(self) -> None:
        self.cancelled = True

    def isRunning(self) -> bool:
        return False


class FakeInfoWorker(QObject):
    """系统信息 / 更新检查线程替身：start 后不发任何结果。"""

    results_ready = Signal(dict, dict)
    finished = Signal()

    def start(self) -> None:
        pass


class FakeWindowController(QObject):
    """QML 壳层测试用窗口控制器替身。"""

    forceCloseChanged = Signal()
    criticalThreadsFinished = Signal()
    environmentTabChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._has_critical = False
        self._force_close = False
        self._environment_tab = "prefixes"
        self._geometry = {"width": 1100, "height": 720, "maximized": False}
        self.saved_geometries: list[tuple[int, int, bool]] = []
        self.wait_called = 0

    def reset(self, *, has_critical: bool = False) -> None:
        self._has_critical = has_critical
        self.set_force_close(False)
        self.set_environment_tab("prefixes")
        self._geometry = {"width": 1100, "height": 720, "maximized": False}
        self.saved_geometries.clear()
        self.wait_called = 0

    def get_environment_tab(self) -> str:
        return self._environment_tab

    def set_environment_tab(self, tab: str) -> None:
        clean = (tab or "").strip()
        if clean not in ("prefixes", "runners") or clean == self._environment_tab:
            return
        self._environment_tab = clean
        self.environmentTabChanged.emit()

    environmentTab = Property(
        str,
        get_environment_tab,
        set_environment_tab,
        notify=environmentTabChanged,
    )

    def get_force_close(self) -> bool:
        return self._force_close

    def set_force_close(self, value: bool) -> None:
        next_val = bool(value)
        if next_val == self._force_close:
            return
        self._force_close = next_val
        self.forceCloseChanged.emit()

    forceClose = Property(bool, get_force_close, set_force_close, notify=forceCloseChanged)

    @Slot(result="QVariantMap")
    def restoreGeometry(self):
        return dict(self._geometry)

    @Slot(int, int, bool)
    def saveGeometry(self, width: int, height: int, maximized: bool) -> None:
        self.saved_geometries.append((width, height, maximized))

    @Slot(result=bool)
    def hasRunningCritical(self) -> bool:
        return self._has_critical

    @Slot()
    def waitForCritical(self) -> None:
        self.wait_called += 1

    def finish_critical(self) -> None:
        self._has_critical = False
        self.criticalThreadsFinished.emit()


@pytest.fixture(scope="session")
def _qml_session(qapp, tmp_path_factory):
    """会话级 QML 引擎与单例替身，避免跨测试重复注册破坏元类型表。"""
    events = GameEvents()
    specs = [
        PageSpec("library", "All Games", "gamepad-2", "library", qml="pages/LibraryPage.qml"),
        PageSpec("collections", "Collections", "heart", "library", qml="pages/CollectionsPage.qml"),
        PageSpec("environment", "Environment", "layers", "manage", qml="pages/EnvironmentPage.qml"),
        PageSpec("statistics", "Statistics", "chart-column", "manage", qml="pages/StatisticsPage.qml"),
        PageSpec("settings", "Settings", "settings", "manage", qml="pages/SettingsPage.qml"),
        PageSpec("settings.general", "General", "settings", "settings", qml="pages/settings/GeneralPage.qml"),
        PageSpec("settings.metadata", "Metadata", "search", "settings", qml="pages/settings/MetadataPage.qml"),
        PageSpec("settings.sources", "Library Sources", "folder", "settings", qml="pages/settings/LibrarySourcesPage.qml"),
        PageSpec("settings.timetracker", "Timetracker", "clock", "settings", qml="pages/settings/TimetrackerPage.qml"),
        PageSpec("settings.savedata", "Savedata", "cloud", "settings", qml="pages/settings/SavedataPage.qml"),
        PageSpec("settings.emulation", "Emulation", "gamepad", "settings", qml="pages/settings/EmulationPage.qml"),
        PageSpec("settings.system_info", "System Info", "monitor", "settings", qml="pages/settings/SystemInfoPage.qml"),
        PageSpec("settings.about", "About", "info", "settings", qml="pages/settings/AboutPage.qml"),
    ]
    nav = NavigationModel(specs, section_filter={"library", "manage"})
    settings_nav = NavigationModel(specs, section_filter={"settings"})
    cli_sync = CliSyncModel()
    console = ConsoleSession()
    env_var_manager = EnvVarManagerModel()
    prefix_editor = PrefixEditorModel(
        console=console,
        before_mutation=lambda: game_editor.flush(),
        games_changed=events.gamesChanged.emit,
    )
    prefixes_vm = PrefixesViewModel(
        before_mutation=lambda: game_editor.flush(),
        games_changed=events.gamesChanged.emit,
    )
    runners_vm = RunnersViewModel(console=console)
    app_settings = AppSettingsModel(env_var_manager=env_var_manager)
    metadata_settings = MetadataSettingsViewModel()
    accounts_vm = AccountsModel()
    collection_sync_vm = CollectionSyncModel()
    comment_publish_vm = CommentPublishModel()
    record_pull_vm = RecordPullModel(is_game_busy=comment_publish_vm.isGameBusy)
    gdrive_auth = GdriveAuthModel(worker_factory=FakeAuthWorker)
    system_info = SystemInfoModel(worker_factory=FakeInfoWorker)
    about = AboutModel(worker_factory=FakeInfoWorker)
    savedata_management = SavedataManagementModel(
        before_mutation=lambda: game_editor.flush(),
        games_changed=events.gamesChanged.emit,
        settings_file=tmp_path_factory.mktemp("savedata_ui") / "ui.ini",
    )
    log_manager = LogManager()
    tracking_entries_vm = TrackingEntriesViewModel(log_manager=log_manager)
    import_center = ImportCenterViewModel()
    auto_match_vm = AutoMatchViewModel()
    library_sources = LibrarySourcesViewModel()
    scan_result = ScanResultViewModel()
    game_logs = GameLogs()
    diagnostics = DiagnosticsModel()
    library_vm = LibraryViewModel(events=events)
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
    game_detail = GameDetailViewModel()
    game_reviews = GameReviewsViewModel(
        fetch_fn=lambda *_, **__: ReviewsPage(items=[], total=0, status="empty"),
        token_provider=lambda: "",
    )
    game_screenshots = GameScreenshots()
    game_editor = GameEditorViewModel(
        events=events,
        console=console,
        env_var_manager=env_var_manager,
        prefix_editor=prefix_editor,
    )
    win_ctrl = FakeWindowController()

    collection_sync_vm.syncCompleted.connect(lambda *_: (library_vm.refresh(), game_detail.refresh()))
    comment_publish_vm.localStatusUpdated.connect(lambda *_: (library_vm.refresh(), game_detail.refresh()))
    record_pull_vm.recordsApplied.connect(lambda: (library_vm.refresh(), game_detail.refresh()))
    auto_match_vm.recordsPullRequested.connect(record_pull_vm.pullForImported)
    game_detail.manualMatchApplied.connect(record_pull_vm.pullForManualMatch)
    library_vm.gameStatusChanged.connect(comment_publish_vm.syncStatus)
    game_detail.myRatingChanged.connect(comment_publish_vm.syncRating)
    library_vm.foldersChanged.connect(collections_vm.refresh)
    collections_vm.foldersChanged.connect(library_vm.syncFolders)
    metadata_settings.changed.connect(game_detail.refresh)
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
    library_sources.previewReady.connect(import_center.loadPreviewFromSource)
    library_sources.scanCompleted.connect(_on_source_scan_completed)
    scan_result.itemResolved.connect(library_vm.refresh)
    scan_result.itemResolved.connect(library_sources.refresh)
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
    nav.currentPageIdChanged.connect(
        lambda: stats_vm.refresh() if nav.currentPageId == "statistics" else None
    )

    engine, theme_ctrl = create_qml_engine(
        qapp,
        persist_theme=False,
        singletons={
            "NavigationModel": nav,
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
            "LibraryViewModel": library_vm,
            "Collections": collections_vm,
            "GameDetail": game_detail,
            "GameReviews": game_reviews,
            "GameScreenshots": game_screenshots,
            "GameEditor": game_editor,
            "WindowController": win_ctrl,
            "CliSync": cli_sync,
        },
    )
    LanguageManager.get_instance(qapp).apply("en")
    fakes = {
        "events": events,
        "cli_sync": cli_sync,
        "nav": nav,
        "settings_nav": settings_nav,
        "console": console,
        "env_var_manager": env_var_manager,
        "prefixes": prefixes_vm,
        "prefix_editor": prefix_editor,
        "runners": runners_vm,
        "app_settings": app_settings,
        "accounts": accounts_vm,
        "collection_sync": collection_sync_vm,
        "comment_publish": comment_publish_vm,
        "record_pull": record_pull_vm,
        "gdrive_auth": gdrive_auth,
        "system_info": system_info,
        "about": about,
        "savedata_management": savedata_management,
        "stats": stats_vm,
        "profile": profile_vm,
        "habits": habits_vm,
        "tracking_entries": tracking_entries_vm,
        "import_center": import_center,
        "auto_match": auto_match_vm,
        "library_sources": library_sources,
        "scan_result": scan_result,
        "game_logs": game_logs,
        "diagnostics": diagnostics,
        "library_vm": library_vm,
        "collections_vm": collections_vm,
        "game_detail": game_detail,
        "game_reviews": game_reviews,
        "game_screenshots": game_screenshots,
        "game_editor": game_editor,
        "win_ctrl": win_ctrl,
    }
    yield engine, theme_ctrl, fakes

    for obj in engine.rootObjects():
        if isinstance(obj, QQuickWindow):
            obj.close()
        obj.deleteLater()
    qapp.processEvents()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    engine.deleteLater()
    qapp.processEvents()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


@pytest.fixture(scope="session")
def qml_engine(_qml_session):
    return _qml_session[0]


@pytest.fixture(scope="session")
def qml_theme_controller(_qml_session):
    return _qml_session[1]


@pytest.fixture
def shell_fakes(_qml_session):
    """重置壳层单例替身状态，供 Main/SettingsWindow 交互测试使用。"""
    fakes = _qml_session[2]
    fakes["cli_sync"]._failure_requests.clear()
    fakes["cli_sync"]._conflict_requests.clear()
    fakes["cli_sync"]._set_status_text("")
    fakes["cli_sync"]._set_active(False)
    fakes["nav"].set_current_page_id("library")
    fakes["settings_nav"].set_current_page_id("settings.general")
    lib = fakes["library_vm"]
    lib.set_search_text("")
    lib._debounced_query = ""
    lib._proxy.set_search_query("")
    lib.setFilter("all", "")
    lib.set_selected_name("")
    lib.refresh()
    fakes["collections_vm"].set_current_id("")
    fakes["collections_vm"].set_search_text("")
    fakes["collections_vm"].set_view_mode("wall")
    fakes["collections_vm"].refresh()
    fakes["game_editor"].close()
    fakes["game_detail"].clear()
    fakes["collection_sync"].cancel()
    fakes["comment_publish"].cancelPrompt()
    fakes["record_pull"].cancelPrompt()
    fakes["env_var_manager"].close()
    fakes["prefix_editor"].cancel()
    fakes["prefixes"].set_search_text("")
    fakes["prefixes"].set_sort_key("updated")
    fakes["prefixes"].select("")
    fakes["prefixes"].refresh()
    fakes["runners"].download.cancel()
    fakes["runners"].set_search_text("")
    fakes["runners"].set_sort_key("newest")
    fakes["runners"].set_filter_type("all")
    fakes["runners"].select("")
    fakes["runners"].refresh()
    fakes["tracking_entries"].form.cancel()
    fakes["tracking_entries"].select(-1)
    fakes["stats"].closeGame()
    fakes["stats"].setViewMode("playtime")
    fakes["stats"].setRange("last7")
    fakes["stats"].refresh()
    fakes["profile"].setActive(False)
    fakes["profile"].setTagTab("theme")
    fakes["profile"]._revealed_tags.clear()
    fakes["import_center"].close()
    fakes["library_sources"].cancelScan()
    fakes["library_sources"].refresh()
    fakes["scan_result"].close()
    fakes["diagnostics"].closeDialog()
    if not fakes["console"].running:
        fakes["console"].cancelAndHide()
    fakes["win_ctrl"].reset(has_critical=False)
    yield fakes
    fakes["win_ctrl"].set_force_close(True)


@pytest.fixture(autouse=True)
def reset_qml_theme(qml_theme_controller):
    """每条 QML 测试结束后恢复主题控制器与语言默认值。"""
    yield
    qml_theme_controller.set_mode(config.DEFAULT_THEME_MODE)
    qml_theme_controller.set_accent(config.DEFAULT_THEME_ACCENT)
    qml_theme_controller.set_reduce_motion(config.DEFAULT_REDUCE_MOTION)
    qml_theme_controller.set_reduce_transparency(config.DEFAULT_REDUCE_TRANSPARENCY)
    LanguageManager.get_instance().apply("en")


@pytest.fixture
def qml_create(qapp, qml_engine):
    """创建 QML 对象并在测试结束后按序关闭窗口与销毁对象。"""
    created = []

    def _create(qml_source: str | Path):
        if isinstance(qml_source, Path):
            comp = QQmlComponent(qml_engine, QUrl.fromLocalFile(str(qml_source)))
        else:
            comp = QQmlComponent(qml_engine)
            comp.setData(qml_source.encode("utf-8"), "")
        assert comp.errors() == []
        obj = comp.create()
        assert obj is not None
        created.append((comp, obj))
        return obj

    yield _create

    for comp, obj in reversed(created):
        if isinstance(obj, QQuickWindow):
            obj.close()
        obj.deleteLater()
        comp.deleteLater()
    qapp.processEvents()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


@pytest.fixture
def ensure_popup():
    """创建页面内按需装载的弹层，owner 为同一 QML 文件内的任意对象。"""

    def _ensure(owner: QObject, popup_id: str) -> QObject:
        expression = QQmlExpression(qmlContext(owner), owner, f"{popup_id}.ensure()")
        popup = expression.evaluate()
        if isinstance(popup, tuple):
            popup = popup[0]
        assert not expression.hasError(), expression.error().toString()
        return popup

    return _ensure
