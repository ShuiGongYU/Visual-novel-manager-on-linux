import logging
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import (
    QAbstractListModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    Property,
    Signal,
    Slot,
)

from core.game_manager import GameManager
from core.prefix_manager import PrefixManager
from core.runner_manager import RunnerManagerInterface
from services.prefix_service import PrefixService
from viewmodels.console_vm import ConsoleSession
from viewmodels.prefix_backup_model import PrefixBackupListModel

logger = logging.getLogger(__name__)


class PrefixesViewModel(QAbstractListModel):
    """Prefix 管理页视图模型：列表筛选与排序、选中详情、删除及 Wine 工具调用。"""

    NameRole = Qt.ItemDataRole.UserRole + 1
    DisplayNameRole = Qt.ItemDataRole.UserRole + 2
    RunnerNameRole = Qt.ItemDataRole.UserRole + 3
    TypeRole = Qt.ItemDataRole.UserRole + 4
    UpdateDateRole = Qt.ItemDataRole.UserRole + 5
    UsedByRole = Qt.ItemDataRole.UserRole + 6
    RunnerMissingRole = Qt.ItemDataRole.UserRole + 7

    searchTextChanged = Signal()
    sortKeyChanged = Signal()
    selectedNameChanged = Signal()
    selectedChanged = Signal()
    countChanged = Signal()
    filteredCountChanged = Signal()
    prefixesMutated = Signal()
    errorOccurred = Signal(str, str)
    toastRequested = Signal(str, str)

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

        self._raw_prefixes: dict[str, dict[str, Any]] = {}
        self._usage: dict[str, list[str]] = {}
        self._all_items: list[dict[str, Any]] = []
        self._items: list[dict[str, Any]] = []

        self._search_text = ""
        self._sort_key = "updated"
        self._selected_name = ""
        self._selected: dict[str, Any] = {}
        self._backups_model = PrefixBackupListModel(self)

        self.refresh()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("PrefixesViewModel", text)

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._items)

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.NameRole: b"name",
            self.DisplayNameRole: b"displayName",
            self.RunnerNameRole: b"runnerName",
            self.TypeRole: b"type",
            self.UpdateDateRole: b"updateDate",
            self.UsedByRole: b"usedBy",
            self.RunnerMissingRole: b"runnerMissing",
        }

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid() or index.row() < 0 or index.row() >= len(self._items):
            return None
        row = self._items[index.row()]
        mapping = {
            self.NameRole: "name",
            self.DisplayNameRole: "displayName",
            self.RunnerNameRole: "runnerName",
            self.TypeRole: "type",
            self.UpdateDateRole: "updateDate",
            self.UsedByRole: "usedBy",
            self.RunnerMissingRole: "runnerMissing",
            Qt.ItemDataRole.DisplayRole: "displayName",
        }
        key = mapping.get(role)
        return row.get(key) if key is not None else None

    def get_search_text(self) -> str:
        return self._search_text

    def set_search_text(self, value: str) -> None:
        next_val = str(value or "")
        if next_val == self._search_text:
            return
        self._search_text = next_val
        self.searchTextChanged.emit()
        self._apply_filter()

    searchText = Property(str, get_search_text, set_search_text, notify=searchTextChanged)

    def get_sort_key(self) -> str:
        return self._sort_key

    def set_sort_key(self, value: str) -> None:
        next_val = "name" if value == "name" else "updated"
        if next_val == self._sort_key:
            return
        self._sort_key = next_val
        self.sortKeyChanged.emit()
        self._rebuild_sorted_items()

    sortKey = Property(str, get_sort_key, set_sort_key, notify=sortKeyChanged)

    def get_selected_name(self) -> str:
        return self._selected_name

    selectedName = Property(str, get_selected_name, notify=selectedNameChanged)

    def get_selected(self) -> dict[str, Any]:
        return dict(self._selected)

    selected = Property("QVariantMap", get_selected, notify=selectedChanged)

    def get_count(self) -> int:
        return len(self._all_items)

    count = Property(int, get_count, notify=countChanged)

    def get_filtered_count(self) -> int:
        return len(self._items)

    filteredCount = Property(int, get_filtered_count, notify=filteredCountChanged)

    def get_backups(self) -> PrefixBackupListModel:
        return self._backups_model

    backups = Property(QObject, get_backups, constant=True)

    @Slot()
    def refresh(self) -> None:
        """重新读取 Prefix 元数据与游戏引用关系并刷新列表。"""
        prev_count = len(self._all_items)
        self._raw_prefixes = PrefixManager.get_prefix_json()
        games = GameManager.list_games()

        usage: dict[str, list[str]] = {}
        for game_name, game_card in games.items():
            p_name = getattr(game_card, "prefix", "")
            if p_name:
                usage.setdefault(p_name, []).append(game_name)
        self._usage = usage

        self._rebuild_sorted_items()
        if len(self._all_items) != prev_count:
            self.countChanged.emit()

    def _build_entry(self, name: str, info: dict[str, Any]) -> dict[str, Any]:
        games = list(self._usage.get(name, []))
        display_name = f"{name} ({', '.join(games)})" if games else name
        runner_path = str(info.get("runner") or "")
        prefix_type = str(info.get("type") or "")
        runner_missing = (
            prefix_type in ("wine", "proton")
            and (not runner_path or not RunnerManagerInterface.is_runner_valid(runner_path))
        )
        raw_env = info.get("envvar")
        envvar = (
            {str(k): str(v) for k, v in raw_env.items() if str(k).strip()}
            if isinstance(raw_env, dict)
            else {}
        )
        envvar_text = ", ".join(f"{k}={v}" for k, v in envvar.items())

        return {
            "name": name,
            "displayName": display_name,
            "runnerName": Path(runner_path).name if runner_path else "",
            "runner": runner_path,
            "runnerMissing": runner_missing,
            "type": prefix_type,
            "isWine": prefix_type == "wine",
            "updateDate": str(info.get("update_date") or ""),
            "path": str(info.get("path") or ""),
            "fonts": bool(info.get("fonts", False)),
            "dpi": bool(info.get("dpi", False)),
            "wayland": bool(info.get("wayland", False)),
            "threetwop": bool(info.get("threetwop", False)),
            "codecs": str(info.get("codecs") or ""),
            "winetricks": str(info.get("winetricks") or ""),
            "envvar": envvar,
            "envvarText": envvar_text,
            "usedBy": games,
        }

    def _build_selected_entry(self, name: str) -> dict[str, Any]:
        """选中项额外检测 DXVK；需读取 DLL，不能放进整个列表。"""
        dxvk = PrefixManager(name).detect_dxvk_status()
        return {
            **self._build_entry(name, self._raw_prefixes[name]),
            "dxvk": dxvk["version"],
            "dxvkStatus": dxvk["status"],
        }

    def _rebuild_sorted_items(self) -> None:
        if self._sort_key == "updated":
            names = sorted(
                self._raw_prefixes,
                key=lambda n: self._raw_prefixes[n].get("update_date", "") or "",
                reverse=True,
            )
        else:
            names = sorted(self._raw_prefixes, key=str.casefold)

        self._all_items = [self._build_entry(n, self._raw_prefixes[n]) for n in names]
        self._apply_filter()

    def _apply_filter(self) -> None:
        prev_filtered = len(self._items)
        query = self._search_text.strip().casefold()
        if query:
            visible = [
                item for item in self._all_items if query in item["displayName"].casefold()
            ]
        else:
            visible = list(self._all_items)

        self.beginResetModel()
        self._items = visible
        self.endResetModel()

        if len(self._items) != prev_filtered:
            self.filteredCountChanged.emit()

        visible_names = {item["name"] for item in self._items}
        if self._selected_name and self._selected_name not in visible_names:
            self._set_selected("")
        elif self._selected_name:
            self._update_selected_payload()

    def _update_selected_payload(self) -> None:
        info = self._raw_prefixes.get(self._selected_name)
        if info is None:
            self._set_selected("")
            return
        entry = self._build_selected_entry(self._selected_name)
        if entry != self._selected:
            self._selected = entry
            self.selectedChanged.emit()

    def _set_selected(self, name: str) -> None:
        target = name if name and name in self._raw_prefixes else ""
        changed_name = target != self._selected_name
        self._selected_name = target
        next_payload = (
            self._build_selected_entry(target) if target else {}
        )
        changed_payload = next_payload != self._selected
        self._selected = next_payload
        if changed_name:
            self.selectedNameChanged.emit()
        if changed_payload:
            self.selectedChanged.emit()
        if target:
            self._backups_model.load_for(target, str(next_payload.get("path") or ""))
        else:
            self._backups_model.clear()

    def _run_console_task(self, title: str, enqueue_fn: Callable[[Any], None], *, select_after: str = "") -> None:
        if self._console is None:
            self.errorOccurred.emit(self._tr("Error"), self._tr("Task console is unavailable."))
            return
        if self._before_mutation is not None:
            self._before_mutation()

        queue = self._console.begin(title, show=False)
        try:
            enqueue_fn(queue)
        except (ValueError, RuntimeError) as exc:
            self._console.cancelAndHide()
            self.errorOccurred.emit(self._tr("Error"), str(exc))
            return

        def _on_done(succeeded: bool) -> None:
            try:
                self._console.finished.disconnect(_on_done)
            except (RuntimeError, TypeError):
                pass
            self.refresh()
            self.prefixesMutated.emit()
            if succeeded and select_after:
                self._set_selected(select_after)
            elif self._selected_name:
                self._backups_model.load_for(
                    self._selected_name,
                    str(self._selected.get("path") or ""),
                )

        self._console.finished.connect(_on_done)
        self._console.start()

    @Slot()
    def refreshBackups(self) -> None:
        """异步刷新当前选中容器的备份列表。"""
        if not self._selected_name:
            self._backups_model.clear()
            return
        self._backups_model.load_for(
            self._selected_name,
            str(self._selected.get("path") or ""),
        )

    @Slot()
    def createBackup(self) -> None:
        """为当前选中的容器创建手动备份。"""
        target = self._selected_name
        if not target:
            return
        self._run_console_task(
            self._tr("Backing up Prefix: {}").format(target),
            lambda q: PrefixService.enqueue_create_backup(target, q),
        )

    @Slot(str)
    def restoreBackup(self, backup_id: str) -> None:
        """从指定备份恢复当前选中的容器。"""
        target = self._selected_name
        if not target or not backup_id:
            return
        self._run_console_task(
            self._tr("Restoring Prefix: {}").format(target),
            lambda q: PrefixService.enqueue_restore_backup(target, backup_id, q),
        )

    @Slot(str)
    def deleteBackup(self, backup_id: str) -> None:
        """删除当前选中容器的指定备份。"""
        target = self._selected_name
        if not target or not backup_id:
            return
        try:
            PrefixService.delete_backup(target, backup_id)
        except Exception as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))
            return
        self.refreshBackups()

    @Slot(str)
    def cloneSelected(self, new_name: str) -> None:
        """将当前选中的容器克隆为独立新容器（不继承游戏关联）。"""
        source = self._selected_name
        target = str(new_name or "").strip()
        if not source:
            return
        self._run_console_task(
            self._tr("Cloning Prefix: {} -> {}").format(source, target),
            lambda q: PrefixService.enqueue_clone(source, target, q),
            select_after=target,
        )

    @Slot()
    def installDxvk(self) -> None:
        """为当前选中的 Wine 容器安装或更新 DXVK 到最新版本。"""
        target = self._selected_name
        if not target:
            return
        self._run_console_task(
            self._tr("Installing DXVK: {}").format(target),
            lambda q: PrefixService.enqueue_install_dxvk(target, q),
        )

    @Slot()
    def uninstallDxvk(self) -> None:
        """从当前选中的 Wine 容器卸载 DXVK 并恢复自带 DLL。"""
        target = self._selected_name
        if not target:
            return
        self._run_console_task(
            self._tr("Uninstalling DXVK: {}").format(target),
            lambda q: PrefixService.enqueue_uninstall_dxvk(target, q),
        )

    @Slot(str)
    def select(self, name: str) -> None:
        """选中指定 Prefix 并刷新右侧检查器快照。"""
        target = str(name or "")
        if not target:
            self._set_selected("")
            return
        if target not in {item["name"] for item in self._items}:
            self._set_selected("")
            return
        self._set_selected(target)

    @Slot()
    def deleteSelected(self) -> None:
        """删除当前选中的 Prefix 并通知游戏库与检查器同步。"""
        target = self._selected_name
        if not target:
            return
        if self._before_mutation is not None:
            self._before_mutation()
        try:
            PrefixService.delete(target)
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))
            return

        self._set_selected("")
        self.refresh()
        self.prefixesMutated.emit()
        if self._games_changed is not None:
            self._games_changed()

    @Slot(str)
    def runTool(self, tool: str) -> None:
        """在当前选中的 Prefix 内启动 Wine 工具。"""
        if not self._selected_name:
            return
        try:
            PrefixService.run_tool(self._selected_name, tool)
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))

    @Slot()
    def openBash(self) -> None:
        """为当前选中的 Prefix 打开终端环境。"""
        if not self._selected_name:
            return
        try:
            PrefixService.open_terminal(self._selected_name)
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))

    @Slot()
    def browseFiles(self) -> None:
        """在系统文件管理器中打开当前选中的 Prefix 目录。"""
        if not self._selected_name:
            return
        try:
            PrefixService.browse(self._selected_name)
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))
