import logging
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import (
    QCoreApplication,
    QObject,
    Property,
    Signal,
    Slot,
)

from core import config
from core.importing.bundle_parser import ConfigBundleParser
from core.launchers.launch_preflight import get_system_locales, is_locale_installed
from core.prefix_manager import PrefixManager
from core.runner_manager import RunnerManagerInterface, parse_runner_version
from core.settings_manager import SettingsManager
from services.prefix_service import PrefixService
from viewmodels.console_vm import ConsoleSession
from viewmodels.env_var_manager_vm import EnvVarManagerModel
from viewmodels.language_manager import LanguageManager

logger = logging.getLogger(__name__)


class PrefixEditorModel(QObject):
    """Prefix 创建与编辑弹窗视图模型，任务提交后通过 ConsoleSession 执行。"""

    modeChanged = Signal()
    visibleChanged = Signal()
    nameChanged = Signal()
    pathPreviewChanged = Signal()
    runnerOptionsChanged = Signal()
    runnerIndexChanged = Signal()
    readOnlyInfoChanged = Signal()
    fontsChanged = Signal()
    dpiChanged = Signal()
    waylandChanged = Signal()
    threetwopChanged = Signal()
    codecsChanged = Signal()
    codecStatesChanged = Signal()
    winetricksChanged = Signal()
    winetrickStatesChanged = Signal()
    extraTricksChanged = Signal()
    canSubmitChanged = Signal()
    errorTextChanged = Signal()
    runnerWarningChanged = Signal()
    presetOptionsChanged = Signal()
    presetIndexChanged = Signal()
    localeWarningChanged = Signal()
    envVarsChanged = Signal()
    envVarStatesChanged = Signal()

    prefixCreated = Signal(str)
    prefixRenamed = Signal(str)
    prefixesChanged = Signal()
    cancelled = Signal()
    errorOccurred = Signal(str, str)

    def __init__(
        self,
        *,
        console: Optional[ConsoleSession] = None,
        env_var_manager: Optional[EnvVarManagerModel] = None,
        before_mutation: Optional[Callable[[], None]] = None,
        games_changed: Optional[Callable[[], None]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._console = console
        self._env_var_manager = env_var_manager
        self._before_mutation = before_mutation
        self._games_changed = games_changed

        self._mode = "create"
        self._visible = False
        self._manager: Optional[PrefixManager] = None
        self._runner_map: dict[str, str] = {}
        self._download_runner_map: dict[str, dict[str, str]] = {}

        self._preset_templates: list[dict[str, Any]] = []
        self._preset_options: list[str] = []
        self._preset_index = 0

        self._name = ""
        self._path_preview = ""
        self._runner_options: list[str] = []
        self._runner_index = -1
        self._runner_label = ""
        self._type_label = ""
        self._update_date = ""

        self._fonts_checked = False
        self._fonts_configured = False
        self._font_folder = ""
        self._locale_warning = ""
        self._system_locales_loaded = False
        self._system_locales: Optional[set[str]] = None
        self._dpi = False
        self._wayland = False
        self._threetwop = False
        self._threetwop_visible = False
        self._threetwop_locked = False

        self._codecs: list[dict[str, Any]] = []
        self._codec_states: dict[str, bool] = {}
        self._winetricks: list[dict[str, Any]] = []
        self._winetrick_states: dict[str, bool] = {}
        self._extra_tricks = ""
        self._env_vars: list[dict[str, Any]] = []
        self._env_var_states: dict[str, bool] = {}
        self._awaiting_env_manager = False
        self._error_text = ""
        self._runner_warning = ""
        self._current_runner_path = ""
        LanguageManager.get_instance().languageChanged.connect(self._on_language_changed)
        if self._env_var_manager is not None:
            self._env_var_manager.committed.connect(self._on_env_vars_committed)

    def _on_language_changed(self) -> None:
        if self._mode == "edit" and self._manager is not None:
            card_date = getattr(getattr(self._manager, "card", None), "update_date", "") or ""
            next_date = str(card_date) if card_date else self._tr("Never")
            if next_date != self._update_date:
                self._update_date = next_date
                self.readOnlyInfoChanged.emit()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("PrefixEditorModel", text)

    def get_mode(self) -> str:
        return self._mode

    mode = Property(str, get_mode, notify=modeChanged)

    def get_visible(self) -> bool:
        return self._visible

    visible = Property(bool, get_visible, notify=visibleChanged)

    def get_name(self) -> str:
        return self._name

    def set_name(self, value: str) -> None:
        next_val = str(value or "")
        if next_val == self._name:
            return
        prev_valid = self.get_can_submit()
        self._name = next_val
        self.nameChanged.emit()
        self._update_path_preview()
        if self._error_text:
            self._set_error("")
        if self.get_can_submit() != prev_valid:
            self.canSubmitChanged.emit()

    name = Property(str, get_name, set_name, notify=nameChanged)

    def get_path_preview(self) -> str:
        return self._path_preview

    pathPreview = Property(str, get_path_preview, notify=pathPreviewChanged)

    def get_runner_options(self) -> list[str]:
        return list(self._runner_options)

    runnerOptions = Property("QStringList", get_runner_options, notify=runnerOptionsChanged)

    def get_runner_index(self) -> int:
        return self._runner_index

    def set_runner_index(self, index: int) -> None:
        idx = int(index)
        if idx < -1 or idx >= len(self._runner_options):
            idx = -1
        if idx == self._runner_index:
            return
        prev_valid = self.get_can_submit()
        prev_type = self._detect_selected_runner_type()
        self._runner_index = idx
        self.runnerIndexChanged.emit()
        self._update_arch_visibility()
        self._update_runner_warning()
        runner_type = self._detect_selected_runner_type()
        if runner_type != prev_type:
            self._rebuild_env_vars(runner_type, self._collect_checked_env_vars())
        if self._error_text:
            self._set_error("")
        if self.get_can_submit() != prev_valid:
            self.canSubmitChanged.emit()

    runnerIndex = Property(int, get_runner_index, set_runner_index, notify=runnerIndexChanged)

    def get_runner_warning(self) -> str:
        return self._runner_warning

    runnerDowngradeWarning = Property(str, get_runner_warning, notify=runnerWarningChanged)

    def get_preset_options(self) -> list[str]:
        return list(self._preset_options)

    presetOptions = Property("QStringList", get_preset_options, notify=presetOptionsChanged)

    def get_preset_index(self) -> int:
        return self._preset_index

    def set_preset_index(self, index: int) -> None:
        idx = int(index)
        if idx < 0 or idx >= len(self._preset_options):
            idx = 0
        if idx == self._preset_index:
            return
        self._preset_index = idx
        self.presetIndexChanged.emit()
        if self._mode == "create":
            self._apply_preset(idx)

    presetIndex = Property(int, get_preset_index, set_preset_index, notify=presetIndexChanged)

    def get_locale_warning(self) -> str:
        return self._locale_warning

    localeWarning = Property(str, get_locale_warning, notify=localeWarningChanged)

    def get_fonts_configured(self) -> bool:
        return self._fonts_configured

    fontsConfigured = Property(bool, get_fonts_configured, notify=fontsChanged)

    def get_has_font_folder(self) -> bool:
        return bool(self._font_folder)

    hasFontFolder = Property(bool, get_has_font_folder, notify=fontsChanged)

    def get_env_vars(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._env_vars]

    envVars = Property("QVariantList", get_env_vars, notify=envVarsChanged)

    def get_env_var_states(self) -> dict[str, bool]:
        return dict(self._env_var_states)

    envVarStates = Property("QVariantMap", get_env_var_states, notify=envVarStatesChanged)

    def _set_locale_warning(self, message: str) -> None:
        msg = str(message or "")
        if msg != self._locale_warning:
            self._locale_warning = msg
            self.localeWarningChanged.emit()

    def _ensure_system_locales(self) -> Optional[set[str]]:
        if not self._system_locales_loaded:
            self._system_locales = get_system_locales()
            self._system_locales_loaded = True
        return self._system_locales

    def _update_locale_warning(self) -> None:
        locales = self._ensure_system_locales()
        if not locales:
            self._set_locale_warning("")
            return
        active = self._collect_checked_env_vars()
        missing: list[str] = []
        seen: set[str] = set()
        for key in ("LC_ALL", "LANG"):
            raw = str(active.get(key, "") or "").strip()
            if not raw or raw in seen:
                continue
            if not is_locale_installed(raw, available_locales=locales):
                seen.add(raw)
                missing.append(
                    self._tr(
                        "Locale '%1' is not installed. Generate it using your distribution's tools."
                    ).replace("%1", raw)
                )
        self._set_locale_warning("\n".join(missing))

    def _detect_selected_runner_type(self) -> str:
        if self._mode == "edit" and self._manager is not None:
            return str(self._manager.type or "wine").lower()
        selected = (
            self._runner_options[self._runner_index]
            if 0 <= self._runner_index < len(self._runner_options)
            else ""
        )
        dl = self._download_runner_map.get(selected)
        if dl:
            return dl["runner_type"]
        path = self._runner_map.get(selected, "")
        return "proton" if path and (Path(path) / "proton").exists() else "wine"

    def _rebuild_env_vars(self, runner_type: str, active_env: dict[str, str]) -> None:
        definitions = SettingsManager().get(
            config.USER_CONF_ENV_VARIABLE_LIST, config.ENV_VARIABLES
        ) or []
        items: list[dict[str, Any]] = []
        states: dict[str, bool] = {}
        matched_keys: set[str] = set()
        normalized_type = str(runner_type or "wine").lower()

        for var in definitions:
            req = str(var.get("req") or "").strip().lower()
            var_id = str(var.get("id") or "")
            key = str(var.get("key") or "").strip()
            val = str(var.get("value", ""))
            if not var_id or not key:
                continue
            checked = active_env.get(key) == val
            if checked:
                matched_keys.add(key)
            # 另一类运行器专用的变量不显示也不保留
            if req and req != normalized_type:
                continue
            label = str(var.get("name") or var_id)
            if label != var_id:
                label = QCoreApplication.translate("Config", label)
            items.append({
                "id": var_id,
                "label": label,
                "key": key,
                "value": val,
                "tooltip": f"{key}={val}",
            })
            states[var_id] = checked

        # 预设或旧容器里存在定义列表之外的自定义变量时保留为勾选项
        for key, val in (active_env or {}).items():
            norm_key = str(key or "").strip()
            if not norm_key or norm_key in matched_keys:
                continue
            custom_id = f"__custom__{norm_key}"
            items.append({
                "id": custom_id,
                "label": f"{norm_key}={val}",
                "key": norm_key,
                "value": str(val),
                "tooltip": f"{norm_key}={val}",
            })
            states[custom_id] = True

        self._env_vars = items
        self._env_var_states = states
        self.envVarsChanged.emit()
        self.envVarStatesChanged.emit()
        self._update_locale_warning()

    def _collect_checked_env_vars(self) -> dict[str, str]:
        result: dict[str, str] = {}
        for item in self._env_vars:
            if self._env_var_states.get(item["id"]):
                result[item["key"]] = str(item["value"])
        return result

    def _on_env_vars_committed(
        self, _new_vars: list[dict[str, Any]], _new_global_states: dict[str, bool]
    ) -> None:
        if not self._awaiting_env_manager:
            return
        self._awaiting_env_manager = False
        current = self._collect_checked_env_vars()
        self._rebuild_env_vars(self._detect_selected_runner_type(), current)

    def _reload_presets(self) -> None:
        self._preset_templates = ConfigBundleParser.list_builtin_templates()
        self._preset_options = [self._tr("Custom")] + [
            str(tpl.get("name") or tpl.get("id") or "") for tpl in self._preset_templates
        ]
        self._preset_index = 0
        self.presetOptionsChanged.emit()
        self.presetIndexChanged.emit()

    def _apply_preset(self, index: int) -> None:
        if index <= 0 or index - 1 >= len(self._preset_templates):
            self._reset_create_fields(keep_name=True)
            return

        tpl = self._preset_templates[index - 1]
        runner_type = str(tpl.get("runner_type") or "wine").strip().lower()
        runner_name = str(tpl.get("runner_name") or "").strip()

        installed = RunnerManagerInterface.get_all_installed_runners()
        self._runner_map = dict(installed)
        self._download_runner_map = {}
        self._runner_options = list(self._runner_map.keys())
        selected_idx = -1

        if runner_name:
            if runner_name in self._runner_map:
                selected_idx = self._runner_options.index(runner_name)
            else:
                auto_suffix = self._tr("will auto-download")
                auto_label = f"{runner_name} ({auto_suffix})"
                self._runner_options.insert(0, auto_label)
                self._download_runner_map[auto_label] = {
                    "runner_type": runner_type,
                    "runner_name": runner_name,
                }
                selected_idx = 0
        elif self._runner_options:
            selected_idx = 0

        self._runner_index = selected_idx
        self.runnerOptionsChanged.emit()
        self.runnerIndexChanged.emit()

        self._font_folder = SettingsManager().get(config.USER_CONF_FONT_FOLDER, "").strip()
        self._fonts_configured = False
        self._fonts_checked = bool(tpl.get("fonts", False))
        self.fontsChanged.emit()

        self._dpi = bool(tpl.get("dpi", False))
        self.dpiChanged.emit()
        self._wayland = bool(tpl.get("wayland", False))
        self.waylandChanged.emit()

        self._threetwop_locked = False
        self._threetwop = bool(tpl.get("threetwop", False))
        self._update_arch_visibility()
        self.threetwopChanged.emit()

        codec_set = set(str(tpl.get("codecs") or "").split())
        self._codecs = [
            {"id": item["id"], "checked": item["id"] in codec_set, "locked": False}
            for item in config.CODEC_LIST
        ]
        self._codec_states = {item["id"]: bool(item["checked"]) for item in self._codecs}
        self.codecsChanged.emit()
        self.codecStatesChanged.emit()

        trick_set = set(str(tpl.get("winetricks") or "").split())
        known_ids = {item["id"] for item in config.WINETRICKS_LIST}
        extra = [t for t in str(tpl.get("winetricks") or "").split() if t not in known_ids]
        self._winetricks = [
            {"id": item["id"], "checked": item["id"] in trick_set, "locked": False}
            for item in config.WINETRICKS_LIST
        ]
        self._winetrick_states = {item["id"]: bool(item["checked"]) for item in self._winetricks}
        self.winetricksChanged.emit()
        self.winetrickStatesChanged.emit()

        self._extra_tricks = " ".join(extra)
        self.extraTricksChanged.emit()

        self._rebuild_env_vars(runner_type, dict(tpl.get("envvar") or {}))
        self._set_error("")
        self.canSubmitChanged.emit()

    def _reset_create_fields(self, *, keep_name: bool) -> None:
        self._runner_map = RunnerManagerInterface.get_all_installed_runners()
        self._download_runner_map = {}
        self._runner_options = list(self._runner_map.keys())
        self._runner_index = 0 if self._runner_options else -1
        self.runnerOptionsChanged.emit()
        self.runnerIndexChanged.emit()

        self._runner_label = ""
        self._type_label = ""
        self._update_date = ""
        self.readOnlyInfoChanged.emit()

        if not keep_name:
            self._name = ""
            self.nameChanged.emit()
            self._path_preview = ""
            self._update_path_preview()

        self._font_folder = SettingsManager().get(config.USER_CONF_FONT_FOLDER, "").strip()
        self._fonts_configured = False
        self._fonts_checked = True
        self.fontsChanged.emit()

        self._dpi = False
        self.dpiChanged.emit()
        self._wayland = False
        self.waylandChanged.emit()

        self._threetwop_locked = False
        self._threetwop = False
        self._threetwop_visible = False
        self._update_arch_visibility()
        self.threetwopChanged.emit()

        self._codecs = [
            {"id": item["id"], "checked": False, "locked": False}
            for item in config.CODEC_LIST
        ]
        self._codec_states = {item["id"]: False for item in self._codecs}
        self.codecsChanged.emit()
        self.codecStatesChanged.emit()

        self._winetricks = [
            {"id": item["id"], "checked": False, "locked": False}
            for item in config.WINETRICKS_LIST
        ]
        self._winetrick_states = {item["id"]: False for item in self._winetricks}
        self.winetricksChanged.emit()
        self.winetrickStatesChanged.emit()

        self._extra_tricks = ""
        self.extraTricksChanged.emit()
        self._rebuild_env_vars(self._detect_selected_runner_type(), {})
        self._current_runner_path = ""
        self._update_runner_warning()
        self._set_error("")
        self.canSubmitChanged.emit()

    def get_runner_label(self) -> str:
        return self._runner_label

    runnerLabel = Property(str, get_runner_label, notify=readOnlyInfoChanged)

    def get_type_label(self) -> str:
        return self._type_label

    typeLabel = Property(str, get_type_label, notify=readOnlyInfoChanged)

    def get_update_date(self) -> str:
        return self._update_date

    updateDate = Property(str, get_update_date, notify=readOnlyInfoChanged)

    def get_fonts_checked(self) -> bool:
        return self._fonts_checked

    def set_fonts_checked(self, value: bool) -> None:
        next_val = bool(value)
        if next_val == self._fonts_checked:
            return
        self._fonts_checked = next_val
        self.fontsChanged.emit()

    fontsChecked = Property(bool, get_fonts_checked, set_fonts_checked, notify=fontsChanged)

    def get_dpi(self) -> bool:
        return self._dpi

    def set_dpi(self, value: bool) -> None:
        next_val = bool(value)
        if next_val == self._dpi:
            return
        self._dpi = next_val
        self.dpiChanged.emit()

    dpi = Property(bool, get_dpi, set_dpi, notify=dpiChanged)

    def get_wayland(self) -> bool:
        return self._wayland

    def set_wayland(self, value: bool) -> None:
        next_val = bool(value)
        if next_val == self._wayland:
            return
        self._wayland = next_val
        self.waylandChanged.emit()

    wayland = Property(bool, get_wayland, set_wayland, notify=waylandChanged)

    def get_threetwop(self) -> bool:
        return self._threetwop

    def set_threetwop(self, value: bool) -> None:
        if self._threetwop_locked:
            return
        next_val = bool(value)
        if next_val == self._threetwop:
            return
        self._threetwop = next_val
        self.threetwopChanged.emit()

    threetwop = Property(bool, get_threetwop, set_threetwop, notify=threetwopChanged)

    def get_threetwop_visible(self) -> bool:
        return self._threetwop_visible

    threetwopVisible = Property(bool, get_threetwop_visible, notify=threetwopChanged)

    def get_threetwop_locked(self) -> bool:
        return self._threetwop_locked

    threetwopLocked = Property(bool, get_threetwop_locked, notify=threetwopChanged)

    def get_codecs(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._codecs]

    codecs = Property("QVariantList", get_codecs, notify=codecsChanged)

    def get_codec_states(self) -> dict[str, bool]:
        return dict(self._codec_states)

    codecStates = Property("QVariantMap", get_codec_states, notify=codecStatesChanged)

    def get_winetricks(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._winetricks]

    winetricks = Property("QVariantList", get_winetricks, notify=winetricksChanged)

    def get_winetrick_states(self) -> dict[str, bool]:
        return dict(self._winetrick_states)

    winetrickStates = Property("QVariantMap", get_winetrick_states, notify=winetrickStatesChanged)

    def get_extra_tricks(self) -> str:
        return self._extra_tricks

    def set_extra_tricks(self, value: str) -> None:
        next_val = str(value or "")
        if next_val == self._extra_tricks:
            return
        self._extra_tricks = next_val
        self.extraTricksChanged.emit()

    extraTricks = Property(str, get_extra_tricks, set_extra_tricks, notify=extraTricksChanged)

    def get_can_submit(self) -> bool:
        if not self._name.strip():
            return False
        if self._mode == "create":
            return 0 <= self._runner_index < len(self._runner_options)
        return bool(self._path_preview.strip())

    canSubmit = Property(bool, get_can_submit, notify=canSubmitChanged)

    def get_error_text(self) -> str:
        return self._error_text

    errorText = Property(str, get_error_text, notify=errorTextChanged)

    def _set_visible(self, visible: bool) -> None:
        val = bool(visible)
        if val == self._visible:
            return
        self._visible = val
        self.visibleChanged.emit()

    def _set_error(self, message: str) -> None:
        msg = str(message or "")
        if msg == self._error_text:
            return
        self._error_text = msg
        self.errorTextChanged.emit()

    def _update_path_preview(self) -> None:
        if self._mode == "create":
            base = Path(
                SettingsManager().get(config.USER_CONF_PREFIXES_PATH, config.PREFIXES_DIR)
            )
            stripped = self._name.strip()
            next_path = str(base / (stripped if stripped else "..."))
        else:
            if self._manager is None or not self._name.strip():
                return
            next_path = str(Path(self._manager.prefix_path).parent / self._name)

        if next_path != self._path_preview:
            self._path_preview = next_path
            self.pathPreviewChanged.emit()

    def _update_runner_warning(self) -> None:
        warning = ""
        if self._mode == "edit" and self._manager is not None:
            selected = (
                self._runner_options[self._runner_index]
                if 0 <= self._runner_index < len(self._runner_options)
                else ""
            )
            selected_path = self._runner_map.get(selected, "")
            if selected_path and selected_path != self._current_runner_path:
                old_ver = parse_runner_version(Path(self._current_runner_path).name)
                new_ver = parse_runner_version(Path(selected_path).name)
                if old_ver and new_ver and new_ver < old_ver:
                    warning = self._tr(
                        "Downgrading runner (%1 → %2) may cause compatibility issues with this prefix."
                    ).replace("%1", Path(self._current_runner_path).name).replace(
                        "%2", Path(selected_path).name
                    )
        if warning != self._runner_warning:
            self._runner_warning = warning
            self.runnerWarningChanged.emit()

    def _update_arch_visibility(self) -> None:
        if self._mode != "create":
            return
        selected = (
            self._runner_options[self._runner_index]
            if 0 <= self._runner_index < len(self._runner_options)
            else ""
        )
        lowered = selected.lower()
        incompatible = not lowered or "proton" in lowered or "wow64" in lowered
        next_visible = not incompatible
        next_checked = False if incompatible else self._threetwop
        if next_visible != self._threetwop_visible or next_checked != self._threetwop:
            self._threetwop_visible = next_visible
            self._threetwop = next_checked
            self.threetwopChanged.emit()

    @Slot()
    def openCreate(self) -> None:
        """打开创建新 Prefix 弹窗并初始化默认值。"""
        self._manager = None
        self._mode = "create"
        self._system_locales_loaded = False
        self._system_locales = None
        self.modeChanged.emit()
        self._reload_presets()
        self._reset_create_fields(keep_name=False)
        self._set_visible(True)

    @Slot(str)
    def openEdit(self, name: str) -> None:
        """加载指定 Prefix 并打开编辑弹窗。"""
        if not name or not PrefixManager.get_prefix_info(name):
            return
        manager = PrefixManager(name)
        self._manager = manager
        self._mode = "edit"
        self._system_locales_loaded = False
        self._system_locales = None
        self.modeChanged.emit()

        current_runner = str(manager.runner_path or "")
        self._current_runner_path = current_runner
        current_valid = bool(current_runner) and RunnerManagerInterface.is_runner_valid(current_runner)

        installed = RunnerManagerInterface.get_all_installed_runners()
        filtered: dict[str, str] = {}
        for r_name, r_path in installed.items():
            is_proton = (Path(r_path) / "proton").exists()
            if manager.type == "proton" and not is_proton:
                continue
            if manager.type == "wine" and is_proton:
                continue
            if manager.threetwop and "wow64" in r_name.lower():
                continue
            if RunnerManagerInterface.is_runner_valid(r_path):
                filtered[r_name] = r_path

        self._runner_map = {}
        self._runner_options = []
        selected_idx = -1
        if not current_valid and current_runner:
            missing_label = f"{Path(current_runner).name} ({self._tr('missing')})"
            self._runner_options.append(missing_label)
            self._runner_map[missing_label] = current_runner
            selected_idx = 0

        for r_name, r_path in filtered.items():
            self._runner_options.append(r_name)
            self._runner_map[r_name] = r_path
            if r_path == current_runner:
                selected_idx = len(self._runner_options) - 1

        self._runner_index = selected_idx
        self.runnerOptionsChanged.emit()
        self.runnerIndexChanged.emit()

        self._runner_label = current_runner
        self._type_label = (manager.type or "").capitalize()
        card_date = getattr(getattr(manager, "card", None), "update_date", "") or ""
        self._update_date = str(card_date) if card_date else self._tr("Never")
        self.readOnlyInfoChanged.emit()

        self._name = manager.name
        self.nameChanged.emit()
        self._path_preview = str(manager.prefix_path)
        self.pathPreviewChanged.emit()

        self._font_folder = SettingsManager().get(config.USER_CONF_FONT_FOLDER, "").strip()
        self._fonts_configured = bool(manager.fonts)
        self._fonts_checked = False
        self.fontsChanged.emit()

        self._dpi = bool(manager.dpi)
        self.dpiChanged.emit()
        self._wayland = bool(manager.wayland_driver)
        self.waylandChanged.emit()

        self._threetwop = bool(manager.threetwop)
        self._threetwop_visible = bool(manager.threetwop)
        self._threetwop_locked = True
        self.threetwopChanged.emit()

        installed_codecs = set(str(manager.codecs or "").split())
        self._codecs = [
            {
                "id": item["id"],
                "checked": item["id"] in installed_codecs,
                "locked": item["id"] in installed_codecs,
            }
            for item in config.CODEC_LIST
        ]
        self._codec_states = {item["id"]: bool(item["checked"]) for item in self._codecs}
        self.codecsChanged.emit()
        self.codecStatesChanged.emit()

        installed_tricks = str(manager.winetricks or "").split()
        installed_trick_set = set(installed_tricks)
        known_ids = {item["id"] for item in config.WINETRICKS_LIST}
        trick_items = list(config.WINETRICKS_LIST)
        for trick_id in installed_tricks:
            if trick_id not in known_ids:
                trick_items.append({"id": trick_id})
        self._winetricks = [
            {
                "id": item["id"],
                "checked": item["id"] in installed_trick_set,
                "locked": item["id"] in installed_trick_set,
            }
            for item in trick_items
        ]
        self._winetrick_states = {item["id"]: bool(item["checked"]) for item in self._winetricks}
        self.winetricksChanged.emit()
        self.winetrickStatesChanged.emit()

        self._extra_tricks = ""
        self.extraTricksChanged.emit()
        self._download_runner_map = {}
        self._rebuild_env_vars(str(manager.type or "wine"), dict(manager.envvar))
        self._update_runner_warning()
        self._set_error("")
        self.canSubmitChanged.emit()
        self._set_visible(True)

    @Slot(str)
    def toggleCodec(self, codec_id: str) -> None:
        for item in self._codecs:
            if item["id"] == codec_id:
                if item["locked"]:
                    return
                next_checked = not item["checked"]
                item["checked"] = next_checked
                self._codec_states[codec_id] = next_checked
                # 仅广播勾选映射，避免 Repeater 重建整组复选框
                self.codecStatesChanged.emit()
                return

    @Slot(str)
    def toggleTrick(self, trick_id: str) -> None:
        for item in self._winetricks:
            if item["id"] == trick_id:
                if item["locked"]:
                    return
                next_checked = not item["checked"]
                item["checked"] = next_checked
                self._winetrick_states[trick_id] = next_checked
                self.winetrickStatesChanged.emit()
                return

    @Slot(str)
    def toggleEnvVar(self, var_id: str) -> None:
        key = str(var_id or "")
        if key not in self._env_var_states:
            return
        self._env_var_states[key] = not self._env_var_states[key]
        self.envVarStatesChanged.emit()
        self._update_locale_warning()

    @Slot()
    def openEnvVarManager(self) -> None:
        if self._env_var_manager is None:
            return
        self._awaiting_env_manager = True
        self._env_var_manager.open()

    def get_data(self) -> dict[str, Any]:
        """按旧 CreatePrefixDialog / EditPrefixDialog.get_data() 规则组装表单数据。"""
        if self._mode == "create":
            selected_runner = (
                self._runner_options[self._runner_index]
                if 0 <= self._runner_index < len(self._runner_options)
                else ""
            )
            new_codecs = [item["id"] for item in self._codecs if item["checked"]]
            new_tricks = [item["id"] for item in self._winetricks if item["checked"]]
            manual_tricks = self._extra_tricks.strip()
            if manual_tricks:
                new_tricks.extend(manual_tricks.split())
            dl_spec = self._download_runner_map.get(selected_runner)
            data: dict[str, Any] = {
                "name": self._name.strip(),
                "runner_path": "" if dl_spec else self._runner_map.get(selected_runner, ""),
                "codecs": " ".join(new_codecs),
                "winetricks": " ".join(new_tricks),
                "dpi": self._dpi,
                "wayland": self._wayland,
                "32bit": self._threetwop,
                "envvar": self._collect_checked_env_vars(),
            }
            if dl_spec:
                data["download_runner"] = dict(dl_spec)
            if self._fonts_checked:
                data["fonts"] = self._font_folder
            return data

        new_codecs = [
            item["id"] for item in self._codecs if item["checked"] and not item["locked"]
        ]
        new_tricks = [
            item["id"] for item in self._winetricks if item["checked"] and not item["locked"]
        ]
        manual_tricks = self._extra_tricks.strip()
        if manual_tricks:
            new_tricks.extend(manual_tricks.split())
        data = {
            "name": self._name,
            "path": self._path_preview,
            "codecs": " ".join(new_codecs),
            "winetricks": " ".join(new_tricks),
            "dpi": self._dpi,
            "wayland": self._wayland,
            "envvar": self._collect_checked_env_vars(),
        }
        selected_runner = (
            self._runner_options[self._runner_index]
            if 0 <= self._runner_index < len(self._runner_options)
            else ""
        )
        selected_path = self._runner_map.get(selected_runner, "")
        if selected_path and selected_path != self._current_runner_path:
            data["runner_path"] = selected_path
        if self._fonts_checked:
            data["fonts"] = self._font_folder
        return data

    def _validate(self) -> bool:
        if not self._name.strip():
            self._set_error(self._tr("Prefix Name is required."))
            return False
        if self._mode == "create":
            if self._runner_index < 0 or self._runner_index >= len(self._runner_options):
                self._set_error(self._tr("A Runner must be selected."))
                return False
        else:
            if not self._path_preview.strip():
                self._set_error(self._tr("Invalid runner"))
                return False
        return True

    @Slot()
    def submit(self) -> None:
        """校验表单后关闭弹窗并按模式执行创建或编辑任务。"""
        if not self._validate():
            return
        if self._mode == "create":
            self._submit_create()
        else:
            self._submit_edit()

    def _submit_create(self) -> None:
        data = self.get_data()
        name = data["name"]
        if self._console is None:
            return

        queue = self._console.begin(
            self._tr("Creating Prefix: {}").format(name),
            show=False,
        )
        try:
            prefix = PrefixService.plan_create(data, queue)
        except (ValueError, RuntimeError) as exc:
            self._console.cancelAndHide()
            self._set_error(str(exc))
            return

        if prefix is None:
            self._console.cancelAndHide()
            self._set_error(self._tr("Failed to prepare prefix creation."))
            return

        self._set_visible(False)

        def _on_done(_succeeded: bool) -> None:
            try:
                self._console.finished.disconnect(_on_done)
            except (RuntimeError, TypeError):
                pass
            self.prefixCreated.emit(name)
            self.prefixesChanged.emit()

        self._console.finished.connect(_on_done)
        self._console.start()

    def _submit_edit(self) -> None:
        if self._manager is None:
            return
        manager = self._manager
        original_name = manager.name
        data = self.get_data()

        if self._before_mutation is not None:
            self._before_mutation()

        if self._console is None:
            return

        queue = self._console.begin(
            self._tr("Edit Prefix: {}").format(data["name"]),
            show=False,
        )
        try:
            has_tasks = PrefixService.plan_edit(manager, data, queue)
        except (ValueError, RuntimeError) as exc:
            self._console.cancelAndHide()
            self._set_error(str(exc))
            return

        renamed = manager.name != original_name
        self._set_visible(False)

        def _finish_edit(succeeded: bool = True) -> None:
            if succeeded:
                try:
                    PrefixService.finalize_edit(manager)
                except RuntimeError as exc:
                    # 弹窗已关闭，错误改走全局对话框
                    self.errorOccurred.emit(self._tr("Error"), str(exc))
            self.prefixesChanged.emit()
            if renamed:
                # 列表刷新后再选中新名称
                self.prefixRenamed.emit(manager.name)
                if self._games_changed is not None:
                    self._games_changed()

        if not has_tasks:
            self._console.cancelAndHide()
            _finish_edit()
            return

        def _on_done(succeeded: bool) -> None:
            try:
                self._console.finished.disconnect(_on_done)
            except (RuntimeError, TypeError):
                pass
            _finish_edit(succeeded)

        self._console.finished.connect(_on_done)
        self._console.start()

    @Slot()
    def cancel(self) -> None:
        """关闭创建或编辑弹窗并放弃未提交更改。"""
        self._set_visible(False)
        self.cancelled.emit()
