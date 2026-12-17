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
from services.prefix_service import PrefixService

logger = logging.getLogger(__name__)


class PrefixesViewModel(QAbstractListModel):
    """Prefix 管理页视图模型：列表筛选与排序、选中详情、删除及 Wine 工具调用。"""

    NameRole = Qt.ItemDataRole.UserRole + 1
    DisplayNameRole = Qt.ItemDataRole.UserRole + 2
    RunnerNameRole = Qt.ItemDataRole.UserRole + 3
    TypeRole = Qt.ItemDataRole.UserRole + 4
    UpdateDateRole = Qt.ItemDataRole.UserRole + 5
    UsedByRole = Qt.ItemDataRole.UserRole + 6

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
        before_mutation: Optional[Callable[[], None]] = None,
        games_changed: Optional[Callable[[], None]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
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
        return {
            "name": name,
            "displayName": display_name,
            "runnerName": Path(runner_path).name if runner_path else "",
            "runner": runner_path,
            "type": str(info.get("type") or ""),
            "updateDate": str(info.get("update_date") or ""),
            "path": str(info.get("path") or ""),
            "fonts": bool(info.get("fonts", False)),
            "dpi": bool(info.get("dpi", False)),
            "wayland": bool(info.get("wayland", False)),
            "threetwop": bool(info.get("threetwop", False)),
            "codecs": str(info.get("codecs") or ""),
            "winetricks": str(info.get("winetricks") or ""),
            "usedBy": games,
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
        entry = self._build_entry(self._selected_name, info)
        if entry != self._selected:
            self._selected = entry
            self.selectedChanged.emit()

    def _set_selected(self, name: str) -> None:
        target = name if name and name in self._raw_prefixes else ""
        changed_name = target != self._selected_name
        self._selected_name = target
        next_payload = (
            self._build_entry(target, self._raw_prefixes[target]) if target else {}
        )
        changed_payload = next_payload != self._selected
        self._selected = next_payload
        if changed_name:
            self.selectedNameChanged.emit()
        if changed_payload:
            self.selectedChanged.emit()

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
