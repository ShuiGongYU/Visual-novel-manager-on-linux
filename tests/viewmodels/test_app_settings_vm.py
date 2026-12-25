import pytest
from PySide6.QtCore import QObject, Signal

from core import config
from core.game_manager import GameManager
from core.gdrive_manager import GdriveManager
from core.platform_profile import Feature, PlatformProfile
from core.settings_manager import SettingsManager
from services import settings_service
from viewmodels.app_settings_vm import AppSettingsModel
from viewmodels.env_var_manager_vm import EnvVarManagerModel
from viewmodels.language_manager import LanguageManager


class _FakeProcessManager(QObject):
    game_started = Signal(str)
    game_stopped = Signal(str)

    def __init__(self):
        super().__init__()
        self.active_runners = {}


def _make(**kwargs):
    kwargs.setdefault("process_manager", _FakeProcessManager())
    return AppSettingsModel(**kwargs)


# 路径 -> 旧页面写入的 (顶层键, 子键, 值)
_LEGACY_LAYOUT = [
    ("font_folder", "/fonts", config.USER_CONF_FONT_FOLDER, None),
    ("gamescope_enabled", True, config.USER_CONF_GAMESCOPE_ENABLED, None),
    ("gamescope_params", "-W 1", config.USER_CONF_GAMESCOPE_PARAMS, None),
    ("rt_upscaler_enabled", True, config.USER_CONF_RT_UPSCALER_ENABLED, None),
    ("rt_upscaler_params", "--p", config.USER_CONF_RT_UPSCALER_PARAMS, None),
    ("auto_dpi_utilities", True, config.USER_CONF_AUTO_DPI_UTILITIES, None),
    ("sgdb_api_key", "key", config.USER_CONF_SGDB_API_KEY, None),
    ("name_autocomplete", "none", config.USER_CONF_NAME_AUTOCOMPLETE, None),
    ("log_to_file", True, config.USER_CONF_LOG_TO_FILE, None),
    ("log_wine", False, config.USER_CONF_LOGS_WINE, None),
    ("texthooker.enabled", True, config.USER_CONF_TEXTHOOKER, "enabled"),
    ("texthooker.path", "/t.exe", config.USER_CONF_TEXTHOOKER, "path"),
    ("timetracker.timetracking", True, config.USER_CONF_TIMETRACKER, "timetracking"),
    ("timetracker.afk_timer", 7, config.USER_CONF_TIMETRACKER, config.USER_CONF_TIMETRACKER_AFK_TIMER),
    ("timetracker.log_periodic_save", 9, config.USER_CONF_TIMETRACKER, config.USER_CONF_TIMETRACKER_PERIODIC_SAVE),
    ("timetracker.autostart", True, config.USER_CONF_TIMETRACKER, config.USER_CONF_TIMETRACKER_AUTOSTART),
    ("timetracker.sync_tracking", True, config.USER_CONF_TIMETRACKER, config.USER_CONF_TIMETRACKER_GDRIVE_SYNC),
    ("savedata_management.enabled", True, config.USER_CONF_SAVEDATA, config.USER_CONF_SAVEDATA_ENABLED),
    ("savedata_management.auto_detect_save", True, config.USER_CONF_SAVEDATA, config.USER_CONF_SAVEDATA_AUTO_DETECT),
    ("savedata_management.gdrive_all_games", True, config.USER_CONF_SAVEDATA, config.USER_CONF_SAVEDATA_GDRIVE_ALL_GAMES),
    ("emulation_management.psx_path", "/psx", config.USER_CONF_EMULATION, config.USER_CONF_EMULATION_PSX_PATH),
    ("emulation_management.switch_config", "-x", config.USER_CONF_EMULATION, config.USER_CONF_EMULATION_SWITCH_CONFIG),
    ("emulation_management.pc98_use_bundled", True, config.USER_CONF_EMULATION, config.USER_CONF_EMULATION_PC98_USE_BUNDLED),
    ("emulation_management.pc98_system_path", "/bios", config.USER_CONF_EMULATION, config.USER_CONF_EMULATION_PC98_SYSTEM_PATH),
]


@pytest.mark.parametrize("path, value, parent, child", _LEGACY_LAYOUT)
def test_set_value_writes_same_keys_as_legacy_pages(qapp, path, value, parent, child):
    model = _make()
    changed = []
    model.changed.connect(changed.append)

    model.setValue(path, value)

    stored = SettingsManager().get(parent)
    assert (stored if child is None else stored[child]) == value
    assert model.value(path) == value
    assert changed == [path]


def test_set_value_rejects_invalid_and_side_effect_keys_without_writing(qapp):
    model = _make()
    errors = []
    model.errorOccurred.connect(lambda title, text: errors.append(text))
    revisions = []
    model.revisionChanged.connect(lambda: revisions.append(model.revision))

    model.setValue("timetracker.afk_timer", 5000)
    model.setValue("gamescope_enabled", "yes")
    model.setValue("unknown.key", 1)
    model.setValue(config.USER_CONF_LOG_LEVEL, "DEBUG")
    model.setValue(config.USER_CONF_PREFIXES_PATH, "/x")

    assert len(errors) == 5
    assert SettingsManager().get(config.USER_CONF_TIMETRACKER) is None
    assert SettingsManager().get(config.USER_CONF_LOG_LEVEL) is None
    assert SettingsManager().get(config.USER_CONF_PREFIXES_PATH) is None
    # 失败也推进 revision，让控件回退
    assert revisions == [1, 2, 3, 4, 5]
    assert model.value("unknown.key") is None


def test_set_log_level_applies_side_effects(qapp, monkeypatch):
    applied = []
    monkeypatch.setattr(settings_service, "set_log_level", lambda level: applied.append(level))
    model = _make()
    errors = []
    model.errorOccurred.connect(lambda title, text: errors.append(text))

    model.setLogLevel("DEBUG")
    assert applied == ["DEBUG"]
    assert SettingsManager().get(config.USER_CONF_LOG_LEVEL) == "DEBUG"
    assert model.value(config.USER_CONF_LOG_LEVEL) == "DEBUG"

    model.setLogLevel("NOPE")
    assert len(errors) == 1
    assert applied == ["DEBUG"]


def test_set_log_to_file_toggles_file_logging_immediately(qapp, monkeypatch):
    from viewmodels import app_settings_vm

    toggled = []
    monkeypatch.setattr(app_settings_vm, "set_file_logging", lambda enabled: toggled.append(enabled))
    model = _make()

    model.setValue(config.USER_CONF_LOG_TO_FILE, False)
    model.setValue(config.USER_CONF_LOG_TO_FILE, True)
    model.setValue(config.USER_CONF_LOG_TO_FILE, "invalid")

    assert toggled == [False, True]


def test_language_applies_immediately_and_zoom_reports_restart(qapp):
    lang_mgr = LanguageManager.get_instance(qapp)
    model = _make(language_manager=lang_mgr)
    errors = []
    model.errorOccurred.connect(lambda title, text: errors.append(text))

    try:
        model.setLanguage("zh_CN")
        assert SettingsManager().get(config.USER_CONF_LANGUAGE) == "zh_CN"
        assert lang_mgr.code == "zh_CN"

        model.setLanguage("en")
        assert SettingsManager().get(config.USER_CONF_LANGUAGE) == "en"
        assert lang_mgr.code == "en"

        model.setLanguage("zh")
        assert SettingsManager().get(config.USER_CONF_LANGUAGE) == "en"

        assert model.setUiZoom(1.25) is True
        assert model.setUiZoom(1.25) is False
        assert SettingsManager().get(config.USER_CONF_UI_ZOOM) == 1.25
        assert model.setUiZoom(1.3) is False
        assert SettingsManager().get(config.USER_CONF_UI_ZOOM) == 1.25
        assert len(errors) == 2
    finally:
        lang_mgr.apply("en")


def test_gdrive_credentials_reset_service_cache_and_logout_clears_all_games(qapp, monkeypatch):
    resets = []
    monkeypatch.setattr(GdriveManager, "reset_service_cache", staticmethod(lambda: resets.append(True)))
    logout_calls = []
    monkeypatch.setattr(GdriveManager, "logout", staticmethod(lambda cid, sec: logout_calls.append((cid, sec))))
    logged_in = [True]
    monkeypatch.setattr(GdriveManager, "is_logged_in", staticmethod(lambda: logged_in[0]))

    model = _make()
    assert model.gdriveLoggedIn is True
    states = []
    model.gdriveLoggedInChanged.connect(lambda: states.append(model.gdriveLoggedIn))

    model.setGdriveCredential("client_id", "  my-id ")
    model.setGdriveCredential("client_secret", "my-secret")
    saved = SettingsManager().get(config.USER_CONF_SAVEDATA)
    assert saved[config.USER_CONF_SAVEDATA_GDRIVE_CLIENT_ID] == "my-id"
    assert saved[config.USER_CONF_SAVEDATA_GDRIVE_CLIENT_SECRET] == "my-secret"
    assert len(resets) == 2

    errors = []
    model.errorOccurred.connect(lambda title, text: errors.append(text))
    model.setGdriveCredential("bogus", "x")
    assert len(errors) == 1

    model.setValue("savedata_management.gdrive_all_games", True)
    logged_in[0] = False
    model.logoutGdrive()
    assert logout_calls == [("my-id", "my-secret")]
    assert SettingsManager().get(config.USER_CONF_SAVEDATA)[config.USER_CONF_SAVEDATA_GDRIVE_ALL_GAMES] is False
    assert model.gdriveLoggedIn is False
    assert states == [False]


def test_game_running_tracks_process_manager(qapp):
    pm = _FakeProcessManager()
    model = _make(process_manager=pm)
    hits = []
    model.gameRunningChanged.connect(lambda: hits.append(model.gameRunning))
    assert model.gameRunning is False

    pm.active_runners["A"] = object()
    pm.game_started.emit("A")
    assert model.gameRunning is True

    pm.active_runners["B"] = object()
    pm.game_started.emit("B")
    del pm.active_runners["A"]
    pm.game_stopped.emit("A")
    assert model.gameRunning is True

    pm.active_runners.clear()
    pm.game_stopped.emit("B")
    assert model.gameRunning is False
    assert hits == [True, False]


def test_move_directory_slot_returns_error_text_and_updates_value(qapp, tmp_path):
    model = _make()
    old = tmp_path / "old"
    new = tmp_path / "new"
    old.mkdir()
    new.mkdir()
    (old / "f.txt").write_text("x", encoding="utf-8")
    SettingsManager().set(config.USER_CONF_COVERS_PATH, str(old))

    assert model.moveDirectory(config.USER_CONF_COVERS_PATH, str(new), True) == ""
    assert (new / "f.txt").exists()
    assert model.value(config.USER_CONF_COVERS_PATH) == str(new)

    assert model.moveDirectory(config.USER_CONF_COVERS_PATH, "  ", False) != ""
    assert model.moveDirectory("font_folder", "/x", False) != ""
    assert model.value(config.USER_CONF_COVERS_PATH) == str(new)


def test_delete_covers_slot_uses_current_covers_dir(qapp, tmp_path):
    folder = tmp_path / "covers_dir_case"
    folder.mkdir()
    (folder / "a.jpg").write_bytes(b"x")
    (folder / "note.txt").write_text("x", encoding="utf-8")
    SettingsManager().set(config.USER_CONF_COVERS_PATH, str(folder))

    model = _make()
    assert model.deleteCovers() == ""
    assert [p.name for p in folder.iterdir()] == ["note.txt"]


def test_global_env_vars_toggle_and_manager_commit_cleans_games(qapp, monkeypatch):
    cleaned = []
    monkeypatch.setattr(GameManager, "cleanup_env_vars", staticmethod(lambda keys: cleaned.append(list(keys))))
    env = EnvVarManagerModel()
    model = _make(env_var_manager=env)

    first = model.globalEnvVars[0]
    assert first["checked"] is False
    assert "=" in first["text"]

    model.setGlobalEnv(first["id"], True)
    assert SettingsManager().get(config.USER_CONF_GLOBAL_VARIABLES)[first["id"]] is True
    assert model.globalEnvVars[0]["checked"] is True

    errors = []
    model.errorOccurred.connect(lambda title, text: errors.append(text))
    model.setGlobalEnv("missing", True)
    assert len(errors) == 1

    # 设置页发起的管理面板提交后写入列表并清理游戏残留变量
    model.openEnvManager()
    assert env.owner == "settings"
    env.setField(0, "key", "LANG_RENAMED")
    env.accept()
    assert cleaned and "LANG_RENAMED" in cleaned[-1]
    assert model.globalEnvVars[0]["text"].startswith("LANG_RENAMED=")

    # 其他发起方的提交不触发清理
    cleaned.clear()
    env.open()
    assert env.owner == ""
    env.accept()
    assert cleaned == []


def test_capabilities_follow_platform_profile(qapp):
    limited = PlatformProfile("test", frozenset({Feature.PREFIXES}))
    model = _make(platform=limited)
    assert model.features == {
        "wine": False,
        "gamescope": False,
        "upscaler": False,
        "prefixes": True,
        "runners": False,
    }
    assert tuple(model.zoomSteps) == settings_service.ZOOM_STEPS


def test_missing_gamescope_or_upscaler_resets_stored_enabled_flag(qapp, monkeypatch):
    monkeypatch.setattr(config, "GAMESCOPE_INSTALLED", False)
    monkeypatch.setattr(config, "RT_UPSCALING_INSTALLED", False)
    SettingsManager().set(config.USER_CONF_GAMESCOPE_ENABLED, True)
    SettingsManager().set(config.USER_CONF_RT_UPSCALER_ENABLED, True)

    _make()
    assert SettingsManager().get(config.USER_CONF_GAMESCOPE_ENABLED) is False
    assert SettingsManager().get(config.USER_CONF_RT_UPSCALER_ENABLED) is False

    monkeypatch.setattr(config, "GAMESCOPE_INSTALLED", True)
    SettingsManager().set(config.USER_CONF_GAMESCOPE_ENABLED, True)
    _make()
    assert SettingsManager().get(config.USER_CONF_GAMESCOPE_ENABLED) is True


def test_app_settings_display_tool_mutual_exclusion(qapp, monkeypatch):
    monkeypatch.setattr(config, "GAMESCOPE_INSTALLED", True)
    monkeypatch.setattr(config, "RT_UPSCALING_INSTALLED", True)
    monkeypatch.setattr("core.system_utils.SystemUtils.get_mainscreen_resolution", staticmethod(lambda: (2560, 1440)))
    SettingsManager().set(config.USER_CONF_GAMESCOPE_ENABLED, True)
    SettingsManager().set(config.USER_CONF_GAMESCOPE_PARAMS, "-W 1280 -H 720")
    SettingsManager().set(config.USER_CONF_RT_UPSCALER_ENABLED, True)
    SettingsManager().set(config.USER_CONF_RT_UPSCALER_PARAMS, "")

    model = _make()
    assert SettingsManager().get(config.USER_CONF_GAMESCOPE_ENABLED) is True
    assert SettingsManager().get(config.USER_CONF_RT_UPSCALER_ENABLED) is False

    # 切换工具时保留原工具参数，首次空参数套用全屏清晰
    model.setDisplayTool("upscaler")
    assert SettingsManager().get(config.USER_CONF_GAMESCOPE_ENABLED) is False
    assert SettingsManager().get(config.USER_CONF_RT_UPSCALER_ENABLED) is True
    assert SettingsManager().get(config.USER_CONF_GAMESCOPE_PARAMS) == "-W 1280 -H 720"
    assert SettingsManager().get(config.USER_CONF_RT_UPSCALER_PARAMS) == "-m fast -U lanczos"

    # 直接 setValue 开启另一个同样互斥
    model.setValue(config.USER_CONF_GAMESCOPE_ENABLED, True)
    assert SettingsManager().get(config.USER_CONF_GAMESCOPE_ENABLED) is True
    assert SettingsManager().get(config.USER_CONF_RT_UPSCALER_ENABLED) is False


def test_open_url_only_allows_http_schemes(qapp, monkeypatch):
    from services.desktop_service import DesktopService

    opened = []
    monkeypatch.setattr(DesktopService, "open_url", staticmethod(lambda url: opened.append(url)))
    model = _make()
    model.openUrl("https://example.com")
    model.openUrl("file:///etc/passwd")
    model.openUrl("")
    assert opened == ["https://example.com"]


def test_install_gnome_extension_and_upscaler_gui_report_results(qapp, monkeypatch):
    from core.execution_manager import ExecutionManager
    from core.timetracker.system_utils import SystemUtils as TrackerUtils

    model = _make()
    errors, infos = [], []
    model.errorOccurred.connect(lambda title, text: errors.append(title))
    model.infoRequested.connect(lambda title, text: infos.append(title))

    def _fail():
        raise RuntimeError("boom")

    monkeypatch.setattr(TrackerUtils, "install_gnome_shell_extension", staticmethod(_fail))
    model.installGnomeExtension()
    assert errors == ["GNOME Extension Installation Failed"]

    monkeypatch.setattr(TrackerUtils, "install_gnome_shell_extension", staticmethod(lambda: "/path"))
    model.installGnomeExtension()
    assert infos == ["GNOME Extension Installed"]

    def _oserror(*args, **kwargs):
        raise OSError("missing")

    monkeypatch.setattr(ExecutionManager, "run", staticmethod(_oserror))
    model.openUpscalerGui()
    assert errors[-1] == "Unable to Open GUI"
