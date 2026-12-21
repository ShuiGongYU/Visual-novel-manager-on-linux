import argparse
import atexit
from datetime import datetime, timedelta
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# 必须在导入 core / app 之前隔离 HOME，防止触碰真实用户配置目录
_TEMP_HOME = tempfile.mkdtemp(prefix="vnmanager_shell_shot_")
os.environ["HOME"] = _TEMP_HOME
atexit.register(shutil.rmtree, _TEMP_HOME, ignore_errors=True)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_APP_DIR = _REPO_ROOT / "vnmanager"
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

from PySide6.QtCore import Q_ARG, QCoreApplication, QEventLoop, QMetaObject, QObject, Property, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

from app import QML_DIR, create_qml_engine
from core import config
from core.game_manager import GameManager
from core.settings_manager import SettingsManager
from core.timetracker.log_manager import LogManager
from services.game_process_manager import GameProcessManager
from viewmodels.about_vm import AboutModel
from viewmodels.app_settings_vm import AppSettingsModel
from viewmodels.auto_match_vm import AutoMatchViewModel
from viewmodels.cli_sync_vm import CliSyncModel
from viewmodels.console_vm import ConsoleSession
from viewmodels.env_var_manager_vm import EnvVarManagerModel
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


class _MockWindowController(QObject):
    forceCloseChanged = Signal()
    criticalThreadsFinished = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._force_close = False
        self.simulate_critical = False

    def get_force_close(self) -> bool:
        return self._force_close

    def set_force_close(self, value: bool) -> None:
        val = bool(value)
        if val != self._force_close:
            self._force_close = val
            self.forceCloseChanged.emit()

    forceClose = Property(bool, get_force_close, set_force_close, notify=forceCloseChanged)

    @Slot(result="QVariantMap")
    def restoreGeometry(self):
        return {"width": 1200, "height": 800, "maximized": False}

    @Slot(int, int, bool)
    def saveGeometry(self, width: int, height: int, maximized: bool) -> None:
        pass

    @Slot(result=bool)
    def hasRunningCritical(self) -> bool:
        return self.simulate_critical

    @Slot()
    def waitForCritical(self) -> None:
        self.criticalThreadsFinished.emit()


class _IdleAuthWorker(QObject):
    device_code_ready = Signal(dict)
    login_success = Signal(dict)
    login_failed = Signal(str)
    login_timeout = Signal()
    finished = Signal()

    def __init__(self, client_id: str = "", client_secret: str = "") -> None:
        super().__init__()

    def start(self) -> None:
        pass

    def cancel(self) -> None:
        pass

    def isRunning(self) -> bool:
        return False


class _SystemInfoWorker(QObject):
    results_ready = Signal(dict, dict)
    finished = Signal()

    def start(self) -> None:
        QTimer.singleShot(
            0,
            lambda: (
                self.results_ready.emit(
                    {
                        "os": "Arch Linux",
                        "kernel": "6.12.1-arch1-1",
                        "desktop_environment": "Hyprland",
                        "session_type": "wayland",
                        "cpu": "AMD Ryzen 7 7840U",
                        "gpu": "AMD Radeon 780M",
                    },
                    {
                        "vulkan_support": True,
                        "gamescope": True,
                        "gamescope_version": "3.15.11",
                        "upscale": False,
                        "umu_run": True,
                        "umu_run_version": "1.2.5",
                        "winetricks": True,
                        "winetricks_version": "20250102",
                        "gstreamer_packages": {"gstreamer": True, "gst-libav": False},
                    },
                ),
                self.finished.emit(),
            ),
        )


class _UpdateWorker(QObject):
    results_ready = Signal(str, str)
    finished = Signal()

    def start(self) -> None:
        QTimer.singleShot(
            0,
            lambda: (
                self.results_ready.emit("v9.9.9", "https://github.com/ShuiGongYU/Visual-novel-manager-on-linux/releases"),
                self.finished.emit(),
            ),
        )


class _DummyRunner:
    def is_running(self) -> bool:
        return True


def _wait_ms(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _fake_specs() -> list[PageSpec]:
    return [
        PageSpec("library", "All Games", "gamepad-2", "library", qml="pages/LibraryPage.qml"),
        PageSpec("prefixes", "Prefixes", "layers", "manage", qml="pages/PrefixesPage.qml"),
        PageSpec("runners", "Runners", "cpu", "manage", qml="pages/RunnersPage.qml"),
        PageSpec("statistics", "Statistics", "chart-column", "manage", qml="pages/StatisticsPage.qml"),
        PageSpec("settings", "Settings", "settings", "manage", qml="pages/SettingsPage.qml"),
        PageSpec("settings.general", "General", "settings", "settings", qml="pages/settings/GeneralPage.qml"),
        PageSpec("settings.sources", "Library Sources", "folder", "settings", qml="pages/settings/LibrarySourcesPage.qml"),
        PageSpec("settings.timetracker", "Timetracker", "clock", "settings", qml="pages/settings/TimetrackerPage.qml"),
        PageSpec("settings.savedata", "Savedata", "cloud", "settings", qml="pages/settings/SavedataPage.qml"),
        PageSpec("settings.emulation", "Emulation", "gamepad", "settings", qml="pages/settings/EmulationPage.qml"),
        PageSpec("settings.system_info", "System Info", "monitor", "settings", qml="pages/settings/SystemInfoPage.qml"),
        PageSpec("settings.about", "About", "info", "settings", qml="pages/settings/AboutPage.qml"),
    ]


def _make_cover_png(target: Path, top_hex: str, bottom_hex: str) -> None:
    img = QImage(240, 360, QImage.Format.Format_ARGB32)
    painter = QPainter(img)
    grad = QLinearGradient(0, 0, 240, 360)
    grad.setColorAt(0.0, QColor(top_hex))
    grad.setColorAt(1.0, QColor(bottom_hex))
    painter.fillRect(img.rect(), grad)
    painter.end()
    img.save(str(target), "PNG")


def _seed_fake_library_data() -> None:
    wine_10 = Path(_TEMP_HOME) / "runners" / "wine" / "wine-10.0-amd64"
    (wine_10 / "bin").mkdir(parents=True, exist_ok=True)
    (wine_10 / "bin" / "wine").touch()
    wine_9 = Path(_TEMP_HOME) / "runners" / "wine" / "wine-9.21-wow64"
    (wine_9 / "bin").mkdir(parents=True, exist_ok=True)
    (wine_9 / "bin" / "wine").touch()

    proton_20 = Path(_TEMP_HOME) / "runners" / "proton" / "GE-Proton9-20"
    proton_20.mkdir(parents=True, exist_ok=True)
    (proton_20 / "proton").touch()
    proton_16 = Path(_TEMP_HOME) / "runners" / "proton" / "GE-Proton9-16"
    proton_16.mkdir(parents=True, exist_ok=True)
    (proton_16 / "proton").touch()

    p1 = Path(_TEMP_HOME) / "prefixes" / "proton-ge"
    p2 = Path(_TEMP_HOME) / "prefixes" / "wine-vn"
    p1.mkdir(parents=True, exist_ok=True)
    p2.mkdir(parents=True, exist_ok=True)

    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "proton-ge": {
                    "name": "proton-ge",
                    "type": "proton",
                    "path": str(p1),
                    "runner": str(proton_20),
                    "codecs": "lavfilters",
                    "winetricks": "quartz",
                    "fonts": True,
                    "dpi": True,
                    "wayland": False,
                    "threetwop": False,
                    "update_date": "2026-12-16 18:30:00",
                },
                "wine-vn": {
                    "name": "wine-vn",
                    "type": "wine",
                    "path": str(p2),
                    "runner": str(wine_10),
                    "codecs": "",
                    "winetricks": "vcrun2019",
                    "fonts": False,
                    "dpi": False,
                    "wayland": False,
                    "threetwop": True,
                    "update_date": "2026-12-10 14:15:00",
                },
            }
        ),
        encoding="utf-8",
    )
    SettingsManager().set(config.USER_CONF_WINE_RUNNERS_PATH, str(wine_10.parent))
    SettingsManager().set(config.USER_CONF_PROTON_RUNNERS_PATH, str(proton_20.parent))
    SettingsManager().set(config.USER_CONF_PREFIXES_PATH, str(p1.parent))
    SettingsManager().set(config.USER_CONF_FONT_FOLDER, "/usr/share/fonts")
    SettingsManager().set(config.USER_CONF_SAVED_LABELS, ["Drama", "Pure", "Mystery"])
    SettingsManager().set(config.USER_CONF_SAVEDATA, {config.USER_CONF_SAVEDATA_ENABLED: True})

    cover_sp = config.COVERS_DIR / "summer_pockets.png"
    cover_cl = config.COVERS_DIR / "clannad.png"
    cover_wa = config.COVERS_DIR / "wa2.png"
    _make_cover_png(cover_sp, "#1B9CFC", "#3B3B98")
    _make_cover_png(cover_cl, "#F8EFBA", "#F97F51")
    _make_cover_png(cover_wa, "#D6A2E8", "#6D214F")

    games = [
        ("Summer Pockets", "proton-ge", "playing", ["Drama", "Pure"], ["Key", "Visual Arts"], str(cover_sp), "2026-12-16 20:15:00", "14:25:00"),
        ("ATRI -My Dear Moments-", "proton-ge", "playing", ["Pure"], ["Frontwing", "Makura"], "", "2026-12-10 19:00:00", "03:40:00"),
        ("CLANNAD", "wine-vn", "completed", ["Drama", "Pure"], ["Key"], str(cover_cl), "2026-11-12 22:00:00", "42:10:00"),
        ("White Album 2", "wine-vn", "on_hold", [], ["Leaf"], str(cover_wa), "2026-10-01 21:00:00", "28:05:00"),
    ]
    exe_dir = Path(_TEMP_HOME) / "games"
    exe_dir.mkdir(parents=True, exist_ok=True)
    log_mgr = LogManager()

    now = datetime.now().replace(microsecond=0)
    last_played_meta: dict[str, dict[str, str]] = {}

    for idx, (name, prefix, status_val, tags_val, devs_val, cover, last_played, duration) in enumerate(games):
        exe_path = exe_dir / f"game_{idx}.exe"
        exe_path.write_bytes(b"MZ" + bytes([idx]) * 16)
        GameManager.add_game(str(exe_path), name, prefix, f"v{idx + 1}")
        GameManager.update_game(
            name,
            {
                "tags": tags_val,
                "status": status_val,
                "developers": devs_val,
                "cover_path": cover,
                "last_played": last_played,
            },
        )
        card = GameManager.get_game(name)
        log_name = log_mgr.get_log_name_from_path(card)
        rows = ["Timestamp_Start;Timestamp_End;Duration;ActiveTime;App;Title;Status;Tags"]
        # 为近期 4 天写入不同游玩时长，让柱状图与按天记录表格均有样本数据
        day_specs = (
            (4, 2, "01:45:00", "Tracked", "intro"),
            (2, 3, "03:20:00", "Tracked", "route"),
            (1, 2, "02:10:00", "Tracked", "chapter"),
            (0, 4, duration, "Manual", "main"),
        )
        for days_ago, offset_h, dur_text, status_val, tag_val in day_specs:
            if idx > 0 and days_ago in (1, 4):
                continue
            start_dt = now - timedelta(days=days_ago, hours=offset_h + idx)
            end_dt = start_dt + timedelta(hours=2)
            rows.append(
                f"{start_dt.strftime('%Y-%m-%d %H:%M:%S')};"
                f"{end_dt.strftime('%Y-%m-%d %H:%M:%S')};"
                f"{dur_text};{dur_text};{log_name};{name};{status_val};{tag_val}"
            )
        log_mgr.get_app_file(log_name).write_text("\n".join(rows) + "\n", encoding="utf-8")
        last_played_meta[log_name] = {
            "time": (now - timedelta(hours=idx + 1)).isoformat(),
            "last_title": name,
        }

    config.LAST_PLAYED_METADATA.write_text(
        json.dumps(last_played_meta, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # 存档管理窗口样本：prefix 内单目录、外部单目录、多目录带排除、无配置
    in_prefix = p1 / "drive_c" / "users" / "steamuser" / "Documents" / "SummerPockets"
    outside = Path(_TEMP_HOME) / "saves" / "ATRI"
    multi_a = Path(_TEMP_HOME) / "saves" / "clannad_a"
    multi_b = Path(_TEMP_HOME) / "saves" / "clannad_b"
    for folder in (in_prefix, outside, multi_a, multi_b):
        folder.mkdir(parents=True, exist_ok=True)

    def _folders(*entries):
        return {
            "version": 1,
            "mode": "folders",
            "folders": [
                {"path": str(path), "excluded": excluded, "source_id": "primary" if i == 0 else f"src{i}"}
                for i, (path, excluded) in enumerate(entries)
            ],
            "file_groups": [],
        }

    GameManager.update_game("Summer Pockets", {"savedata": _folders((in_prefix, [])), "gdrive": True})
    GameManager.update_game("ATRI -My Dear Moments-", {"savedata": _folders((outside, []))})
    GameManager.update_game("CLANNAD", {"savedata": _folders((multi_a, ["cache.bin"]), (multi_b, [])), "gdrive": True})

    pm = GameProcessManager.get_instance()
    pm.monitor_timer.stop()
    pm.active_runners["Summer Pockets"] = _DummyRunner()


def _create_singletons():
    events = GameEvents()
    specs = _fake_specs()
    console = ConsoleSession()
    env_var_mgr = EnvVarManagerModel()
    prefix_editor = PrefixEditorModel(
        console=console,
        games_changed=events.gamesChanged.emit,
    )
    prefixes_vm = PrefixesViewModel(
        games_changed=events.gamesChanged.emit,
    )
    runners_vm = RunnersViewModel(console=console)
    app_settings = AppSettingsModel(env_var_manager=env_var_mgr)
    gdrive_auth = GdriveAuthModel(worker_factory=_IdleAuthWorker)
    system_info = SystemInfoModel(worker_factory=_SystemInfoWorker)
    about = AboutModel(worker_factory=_UpdateWorker)
    savedata_management = SavedataManagementModel(
        games_changed=events.gamesChanged.emit,
        settings_file=Path(_TEMP_HOME) / "savedata_window.ini",
    )
    log_manager = LogManager()
    tracking_entries_vm = TrackingEntriesViewModel(log_manager=log_manager)
    stats_vm = StatsViewModel(
        log_manager=log_manager,
        on_refresh_entries=tracking_entries_vm.refreshApps,
    )
    import_center = ImportCenterViewModel()
    auto_match_vm = AutoMatchViewModel()
    library_sources = LibrarySourcesViewModel()
    scan_result = ScanResultViewModel()
    game_logs = GameLogs()
    library_vm = LibraryViewModel(events=events)
    game_editor = GameEditorViewModel(
        events=events,
        console=console,
        env_var_manager=env_var_mgr,
        prefix_editor=prefix_editor,
    )
    savedata_management._before_mutation = game_editor.flush
    prefix_editor._before_mutation = game_editor.flush
    prefixes_vm._before_mutation = game_editor.flush
    game_editor.saved.connect(library_vm.onGameSaved)
    game_editor.deleted.connect(library_vm.onGameDeleted)
    game_editor.trackingStopped.connect(library_vm.clearSessionStats)
    import_center.importFinished.connect(library_vm.refresh)
    tracking_entries_vm.changed.connect(stats_vm.refresh)
    nav_main = NavigationModel(specs, section_filter={"library", "manage"})
    nav_main.currentPageIdChanged.connect(
        lambda: stats_vm.refresh() if nav_main.currentPageId == "statistics" else None
    )
    win_ctrl = _MockWindowController()
    singletons = {
        "NavigationModel": nav_main,
        "SettingsNavigationModel": NavigationModel(specs, section_filter={"settings"}),
        "Console": console,
        "EnvVarManager": env_var_mgr,
        "Prefixes": prefixes_vm,
        "PrefixEditor": prefix_editor,
        "Runners": runners_vm,
        "AppSettings": app_settings,
        "GdriveAuth": gdrive_auth,
        "SystemInfo": system_info,
        "About": about,
        "SavedataManagement": savedata_management,
        "Stats": stats_vm,
        "TrackingEntries": tracking_entries_vm,
        "ImportCenter": import_center,
        "AutoMatch": auto_match_vm,
        "LibrarySources": library_sources,
        "ScanResult": scan_result,
        "GameLogs": game_logs,
        "LibraryViewModel": library_vm,
        "GameEditor": game_editor,
        "WindowController": win_ctrl,
    }
    return singletons


def _capture_settings_only(out_dir: Path, accent: str) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    app = QGuiApplication(sys.argv[:1])
    _seed_fake_library_data()
    singletons = _create_singletons()
    engine, theme_ctrl = create_qml_engine(app, persist_theme=False, singletons=singletons)
    theme_ctrl.set_accent(accent)
    theme_ctrl.set_reduce_motion(True)

    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
    roots = engine.rootObjects()
    if not roots or not isinstance(roots[0], QQuickWindow):
        return 1
    win = roots[0]
    win.show()
    QTest.qWaitForWindowExposed(win)
    singletons["NavigationModel"].activate("settings")
    _wait_ms(260)
    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(200)
        win.grabWindow().save(str(out_dir / f"{mode}-settings.png"))
    win.close()
    return 0


def _capture_logs_only(out_dir: Path, accent: str) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    app = QGuiApplication(sys.argv[:1])
    _seed_fake_library_data()
    singletons = _create_singletons()
    pm = GameProcessManager.get_instance()
    pm.monitor_timer.stop()
    pm.active_runners.pop("Summer Pockets", None)
    pm.runners_logs["Summer Pockets"] = (
        "[INFO] Starting Proton-GE...\n"
        "[ENVIRONMENT] Prefix: /home/user/.local/share/vn-manager/prefixes/proton-ge\n"
        "fsync: up and running.\n"
        "wine: configuration in L'...' has been updated.\n"
        "[TRACKER] Attached window 'Summer Pockets'\n"
        "\n--- New Instance Started ---\n\n"
        "[INFO] Resuming session with savedata sync enabled."
    )
    engine, theme_ctrl = create_qml_engine(app, persist_theme=False, singletons=singletons)
    theme_ctrl.set_accent(accent)
    theme_ctrl.set_reduce_motion(True)

    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
    roots = engine.rootObjects()
    if not roots or not isinstance(roots[0], QQuickWindow):
        return 1
    win = roots[0]
    win.show()
    QTest.qWaitForWindowExposed(win)
    QMetaObject.invokeMethod(win, "openLogPage", Q_ARG("QVariant", "Summer Pockets"))
    _wait_ms(240)
    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(200)
        win.grabWindow().save(str(out_dir / f"{mode}-log-page.png"))
    win.close()
    return 0


_P46_SETTINGS_PAGES = (
    ("settings.general", "general", 1750),
    ("settings.timetracker", "timetracker", 640),
    ("settings.savedata", "savedata", 760),
    ("settings.emulation", "emulation", 1700),
    ("settings.system_info", "system-info", 900),
    ("settings.about", "about", 520),
)


def _capture_p46_settings(out_dir: Path, accent: str, lang: str = "en") -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    app = QGuiApplication(sys.argv[:1])
    _seed_fake_library_data()
    SettingsManager().set(config.USER_CONF_LANGUAGE, lang)
    singletons = _create_singletons()
    engine, theme_ctrl = create_qml_engine(app, persist_theme=False, singletons=singletons)
    LanguageManager.get_instance(app).apply(lang)
    theme_ctrl.set_accent(accent)
    theme_ctrl.set_reduce_motion(True)
    nav: NavigationModel = singletons["SettingsNavigationModel"]
    env_mgr: EnvVarManagerModel = singletons["EnvVarManager"]
    app_settings: AppSettingsModel = singletons["AppSettings"]
    gdrive: GdriveAuthModel = singletons["GdriveAuth"]

    warnings: list[str] = []
    engine.warnings.connect(lambda w: warnings.extend(str(item) for item in w))

    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
    roots = engine.rootObjects()
    if not roots or not isinstance(roots[0], QQuickWindow):
        return 1
    settings_win = roots[0]
    settings_win.show()
    QTest.qWaitForWindowExposed(settings_win)
    settings_win.requestActivate()
    QTest.qWaitForWindowActive(settings_win)
    singletons["NavigationModel"].activate("settings")
    _wait_ms(260)

    for page_id, slug, height in _P46_SETTINGS_PAGES:
        settings_win.setHeight(height)
        nav.activate(page_id)
        _wait_ms(320)
        for mode in ("dark", "light"):
            theme_ctrl.set_mode(mode)
            _wait_ms(260)
            settings_win.grabWindow().save(str(out_dir / f"{mode}-settings-{slug}.png"))

    # Google Drive 登录面板：申请中 / 等待授权 / 失败
    settings_win.setHeight(760)
    nav.activate("settings.savedata")
    _wait_ms(320)
    gdrive._set_state("requesting")
    gdrive._set_visible(True)
    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(260)
        settings_win.grabWindow().save(str(out_dir / f"{mode}-gdrive-login-requesting.png"))
    gdrive._on_device_code_ready({"user_code": "ABCD-EFGH", "verification_url": "https://www.google.com/device"})
    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(260)
        settings_win.grabWindow().save(str(out_dir / f"{mode}-gdrive-login-waiting.png"))
    gdrive._fail("Sign-in timed out. Please try again.")
    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(260)
        settings_win.grabWindow().save(str(out_dir / f"{mode}-gdrive-login-error.png"))
    gdrive.cancel()
    _wait_ms(200)

    # 环境变量管理面板（设置窗口内的实例）
    nav.activate("settings.general")
    _wait_ms(320)
    app_settings.openEnvManager()
    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(260)
        settings_win.grabWindow().save(str(out_dir / f"{mode}-settings-env-manager.png"))
    env_mgr.close()
    _wait_ms(200)

    settings_win.close()
    if warnings:
        print("QML_WARNINGS:", "\n".join(warnings), file=sys.stderr)
        return 2
    return 0


def _capture_p46_savedata(out_dir: Path, accent: str, lang: str = "en") -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    app = QGuiApplication(sys.argv[:1])
    _seed_fake_library_data()
    SettingsManager().set(config.USER_CONF_LANGUAGE, lang)
    singletons = _create_singletons()
    engine, theme_ctrl = create_qml_engine(app, persist_theme=False, singletons=singletons)
    LanguageManager.get_instance(app).apply(lang)
    theme_ctrl.set_accent(accent)
    theme_ctrl.set_reduce_motion(True)
    mgmt: SavedataManagementModel = singletons["SavedataManagement"]

    warnings: list[str] = []
    engine.warnings.connect(lambda w: warnings.extend(str(item) for item in w))

    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
    roots = engine.rootObjects()
    if not roots or not isinstance(roots[0], QQuickWindow):
        return 1
    win = roots[0]
    win.show()
    QTest.qWaitForWindowExposed(win)
    win.requestActivate()
    QTest.qWaitForWindowActive(win)
    mgmt.requestWindow()
    _wait_ms(300)
    page = win.findChild(QObject, "savedataPage") or win

    def shot(slug: str) -> None:
        for mode in ("dark", "light"):
            theme_ctrl.set_mode(mode)
            _wait_ms(260)
            win.grabWindow().save(str(out_dir / f"{mode}-savedata-{slug}.png"))

    shot("table")

    # 同步中：进度条与步骤文字
    mgmt._set_busy(True)
    mgmt._set_sync_text(
        QCoreApplication.translate(
            "SavedataManagementModel", "Syncing save data with Google Drive..."
        )
    )
    shot("syncing")
    mgmt._set_busy(False)
    mgmt._set_sync_text("")

    # 存档源配置面板
    QMetaObject.invokeMethod(page, "_openConfigure", Q_ARG("QVariant", "CLANNAD"))
    shot("configure")
    sheet = page.findChild(QObject, "savedataConfigSheet")
    if sheet is not None:
        QMetaObject.invokeMethod(sheet, "close")
    _wait_ms(200)

    # 复制到 prefix 面板
    QMetaObject.invokeMethod(page, "_openCopy", Q_ARG("QVariant", "Summer Pockets"), Q_ARG("QVariant", "proton-ge"))
    shot("copy")
    copy_sheet = page.findChild(QObject, "copyToPrefixSheet")
    if copy_sheet is not None:
        QMetaObject.invokeMethod(copy_sheet, "close")
    _wait_ms(200)

    # 同步冲突决策框
    now = time.time()
    mgmt.conflictPrompt.emit(
        "demo",
        "Summer Pockets",
        [
            {"rel_path": "save01.dat", "local_mtime": now - 300, "remote_mtime": now - 86400 * 2},
            {"rel_path": "system/config.ini", "local_mtime": now - 7200, "remote_mtime": now - 86400 * 5},
        ],
    )
    shot("conflict")
    dialog = win.findChild(QObject, "savedataConflictDialog")
    if dialog is not None:
        QMetaObject.invokeMethod(dialog, "close")
    _wait_ms(200)

    win.close()
    if warnings:
        print("QML_WARNINGS:", "\n".join(warnings), file=sys.stderr)
        return 2
    return 0


def _capture_p47_cli_sync(out_dir: Path, accent: str) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    app = QGuiApplication(sys.argv[:1])
    vm = CliSyncModel()
    engine, theme_ctrl = create_qml_engine(
        app,
        persist_theme=False,
        singletons={"CliSync": vm},
    )
    theme_ctrl.set_accent(accent)
    theme_ctrl.set_reduce_motion(True)

    warnings: list[str] = []
    engine.warnings.connect(lambda w: warnings.extend(str(item) for item in w))

    comp = QQmlComponent(engine, QUrl.fromLocalFile(str(QML_DIR / "CliSyncWindow.qml")))
    win = comp.create()
    if not isinstance(win, QQuickWindow):
        return 1

    vm._set_status_text("Syncing save data with Google Drive...")
    vm._set_active(True)
    QTest.qWaitForWindowExposed(win)
    win.requestActivate()
    QTest.qWaitForWindowActive(win)
    _wait_ms(220)

    def shot(slug: str) -> None:
        for mode in ("dark", "light"):
            theme_ctrl.set_mode(mode)
            _wait_ms(240)
            win.grabWindow().save(str(out_dir / f"{mode}-cli-sync-{slug}.png"))

    shot("progress")

    # 失败继续询问弹窗
    vm.failurePrompt.emit("shot-fail", "Network connection timed out while contacting Google Drive.")
    shot("failure")
    fail_dlg = win.findChild(QObject, "cliSyncFailureDialog")
    if fail_dlg is not None:
        QMetaObject.invokeMethod(fail_dlg, "close")
    _wait_ms(160)

    # 存档冲突决策弹窗
    now = time.time()
    vm.conflictPrompt.emit(
        "shot-conflict",
        "Summer Pockets",
        [
            {"rel_path": "save01.dat", "local_mtime": now - 300, "remote_mtime": now - 86400 * 2},
            {"rel_path": "system/config.ini", "local_mtime": now - 7200, "remote_mtime": now - 86400 * 5},
        ],
    )
    shot("conflict")
    conflict_dlg = win.findChild(QObject, "savedataConflictDialog")
    if conflict_dlg is not None:
        QMetaObject.invokeMethod(conflict_dlg, "close")
    _wait_ms(160)

    vm._set_active(False)
    win.close()
    if warnings:
        print("QML_WARNINGS:", "\n".join(warnings), file=sys.stderr)
        return 2
    return 0


def _capture_p44(
    main_win: QQuickWindow,
    theme_ctrl,
    singletons: dict,
    out_dir: Path,
) -> None:
    nav: NavigationModel = singletons["NavigationModel"]
    prefixes: PrefixesViewModel = singletons["Prefixes"]
    prefix_editor: PrefixEditorModel = singletons["PrefixEditor"]
    runners: RunnersViewModel = singletons["Runners"]

    out_dir.mkdir(parents=True, exist_ok=True)
    theme_ctrl.set_reduce_motion(True)

    # Prefix 页（含右侧检查器）深/浅色
    nav.activate("prefixes")
    _wait_ms(260)
    prefixes.select("proton-ge")
    inspector = main_win.findChild(QObject, "prefixInspectorDrawer")
    if inspector is not None:
        QMetaObject.invokeMethod(inspector, "open")
    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(260)
        main_win.grabWindow().save(str(out_dir / f"{mode}-prefixes-inspector.png"))

    # PrefixEditorSheet 创建模式（深/浅色）
    prefix_editor.openCreate()
    prefix_editor.set_name("mahoyo-prefix")
    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(260)
        main_win.grabWindow().save(str(out_dir / f"{mode}-prefix-editor-create.png"))
    prefix_editor.cancel()
    _wait_ms(160)

    # PrefixEditorSheet 编辑模式（深/浅色）
    prefix_editor.openEdit("wine-vn")
    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(260)
        main_win.grabWindow().save(str(out_dir / f"{mode}-prefix-editor-edit.png"))
    prefix_editor.cancel()
    _wait_ms(160)
    if inspector is not None:
        QMetaObject.invokeMethod(inspector, "close")
        _wait_ms(160)

    # Runner 页 Wine 与 Proton（深/浅色）
    nav.activate("runners")
    _wait_ms(260)
    for rtype in ("wine", "proton"):
        runners.set_runner_type(rtype)
        runners.select("wine-10.0-amd64" if rtype == "wine" else "GE-Proton9-20")
        for mode in ("dark", "light"):
            theme_ctrl.set_mode(mode)
            _wait_ms(240)
            main_win.grabWindow().save(str(out_dir / f"{mode}-runners-{rtype}.png"))

    # RunnerDownloadSheet 加载中与版本列表（离线拦截网络线程，直接模拟状态）
    runners.set_runner_type("wine")
    dl = runners.download
    dl._runner_type = "wine"
    dl.runnerTypeChanged.emit()
    dl._page = 1
    dl.pageChanged.emit()
    dl._loading = True
    dl.loadingChanged.emit()
    dl._error = ""
    dl.errorChanged.emit()
    dl._items = []
    dl.itemsChanged.emit()
    dl._set_visible(True)
    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(220)
        main_win.grabWindow().save(str(out_dir / f"{mode}-runner-download-loading.png"))

    dl._loading = False
    dl.loadingChanged.emit()
    dl._items = [
        {"label": "10.0 (amd64)", "tag": "10.0", "arch": "amd64", "release": {"tag": "10.0", "has_amd64": True, "has_wow64": True}},
        {"label": "10.0 (wow64)", "tag": "10.0", "arch": "wow64", "release": {"tag": "10.0", "has_amd64": True, "has_wow64": True}},
        {"label": "9.21 (amd64)", "tag": "9.21", "arch": "amd64", "release": {"tag": "9.21", "has_amd64": True, "has_wow64": True}},
    ]
    dl.itemsChanged.emit()
    dl._can_next = True
    dl.paginationChanged.emit()
    dl.select(0)
    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(220)
        main_win.grabWindow().save(str(out_dir / f"{mode}-runner-download-list.png"))
    dl.cancel()
    _wait_ms(160)


def _capture_p45(
    main_win: QQuickWindow,
    theme_ctrl,
    singletons: dict,
    out_dir: Path,
) -> None:
    nav: NavigationModel = singletons["NavigationModel"]
    stats: StatsViewModel = singletons["Stats"]
    entries: TrackingEntriesViewModel = singletons["TrackingEntries"]

    out_dir.mkdir(parents=True, exist_ok=True)
    theme_ctrl.set_reduce_motion(True)

    pm = GameProcessManager.get_instance()
    saved_active = dict(pm.active_runners)
    pm.active_runners.clear()
    pm.game_stopped.emit("Summer Pockets")

    try:
        nav.activate("statistics")
        _wait_ms(260)
        seg = main_win.findChild(QObject, "statsSegmented")

        # 视图一：Individual App 深/浅色
        stats.selectApp(0)
        if seg is not None:
            seg.activated.emit(0)
        for mode in ("dark", "light"):
            theme_ctrl.set_mode(mode)
            _wait_ms(260)
            main_win.grabWindow().save(str(out_dir / f"{mode}-stats-individual.png"))

        # 视图二：Global Summary 深/浅色
        stats.setTimeframe("last7")
        if seg is not None:
            seg.activated.emit(1)
        for mode in ("dark", "light"):
            theme_ctrl.set_mode(mode)
            _wait_ms(260)
            main_win.grabWindow().save(str(out_dir / f"{mode}-stats-global.png"))

        # 视图三：Log Files 深/浅色
        if seg is not None:
            seg.activated.emit(2)
        _wait_ms(200)
        entries.select(0)
        for mode in ("dark", "light"):
            theme_ctrl.set_mode(mode)
            _wait_ms(260)
            main_win.grabWindow().save(str(out_dir / f"{mode}-stats-entries.png"))

        # 单条编辑弹窗（深/浅色）
        entries.openEdit(0)
        for mode in ("dark", "light"):
            theme_ctrl.set_mode(mode)
            _wait_ms(240)
            main_win.grabWindow().save(str(out_dir / f"{mode}-tracking-entry-edit.png"))
        entries.form.cancel()
        _wait_ms(160)

        # 切回 library 页确认切换卸载无报错与警告
        nav.activate("library")
        _wait_ms(200)
    finally:
        pm.active_runners.update(saved_active)
        if saved_active:
            pm.game_started.emit("Summer Pockets")


def _capture_p5_zh(
    main_win: QQuickWindow,
    theme_ctrl,
    singletons: dict,
    out_dir: Path,
    accent: str,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    theme_ctrl.set_reduce_motion(True)
    theme_ctrl.set_accent(accent)

    app_settings: AppSettingsModel = singletons["AppSettings"]
    lib_vm: LibraryViewModel = singletons["LibraryViewModel"]
    game_editor: GameEditorViewModel = singletons["GameEditor"]

    app_settings.setLanguage("zh_CN")
    _wait_ms(260)

    QTest.qWaitForWindowExposed(main_win)
    main_win.requestActivate()
    QTest.qWaitForWindowActive(main_win)

    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(220)
        main_win.grabWindow().save(str(out_dir / f"{mode}-main.png"))

    lib_vm.set_selected_name("Summer Pockets")
    game_editor.load("Summer Pockets")
    detail = main_win.findChild(QObject, "gameDetailPage")
    if detail is not None:
        QMetaObject.invokeMethod(detail, "open")
        for mode in ("dark", "light"):
            theme_ctrl.set_mode(mode)
            _wait_ms(240)
            main_win.grabWindow().save(str(out_dir / f"{mode}-detail-hero.png"))
        QMetaObject.invokeMethod(detail, "close")
        _wait_ms(180)

    _capture_p44(main_win, theme_ctrl, singletons, out_dir)
    _capture_p45(main_win, theme_ctrl, singletons, out_dir)

    for sub in ("p46-settings", "p46-savedata"):
        subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--only",
                sub,
                "--accent",
                accent,
                "--lang",
                "zh_CN",
                "--screenshot",
                str(out_dir),
            ],
            check=True,
        )


def _capture_p8(
    main_win: QQuickWindow,
    theme_ctrl,
    singletons: dict,
    out_dir: Path,
    accent: str,
) -> None:
    lib_vm: LibraryViewModel = singletons["LibraryViewModel"]
    game_editor: GameEditorViewModel = singletons["GameEditor"]

    out_dir.mkdir(parents=True, exist_ok=True)
    theme_ctrl.set_reduce_motion(True)
    theme_ctrl.set_accent(accent)

    QTest.qWaitForWindowExposed(main_win)
    main_win.requestActivate()
    QTest.qWaitForWindowActive(main_win)
    for mode in ("light", "dark"):
        theme_ctrl.set_mode(mode)
        _wait_ms(200)
        main_win.grabWindow().save(str(out_dir / f"{mode}-main.png"))

    lib_vm.set_selected_name("Summer Pockets")
    game_editor.load("Summer Pockets")
    detail = main_win.findChild(QObject, "gameDetailPage")
    if detail is not None:
        QMetaObject.invokeMethod(detail, "open")
        for mode in ("light", "dark"):
            theme_ctrl.set_mode(mode)
            _wait_ms(220)
            main_win.grabWindow().save(str(out_dir / f"{mode}-detail-hero.png"))
        QMetaObject.invokeMethod(detail, "close")
        _wait_ms(160)

    # 展开“开发商”分组并弹出组标题右键菜单截图
    lib_vm.setGroupExpanded("tags", False)
    lib_vm.setGroupExpanded("developers", True)
    _wait_ms(200)
    nav_rail = main_win.findChild(QObject, "navRail")
    devs_menu = main_win.findChild(QObject, "sidebarDevelopersGroupContextMenu")
    if nav_rail is not None and devs_menu is not None:
        nav_rail.groupContextMenuRequested.emit("developers", {"id": "developers"}, 120, 260)
        _wait_ms(220)
        for mode in ("light", "dark"):
            theme_ctrl.set_mode(mode)
            _wait_ms(220)
            main_win.grabWindow().save(str(out_dir / f"{mode}-developers-menu.png"))
        QMetaObject.invokeMethod(devs_menu, "close")
        _wait_ms(120)


def _capture(
    main_win: QQuickWindow,
    theme_ctrl,
    singletons: dict,
    out_dir: Path,
    accent: str,
) -> None:
    lib_vm: LibraryViewModel = singletons["LibraryViewModel"]
    game_editor: GameEditorViewModel = singletons["GameEditor"]
    console: ConsoleSession = singletons["Console"]
    env_mgr: EnvVarManagerModel = singletons["EnvVarManager"]
    import_center: ImportCenterViewModel = singletons["ImportCenter"]
    win_ctrl: _MockWindowController = singletons["WindowController"]

    out_dir.mkdir(parents=True, exist_ok=True)
    theme_ctrl.set_reduce_motion(True)
    theme_ctrl.set_accent(accent)

    # 游戏库页浅色与深色截图
    QTest.qWaitForWindowExposed(main_win)
    main_win.requestActivate()
    QTest.qWaitForWindowActive(main_win)
    lib_vm.set_selected_name("Summer Pockets")
    _wait_ms(220)
    for mode in ("light", "dark"):
        theme_ctrl.set_mode(mode)
        _wait_ms(180)
        main_win.grabWindow().save(str(out_dir / f"{mode}-main.png"))

    # 滚动内容到顶栏与 Dock 下方（使用较矮窗口触发垂直滚动）
    orig_h = main_win.height()
    main_win.setHeight(600)
    _wait_ms(180)
    grid = main_win.findChild(QObject, "flatGridView")
    if grid is not None:
        grid.setProperty("contentY", 140)
    _wait_ms(200)
    for mode in ("light", "dark"):
        theme_ctrl.set_mode(mode)
        _wait_ms(180)
        main_win.grabWindow().save(str(out_dir / f"{mode}-main-scrolled.png"))
    if grid is not None:
        grid.setProperty("contentY", 0)
    main_win.setHeight(orig_h)
    _wait_ms(180)

    # 筛选 Popover 展开态
    filter_pop = main_win.findChild(QObject, "filterPopover")
    if filter_pop is not None:
        QMetaObject.invokeMethod(filter_pop, "openFromAnchor")
        for mode in ("light", "dark"):
            theme_ctrl.set_mode(mode)
            _wait_ms(200)
            main_win.grabWindow().save(str(out_dir / f"{mode}-filter-popover.png"))
        QMetaObject.invokeMethod(filter_pop, "close")
        _wait_ms(160)

    # 文件夹管理面板
    lib_vm.createFolder("Favorites")
    lib_vm.createFolder("Nakige")
    folder_sheet = main_win.findChild(QObject, "folderManagerSheet")
    if folder_sheet is not None:
        QMetaObject.invokeMethod(folder_sheet, "open")
        for mode in ("light", "dark"):
            theme_ctrl.set_mode(mode)
            _wait_ms(200)
            main_win.grabWindow().save(str(out_dir / f"{mode}-folder-manager.png"))
        QMetaObject.invokeMethod(folder_sheet, "close")
        _wait_ms(160)

    # 英雄详情页编辑态、展开中途帧、高级设置与图片管理二级面板截图
    from PySide6.QtCore import QRectF

    lib_vm.set_selected_name("Summer Pockets")
    game_editor.load("Summer Pockets")
    detail = main_win.findChild(QObject, "gameDetailPage")
    if detail is not None:
        # 展开动画中途帧（约 0.5 进度：矩形形变 + 共享封面飞行）
        theme_ctrl.set_reduce_motion(False)
        detail.setProperty("originRect", QRectF(20, 316, 184, 294))
        detail.setProperty("originCoverRect", QRectF(28, 324, 168, 240))
        QMetaObject.invokeMethod(detail, "previewTransitionAt", Q_ARG("QVariant", 0.5))
        for mode in ("light", "dark"):
            theme_ctrl.set_mode(mode)
            _wait_ms(220)
            main_win.grabWindow().save(str(out_dir / f"{mode}-detail-mid.png"))
        QMetaObject.invokeMethod(detail, "clearPreviewTransition")
        theme_ctrl.set_reduce_motion(True)

        QMetaObject.invokeMethod(detail, "open")
        for mode in ("light", "dark"):
            theme_ctrl.set_mode(mode)
            _wait_ms(240)
            main_win.grabWindow().save(str(out_dir / f"{mode}-detail-hero.png"))

        # 高级设置二级面板（深色 + 浅色）
        game_editor.openAdvanced()
        for mode in ("dark", "light"):
            theme_ctrl.set_mode(mode)
            _wait_ms(320)
            main_win.grabWindow().save(str(out_dir / f"{mode}-advanced-settings.png"))
        game_editor.closeSubpage()
        _wait_ms(320)

        # 图片管理二级面板（注入样例候选项，深色 + 浅色）
        game_editor.openImages()
        img_a = Path(_TEMP_HOME) / "cand_a.png"
        img_b = Path(_TEMP_HOME) / "cand_b.png"
        _make_cover_png(img_a, "#1B9CFC", "#3B3B98")
        _make_cover_png(img_b, "#FD7272", "#B33771")
        game_editor.images._set_gallery(
            "vndb",
            [
                {
                    "key": f"vndb:{img_a}",
                    "source": "vndb",
                    "local_path": str(img_a),
                    "source_url": "",
                    "game_id": "v1",
                    "meta": "",
                },
                {
                    "key": f"vndb:{img_b}",
                    "source": "vndb",
                    "local_path": str(img_b),
                    "source_url": "",
                    "game_id": "v1",
                    "meta": "",
                },
            ],
        )
        game_editor.images.setRole(f"vndb:{img_a}", 1)
        game_editor.images.setRole(f"vndb:{img_b}", 2)
        for mode in ("dark", "light"):
            theme_ctrl.set_mode(mode)
            _wait_ms(340)
            main_win.grabWindow().save(str(out_dir / f"{mode}-image-manager.png"))
        game_editor.closeSubpage()
        _wait_ms(320)

        # 手动计时选择窗口（深色 + 浅色）
        game_editor._tracking_window_items = [
            ("Summer Pockets [Proton]", 1001),
            ("Wine System Tray", 1002),
        ]
        game_editor._tracking_windows = [t for t, _ in game_editor._tracking_window_items]
        game_editor.trackingWindowsChanged.emit()
        manual_sheet = detail.findChild(QObject, "manualTrackingSheet")
        if manual_sheet is not None:
            QMetaObject.invokeMethod(manual_sheet, "open")
            for mode in ("dark", "light"):
                theme_ctrl.set_mode(mode)
                _wait_ms(200)
                main_win.grabWindow().save(str(out_dir / f"{mode}-manual-tracking.png"))
            QMetaObject.invokeMethod(manual_sheet, "close")
            _wait_ms(120)

        QMetaObject.invokeMethod(detail, "close")
        _wait_ms(140)

    # 环境变量管理面板（深色 + 浅色）
    env_mgr.open()
    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(220)
        main_win.grabWindow().save(str(out_dir / f"{mode}-env-var-manager.png"))
    env_mgr.close()
    _wait_ms(120)

    # 导入面板（深色 + 浅色）
    sample_library = Path(_TEMP_HOME) / "sample_library"
    for title in ("Harmonia", "Starlight Diary", "Blue Hour", "Paper Moon"):
        game_dir = sample_library / title
        game_dir.mkdir(parents=True, exist_ok=True)
        (game_dir / f"{title}.exe").write_bytes(b"MZ" + b"\0" * 64)
    import_center.scanAdHocFolder(sample_library.as_uri())
    _wait_ms(600)
    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(220)
        main_win.grabWindow().save(str(out_dir / f"{mode}-import.png"))
    import_center.close()
    _wait_ms(120)

    # 通用控制台面板（深色 + 浅色）
    q = console.begin("Copying Registry Data")
    q.set_header_info("/home/user/.local/share/vn-manager/prefixes/wine-a", "/opt/wine/bin/wine")
    console._on_output("\n>>> Exporting HKCU\\Software\\Key from wine-a...")
    console._on_output("$ wine reg export HKCU\\Software\\Key Z:\\tmp\\export.reg /y")
    console._on_output("The operation completed successfully.")
    console._on_output("\n--- All tasks completed successfully ---")
    console._set_succeeded(True)
    for mode in ("dark", "light"):
        theme_ctrl.set_mode(mode)
        _wait_ms(220)
        main_win.grabWindow().save(str(out_dir / f"{mode}-console.png"))
    console.close()
    _wait_ms(120)

    _capture_p44(main_win, theme_ctrl, singletons, out_dir)
    _capture_p45(main_win, theme_ctrl, singletons, out_dir)

    # 退出确认对话框与设置/日志独立窗口
    win_ctrl.simulate_critical = True
    main_win.requestActivate()
    main_win.close()
    _wait_ms(200)
    main_win.grabWindow().save(str(out_dir / "dark-exit-dialog.png"))
    win_ctrl.set_force_close(True)

    # 离屏 OpenGL RHI 下同进程第二个 QQuickWindow 纹理会失效，用子进程分别截取设置与日志窗口
    for sub in ("settings", "logs", "p46-settings", "p46-savedata", "p47-cli-sync"):
        subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--only",
                sub,
                "--accent",
                accent,
                "--screenshot",
                str(out_dir),
            ],
            check=True,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="VN Manager QML 外壳与游戏库离屏截图工具")
    parser.add_argument(
        "--theme",
        choices=config.THEME_MODES,
        default="dark",
        help="初始主题模式",
    )
    parser.add_argument(
        "--accent",
        choices=tuple(config.THEME_ACCENTS.keys()),
        default=config.DEFAULT_THEME_ACCENT,
        help="强调色",
    )
    parser.add_argument(
        "--screenshot",
        type=Path,
        default=None,
        metavar="DIR",
        help="输出深/浅色库页、检查器、右键菜单、删除与退出对话框截图到指定目录后退出",
    )
    parser.add_argument(
        "--only",
        choices=("all", "settings", "logs", "p44", "p45", "p46-settings", "p46-savedata", "p47-cli-sync", "p5-zh", "p8"),
        default="all",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--lang",
        choices=("en", "zh_CN"),
        default="en",
        help="界面语言",
    )
    args = parser.parse_args(argv)

    if args.only == "settings":
        if args.screenshot is None:
            return 1
        return _capture_settings_only(args.screenshot, args.accent)
    if args.only == "logs":
        if args.screenshot is None:
            return 1
        return _capture_logs_only(args.screenshot, args.accent)
    if args.only == "p46-settings":
        if args.screenshot is None:
            return 1
        return _capture_p46_settings(args.screenshot, args.accent, args.lang)
    if args.only == "p46-savedata":
        if args.screenshot is None:
            return 1
        return _capture_p46_savedata(args.screenshot, args.accent, args.lang)
    if args.only == "p47-cli-sync":
        if args.screenshot is None:
            return 1
        return _capture_p47_cli_sync(args.screenshot, args.accent)

    app = QGuiApplication(sys.argv[:1])
    _seed_fake_library_data()

    singletons = _create_singletons()
    engine, theme_ctrl = create_qml_engine(
        app,
        persist_theme=False,
        singletons=singletons,
    )
    LanguageManager.get_instance(app).apply(args.lang)
    theme_ctrl.set_mode(args.theme)
    theme_ctrl.set_accent(args.accent)

    warnings: list[str] = []
    engine.warnings.connect(lambda w: warnings.extend(str(item) for item in w))

    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
    roots = engine.rootObjects()
    if not roots or not isinstance(roots[0], QQuickWindow):
        return 1

    main_win = roots[0]
    main_win.show()

    if args.screenshot is not None:
        if args.only == "p44":
            QTest.qWaitForWindowExposed(main_win)
            main_win.requestActivate()
            QTest.qWaitForWindowActive(main_win)
            theme_ctrl.set_accent(args.accent)
            _capture_p44(main_win, theme_ctrl, singletons, args.screenshot)
        elif args.only == "p45":
            QTest.qWaitForWindowExposed(main_win)
            main_win.requestActivate()
            QTest.qWaitForWindowActive(main_win)
            theme_ctrl.set_accent(args.accent)
            _capture_p45(main_win, theme_ctrl, singletons, args.screenshot)
        elif args.only == "p5-zh":
            _capture_p5_zh(main_win, theme_ctrl, singletons, args.screenshot, args.accent)
        elif args.only == "p8":
            _capture_p8(main_win, theme_ctrl, singletons, args.screenshot, args.accent)
        else:
            _capture(main_win, theme_ctrl, singletons, args.screenshot, args.accent)
        main_win.close()
        if warnings:
            print("QML_WARNINGS:", "\n".join(warnings), file=sys.stderr)
            return 2
        return 0

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
