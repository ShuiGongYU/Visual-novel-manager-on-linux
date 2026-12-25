import os
import shutil
import sys
import tempfile
from pathlib import Path

# 必须在导入任何 vnmanager 模块之前设置 HOME 与 offscreen 平台，防止 config.py 在 import 时读写 ~/.local/share/vn-manager
_SESSION_HOME = tempfile.mkdtemp(prefix="vnmanager_pytest_home_")
os.environ["HOME"] = _SESSION_HOME
os.environ["QT_QPA_PLATFORM"] = "offscreen"
# 与 launcher.py 保持一致
os.environ.setdefault("QV4_GC_TIMELIMIT", "0")

_REPO_ROOT = Path(__file__).resolve().parent.parent
_APP_DIR = _REPO_ROOT / "vnmanager"
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

import pytest
import requests
import urllib.request
from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QGuiApplication

from core import config
from core.game_manager import GameManager
from core.launchers.launcher_base_game import LauncherBaseGame
from core.log_redaction import clear_registered_secrets
from core.logging_manager import shutdown_logging
from core.prefix_manager import PrefixManager
from core.savedata_manager import SavedataManager
from core.settings_manager import SettingsManager
from core.timetracker.log_manager import LogManager


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_SESSION_HOME, ignore_errors=True)


@pytest.fixture(scope="session")
def qapp():
    """提供会话级 QGuiApplication 实例以支持 QObject/QThread/QML 测试。"""
    app = QCoreApplication.instance()
    if app is None:
        app = QGuiApplication([])
    return app


@pytest.fixture(autouse=True)
def stop_process_manager_timers(monkeypatch):
    """停止测试中创建的 GameProcessManager 轮询定时器，避免其在后续测试的事件循环里触发并被 GC 误回收。"""
    from services.game_process_manager import GameProcessManager

    created: list[GameProcessManager] = []
    original_init = GameProcessManager.__init__

    def tracked_init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        created.append(self)

    monkeypatch.setattr(GameProcessManager, "__init__", tracked_init)
    yield
    for manager in created:
        manager.monitor_timer.stop()


def _reset_singletons():
    SettingsManager._instance = None
    SettingsManager._settings = {}
    SavedataManager._instance = None
    LogManager._instance = None
    from services.managed_thread import ManagedThread
    from services.metadata.auto_match_service import AutoMatchService

    if AutoMatchService._instance is not None:
        AutoMatchService._instance.cancel()
        AutoMatchService._instance = None
    ManagedThread.shutdown_all(timeout_ms=2000)
    shutdown_logging()
    clear_registered_secrets()


@pytest.fixture(autouse=True)
def isolated_app_env(tmp_path, monkeypatch):
    """隔离所有数据目录、类缓存路径、单例状态与外部网络请求。"""
    _reset_singletons()

    data_dir = tmp_path / "vnmanager_data"
    wine_runners_dir = data_dir / "runners" / "wine"
    proton_runners_dir = tmp_path / "Steam" / "compatibilitytools.d"
    dxvk_dir = data_dir / "runners" / "dxvk"
    prefixes_dir = data_dir / "prefixes"
    covers_dir = data_dir / "covers"
    collection_covers_dir = data_dir / "collection_covers"
    log_dir = data_dir / "tracking"
    app_logs_dir = data_dir / "logs" / "app"
    game_logs_dir = data_dir / "logs" / "games"
    pc98_dir = data_dir / "emulation" / "pc98"
    pc98_system_dir = pc98_dir / "system"

    for directory in (
        data_dir,
        wine_runners_dir,
        proton_runners_dir,
        dxvk_dir,
        prefixes_dir,
        covers_dir,
        collection_covers_dir,
        log_dir,
        app_logs_dir,
        game_logs_dir,
        pc98_system_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)

    prefixes_data = data_dir / ".prefixes.json"
    games_data = data_dir / ".games.json"
    ui_settings = data_dir / ".ui.config"
    user_settings = data_dir / ".userconf.json"
    last_played = log_dir / ".last_played.json"
    gsync_metadata = data_dir / ".gsync_metadata.json"
    sources_data = data_dir / ".sources.json"
    scan_results_data = data_dir / ".scan_results.json"

    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(config, "WINE_RUNNERS_DIR", wine_runners_dir)
    monkeypatch.setattr(config, "PROTON_RUNNERS_DIR", proton_runners_dir)
    monkeypatch.setattr(config, "DXVK_DIR", dxvk_dir)
    monkeypatch.setattr(config, "PREFIXES_DIR", prefixes_dir)
    monkeypatch.setattr(config, "COVERS_DIR", covers_dir)
    monkeypatch.setattr(config, "COLLECTION_COVERS_DIR", collection_covers_dir)
    monkeypatch.setattr(config, "LOG_DIR", log_dir)
    monkeypatch.setattr(config, "APP_LOGS_DIR", app_logs_dir)
    monkeypatch.setattr(config, "GAME_LOGS_DIR", game_logs_dir)
    monkeypatch.setattr(config, "PC98_DIR", pc98_dir)
    monkeypatch.setattr(config, "PC98_SYSTEM_DIR", pc98_system_dir)
    monkeypatch.setattr(config, "PREFIXES_DATA", prefixes_data)
    monkeypatch.setattr(config, "GAMES_DATA", games_data)
    monkeypatch.setattr(config, "UI_SETTINGS", ui_settings)
    monkeypatch.setattr(config, "USER_SETTINGS", user_settings)
    monkeypatch.setattr(config, "LAST_PLAYED_METADATA", last_played)
    monkeypatch.setattr(config, "GSYNC_METADATA", gsync_metadata)
    monkeypatch.setattr(config, "SOURCES_DATA", sources_data)
    monkeypatch.setattr(config, "SCAN_RESULTS_DATA", scan_results_data)

    # 同步重定向 Manager 类上在 import 时缓存的类属性
    monkeypatch.setattr(GameManager, "GAME_FILE", games_data)
    monkeypatch.setattr(PrefixManager, "PREFIXES_FILE", prefixes_data)
    monkeypatch.setattr(PrefixManager, "DXVK_DIR", dxvk_dir)
    monkeypatch.setattr(SettingsManager, "SETTINGS_FILE", user_settings)
    monkeypatch.setattr(LauncherBaseGame, "PREFIXES_DATA", prefixes_data)
    monkeypatch.setattr(LauncherBaseGame, "GAME_DATA", games_data)

    # 默认禁止真实网络访问
    def _deny_network(*args, **kwargs):
        raise AssertionError("测试禁止发起真实网络请求")

    monkeypatch.setattr(urllib.request, "urlopen", _deny_network)
    monkeypatch.setattr(requests, "get", _deny_network)
    monkeypatch.setattr(requests, "post", _deny_network)
    monkeypatch.setattr(requests, "request", _deny_network)

    yield

    _reset_singletons()
