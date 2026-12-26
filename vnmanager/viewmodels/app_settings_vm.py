import logging
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, Signal, Slot

from core import config
from core.display_params import (
    PRESET_SHARP_FULLSCREEN,
    TOOL_GAMESCOPE,
    TOOL_OFF,
    TOOL_UPSCALER,
    resolve_active_tool,
)
from core.execution_manager import ExecutionManager
from core.game_manager import GameManager
from core.gdrive_manager import GdriveManager
from core.logging_manager import set_file_logging
from core.platform_profile import CURRENT_PLATFORM, Feature, PlatformProfile
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils
from core.timetracker.system_utils import SystemUtils as TimeTrackerSystemUtils
from services.desktop_service import DesktopService
from services.game_process_manager import GameProcessManager
from services.settings_service import ZOOM_STEPS, SettingsService
from viewmodels.display_params_bridge import DisplayParamsBridge
from viewmodels.env_var_manager_vm import EnvVarManagerModel
from viewmodels.language_manager import LanguageManager

logger = logging.getLogger(__name__)

_GDRIVE_CREDENTIAL_PATHS = {
    "client_id": f"{config.USER_CONF_SAVEDATA}.{config.USER_CONF_SAVEDATA_GDRIVE_CLIENT_ID}",
    "client_secret": f"{config.USER_CONF_SAVEDATA}.{config.USER_CONF_SAVEDATA_GDRIVE_CLIENT_SECRET}",
}
_ALL_GAMES_PATH = f"{config.USER_CONF_SAVEDATA}.{config.USER_CONF_SAVEDATA_GDRIVE_ALL_GAMES}"
_ENV_OWNER = "settings"


class AppSettingsModel(QObject):
    """设置窗口各子页共用的键值读写模型：白名单校验、专用副作用 Slot 与能力位。"""

    changed = Signal(str)
    revisionChanged = Signal()
    screenshotLocationChanged = Signal()
    gameRunningChanged = Signal()
    gdriveLoggedInChanged = Signal()
    globalEnvVarsChanged = Signal()
    globalEnvStatesChanged = Signal()
    errorOccurred = Signal(str, str)
    infoRequested = Signal(str, str)

    def __init__(
        self,
        *,
        settings: Optional[SettingsManager] = None,
        platform: PlatformProfile = CURRENT_PLATFORM,
        env_var_manager: Optional[EnvVarManagerModel] = None,
        process_manager: Optional[GameProcessManager] = None,
        language_manager: Optional[LanguageManager] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._settings_override = settings
        self._platform = platform
        self._env_var_manager = env_var_manager
        self._process_manager = process_manager or GameProcessManager.get_instance()
        self._language_manager = language_manager or LanguageManager.get_instance()

        self._revision = 0
        self._game_running = bool(self._process_manager.active_runners)
        self._gdrive_logged_in = GdriveManager.is_logged_in()
        self._global_env_vars: list[dict[str, Any]] = []
        self._global_env_states: dict[str, bool] = {}
        self._display_params = DisplayParamsBridge(parent=self)

        self._process_manager.game_started.connect(self._refresh_game_running)
        self._process_manager.game_stopped.connect(self._refresh_game_running)
        self._language_manager.languageChanged.connect(self._reload_global_env_vars)
        if self._env_var_manager is not None:
            self._env_var_manager.committed.connect(self._on_env_vars_committed)

        self._disable_missing_tools()
        self._reload_global_env_vars()

    @property
    def _settings(self) -> SettingsManager:
        # SettingsManager 是进程内单例，按需获取以便测试替换
        return self._settings_override if self._settings_override is not None else SettingsManager()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("AppSettingsModel", text)

    def _disable_missing_tools(self) -> None:
        """未安装 gamescope / linux-rt-upscaler 时把遗留的启用状态关掉，同时规整旧的双开状态。"""
        gs_on = bool(SettingsService.read(self._settings, config.USER_CONF_GAMESCOPE_ENABLED))
        up_on = bool(SettingsService.read(self._settings, config.USER_CONF_RT_UPSCALER_ENABLED))
        active = resolve_active_tool(
            gs_on,
            up_on,
            gamescope_available=bool(config.GAMESCOPE_INSTALLED),
            upscaler_available=bool(config.RT_UPSCALING_INSTALLED),
        )
        next_gs = active == TOOL_GAMESCOPE
        next_up = active == TOOL_UPSCALER
        if gs_on != next_gs:
            SettingsService.write(self._settings, config.USER_CONF_GAMESCOPE_ENABLED, next_gs)
        if up_on != next_up:
            SettingsService.write(self._settings, config.USER_CONF_RT_UPSCALER_ENABLED, next_up)

    def _bump(self, path: str) -> None:
        self._revision += 1
        self.revisionChanged.emit()
        self.changed.emit(path)
        if path == config.USER_CONF_SCREENSHOT_LOCATION:
            self.screenshotLocationChanged.emit()

    def get_screenshot_location(self) -> str:
        return str(SettingsService.read(self._settings, config.USER_CONF_SCREENSHOT_LOCATION))

    def set_screenshot_location(self, location: str) -> None:
        self.setValue(config.USER_CONF_SCREENSHOT_LOCATION, str(location))

    screenshotLocation = Property(
        str,
        get_screenshot_location,
        set_screenshot_location,
        notify=screenshotLocationChanged,
    )

    def get_revision(self) -> int:
        return self._revision

    # 页面绑定读取 value() 前先读 revision，写入后借此重新求值
    revision = Property(int, get_revision, notify=revisionChanged)

    @Slot(str, result="QVariant")
    def value(self, path: str) -> Any:
        try:
            return SettingsService.read(self._settings, str(path))
        except ValueError as exc:
            logger.warning("读取未知设置键 %r: %s", path, exc)
            return None

    def get_display_params(self) -> DisplayParamsBridge:
        return self._display_params

    displayParams = Property(QObject, get_display_params, constant=True)

    @Slot(str)
    def setDisplayTool(self, tool: str) -> None:
        """二选一切换全局默认放大工具；未安装不写入，首次启用且参数为空时套用全屏清晰。"""
        tools = {
            TOOL_GAMESCOPE: (
                config.GAMESCOPE_INSTALLED, config.USER_CONF_GAMESCOPE_ENABLED, config.USER_CONF_GAMESCOPE_PARAMS
            ),
            TOOL_UPSCALER: (
                config.RT_UPSCALING_INSTALLED, config.USER_CONF_RT_UPSCALER_ENABLED, config.USER_CONF_RT_UPSCALER_PARAMS
            ),
        }
        if tool == TOOL_OFF:
            for _installed, enabled_path, _params_path in tools.values():
                self.setValue(enabled_path, False)
            return
        if tool not in tools:
            return
        installed, enabled_path, params_path = tools[tool]
        if not installed:
            return
        if not str(SettingsService.read(self._settings, params_path) or "").strip():
            preset = self._display_params.presetParams(tool, PRESET_SHARP_FULLSCREEN)
            if preset:
                self.setValue(params_path, preset)
        self.setValue(enabled_path, True)

    @Slot(str, "QVariant")
    def setValue(self, path: str, value: Any) -> None:
        path = str(path)
        extra_bump = ""
        try:
            if not SettingsService.is_plain(path):
                raise ValueError(self._tr("Setting '{}' cannot be changed directly.").format(path))
            SettingsService.write(self._settings, path, value)
        except ValueError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))
        else:
            if path == config.USER_CONF_LOG_TO_FILE:
                set_file_logging(bool(value))
            elif path == config.USER_CONF_GAMESCOPE_ENABLED and bool(value):
                if SettingsService.read(self._settings, config.USER_CONF_RT_UPSCALER_ENABLED):
                    SettingsService.write(self._settings, config.USER_CONF_RT_UPSCALER_ENABLED, False)
                    extra_bump = config.USER_CONF_RT_UPSCALER_ENABLED
            elif path == config.USER_CONF_RT_UPSCALER_ENABLED and bool(value):
                if SettingsService.read(self._settings, config.USER_CONF_GAMESCOPE_ENABLED):
                    SettingsService.write(self._settings, config.USER_CONF_GAMESCOPE_ENABLED, False)
                    extra_bump = config.USER_CONF_GAMESCOPE_ENABLED
        # 校验失败也通知，让已输入的控件回退到存储值
        self._bump(path)
        if extra_bump:
            self._bump(extra_bump)

    @Slot(str)
    def revert(self, path: str) -> None:
        """丢弃控件里未提交的输入，让绑定回到存储值。"""
        self._bump(str(path))

    def get_game_running(self) -> bool:
        return self._game_running

    gameRunning = Property(bool, get_game_running, notify=gameRunningChanged)

    def _refresh_game_running(self, *_args) -> None:
        running = bool(self._process_manager.active_runners)
        if running != self._game_running:
            self._game_running = running
            self.gameRunningChanged.emit()

    def get_gdrive_logged_in(self) -> bool:
        return self._gdrive_logged_in

    gdriveLoggedIn = Property(bool, get_gdrive_logged_in, notify=gdriveLoggedInChanged)

    @Slot()
    def refreshGdrive(self) -> None:
        logged_in = GdriveManager.is_logged_in()
        if logged_in != self._gdrive_logged_in:
            self._gdrive_logged_in = logged_in
            self.gdriveLoggedInChanged.emit()

    def get_features(self) -> dict[str, bool]:
        platform = self._platform
        return {
            "wine": platform.supports(Feature.WINE_CONFIGURATION),
            "gamescope": platform.supports(Feature.GAMESCOPE),
            "upscaler": platform.supports(Feature.RT_UPSCALER),
            "prefixes": platform.supports(Feature.PREFIXES),
            "runners": platform.supports(Feature.RUNNERS),
        }

    features = Property("QVariantMap", get_features, constant=True)

    def get_is_gnome(self) -> bool:
        return SystemUtils.is_gnome_desktop()

    isGnome = Property(bool, get_is_gnome, constant=True)

    def get_is_flatpak(self) -> bool:
        return SystemUtils.get_runtime_type() == "flatpak"

    isFlatpak = Property(bool, get_is_flatpak, constant=True)

    def get_gamescope_installed(self) -> bool:
        return bool(config.GAMESCOPE_INSTALLED)

    gamescopeInstalled = Property(bool, get_gamescope_installed, constant=True)

    def get_upscaler_installed(self) -> bool:
        return bool(config.RT_UPSCALING_INSTALLED)

    upscalerInstalled = Property(bool, get_upscaler_installed, constant=True)

    def get_gamescope_download_url(self) -> str:
        return config.GAMESCOPE_DOWNLOAD_URL

    gamescopeDownloadUrl = Property(str, get_gamescope_download_url, constant=True)

    def get_upscaler_download_url(self) -> str:
        return config.RT_UPSCALER_DOWNLOAD_URL

    upscalerDownloadUrl = Property(str, get_upscaler_download_url, constant=True)

    def get_zoom_steps(self) -> list[float]:
        return list(ZOOM_STEPS)

    zoomSteps = Property("QVariantList", get_zoom_steps, constant=True)

    def get_languages(self) -> list[dict[str, str]]:
        return [dict(lang) for lang in config.LANGUAGES]

    languages = Property("QVariantList", get_languages, constant=True)

    @staticmethod
    def _logs_root_dir() -> Path:
        return config.APP_LOGS_DIR.parent

    def get_logs_directory(self) -> str:
        return str(self._logs_root_dir())

    logsDirectory = Property(str, get_logs_directory, constant=True)

    @Slot()
    def openLogsFolder(self) -> None:
        target = self._logs_root_dir()
        try:
            target.mkdir(parents=True, exist_ok=True)
            DesktopService.browse_files(str(target))
        except (OSError, ValueError) as exc:
            logger.warning("打开日志目录失败 '%s': %s", target, exc)
            self.errorOccurred.emit(
                self._tr("Error"),
                self._tr("Failed to open logs folder:\n{}").format(exc),
            )

    @Slot(str)
    def setLogLevel(self, level: str) -> None:
        try:
            SettingsService.apply_log_level(level)
        except ValueError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))
        self._bump(config.USER_CONF_LOG_LEVEL)

    @Slot(str)
    def setLanguage(self, code: str) -> None:
        """写入语言设置并立即应用切换，无需重启。"""
        path = config.USER_CONF_LANGUAGE
        try:
            normalized = SettingsService.validate(path, code)
        except ValueError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))
            self._bump(path)
            return
        if normalized != SettingsService.read(self._settings, path):
            SettingsService.write(self._settings, path, normalized)
        self._language_manager.apply(normalized)
        self._bump(path)

    @Slot(float, result=bool)
    def setUiZoom(self, factor: float) -> bool:
        """写入界面缩放档位，返回是否发生变化（需提示重启生效）。"""
        return self._set_restart_setting(config.USER_CONF_UI_ZOOM, factor)

    def _set_restart_setting(self, path: str, value: Any) -> bool:
        try:
            normalized = SettingsService.validate(path, value)
        except ValueError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))
            self._bump(path)
            return False
        changed = normalized != SettingsService.read(self._settings, path)
        if changed:
            SettingsService.write(self._settings, path, normalized)
        self._bump(path)
        return changed

    @Slot(str, str, bool, result=str)
    def moveDirectory(self, key: str, new_path: str, move_files: bool) -> str:
        """切换目录设置并按需迁移内容，返回需要展示的错误文案，空串表示成功。"""
        key = str(key)
        error = ""
        try:
            old_path = SettingsService.read(self._settings, key)
            error = SettingsService.move_directory(key, old_path, new_path, bool(move_files))
        except ValueError as exc:
            error = str(exc)
        self._bump(key)
        return error

    @Slot(result=str)
    def deleteCovers(self) -> str:
        """清空封面目录，返回错误文案，空串表示成功。"""
        try:
            SettingsService.delete_covers(SettingsService.read(self._settings, config.USER_CONF_COVERS_PATH))
        except (ValueError, RuntimeError) as exc:
            return str(exc)
        return ""

    @Slot()
    def openUpscalerGui(self) -> None:
        try:
            ExecutionManager.run(
                [SystemUtils.get_upscaler_path("upscale-gui") or "upscale-gui"],
                SystemUtils.get_clean_env(),
                wait=False,
                detached=True,
            )
        except OSError as exc:
            logger.error("Failed to open linux-rt-upscaler GUI: %s", exc)
            self.errorOccurred.emit(
                self._tr("Unable to Open GUI"),
                self._tr("linux-rt-upscaler GUI could not be started:\n{}").format(exc),
            )

    @Slot()
    def installGnomeExtension(self) -> None:
        try:
            TimeTrackerSystemUtils.install_gnome_shell_extension()
        except RuntimeError as exc:
            logger.error("Failed to install GNOME Shell extension: %s", exc)
            self.errorOccurred.emit(
                self._tr("GNOME Extension Installation Failed"),
                self._tr("The GNOME Shell extension could not be installed:\n{}").format(exc),
            )
            return
        self.infoRequested.emit(
            self._tr("GNOME Extension Installed"),
            self._tr(
                "The VN Manager GNOME Shell extension was installed successfully. "
                "Log out and log back in to restart your GNOME session before using native Wayland tracking."
            ),
        )

    @Slot(str)
    def openUrl(self, url: str) -> None:
        url = str(url or "")
        if url.startswith(("https://", "http://")):
            DesktopService.open_url(url)
        else:
            logger.warning("拒绝打开非 http(s) 链接: %r", url)

    @Slot(str, str)
    def setGdriveCredential(self, which: str, text: str) -> None:
        path = _GDRIVE_CREDENTIAL_PATHS.get(str(which))
        if path is None:
            self.errorOccurred.emit(self._tr("Error"), self._tr("Unknown credential '{}'.").format(which))
            return
        try:
            SettingsService.write(self._settings, path, str(text or ""))
        except ValueError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))
        GdriveManager.reset_service_cache()
        self._bump(path)

    @Slot()
    def logoutGdrive(self) -> None:
        client_id = SettingsService.read(self._settings, _GDRIVE_CREDENTIAL_PATHS["client_id"])
        client_secret = SettingsService.read(self._settings, _GDRIVE_CREDENTIAL_PATHS["client_secret"])
        GdriveManager.logout(client_id, client_secret)
        SettingsService.write(self._settings, _ALL_GAMES_PATH, False)
        self._bump(_ALL_GAMES_PATH)
        self.refreshGdrive()

    def _env_variable_definitions(self) -> list[dict[str, Any]]:
        stored = self._settings.get(config.USER_CONF_ENV_VARIABLE_LIST, None)
        return stored if isinstance(stored, list) else config.ENV_VARIABLES

    def _reload_global_env_vars(self) -> None:
        stored = self._settings.get(config.USER_CONF_GLOBAL_VARIABLES, {})
        states = stored if isinstance(stored, dict) else {}
        items: list[dict[str, Any]] = []
        next_states: dict[str, bool] = {}
        for var in self._env_variable_definitions():
            if not isinstance(var, dict) or not var.get("id"):
                continue
            var_id = str(var["id"])
            checked = bool(states.get(var_id, False))
            next_states[var_id] = checked
            items.append(
                {
                    "id": var_id,
                    "name": QCoreApplication.translate("Config", str(var.get("name") or var_id)),
                    "text": f"{var.get('key', '')}={var.get('value', '')}",
                    "checked": checked,
                }
            )
        old_shape = [(it["id"], it["name"], it["text"]) for it in self._global_env_vars]
        new_shape = [(it["id"], it["name"], it["text"]) for it in items]
        self._global_env_vars = items
        states_changed = next_states != self._global_env_states
        self._global_env_states = next_states
        # 仅定义变化时通知重建列表，避免单纯勾选导致 Repeater 销毁重建复选框
        if new_shape != old_shape:
            self.globalEnvVarsChanged.emit()
        if states_changed or new_shape != old_shape:
            self.globalEnvStatesChanged.emit()

    def get_global_env_vars(self) -> list[dict[str, Any]]:
        return list(self._global_env_vars)

    globalEnvVars = Property("QVariantList", get_global_env_vars, notify=globalEnvVarsChanged)

    def get_global_env_states(self) -> dict[str, bool]:
        return dict(self._global_env_states)

    globalEnvStates = Property("QVariantMap", get_global_env_states, notify=globalEnvStatesChanged)

    @Slot(str, bool)
    def setGlobalEnv(self, var_id: str, checked: bool) -> None:
        var_id = str(var_id)
        if var_id not in {item["id"] for item in self._global_env_vars}:
            self.errorOccurred.emit(self._tr("Error"), self._tr("Unknown environment variable '{}'.").format(var_id))
            return
        next_checked = bool(checked)
        stored = self._settings.get(config.USER_CONF_GLOBAL_VARIABLES, {})
        states = dict(stored) if isinstance(stored, dict) else {}
        states[var_id] = next_checked
        self._settings.set(config.USER_CONF_GLOBAL_VARIABLES, states)
        self._global_env_states[var_id] = next_checked
        for item in self._global_env_vars:
            if item["id"] == var_id:
                item["checked"] = next_checked
                break
        self.globalEnvStatesChanged.emit()

    @Slot()
    def openEnvManager(self) -> None:
        if self._env_var_manager is not None:
            self._env_var_manager.openFor(_ENV_OWNER)

    def _on_env_vars_committed(self, new_vars: list, _states: dict) -> None:
        if self._env_var_manager is None or self._env_var_manager.owner != _ENV_OWNER:
            return
        GameManager.cleanup_env_vars([var["key"] for var in new_vars])
        self._reload_global_env_vars()
