import copy
import json
import logging
import os
import urllib.parse
from typing import Any, Optional

from PySide6.QtCore import (
    QCoreApplication,
    QObject,
    QTimer,
    QUrl,
    Property,
    Signal,
    Slot,
)

from core import config
from core.display_params import (
    PRESET_SHARP_FULLSCREEN,
    TOOL_GAMESCOPE,
    TOOL_OFF,
    TOOL_UPSCALER,
    resolve_active_tool,
)
from core.game_manager import GameManager
from core.metadata.user_overrides import is_auto_named_by_path
from core.model.game_card import GameCard, SavedataConfig
from core.platform_profile import CURRENT_PLATFORM, Feature, PlatformProfile
from core.prefix_manager import PrefixManager
from core.savedata_manager import SavedataManager
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils
from core.timetracker.system_utils import SystemUtils as TrackerSystemUtils
from services.game_metadata_service import GameMetadataService
from services.game_process_manager import GameProcessManager
from services.game_session_service import GameSessionService
from services.savedata_management_service import SavedataManagementService
from viewmodels.advanced_settings_vm import AdvancedSettingsModel
from viewmodels.console_vm import ConsoleSession
from viewmodels.display_params_bridge import DisplayParamsBridge
from viewmodels.env_var_manager_vm import EnvVarManagerModel
from viewmodels.game_events import GameEvents
from viewmodels.image_manager_vm import ImageManagerModel
from viewmodels.language_manager import LanguageManager
from viewmodels.name_suggestions import NameSuggestionProvider
from viewmodels.prefix_editor_vm import PrefixEditorModel

logger = logging.getLogger(__name__)


class GameEditorViewModel(QObject):
    """游戏检查器视图模型：编辑与新建双模式、600ms 自动保存、补全与元数据拉取联动。"""

    modeChanged = Signal()
    originalNameChanged = Signal()
    isRunningChanged = Signal()
    nameChanged = Signal()
    pathChanged = Signal()
    prefixChanged = Signal()
    metadataIdChanged = Signal()
    gdriveChanged = Signal()
    gamescopeEnabledChanged = Signal()
    gamescopeParamsChanged = Signal()
    upscalerEnabledChanged = Signal()
    upscalerParamsChanged = Signal()
    prefixesChanged = Signal()
    missingPrefixChanged = Signal()
    envVarsChanged = Signal()
    envVarStatesChanged = Signal()
    savedataChanged = Signal()
    mediaChanged = Signal()
    statusTextChanged = Signal()
    subpageChanged = Signal()
    trackingWindowsChanged = Signal()
    wineOnlyChanged = Signal()

    saved = Signal(str, str)
    deleted = Signal(str)
    errorOccurred = Signal(str, str)
    infoRequested = Signal(str, str)
    prefixChangeWarning = Signal(str, str)
    toastRequested = Signal(str, str)
    createFinished = Signal(str)
    manualTrackingRequested = Signal()
    savedataManagementRequested = Signal()
    trackingStopped = Signal(str)

    def __init__(
        self,
        *,
        events: Optional[GameEvents] = None,
        platform: PlatformProfile = CURRENT_PLATFORM,
        metadata_service: Optional[GameMetadataService] = None,
        session_service: Optional[GameSessionService] = None,
        process_manager: Optional[GameProcessManager] = None,
        console: Optional[ConsoleSession] = None,
        env_var_manager: Optional[EnvVarManagerModel] = None,
        prefix_editor: Optional[PrefixEditorModel] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._events: Optional[GameEvents] = None
        self._platform = platform
        self._metadata_service = metadata_service or GameMetadataService.get_instance()
        self._session = session_service or GameSessionService.get_instance()
        self._process_mgr = process_manager or GameProcessManager.get_instance()
        self._console = console
        self._env_var_manager = env_var_manager
        self._prefix_editor = prefix_editor
        self._awaiting_env_manager = False
        self._awaiting_create_prefix: Optional[tuple[str, str]] = None
        self._env_pending_active_vars: dict[str, str] = {}

        if self._env_var_manager is not None:
            self._env_var_manager.committed.connect(self._on_env_vars_committed)
        if self._prefix_editor is not None:
            self._prefix_editor.prefixCreated.connect(self._on_prefix_created)
            self._prefix_editor.cancelled.connect(self._on_prefix_create_cancelled)

        self._mode = ""
        self._original_name = ""
        self._is_running = False
        self._current_card: Optional[GameCard] = None
        self._create_mode_defaults: Optional[dict[str, str]] = None
        self._pending_source_ids: dict[str, str] = {}

        self._name = ""
        self._path = ""
        self._prefix = ""
        self._metadata_id = ""
        self._gdrive = False
        self._gamescope_enabled = False
        self._gamescope_params = ""
        self._upscaler_enabled = False
        self._upscaler_params = ""

        self._all_prefixes: dict[str, dict[str, Any]] = {}
        self._prefixes: list[dict[str, str]] = []
        self._missing_prefix = ""
        self._env_vars: list[dict[str, Any]] = []
        self._env_var_states: dict[str, bool] = {}
        self._status_text = ""

        self._loading = False
        self._autosave_in_progress = False
        self._text_edit_pending = False
        self._text_edit_active = False

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(600)
        self._autosave_timer.timeout.connect(self._autosave)

        self._name_suggestions = NameSuggestionProvider(
            source=self._configured_autocomplete_source(),
            parent=self,
        )
        self._name_suggestions.apiKeyMissing.connect(self._on_suggestion_api_key_missing)

        self._subpage = ""
        self._wine_only = False
        self._tracking_windows: list[str] = []
        self._tracking_window_items: list[tuple[str, Any]] = []

        self._advanced = AdvancedSettingsModel(
            platform=platform,
            console=console,
            on_text_edited=self.textEdited,
            on_editing_finished=self.editingFinished,
            on_changed=self._schedule_autosave,
            card_probe=self._probe_card_for_advanced,
            parent=self,
        )
        self._advanced.errorOccurred.connect(self.errorOccurred)
        self._advanced.infoRequested.connect(self.infoRequested)

        self._images = ImageManagerModel(
            card_getter=lambda: self._current_card,
            parent=self,
        )
        self._images.errorOccurred.connect(self.errorOccurred)
        self._images.saved.connect(self._on_images_saved)
        self._display_params = DisplayParamsBridge(parent=self)

        self._metadata_service.metadata_updated.connect(self._on_metadata_updated)
        self._process_mgr.game_started.connect(self._on_game_started)
        self._process_mgr.game_stopped.connect(self._on_game_stopped)
        self.set_events(events)
        LanguageManager.get_instance().languageChanged.connect(self._on_language_changed)

    def _on_language_changed(self) -> None:
        if self._mode in ("edit", "create"):
            prefix_type = self._all_prefixes.get(self._prefix, {}).get("type", "wine")
            self._rebuild_env_vars(prefix_type, self._collect_checked_env_vars())
            self.savedataChanged.emit()

    def set_events(self, events: Optional[GameEvents]) -> None:
        if self._events is not None:
            try:
                self._events.gamesChanged.disconnect(self._reload_card_snapshot)
            except (RuntimeError, TypeError):
                pass
        self._events = events
        if events is not None:
            events.gamesChanged.connect(self._reload_card_snapshot)

    def _reload_card_snapshot(self) -> None:
        # 外部窗口可能改了表单外字段，同步最新磁盘快照与高级设置子模型
        if self._mode != "edit" or not self._original_name:
            return
        latest = GameManager.get_game(self._original_name)
        if latest is None:
            return
        self._current_card = latest
        self._gdrive = bool(latest.gdrive)
        self.gdriveChanged.emit()
        prefix_type = self._all_prefixes.get(self._prefix, {}).get("type", "wine")
        self._advanced.load(latest, prefix_type, self._prefix)
        self.mediaChanged.emit()
        self.savedataChanged.emit()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("GameEditorViewModel", text)

    @staticmethod
    def _get_sgdb_id(metadata_id: str) -> Optional[int]:
        value = (metadata_id or "").strip().lower()
        if not value.startswith("sgdb"):
            return None
        numeric_id = value[4:].lstrip(":")
        return int(numeric_id) if numeric_id.isdigit() else None

    @staticmethod
    def _configured_autocomplete_source() -> str:
        source = SettingsManager().get(config.USER_CONF_NAME_AUTOCOMPLETE, "vndb")
        return source if source in ("vndb", "bangumi", "ymgal", "sgdb", "none") else "vndb"

    def _on_suggestion_api_key_missing(self) -> None:
        self.errorOccurred.emit(
            self._tr("No API Key"),
            self._tr("No SteamGridDB API key is set.\n\nPlease add your key in Settings."),
        )

    def _probe_card_for_advanced(self) -> Optional[GameCard]:
        if self._current_card is None:
            return None
        probe = copy.deepcopy(self._current_card)
        probe.name = self._name
        probe.path = self._path
        probe.prefix = self._prefix
        return probe

    def _on_images_saved(self, game_name: str) -> None:
        if self._mode == "edit" and self._original_name == game_name:
            updated = GameManager.get_game(game_name)
            if updated is not None:
                self._current_card = updated
                self.mediaChanged.emit()
            self.saved.emit(game_name, game_name)

    def get_advanced(self) -> AdvancedSettingsModel:
        return self._advanced

    advanced = Property(QObject, get_advanced, constant=True)

    def get_images(self) -> ImageManagerModel:
        return self._images

    images = Property(QObject, get_images, constant=True)

    def get_display_params(self) -> DisplayParamsBridge:
        return self._display_params

    displayParams = Property(QObject, get_display_params, constant=True)

    def get_subpage(self) -> str:
        return self._subpage

    def _set_subpage(self, page: str) -> None:
        val = page or ""
        if val == self._subpage:
            return
        self._subpage = val
        self.subpageChanged.emit()

    subpage = Property(str, get_subpage, notify=subpageChanged)

    def get_tracking_windows(self) -> list[str]:
        return list(self._tracking_windows)

    trackingWindows = Property(
        "QStringList", get_tracking_windows, notify=trackingWindowsChanged
    )

    def get_wine_only(self) -> bool:
        return self._wine_only

    def set_wine_only(self, value: bool) -> None:
        val = bool(value)
        if val == self._wine_only:
            return
        self._wine_only = val
        self.wineOnlyChanged.emit()
        self.refreshTrackingWindows()

    wineOnly = Property(bool, get_wine_only, set_wine_only, notify=wineOnlyChanged)

    def get_mode(self) -> str:
        return self._mode

    def _set_mode(self, mode: str) -> None:
        if mode == self._mode:
            return
        self._mode = mode
        self.modeChanged.emit()

    mode = Property(str, get_mode, notify=modeChanged)

    def get_original_name(self) -> str:
        return self._original_name

    originalName = Property(str, get_original_name, notify=originalNameChanged)

    def get_is_running(self) -> bool:
        return self._is_running

    def _set_is_running(self, running: bool) -> None:
        val = bool(running)
        if val == self._is_running:
            return
        self._is_running = val
        self.isRunningChanged.emit()

    isRunning = Property(bool, get_is_running, notify=isRunningChanged)

    def get_name(self) -> str:
        return self._name

    def set_name(self, value: str) -> None:
        val = value or ""
        if val == self._name:
            return
        self._name = val
        self.nameChanged.emit()

    name = Property(str, get_name, set_name, notify=nameChanged)

    def get_path(self) -> str:
        return self._path

    def set_path(self, value: str) -> None:
        val = value or ""
        if val == self._path:
            return
        self._path = val
        self.pathChanged.emit()

    path = Property(str, get_path, set_path, notify=pathChanged)

    def get_prefix(self) -> str:
        return self._prefix

    def set_prefix(self, value: str) -> None:
        self.setPrefix(value)

    prefix = Property(str, get_prefix, set_prefix, notify=prefixChanged)

    def get_metadata_id(self) -> str:
        return self._metadata_id

    def set_metadata_id(self, value: str) -> None:
        val = value or ""
        if val == self._metadata_id:
            return
        self._metadata_id = val
        self.metadataIdChanged.emit()

    metadataId = Property(str, get_metadata_id, set_metadata_id, notify=metadataIdChanged)

    def get_gdrive(self) -> bool:
        return self._gdrive

    def set_gdrive(self, value: bool) -> None:
        val = bool(value)
        if val == self._gdrive:
            return
        self._gdrive = val
        self.gdriveChanged.emit()
        if not self._loading:
            self._schedule_autosave()

    gdrive = Property(bool, get_gdrive, set_gdrive, notify=gdriveChanged)

    def get_gamescope_enabled(self) -> bool:
        return self._gamescope_enabled

    def set_gamescope_enabled(self, value: bool) -> None:
        val = bool(value)
        changed = False
        if val != self._gamescope_enabled:
            self._gamescope_enabled = val
            self.gamescopeEnabledChanged.emit()
            changed = True
        if val and self._upscaler_enabled:
            self._upscaler_enabled = False
            self.upscalerEnabledChanged.emit()
            changed = True
        if changed and not self._loading:
            self._schedule_autosave()

    gamescopeEnabled = Property(
        bool, get_gamescope_enabled, set_gamescope_enabled, notify=gamescopeEnabledChanged
    )

    def get_gamescope_params(self) -> str:
        return self._gamescope_params

    def set_gamescope_params(self, value: str) -> None:
        val = value or ""
        if val == self._gamescope_params:
            return
        self._gamescope_params = val
        self.gamescopeParamsChanged.emit()

    gamescopeParams = Property(
        str, get_gamescope_params, set_gamescope_params, notify=gamescopeParamsChanged
    )

    def get_upscaler_enabled(self) -> bool:
        return self._upscaler_enabled

    def set_upscaler_enabled(self, value: bool) -> None:
        val = bool(value)
        changed = False
        if val != self._upscaler_enabled:
            self._upscaler_enabled = val
            self.upscalerEnabledChanged.emit()
            changed = True
        if val and self._gamescope_enabled:
            self._gamescope_enabled = False
            self.gamescopeEnabledChanged.emit()
            changed = True
        if changed and not self._loading:
            self._schedule_autosave()

    upscalerEnabled = Property(
        bool, get_upscaler_enabled, set_upscaler_enabled, notify=upscalerEnabledChanged
    )

    def get_upscaler_params(self) -> str:
        return self._upscaler_params

    def set_upscaler_params(self, value: str) -> None:
        val = value or ""
        if val == self._upscaler_params:
            return
        self._upscaler_params = val
        self.upscalerParamsChanged.emit()

    upscalerParams = Property(
        str, get_upscaler_params, set_upscaler_params, notify=upscalerParamsChanged
    )

    @Slot(str)
    def setDisplayTool(self, tool: str) -> None:
        """二选一切换放大工具；未安装不写入，首次启用且参数为空时套用全屏清晰。"""
        if tool == TOOL_OFF:
            self.set_gamescope_enabled(False)
            self.set_upscaler_enabled(False)
        elif tool == TOOL_GAMESCOPE and config.GAMESCOPE_INSTALLED:
            if not self._gamescope_params.strip():
                self.setDisplayParams(tool, self._display_params.presetParams(tool, PRESET_SHARP_FULLSCREEN))
            self.set_gamescope_enabled(True)
        elif tool == TOOL_UPSCALER and config.RT_UPSCALING_INSTALLED:
            if not self._upscaler_params.strip():
                self.setDisplayParams(tool, self._display_params.presetParams(tool, PRESET_SHARP_FULLSCREEN))
            self.set_upscaler_enabled(True)

    @Slot(str, str)
    def setDisplayParams(self, tool: str, params: str) -> None:
        """图形控件修改参数后立即更新并触发自动保存。"""
        val = params or ""
        changed = False
        if tool == TOOL_GAMESCOPE and val != self._gamescope_params:
            self.set_gamescope_params(val)
            changed = True
        elif tool == TOOL_UPSCALER and val != self._upscaler_params:
            self.set_upscaler_params(val)
            changed = True
        if changed and not self._loading:
            self._schedule_autosave()

    def get_prefixes(self) -> list[dict[str, str]]:
        return list(self._prefixes)

    prefixes = Property("QVariantList", get_prefixes, notify=prefixesChanged)

    def get_missing_prefix(self) -> str:
        return self._missing_prefix

    def _set_missing_prefix(self, value: str) -> None:
        val = value or ""
        if val == self._missing_prefix:
            return
        self._missing_prefix = val
        self.missingPrefixChanged.emit()

    missingPrefix = Property(str, get_missing_prefix, notify=missingPrefixChanged)

    def get_env_vars(self) -> list[dict[str, Any]]:
        return list(self._env_vars)

    envVars = Property("QVariantList", get_env_vars, notify=envVarsChanged)

    def get_env_var_states(self) -> dict[str, bool]:
        return dict(self._env_var_states)

    envVarStates = Property("QVariantMap", get_env_var_states, notify=envVarStatesChanged)

    def get_savedata_summary(self) -> str:
        if self._current_card is None:
            return ""
        game_data = self._current_card.to_dict()
        game_data["path"] = self._path
        savedata_config = SavedataManager.get_savedata_config(game_data)
        if savedata_config.get("mode") == "files":
            count = sum(len(group.get("files", [])) for group in savedata_config.get("file_groups", []))
            return self._tr("{0} selected files").format(count) if count else ""
        folders = savedata_config.get("folders", [])
        excluded = sum(len(folder.get("excluded", [])) for folder in folders)
        return self._tr("{0} folders ({1} excluded)").format(len(folders), excluded) if folders else ""

    def get_savedata_visible(self) -> bool:
        savedata_settings = SettingsManager().get(config.USER_CONF_SAVEDATA, {})
        return bool(savedata_settings.get(config.USER_CONF_SAVEDATA_ENABLED, False))

    savedataSummary = Property(str, get_savedata_summary, notify=savedataChanged)
    savedataVisible = Property(bool, get_savedata_visible, notify=savedataChanged)

    def get_gamescope_available(self) -> bool:
        return bool(config.GAMESCOPE_INSTALLED)

    def get_upscaler_available(self) -> bool:
        return bool(config.RT_UPSCALING_INSTALLED)

    gamescopeAvailable = Property(bool, get_gamescope_available, notify=modeChanged)
    upscalerAvailable = Property(bool, get_upscaler_available, notify=modeChanged)

    def get_features(self) -> dict[str, bool]:
        return {
            "prefixes": self._platform.supports(Feature.PREFIXES),
            "emulation": self._platform.supports(Feature.EMULATION),
            "gamescope": self._platform.supports(Feature.GAMESCOPE),
            "upscaler": self._platform.supports(Feature.RT_UPSCALER),
            "wineConfiguration": self._platform.supports(Feature.WINE_CONFIGURATION),
            "advancedSettings": self._platform.supports(Feature.ADVANCED_SETTINGS),
        }

    features = Property("QVariantMap", get_features, constant=True)

    def get_cover_url(self) -> str:
        if self._current_card is None:
            return ""
        cover_path = SystemUtils.get_cover_path(
            self._current_card.cover_path,
            self._current_card.vndb,
        )
        return QUrl.fromLocalFile(cover_path).toString() if cover_path else ""

    def get_links(self) -> list[dict[str, str]]:
        if self._current_card is None:
            return []
        metadata = (self._current_card.vndb or "").strip()
        if not metadata:
            return []

        sgdb_id = self._get_sgdb_id(metadata)
        if sgdb_id is not None:
            return [
                {
                    "title": "SteamGridDB",
                    "url": config.SGDB_SITE_URL.format(sgdbid=sgdb_id),
                }
            ]

        jp_encoded_name = urllib.parse.quote(
            self._current_card.ogtitle or self._current_card.name or self._name
        )
        return [
            {"title": "VNDB", "url": config.VNDB_SITE_URL.format(vndbid=metadata)},
            {"title": "ErogameScape", "url": config.EGS_SITE_URL.format(jpname=jp_encoded_name)},
            {"title": "EGS_V2", "url": config.EGS_V2_SITE_URL.format(jpname=jp_encoded_name)},
        ]

    coverUrl = Property(str, get_cover_url, notify=mediaChanged)
    links = Property("QVariantList", get_links, notify=mediaChanged)

    def get_name_suggestions(self) -> NameSuggestionProvider:
        return self._name_suggestions

    nameSuggestions = Property(QObject, get_name_suggestions, constant=True)

    def get_status_text(self) -> str:
        return self._status_text

    def _set_status_text(self, text: str) -> None:
        val = text or ""
        if val == self._status_text:
            return
        self._status_text = val
        self.statusTextChanged.emit()

    statusText = Property(str, get_status_text, notify=statusTextChanged)

    def _reload_prefixes(self) -> None:
        self._all_prefixes = PrefixManager.get_all_prefixes()
        self._prefixes = [
            {"name": name, "type": str(info.get("type", "wine"))}
            for name, info in self._all_prefixes.items()
        ]
        self.prefixesChanged.emit()

    def _rebuild_env_vars(self, prefix_type: str, active_vars: dict[str, str]) -> None:
        env_vars_list = SettingsManager().get(
            config.USER_CONF_ENV_VARIABLE_LIST, config.ENV_VARIABLES
        )
        built: list[dict[str, Any]] = []
        for var in env_vars_list:
            req = var.get("req")
            if req and req != prefix_type:
                continue
            raw_name = var.get("name") or var["id"]
            label = (
                QCoreApplication.translate("Config", raw_name)
                if var.get("name")
                else raw_name
            )
            built.append(
                {
                    "id": var["id"],
                    "label": label,
                    "tooltip": f"{var['key']}={var['value']}",
                    "checked": active_vars.get(var["key"]) == var["value"],
                }
            )
        self._env_vars = built
        self._env_var_states = {item["id"]: bool(item["checked"]) for item in built}
        self.envVarsChanged.emit()
        self.envVarStatesChanged.emit()

    def _collect_checked_env_vars(self) -> dict[str, str]:
        env_vars_list = SettingsManager().get(
            config.USER_CONF_ENV_VARIABLE_LIST, config.ENV_VARIABLES
        )
        checked_ids = {item["id"] for item in self._env_vars if item.get("checked")}
        collected: dict[str, str] = {}
        for var in env_vars_list:
            if var["id"] in checked_ids:
                collected[var["key"]] = var["value"]
        return collected

    def _reset_form_edit_tracking(self) -> None:
        self._autosave_timer.stop()
        self._text_edit_pending = False
        self._text_edit_active = False
        self._pending_source_ids.clear()
        self._set_status_text("")
        self._name_suggestions.set_source(self._configured_autocomplete_source())
        self._name_suggestions.clear()

    @Slot(str)
    def load(self, name: str) -> None:
        if self._mode in ("edit", "create"):
            self.flush()
        card = GameManager.get_game(name)
        if card is None:
            return

        self._reset_form_edit_tracking()
        self._loading = True
        try:
            self._current_card = card
            self._create_mode_defaults = None
            if self._original_name != card.name:
                self._original_name = card.name
                self.originalNameChanged.emit()

            self._set_is_running(self._process_mgr.is_game_running(card.name))
            self.set_name(card.name)
            self.set_path(card.path)
            self.set_metadata_id(card.vndb)
            self._gdrive = bool(getattr(card, "gdrive", False))
            self.gdriveChanged.emit()

            active_tool = resolve_active_tool(
                card.gamescope.enabled == "true",
                card.rtUpscaler.enabled == "true",
                gamescope_available=bool(config.GAMESCOPE_INSTALLED),
                upscaler_available=bool(config.RT_UPSCALING_INSTALLED),
            )
            self._gamescope_enabled = active_tool == TOOL_GAMESCOPE
            self.gamescopeEnabledChanged.emit()
            self.set_gamescope_params(card.gamescope.parameters)

            self._upscaler_enabled = active_tool == TOOL_UPSCALER
            self.upscalerEnabledChanged.emit()
            self.set_upscaler_params(card.rtUpscaler.parameters)

            self._reload_prefixes()
            if card.prefix in self._all_prefixes:
                self._prefix = card.prefix
                self._set_missing_prefix("")
            else:
                self._prefix = ""
                self._set_missing_prefix(card.prefix)
            self.prefixChanged.emit()

            prefix_type = self._all_prefixes.get(self._prefix, {}).get("type", "wine")
            self._rebuild_env_vars(prefix_type, dict(card.envvar or {}))
            self._advanced.load(card, prefix_type, self._prefix)
            self._images.close()
            self._set_subpage("")

            self._set_mode("edit")
            self.savedataChanged.emit()
            self.mediaChanged.emit()
        finally:
            self._loading = False

    @Slot()
    def startCreate(self) -> None:
        if self._mode in ("edit", "create"):
            self.flush()

        self._reset_form_edit_tracking()
        self._loading = True
        try:
            self._current_card = GameCard(name="", path="", prefix="", vndb="")
            if self._original_name != "":
                self._original_name = ""
                self.originalNameChanged.emit()
            self._set_is_running(False)

            self.set_name("")
            self.set_path("")
            self.set_metadata_id("")

            user_settings = SettingsManager()
            savedata_settings = user_settings.get(config.USER_CONF_SAVEDATA, {})
            self._gdrive = bool(
                savedata_settings.get(config.USER_CONF_SAVEDATA_ENABLED, False)
                and savedata_settings.get(config.USER_CONF_SAVEDATA_GDRIVE_ALL_GAMES, False)
            )
            self.gdriveChanged.emit()

            active_tool = resolve_active_tool(
                bool(user_settings.get(config.USER_CONF_GAMESCOPE_ENABLED, False)),
                bool(user_settings.get(config.USER_CONF_RT_UPSCALER_ENABLED, False)),
                gamescope_available=bool(config.GAMESCOPE_INSTALLED),
                upscaler_available=bool(config.RT_UPSCALING_INSTALLED),
            )
            self._gamescope_enabled = active_tool == TOOL_GAMESCOPE
            self.gamescopeEnabledChanged.emit()
            self.set_gamescope_params(
                user_settings.get(config.USER_CONF_GAMESCOPE_PARAMS, "")
            )

            self._upscaler_enabled = active_tool == TOOL_UPSCALER
            self.upscalerEnabledChanged.emit()
            self.set_upscaler_params(
                user_settings.get(config.USER_CONF_RT_UPSCALER_PARAMS, "")
            )

            self._reload_prefixes()
            self._prefix = ""
            self._set_missing_prefix("")
            self.prefixChanged.emit()

            global_env_var = user_settings.get(config.USER_CONF_GLOBAL_VARIABLES, {})
            env_vars_definitions = user_settings.get(
                config.USER_CONF_ENV_VARIABLE_LIST, config.ENV_VARIABLES
            )
            default_env_vars = {
                var["key"]: var["value"]
                for var in env_vars_definitions
                if global_env_var.get(var.get("id"))
            }
            self._create_mode_defaults = default_env_vars
            self._rebuild_env_vars("wine", default_env_vars)
            self._advanced.load(self._current_card, "wine", "")
            self._images.close()
            self._set_subpage("")

            self._set_mode("create")
            self.savedataChanged.emit()
            self.mediaChanged.emit()
        finally:
            self._loading = False

    @Slot()
    def close(self) -> None:
        if self._mode in ("edit", "create"):
            self.flush()
        self._autosave_timer.stop()
        self._text_edit_pending = False
        self._text_edit_active = False
        self._name_suggestions.clear()
        self._images.close()
        self._set_subpage("")
        self._set_status_text("")
        self._current_card = None
        self._create_mode_defaults = None
        self._awaiting_env_manager = False
        if self._original_name != "":
            self._original_name = ""
            self.originalNameChanged.emit()
        self._set_is_running(False)
        self._set_mode("")

    @Slot()
    def textEdited(self) -> None:
        if self._mode not in ("edit", "create") or self._current_card is None or self._loading:
            return
        self._text_edit_pending = True
        self._text_edit_active = True
        self._autosave_timer.stop()

    @Slot()
    def editingFinished(self) -> None:
        self._text_edit_active = False
        if self._text_edit_pending:
            self._schedule_autosave()

    def _schedule_autosave(self) -> None:
        if (
            self._mode in ("edit", "create")
            and self._current_card is not None
            and not self._loading
            and not self._autosave_in_progress
            and not self._text_edit_active
        ):
            self._autosave_timer.start()

    def _can_autosave(self) -> bool:
        if self._current_card is None or self._loading or self._autosave_in_progress:
            return False
        if not self._name.strip():
            return False
        if self._mode == "create" and (not self._path.strip() or not self._prefix):
            return False
        return self._mode in ("edit", "create")

    def _autosave(self) -> None:
        if not self._can_autosave():
            return
        self._autosave_in_progress = True
        try:
            self._perform_save()
            self._text_edit_pending = False
            self._text_edit_active = False
        finally:
            self._autosave_in_progress = False

    @Slot()
    def flush(self) -> None:
        if self._autosave_timer.isActive() or self._text_edit_pending:
            self._autosave_timer.stop()
            self._text_edit_active = False
            self._autosave()

    def _perform_save(self) -> None:
        if self._current_card is None or self._mode not in ("edit", "create"):
            return

        is_new_game = self._mode == "create"
        original_name = self._original_name
        new_name = self._name
        if not new_name.strip():
            return

        if (is_new_game or new_name != original_name) and GameManager.get_game(new_name) is not None:
            self._set_status_text(
                self._tr("A game named '{}' already exists.").format(new_name)
            )
            return

        self._set_status_text("")
        old_vndb = (self._current_card.vndb or "").strip()
        input_vndb = (self._metadata_id or "").strip()
        vndb_edited_here = input_vndb != old_vndb

        latest_json_card = None if is_new_game else GameManager.get_game(original_name)

        self._current_card.name = new_name
        self._current_card.path = self._path
        self._current_card.prefix = self._prefix or ""
        self._current_card.gdrive = bool(self._gdrive)

        cover_locked = bool(latest_json_card and "cover" in latest_json_card.meta_locks)
        if vndb_edited_here:
            self._current_card.vndb = input_vndb
            if cover_locked and latest_json_card is not None:
                self._current_card.cover_path = latest_json_card.cover_path
                self._current_card.cover_source_url = latest_json_card.cover_source_url
            else:
                logger.info(
                    "Metadata ID changed for %s. Clearing the old cover path.",
                    self._current_card.name,
                )
                self._current_card.cover_path = ""
                self._current_card.cover_source_url = ""
        elif latest_json_card is not None:
            self._current_card.vndb = latest_json_card.vndb
            self._current_card.cover_path = latest_json_card.cover_path
            self._current_card.cover_source_url = latest_json_card.cover_source_url
            if self._metadata_id != latest_json_card.vndb:
                self._metadata_id = latest_json_card.vndb
                self.metadataIdChanged.emit()
        else:
            self._current_card.vndb = input_vndb

        self._current_card.envvar = self._collect_checked_env_vars()
        self._current_card.gamescope.enabled = "true" if self._gamescope_enabled else "false"
        self._current_card.gamescope.parameters = self._gamescope_params
        self._current_card.rtUpscaler.enabled = "true" if self._upscaler_enabled else "false"
        self._current_card.rtUpscaler.parameters = self._upscaler_params
        self._advanced.write_to_card(self._current_card)

        try:
            if is_new_game:
                self._current_card.manual_name = not is_auto_named_by_path(
                    self._current_card.name, self._current_card.path
                )
                logger.debug("Creating game: %s", self._current_card.name)
                GameManager.add_game(
                    exe=self._current_card.path,
                    name=self._current_card.name,
                    prefix=self._current_card.prefix,
                    vndb=self._current_card.vndb,
                )
                GameManager.update_game(self._current_card.name, self._current_card.to_dict())
                self._create_mode_defaults = None
                self._pending_source_ids.clear()
                self._original_name = self._current_card.name
                self.originalNameChanged.emit()
                self._set_mode("edit")
            else:
                logger.debug("Updating game: %s", original_name)
                if new_name != original_name:
                    self._current_card.manual_name = True
                elif latest_json_card is not None:
                    self._current_card.manual_name = latest_json_card.manual_name
                if latest_json_card is not None:
                    self._current_card.status = latest_json_card.status
                    self._current_card.tags = list(latest_json_card.tags)
                    self._current_card.developers = list(latest_json_card.developers)
                    self._current_card.last_played = latest_json_card.last_played
                    self._current_card.detail_id = latest_json_card.detail_id
                    self._current_card.my_rating = latest_json_card.my_rating
                    self._current_card.comment = latest_json_card.comment
                    self._current_card.private_comment = latest_json_card.private_comment
                    self._current_card.notes = [dict(n) for n in latest_json_card.notes]
                    self._current_card.public_note_id = latest_json_card.public_note_id
                    self._current_card.meta_locks = dict(latest_json_card.meta_locks)
                    self._current_card.meta_field_sources = dict(latest_json_card.meta_field_sources)
                    self._current_card.meta_locked_sources = list(latest_json_card.meta_locked_sources)
                    self._current_card.ogtitle = latest_json_card.ogtitle
                    self._current_card.layout_path = latest_json_card.layout_path
                    self._current_card.layout_source_url = latest_json_card.layout_source_url
                    if "bangumi" not in self._pending_source_ids:
                        self._current_card.bangumi = latest_json_card.bangumi
                    if "ymgal" not in self._pending_source_ids:
                        self._current_card.ymgal = latest_json_card.ymgal
                self._pending_source_ids.clear()
                GameManager.update_game(original_name, self._current_card.to_dict())
                if self._original_name != self._current_card.name:
                    self._original_name = self._current_card.name
                    self.originalNameChanged.emit()
        except Exception as exc:
            logger.error("保存游戏失败: %s", exc, exc_info=True)
            self.errorOccurred.emit(self._tr("Error"), str(exc))
            return

        new_vndb = self._current_card.vndb
        sgdb_id = self._get_sgdb_id(new_vndb)
        if vndb_edited_here:
            if not is_new_game:
                self._metadata_service.discard_source_detail(self._current_card.name, {"vndb"})
            if sgdb_id is not None:
                if not self._metadata_service.fetch_sgdb_cover(self._current_card.name, sgdb_id):
                    self.errorOccurred.emit(
                        self._tr("No API Key"),
                        self._tr(
                            "No SteamGridDB API key is set.\n\nPlease add your key in Settings."
                        ),
                    )
            elif new_vndb.lower().startswith("sgdb"):
                logger.warning("Invalid SteamGridDB ID: %s", new_vndb)
            elif new_vndb:
                logger.debug("Fetching VNDB data")
                self._metadata_service.fetch_vndb(
                    self._current_card.name,
                    new_vndb,
                    self._current_card.cover_path,
                )

        self.mediaChanged.emit()
        self.savedataChanged.emit()
        self.saved.emit("" if is_new_game else original_name, self._current_card.name)
        if is_new_game:
            self.createFinished.emit(self._current_card.name)

    @Slot(str)
    def setPrefix(self, prefix_name: str) -> None:
        next_prefix = prefix_name or ""
        if not next_prefix:
            return
        if next_prefix == self._prefix and not self._missing_prefix:
            return

        savedata_enabled = self.get_savedata_visible()
        if (
            not self._loading
            and self._current_card is not None
            and self._gdrive
            and savedata_enabled
            and SavedataManager.is_savedata_inside_prefix(self._current_card.to_dict())
        ):
            self.prefixChangeWarning.emit(
                self._tr("Prefix Changed"),
                self._tr(
                    "This game's savedata lives inside its prefix, and Gdrive sync is enabled.\n\n"
                    "Your existing saves won't be deleted. But the game will create fresh saves at the new prefix location.\n\n"
                    "If you want to bring them along, use 'Copy to...' in Manage Savedata before changing the prefix, "
                    "and update the savedata sources to keep GDrive sync working.\n\n"
                    "Alternatively, remove the savedata sources so the next GDrive sync can restore their locations for the new prefix."
                ),
            )

        if next_prefix != self._prefix:
            self._prefix = next_prefix
            self.prefixChanged.emit()
        self._set_missing_prefix("")

        prefix_type = self._all_prefixes.get(next_prefix, {}).get("type", "wine")
        if self._current_card is not None:
            if self._create_mode_defaults is not None:
                # 写入游戏的变量优先于容器，同名的全局默认值需让位
                prefix_vars = self._all_prefixes.get(next_prefix, {}).get("envvar") or {}
                active_vars = {
                    k: v for k, v in self._create_mode_defaults.items() if k not in prefix_vars
                }
            else:
                active_vars = self._collect_checked_env_vars()
                self._current_card.envvar = dict(active_vars)
            self._rebuild_env_vars(prefix_type, active_vars)
        self._advanced.on_prefix_changed(prefix_type, next_prefix)

        if not self._loading:
            self._schedule_autosave()

    @Slot(str, bool)
    def setEnvVar(self, var_id: str, checked: bool) -> None:
        next_checked = bool(checked)
        changed = False
        updated: list[dict[str, Any]] = []
        for item in self._env_vars:
            if item["id"] == var_id:
                if bool(item.get("checked")) != next_checked:
                    changed = True
                entry = dict(item)
                entry["checked"] = next_checked
                updated.append(entry)
            else:
                updated.append(item)
        if not changed:
            return
        self._env_vars = updated
        self._env_var_states[var_id] = next_checked
        # 仅广播勾选映射，避免 Repeater 重建复选框吞掉动画
        self.envVarStatesChanged.emit()
        if not self._loading:
            self._schedule_autosave()

    @Slot(str, result=QUrl)
    def folderUrlFor(self, path: str) -> QUrl:
        """文件所在目录；目录失效时取最近的有效上级，非绝对路径返回空。"""
        if not os.path.isabs(path):
            return QUrl()
        folder = os.path.dirname(path)
        while not os.path.isdir(folder):
            folder = os.path.dirname(folder)
        return QUrl.fromLocalFile(folder)

    @Slot(str)
    def setPathFromUrl(self, file_url: str) -> None:
        local = QUrl(file_url).toLocalFile() or (file_url or "")
        if not local:
            return
        self.set_path(local)
        if not self._loading:
            self._schedule_autosave()

    @Slot(int)
    def applySuggestion(self, index: int) -> None:
        items = self._name_suggestions.get_results()
        if index < 0 or index >= len(items):
            return
        chosen = items[index]
        data = chosen.get("data") or {}
        source = self._name_suggestions.get_source()
        if source == "sgdb":
            title = str(data.get("name") or chosen.get("title") or "")
            raw_id = data.get("id")
            meta_id = f"sgdb{raw_id}" if raw_id is not None else ""
        elif source in ("bangumi", "ymgal"):
            title = str(data.get("title") or chosen.get("title") or "")
            raw_id = str(data.get("id") or chosen.get("id") or "").strip()
            if self._current_card is not None and raw_id:
                if source == "bangumi":
                    self._current_card.bangumi = raw_id
                    self._pending_source_ids["bangumi"] = raw_id
                else:
                    self._current_card.ymgal = raw_id
                    self._pending_source_ids["ymgal"] = raw_id
            meta_id = ""
        else:
            title = str(data.get("title") or chosen.get("title") or "")
            meta_id = str(data.get("id") or chosen.get("id") or "")

        self.set_name(title)
        if meta_id:
            self.set_metadata_id(meta_id)
        self._name_suggestions.clear()
        self._text_edit_active = False
        self._schedule_autosave()

    @Slot(result="QVariantMap")
    def savedataConfig(self) -> dict[str, Any]:
        if self._current_card is None:
            return {"version": 1, "mode": "folders", "folders": [], "file_groups": []}
        game_data = self._current_card.to_dict()
        game_data["path"] = self._path
        return SavedataManager.get_savedata_config(game_data)

    @Slot("QVariantMap")
    def applySavedataConfig(self, data: dict[str, Any]) -> None:
        if self._current_card is None:
            return
        normalized = dict(data or {})
        self._current_card.savedata = SavedataConfig.from_dict(normalized)
        self._current_card.savedata_path = self._current_card.savedata.primary_path()
        self.savedataChanged.emit()
        if self._mode == "edit" and self._original_name and GameManager.get_game(self._original_name):
            try:
                GameManager.update_game(self._original_name, {"savedata": normalized})
            except Exception as exc:
                self.errorOccurred.emit(self._tr("Error"), str(exc))

    @Slot(str, list, result="QVariantMap")
    def validateExclusions(self, folder_path: str, file_urls: list) -> dict[str, Any]:
        try:
            files = SavedataManagementService.relative_exclusions(folder_path, file_urls)
        except ValueError:
            return {
                "ok": False,
                "files": [],
                "error": self._tr("Excluded files must be inside the selected folder."),
            }
        return {"ok": True, "files": files, "error": ""}

    @Slot()
    def openCreatePrefix(self) -> None:
        if not self._platform.supports(Feature.PREFIXES):
            return
        self.flush()
        if self._prefix_editor is None:
            return
        self._awaiting_create_prefix = (self._mode, self._original_name)
        self._prefix_editor.openCreate()

    def _on_prefix_created(self, created_name: str) -> None:
        target = self._awaiting_create_prefix
        self._awaiting_create_prefix = None
        # 创建任务异步执行，期间检查器可能已切到别的游戏
        if target is None or target != (self._mode, self._original_name):
            return
        if not created_name:
            return
        self._reload_prefixes()
        if created_name in self._all_prefixes:
            self.setPrefix(created_name)

    def _on_prefix_create_cancelled(self) -> None:
        self._awaiting_create_prefix = None

    @Slot()
    def openSavedataManagement(self) -> None:
        if self._current_card is None:
            return
        self.flush()
        self.savedataManagementRequested.emit()

    @Slot()
    def openEnvVarManager(self) -> None:
        if self._current_card is None:
            return
        self.flush()
        if self._env_var_manager is None:
            return
        self._env_pending_active_vars = self._collect_checked_env_vars()
        self._awaiting_env_manager = True
        self._env_var_manager.open()

    def _on_env_vars_committed(
        self, new_vars: list[dict[str, Any]], _new_global_states: dict[str, bool]
    ) -> None:
        if not self._awaiting_env_manager or self._current_card is None:
            return
        self._awaiting_env_manager = False

        new_keys = [var["key"] for var in new_vars]
        GameManager.cleanup_env_vars(new_keys)

        self._current_card.envvar = {
            k: v for k, v in self._current_card.envvar.items() if k in new_keys
        }
        active_vars_for_ui = {
            k: v for k, v in self._env_pending_active_vars.items() if k in new_keys
        }

        prefix_type = self._all_prefixes.get(self._prefix, {}).get("type", "wine")
        self._rebuild_env_vars(prefix_type, active_vars_for_ui)
        self._schedule_autosave()

    @Slot()
    def openAdvanced(self) -> None:
        if self._mode != "edit" or not self._original_name:
            return
        self.flush()
        self._images.close()
        self._set_subpage("advanced")

    @Slot()
    def openImages(self) -> None:
        if self._mode != "edit" or not self._original_name:
            return
        self.flush()
        self._images.open(self._current_card)
        self._set_subpage("images")

    @Slot()
    def closeSubpage(self) -> None:
        if self._subpage == "advanced":
            self.flush()
        elif self._subpage == "images":
            self._images.close()
        self._set_subpage("")

    @Slot()
    def openManualTracking(self) -> None:
        if self._mode != "edit" or not self._original_name:
            return
        self.flush()
        card = GameManager.get_game(self._original_name)
        if card is None:
            return
        timetracker_settings = SettingsManager().get(config.USER_CONF_TIMETRACKER, {})
        tracker = self._process_mgr.get_tracker(self._original_name)
        if not tracker or not tracker.tracker:
            logger.warning("No active tracker found for %s. Creating one.", self._original_name)
            tracker = self._process_mgr.start_timetracker(
                self._original_name, card, timetracker_settings
            )
        if not tracker or not tracker.tracker:
            return

        if self._wine_only:
            self._wine_only = False
            self.wineOnlyChanged.emit()
        self.refreshTrackingWindows()
        self.manualTrackingRequested.emit()

    @Slot()
    def refreshTrackingWindows(self) -> None:
        if not self._original_name:
            self._tracking_window_items = []
            self._tracking_windows = []
            self.trackingWindowsChanged.emit()
            return
        tracker = self._process_mgr.get_tracker(self._original_name)
        if not tracker or not tracker.tracker:
            self._tracking_window_items = []
            self._tracking_windows = []
            self.trackingWindowsChanged.emit()
            return
        utils = tracker.tracker.desktop_utils
        windows = TrackerSystemUtils.get_window_list(utils, self._wine_only)
        filtered = [(title, wid) for title, wid in windows if title]
        self._tracking_window_items = filtered
        self._tracking_windows = [title for title, _wid in filtered]
        self.trackingWindowsChanged.emit()

    @Slot(int)
    def attachTracking(self, index: int) -> None:
        if not self._original_name or index < 0 or index >= len(self._tracking_window_items):
            return
        title, wid = self._tracking_window_items[index]
        self._process_mgr.start_manual_tracking(self._original_name, wid, title)

    @Slot()
    def stopTracking(self) -> None:
        if not self._original_name:
            return
        self._process_mgr.stop_tracking(self._original_name)
        self.trackingStopped.emit(self._original_name)

    @Slot()
    def toggleRun(self) -> None:
        if self._current_card is None or self._mode != "edit":
            return
        self.flush()
        game_name = self._original_name or self._current_card.name
        if not game_name:
            return
        if self._session.is_running(game_name):
            self._session.stop(game_name)
        else:
            self._session.launch(game_name)

    @Slot(str)
    def exportTo(self, file_url: str) -> None:
        if self._mode != "edit" or not self._original_name:
            return
        self.flush()
        save_path = QUrl(file_url).toLocalFile() or (file_url or "")
        if not save_path:
            return
        if not save_path.lower().endswith(".json"):
            save_path += ".json"
        try:
            json_data = GameManager.export_game(self._original_name)
            if not json_data:
                logger.error("No json data to export")
                return
            with open(save_path, "w", encoding="utf-8") as handle:
                json.dump(json_data, handle, indent=4, ensure_ascii=False)
            self.toastRequested.emit(
                self._tr("Game '{}' exported").format(self._original_name),
                "success",
            )
        except Exception as exc:
            logger.error("导出游戏 '%s' 失败: %s", self._original_name, exc)
            self.errorOccurred.emit(self._tr("Failed to export"), str(exc))

    @Slot()
    def deleteGame(self) -> None:
        if self._mode != "edit" or not self._original_name:
            return
        self.flush()
        target = self._original_name
        try:
            GameManager.delete_game(target)
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))
            return

        self.close()
        self.deleted.emit(target)

    def _on_metadata_updated(self, game_name: str) -> None:
        if self._current_card is None or self._mode != "edit" or game_name != self._original_name:
            return
        updated = GameManager.get_game(game_name)
        if updated:
            self._current_card.ogtitle = updated.ogtitle
            self._current_card.cover_path = updated.cover_path
            self._current_card.cover_source_url = updated.cover_source_url
            self._current_card.layout_path = updated.layout_path
            self._current_card.layout_source_url = updated.layout_source_url
            self._current_card.developers = list(updated.developers)
            self._current_card.detail_id = updated.detail_id
            self._current_card.meta_locks = dict(updated.meta_locks)
            self._current_card.meta_field_sources = dict(updated.meta_field_sources)
            self._current_card.meta_locked_sources = list(updated.meta_locked_sources)
            if "bangumi" not in self._pending_source_ids:
                self._current_card.bangumi = updated.bangumi
            if "ymgal" not in self._pending_source_ids:
                self._current_card.ymgal = updated.ymgal
            if not self._text_edit_active and not self._text_edit_pending:
                self._current_card.vndb = updated.vndb
                if self._metadata_id != updated.vndb:
                    self._metadata_id = updated.vndb
                    self.metadataIdChanged.emit()
        self.mediaChanged.emit()

    def _on_game_started(self, name: str) -> None:
        if self._mode == "edit" and name == self._original_name:
            self._set_is_running(True)

    def _on_game_stopped(self, name: str) -> None:
        if self._mode == "edit" and name == self._original_name:
            self._set_is_running(False)
            updated = GameManager.get_game(name)
            if updated and self._current_card is not None:
                self._current_card.status = updated.status
                self._current_card.last_played = updated.last_played
                self._current_card.savedata_path = updated.savedata_path
                self._current_card.savedata = updated.savedata
                self.savedataChanged.emit()
                self.mediaChanged.emit()
