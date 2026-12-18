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
from core.prefix_manager import PrefixManager
from core.runner_manager import RunnerManagerInterface
from core.settings_manager import SettingsManager
from services.prefix_service import PrefixService
from viewmodels.console_vm import ConsoleSession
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
    winetricksChanged = Signal()
    extraTricksChanged = Signal()
    canSubmitChanged = Signal()
    errorTextChanged = Signal()

    prefixCreated = Signal(str)
    prefixRenamed = Signal(str)
    prefixesChanged = Signal()
    cancelled = Signal()
    errorOccurred = Signal(str, str)

    def __init__(
        self,
        *,
        console: Optional[ConsoleSession] = None,
        before_mutation: Optional[Callable[[], None]] = None,
        games_changed: Optional[Callable[[], None]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._console = console
        self._before_mutation = before_mutation
        self._games_changed = games_changed

        self._mode = "create"
        self._visible = False
        self._manager: Optional[PrefixManager] = None
        self._runner_map: dict[str, str] = {}

        self._name = ""
        self._path_preview = ""
        self._runner_options: list[str] = []
        self._runner_index = -1
        self._runner_label = ""
        self._type_label = ""
        self._update_date = ""

        self._fonts_available = False
        self._fonts_checked = False
        self._fonts_locked = False
        self._font_folder = ""
        self._dpi = False
        self._wayland = False
        self._threetwop = False
        self._threetwop_visible = False
        self._threetwop_locked = False

        self._codecs: list[dict[str, Any]] = []
        self._winetricks: list[dict[str, Any]] = []
        self._extra_tricks = ""
        self._error_text = ""
        LanguageManager.get_instance().languageChanged.connect(self._on_language_changed)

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
        self._runner_index = idx
        self.runnerIndexChanged.emit()
        self._update_arch_visibility()
        if self._error_text:
            self._set_error("")
        if self.get_can_submit() != prev_valid:
            self.canSubmitChanged.emit()

    runnerIndex = Property(int, get_runner_index, set_runner_index, notify=runnerIndexChanged)

    def get_runner_label(self) -> str:
        return self._runner_label

    runnerLabel = Property(str, get_runner_label, notify=readOnlyInfoChanged)

    def get_type_label(self) -> str:
        return self._type_label

    typeLabel = Property(str, get_type_label, notify=readOnlyInfoChanged)

    def get_update_date(self) -> str:
        return self._update_date

    updateDate = Property(str, get_update_date, notify=readOnlyInfoChanged)

    def get_fonts_available(self) -> bool:
        return self._fonts_available

    fontsAvailable = Property(bool, get_fonts_available, notify=fontsChanged)

    def get_fonts_checked(self) -> bool:
        return self._fonts_checked

    def set_fonts_checked(self, value: bool) -> None:
        if self._fonts_locked:
            return
        next_val = bool(value)
        if next_val == self._fonts_checked:
            return
        self._fonts_checked = next_val
        self.fontsChanged.emit()

    fontsChecked = Property(bool, get_fonts_checked, set_fonts_checked, notify=fontsChanged)

    def get_fonts_locked(self) -> bool:
        return self._fonts_locked

    fontsLocked = Property(bool, get_fonts_locked, notify=fontsChanged)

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

    def get_winetricks(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._winetricks]

    winetricks = Property("QVariantList", get_winetricks, notify=winetricksChanged)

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
        self.modeChanged.emit()

        self._runner_map = RunnerManagerInterface.get_all_installed_runners()
        self._runner_options = list(self._runner_map.keys())
        self._runner_index = 0 if self._runner_options else -1
        self.runnerOptionsChanged.emit()
        self.runnerIndexChanged.emit()

        self._runner_label = ""
        self._type_label = ""
        self._update_date = ""
        self.readOnlyInfoChanged.emit()

        self._name = ""
        self.nameChanged.emit()
        self._path_preview = ""
        self._update_path_preview()

        self._font_folder = SettingsManager().get(config.USER_CONF_FONT_FOLDER, "").strip()
        has_fonts = bool(self._font_folder)
        self._fonts_available = has_fonts
        self._fonts_checked = has_fonts
        self._fonts_locked = not has_fonts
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
        self.codecsChanged.emit()

        self._winetricks = [
            {"id": item["id"], "checked": False, "locked": False}
            for item in config.WINETRICKS_LIST
        ]
        self.winetricksChanged.emit()

        self._extra_tricks = ""
        self.extraTricksChanged.emit()
        self._set_error("")
        self.canSubmitChanged.emit()
        self._set_visible(True)

    @Slot(str)
    def openEdit(self, name: str) -> None:
        """加载指定 Prefix 并打开编辑弹窗。"""
        if not name or not PrefixManager.get_prefix_info(name):
            return
        manager = PrefixManager(name)
        self._manager = manager
        self._mode = "edit"
        self.modeChanged.emit()

        self._runner_map = {}
        self._runner_options = []
        self._runner_index = -1
        self.runnerOptionsChanged.emit()
        self.runnerIndexChanged.emit()

        self._runner_label = str(manager.runner_path or "")
        self._type_label = (manager.type or "").capitalize()
        card_date = getattr(getattr(manager, "card", None), "update_date", "") or ""
        self._update_date = str(card_date) if card_date else self._tr("Never")
        self.readOnlyInfoChanged.emit()

        self._name = manager.name
        self.nameChanged.emit()
        self._path_preview = str(manager.prefix_path)
        self.pathPreviewChanged.emit()

        self._font_folder = SettingsManager().get(config.USER_CONF_FONT_FOLDER, "").strip()
        has_font_cfg = bool(self._font_folder)
        linked_fonts = bool(manager.fonts)
        self._fonts_available = has_font_cfg or linked_fonts
        self._fonts_checked = linked_fonts
        self._fonts_locked = linked_fonts or not has_font_cfg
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
        self.codecsChanged.emit()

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
        self.winetricksChanged.emit()

        self._extra_tricks = ""
        self.extraTricksChanged.emit()
        self._set_error("")
        self.canSubmitChanged.emit()
        self._set_visible(True)

    @Slot(str)
    def toggleCodec(self, codec_id: str) -> None:
        for item in self._codecs:
            if item["id"] == codec_id:
                if item["locked"]:
                    return
                item["checked"] = not item["checked"]
                self.codecsChanged.emit()
                return

    @Slot(str)
    def toggleTrick(self, trick_id: str) -> None:
        for item in self._winetricks:
            if item["id"] == trick_id:
                if item["locked"]:
                    return
                item["checked"] = not item["checked"]
                self.winetricksChanged.emit()
                return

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
            data: dict[str, Any] = {
                "name": self._name.strip(),
                "runner_path": self._runner_map.get(selected_runner, ""),
                "codecs": " ".join(new_codecs),
                "winetricks": " ".join(new_tricks),
                "dpi": self._dpi,
                "wayland": self._wayland,
                "32bit": self._threetwop,
            }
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
        }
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

        def _finish_edit() -> None:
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

        def _on_done(_succeeded: bool) -> None:
            try:
                self._console.finished.disconnect(_on_done)
            except (RuntimeError, TypeError):
                pass
            _finish_edit()

        self._console.finished.connect(_on_done)
        self._console.start()

    @Slot()
    def cancel(self) -> None:
        """关闭创建或编辑弹窗并放弃未提交更改。"""
        self._set_visible(False)
        self.cancelled.emit()
