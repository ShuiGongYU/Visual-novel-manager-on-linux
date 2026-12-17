import copy
import logging
from typing import Any, Callable, Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, QUrl, Signal, Slot

from core import config
from core.config import QT_TRANSLATE_NOOP
from core.model.game_card import GameCard
from core.platform_profile import CURRENT_PLATFORM, Feature, PlatformProfile
from core.prefix_manager import PrefixManager
from core.regedit_management import RegeditManager
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils
from viewmodels.console_vm import ConsoleSession
from viewmodels.language_manager import LanguageManager

logger = logging.getLogger(__name__)

_PC98_DEFINITIONS = [
    ("model", QT_TRANSLATE_NOOP("AdvancedSettingsModel", "Machine model:"), ["PC-9801VX", "PC-286", "PC-9801VM"]),
    ("base_clock", QT_TRANSLATE_NOOP("AdvancedSettingsModel", "CPU base clock:"), ["2.4576 MHz", "1.9968 MHz"]),
    (
        "cpu_multiplier",
        QT_TRANSLATE_NOOP("AdvancedSettingsModel", "CPU clock multiplier:"),
        ["4", "5", "6", "8", "10", "12", "16", "20", "24", "30", "36", "40", "42"],
    ),
    ("ram_size", QT_TRANSLATE_NOOP("AdvancedSettingsModel", "RAM size (MB):"), ["1", "3", "7", "11", "13", "16", "32", "64", "120", "230"]),
    ("sound_board", QT_TRANSLATE_NOOP("AdvancedSettingsModel", "Sound board:"), ["PC9801-86", "PC9801-26K + 86", "PC9801-26K", "None"]),
    ("gdc", QT_TRANSLATE_NOOP("AdvancedSettingsModel", "GDC:"), ["uPD7220", "uPD72020"]),
]


def _default_pc98_map() -> dict[str, str]:
    return {field: "" for field, _, _ in _PC98_DEFINITIONS}


class AdvancedSettingsModel(QObject):
    """游戏高级设置子模型，挂载在 GameEditor.advanced 上并共享 600ms 自动保存。"""

    umuStoreChanged = Signal()
    umuGameIdChanged = Signal()
    preLaunchArgsChanged = Signal()
    argumentsChanged = Signal()
    pc98Changed = Signal()
    preLaunchScriptChanged = Signal()
    preLaunchScriptWaitChanged = Signal()
    exitScriptChanged = Signal()
    autostartUseGlobalChanged = Signal()
    autostartChanged = Signal()
    registryPathChanged = Signal()
    disableNetworkChanged = Signal()
    prefixTypeChanged = Signal()
    registryAlternativesChanged = Signal()
    registryCopyTargetsChanged = Signal()

    errorOccurred = Signal(str, str)
    infoRequested = Signal(str, str)
    pc98OptionsChanged = Signal()

    def __init__(
        self,
        *,
        platform: PlatformProfile = CURRENT_PLATFORM,
        console: Optional[ConsoleSession] = None,
        on_text_edited: Optional[Callable[[], None]] = None,
        on_editing_finished: Optional[Callable[[], None]] = None,
        on_changed: Optional[Callable[[], None]] = None,
        card_probe: Optional[Callable[[], Optional[GameCard]]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._platform = platform
        self._console = console
        self._on_text_edited = on_text_edited
        self._on_editing_finished = on_editing_finished
        self._on_changed = on_changed
        self._card_probe = card_probe

        self._prefix_type = "wine"
        self._current_prefix = ""
        self._loading = False

        self._umu_store = "none"
        self._umu_game_id = "umu-default"
        self._pre_launch_args = ""
        self._arguments = ""
        self._pc98: dict[str, str] = _default_pc98_map()
        self._pre_launch_script = ""
        self._pre_launch_script_wait = False
        self._exit_script = ""
        self._autostart_use_global = True
        self._autostart = False
        self._registry_path = ""
        self._disable_network = False
        self._registry_alternatives: list[str] = []
        self._registry_copy_targets: list[str] = []
        self._dirty = False

        # 只在用户改过高级字段时写回，避免主表单自动保存改写旧值
        for sig in (
            self.umuStoreChanged, self.umuGameIdChanged, self.preLaunchArgsChanged,
            self.argumentsChanged, self.pc98Changed, self.preLaunchScriptChanged,
            self.preLaunchScriptWaitChanged, self.exitScriptChanged,
            self.autostartUseGlobalChanged, self.autostartChanged,
            self.registryPathChanged, self.disableNetworkChanged,
        ):
            sig.connect(self._mark_dirty)
        LanguageManager.get_instance().languageChanged.connect(self.pc98OptionsChanged)

    def set_console(self, console: Optional[ConsoleSession]) -> None:
        self._console = console

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("AdvancedSettingsModel", text)

    def _mark_dirty(self) -> None:
        if not self._loading:
            self._dirty = True

    def _notify_changed(self) -> None:
        if not self._loading and self._on_changed is not None:
            self._on_changed()

    def load(
        self,
        card: Optional[GameCard],
        prefix_type: str = "wine",
        current_prefix: str = "",
    ) -> None:
        """从 GameCard 与当前选中 prefix 类型加载高级设置。"""
        self._loading = True
        self._dirty = False
        try:
            self._prefix_type = prefix_type or "wine"
            self._current_prefix = current_prefix or ""
            self.prefixTypeChanged.emit()

            if card is None:
                self._umu_store = "none"
                self._umu_game_id = "umu-default"
                self._pre_launch_args = ""
                self._arguments = ""
                self._pc98 = _default_pc98_map()
                self._pre_launch_script = ""
                self._pre_launch_script_wait = False
                self._exit_script = ""
                self._autostart_use_global = True
                self._autostart = False
                self._registry_path = ""
                self._disable_network = False
            else:
                self._umu_store = str(getattr(card, "umu_store", "none"))
                self._umu_game_id = str(getattr(card, "umu_gameid", "umu-default"))
                self._pre_launch_args = str(getattr(card, "pre_launch_args", ""))
                self._arguments = str(getattr(card, "arguments", ""))
                self._pc98 = {
                    field: str(getattr(card.pc98, field, "") or "")
                    for field, _, _ in _PC98_DEFINITIONS
                }
                self._pre_launch_script = str(getattr(card, "pre_launch_script", ""))
                self._pre_launch_script_wait = bool(getattr(card, "pre_launch_script_wait", False))
                self._exit_script = str(getattr(card, "exit_script", ""))

                autostart_override = getattr(card, "timetracker_autostart", None)
                self._autostart_use_global = autostart_override is None
                self._autostart = (
                    bool(autostart_override) if autostart_override is not None else False
                )

                self._registry_path = str(getattr(card, "registry_path", ""))
                self._disable_network = bool(
                    self.get_network_available() and getattr(card, "disable_network", False)
                )

            self._registry_alternatives = []
            self._refresh_copy_targets()

            self.umuStoreChanged.emit()
            self.umuGameIdChanged.emit()
            self.preLaunchArgsChanged.emit()
            self.argumentsChanged.emit()
            self.pc98Changed.emit()
            self.preLaunchScriptChanged.emit()
            self.preLaunchScriptWaitChanged.emit()
            self.exitScriptChanged.emit()
            self.autostartUseGlobalChanged.emit()
            self.autostartChanged.emit()
            self.registryPathChanged.emit()
            self.disableNetworkChanged.emit()
            self.registryAlternativesChanged.emit()
        finally:
            self._loading = False

    def on_prefix_changed(self, prefix_type: str, current_prefix: str) -> None:
        self._prefix_type = prefix_type or "wine"
        self._current_prefix = current_prefix or ""
        self.prefixTypeChanged.emit()
        self._refresh_copy_targets()

    def _refresh_copy_targets(self) -> None:
        targets = sorted(
            name
            for name, data in PrefixManager.get_prefix_json().items()
            if name != self._current_prefix and data.get("type") in ("wine", "proton")
        )
        if targets != self._registry_copy_targets:
            self._registry_copy_targets = targets
            self.registryCopyTargetsChanged.emit()

    def write_to_card(self, card: GameCard) -> None:
        """按旧 AdvancedSettingsDialog.accept 规则条件写回 GameCard；未改动时不写。"""
        if not self._dirty:
            return
        self._dirty = False
        card.umu_store = self._umu_store
        card.umu_gameid = self._umu_game_id
        card.pre_launch_args = self._pre_launch_args
        if self._platform.supports(Feature.NETWORK_ISOLATION):
            card.disable_network = bool(self._disable_network)
        card.arguments = self._arguments
        if self.get_timetracking_enabled():
            card.timetracker_autostart = None if self._autostart_use_global else bool(self._autostart)
        for field_name, _, _ in _PC98_DEFINITIONS:
            setattr(card.pc98, field_name, str(self._pc98.get(field_name, "") or ""))
        card.pre_launch_script = self._pre_launch_script
        card.pre_launch_script_wait = bool(self._pre_launch_script_wait)
        card.exit_script = self._exit_script
        if self._platform.supports(Feature.REGISTRY_MANAGEMENT):
            card.registry_path = self._registry_path.strip()

    def get_umu_store(self) -> str:
        return self._umu_store

    def set_umu_store(self, value: str) -> None:
        val = value if value is not None else ""
        if val == self._umu_store:
            return
        self._umu_store = val
        self.umuStoreChanged.emit()

    umuStore = Property(str, get_umu_store, set_umu_store, notify=umuStoreChanged)

    def get_umu_game_id(self) -> str:
        return self._umu_game_id

    def set_umu_game_id(self, value: str) -> None:
        val = value if value is not None else ""
        if val == self._umu_game_id:
            return
        self._umu_game_id = val
        self.umuGameIdChanged.emit()

    umuGameId = Property(str, get_umu_game_id, set_umu_game_id, notify=umuGameIdChanged)

    def get_pre_launch_args(self) -> str:
        return self._pre_launch_args

    def set_pre_launch_args(self, value: str) -> None:
        val = value or ""
        if val == self._pre_launch_args:
            return
        self._pre_launch_args = val
        self.preLaunchArgsChanged.emit()

    preLaunchArgs = Property(
        str, get_pre_launch_args, set_pre_launch_args, notify=preLaunchArgsChanged
    )

    def get_arguments(self) -> str:
        return self._arguments

    def set_arguments(self, value: str) -> None:
        val = value or ""
        if val == self._arguments:
            return
        self._arguments = val
        self.argumentsChanged.emit()

    arguments = Property(str, get_arguments, set_arguments, notify=argumentsChanged)

    def get_pc98(self) -> dict[str, str]:
        return dict(self._pc98)

    def set_pc98(self, value: dict[str, Any]) -> None:
        normalized = {
            field: str((value or {}).get(field, "") or "")
            for field, _, _ in _PC98_DEFINITIONS
        }
        if normalized == self._pc98:
            return
        self._pc98 = normalized
        self.pc98Changed.emit()
        self._notify_changed()

    pc98 = Property("QVariantMap", get_pc98, set_pc98, notify=pc98Changed)

    @Slot(str, str)
    def setPc98Field(self, field_name: str, value: str) -> None:
        if field_name not in self._pc98:
            return
        next_val = value or ""
        if self._pc98[field_name] == next_val:
            return
        self._pc98[field_name] = next_val
        self.pc98Changed.emit()
        self._notify_changed()

    def get_pre_launch_script(self) -> str:
        return self._pre_launch_script

    def set_pre_launch_script(self, value: str) -> None:
        val = value or ""
        if val == self._pre_launch_script:
            return
        self._pre_launch_script = val
        self.preLaunchScriptChanged.emit()

    preLaunchScript = Property(
        str, get_pre_launch_script, set_pre_launch_script, notify=preLaunchScriptChanged
    )

    def get_pre_launch_script_wait(self) -> bool:
        return self._pre_launch_script_wait

    def set_pre_launch_script_wait(self, value: bool) -> None:
        val = bool(value)
        if val == self._pre_launch_script_wait:
            return
        self._pre_launch_script_wait = val
        self.preLaunchScriptWaitChanged.emit()
        self._notify_changed()

    preLaunchScriptWait = Property(
        bool,
        get_pre_launch_script_wait,
        set_pre_launch_script_wait,
        notify=preLaunchScriptWaitChanged,
    )

    def get_exit_script(self) -> str:
        return self._exit_script

    def set_exit_script(self, value: str) -> None:
        val = value or ""
        if val == self._exit_script:
            return
        self._exit_script = val
        self.exitScriptChanged.emit()

    exitScript = Property(str, get_exit_script, set_exit_script, notify=exitScriptChanged)

    def get_autostart_use_global(self) -> bool:
        return self._autostart_use_global

    def set_autostart_use_global(self, value: bool) -> None:
        val = bool(value)
        if val == self._autostart_use_global:
            return
        self._autostart_use_global = val
        self.autostartUseGlobalChanged.emit()
        self._notify_changed()

    autostartUseGlobal = Property(
        bool,
        get_autostart_use_global,
        set_autostart_use_global,
        notify=autostartUseGlobalChanged,
    )

    def get_autostart(self) -> bool:
        return self._autostart

    def set_autostart(self, value: bool) -> None:
        val = bool(value)
        if val == self._autostart:
            return
        self._autostart = val
        self.autostartChanged.emit()
        self._notify_changed()

    autostart = Property(bool, get_autostart, set_autostart, notify=autostartChanged)

    def get_registry_path(self) -> str:
        return self._registry_path

    def set_registry_path(self, value: str) -> None:
        val = value or ""
        if val == self._registry_path:
            return
        self._registry_path = val
        self.registryPathChanged.emit()

    registryPath = Property(
        str, get_registry_path, set_registry_path, notify=registryPathChanged
    )

    def get_disable_network(self) -> bool:
        return self._disable_network

    def set_disable_network(self, value: bool) -> None:
        val = bool(value)
        if val == self._disable_network:
            return
        self._disable_network = val
        self.disableNetworkChanged.emit()
        self._notify_changed()

    disableNetwork = Property(
        bool, get_disable_network, set_disable_network, notify=disableNetworkChanged
    )

    def get_is_proton(self) -> bool:
        return self._prefix_type == "proton"

    isProton = Property(bool, get_is_proton, notify=prefixTypeChanged)

    def get_is_pc98(self) -> bool:
        return self._prefix_type == config.EMULATION_PC98

    isPc98 = Property(bool, get_is_pc98, notify=prefixTypeChanged)

    def get_pc98_options(self) -> list[dict[str, Any]]:
        return [
            {
                "field": field,
                "label": self._tr(label),
                "values": list(values),
            }
            for field, label, values in _PC98_DEFINITIONS
        ]

    pc98Options = Property("QVariantList", get_pc98_options, notify=pc98OptionsChanged)

    def get_timetracking_enabled(self) -> bool:
        return bool(SettingsManager().get(config.USER_CONF_TIMETRACKER, {}).get("timetracking", False))

    timetrackingEnabled = Property(bool, get_timetracking_enabled, notify=prefixTypeChanged)

    def get_registry_visible(self) -> bool:
        return (
            self._prefix_type in ("wine", "proton")
            and self._platform.supports(Feature.REGISTRY_MANAGEMENT)
        )

    registryVisible = Property(bool, get_registry_visible, notify=prefixTypeChanged)

    def get_network_visible(self) -> bool:
        return (
            self._prefix_type in ("wine", "proton")
            and self._platform.supports(Feature.NETWORK_ISOLATION)
        )

    networkVisible = Property(bool, get_network_visible, notify=prefixTypeChanged)

    def get_network_available(self) -> bool:
        return (
            SystemUtils.get_runtime_type() == "flatpak"
            or SystemUtils.get_firejail_path() is not None
        )

    networkAvailable = Property(bool, get_network_available, notify=prefixTypeChanged)

    def get_registry_alternatives(self) -> list[str]:
        return list(self._registry_alternatives)

    registryAlternatives = Property(
        "QStringList", get_registry_alternatives, notify=registryAlternativesChanged
    )

    def get_registry_copy_targets(self) -> list[str]:
        return list(self._registry_copy_targets)

    registryCopyTargets = Property(
        "QStringList", get_registry_copy_targets, notify=registryCopyTargetsChanged
    )

    @Slot()
    def textEdited(self) -> None:
        if not self._loading and self._on_text_edited is not None:
            self._on_text_edited()

    @Slot()
    def editingFinished(self) -> None:
        if not self._loading and self._on_editing_finished is not None:
            self._on_editing_finished()

    @Slot(str, str)
    def setScriptFromUrl(self, field: str, file_url: str) -> None:
        local = QUrl(file_url).toLocalFile() or (file_url or "")
        if not local:
            return
        if field == "preLaunchScript":
            self.set_pre_launch_script(local)
        elif field == "exitScript":
            self.set_exit_script(local)
        else:
            return
        self._notify_changed()

    def _build_probe_card(self) -> Optional[GameCard]:
        if self._card_probe is not None:
            return self._card_probe()
        return None

    @Slot()
    def detectRegistry(self) -> None:
        """根据当前表单的 name / path / prefix 自动探测注册表键。"""
        probe = self._build_probe_card()
        if probe is None:
            return
        try:
            candidates = RegeditManager.find_registry_keys(probe)
        except Exception as exc:
            logger.exception("Registry auto-detection failed")
            self.errorOccurred.emit(self._tr("Registry Detection Failed"), str(exc))
            return

        if not candidates:
            self.infoRequested.emit(
                self._tr("Registry Key Not Found"),
                self._tr("No likely registry key was found. You can enter one manually."),
            )
            return

        self.set_registry_path(candidates[0])
        alts = list(candidates[1:6])
        if alts != self._registry_alternatives:
            self._registry_alternatives = alts
            self.registryAlternativesChanged.emit()
        self._notify_changed()

    @Slot(str)
    def copyRegistry(self, target_prefix: str) -> None:
        """校验注册表路径与目标 prefix，入队复制并在控制台完成后执行清理。"""
        registry_path = self._registry_path.strip()
        if not registry_path:
            self.infoRequested.emit(
                self._tr("Registry Path Required"),
                self._tr("Enter or auto-detect a registry path first."),
            )
            return

        self._refresh_copy_targets()
        if not self._registry_copy_targets:
            self.infoRequested.emit(
                self._tr("No Target Prefix"),
                self._tr("There are no other Wine or Proton prefixes available."),
            )
            return

        target = (target_prefix or "").strip()
        if not target:
            self.infoRequested.emit(
                self._tr("No Target Prefix"),
                self._tr("There are no other Wine or Proton prefixes available."),
            )
            return

        probe = self._build_probe_card()
        if probe is None or self._console is None:
            return

        queue = self._console.begin(self._tr("Copying Registry Data"))
        try:
            cleanup = RegeditManager.queue_registry_copy(
                registry_path,
                probe.prefix,
                target,
                queue,
                game=copy.deepcopy(probe),
            )
        except Exception as exc:
            logger.exception("Registry copy failed")
            self._console.cancelAndHide()
            self.errorOccurred.emit(self._tr("Registry Copy Failed"), str(exc))
            return

        def _on_done(_succeeded: bool) -> None:
            try:
                self._console.finished.disconnect(_on_done)
            except (RuntimeError, TypeError):
                pass
            if cleanup:
                cleanup()

        self._console.finished.connect(_on_done)
        self._console.start()
