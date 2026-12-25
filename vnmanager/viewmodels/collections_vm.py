from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import (
    QAbstractListModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QSettings,
    QUrl,
    Qt,
    Property,
    Signal,
    Slot,
)

from core import config
from core.folder_manager import FAVORITES_ID, FolderManager
from core.game_manager import GameManager
from viewmodels.game_list_model import GameEntry, GameListModel
from viewmodels.language_manager import LanguageManager

logger = logging.getLogger(__name__)

_VALID_VIEW_MODES = ("wall", "split")
_UI_KEY_VIEW_MODE = "Collections/ViewMode"
_UI_KEY_SIDEBAR_COLLAPSED = "Collections/SidebarCollapsed"


def _local_path_from_url(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    parsed = QUrl(raw)
    if parsed.isLocalFile():
        return parsed.toLocalFile()
    return raw


class _SyncedListModel(QAbstractListModel):
    """按键增量更新的列表模型基类，避免整体重置导致滚动归位与拖动中断。"""

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._rows: list[Any] = []

    @staticmethod
    def _key(row: Any) -> str:
        raise NotImplementedError

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._rows)

    def sync_rows(self, rows: list[Any]) -> None:
        root = QModelIndex()
        wanted = {self._key(row) for row in rows}
        for i in range(len(self._rows) - 1, -1, -1):
            if self._key(self._rows[i]) not in wanted:
                self.beginRemoveRows(root, i, i)
                del self._rows[i]
                self.endRemoveRows()

        for i, row in enumerate(rows):
            key = self._key(row)
            cur = next((j for j in range(i, len(self._rows)) if self._key(self._rows[j]) == key), -1)
            if cur < 0:
                self.beginInsertRows(root, i, i)
                self._rows.insert(i, row)
                self.endInsertRows()
                continue
            if cur != i:
                self.beginMoveRows(root, cur, cur, root, i)
                self._rows.insert(i, self._rows.pop(cur))
                self.endMoveRows()
            if self._rows[i] != row:
                self._rows[i] = row
                idx = self.index(i, 0)
                self.dataChanged.emit(idx, idx)

    def reset_rows(self, rows: list[Any]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()


class CollectionsListModel(_SyncedListModel):
    """收藏夹列表模型，支持名称搜索过滤与顺序标识。"""

    CollectionIdRole = Qt.ItemDataRole.UserRole + 1
    NameRole = Qt.ItemDataRole.UserRole + 2
    DescriptionRole = Qt.ItemDataRole.UserRole + 3
    CoverUrlRole = Qt.ItemDataRole.UserRole + 4
    CountRole = Qt.ItemDataRole.UserRole + 5
    IsBuiltinRole = Qt.ItemDataRole.UserRole + 6
    CanMoveUpRole = Qt.ItemDataRole.UserRole + 7
    CanMoveDownRole = Qt.ItemDataRole.UserRole + 8

    @staticmethod
    def _key(row: dict[str, Any]) -> str:
        return row["collectionId"]

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.CollectionIdRole: b"collectionId",
            self.NameRole: b"name",
            self.DescriptionRole: b"description",
            self.CoverUrlRole: b"coverUrl",
            self.CountRole: b"count",
            self.IsBuiltinRole: b"isBuiltin",
            self.CanMoveUpRole: b"canMoveUp",
            self.CanMoveDownRole: b"canMoveDown",
        }

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._rows):
            return None
        item = self._rows[row]
        if role == self.CollectionIdRole:
            return item["collectionId"]
        if role in (self.NameRole, Qt.ItemDataRole.DisplayRole):
            return item["name"]
        if role == self.DescriptionRole:
            return item["description"]
        if role == self.CoverUrlRole:
            return item["coverUrl"]
        if role == self.CountRole:
            return item["count"]
        if role == self.IsBuiltinRole:
            return item["isBuiltin"]
        if role == self.CanMoveUpRole:
            return item["canMoveUp"]
        if role == self.CanMoveDownRole:
            return item["canMoveDown"]
        return None


class CollectionGamesModel(_SyncedListModel):
    """当前收藏夹内的游戏列表模型，角色与 GameListModel 保持一致。"""

    def __init__(
        self,
        source_model: GameListModel,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._source = source_model
        self._collection_id = ""

    @staticmethod
    def _key(row: GameEntry) -> str:
        return row.name

    def roleNames(self) -> dict[int, Any]:
        return self._source.roleNames()

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._rows):
            return None
        entry = self._rows[row]
        if role in (GameListModel.NameRole, Qt.ItemDataRole.DisplayRole):
            return entry.name
        if role == GameListModel.CoverUrlRole:
            return entry.cover_url
        if role == GameListModel.PrefixRole:
            return entry.prefix
        if role == GameListModel.PathRole:
            return entry.path
        if role == GameListModel.StatusRole:
            return entry.status
        if role == GameListModel.TagsRole:
            return list(entry.tags)
        if role == GameListModel.DevelopersRole:
            return list(entry.developers)
        if role == GameListModel.LastPlayedRole:
            return entry.last_played
        if role == GameListModel.TotalSecondsRole:
            return entry.total_seconds
        if role == GameListModel.PlaytimeTextRole:
            return entry.playtime_text
        if role == GameListModel.IsRunningRole:
            return entry.is_running
        if role == GameListModel.IsWineRole:
            return entry.is_wine
        if role == GameListModel.DisplayNameRole:
            return entry.display_name or entry.name
        if role == GameListModel.SubtitleRole:
            return entry.subtitle
        return None

    def set_entries(self, collection_id: str, entries: list[GameEntry]) -> None:
        # GameEntry 会被源模型原地修改，保存副本才能比较出变化
        rows = [replace(entry) for entry in entries]
        if collection_id == self._collection_id:
            self.sync_rows(rows)
            return
        self._collection_id = collection_id
        self.reset_rows(rows)


class CollectionGamePickerModel(QAbstractListModel):
    """收藏夹成员选择面板列表模型：支持名称搜索过滤与多选勾选。"""

    NameRole = Qt.ItemDataRole.UserRole + 1
    PrefixRole = Qt.ItemDataRole.UserRole + 2
    CheckedRole = Qt.ItemDataRole.UserRole + 3
    DisplayNameRole = Qt.ItemDataRole.UserRole + 4

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._all_entries: list[tuple[str, str, str]] = []
        self._checked_names: set[str] = set()
        self._search_query = ""
        self._visible_indices: list[int] = []

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._visible_indices)

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.NameRole: b"name",
            self.PrefixRole: b"prefix",
            self.CheckedRole: b"checked",
            self.DisplayNameRole: b"displayName",
        }

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._visible_indices):
            return None
        name, prefix, display_name = self._all_entries[self._visible_indices[row]]
        if role == self.NameRole:
            return name
        if role in (self.DisplayNameRole, Qt.ItemDataRole.DisplayRole):
            return display_name or name
        if role == self.PrefixRole:
            return prefix
        if role == self.CheckedRole:
            return name in self._checked_names
        return None

    def _rebuild_visible(self) -> None:
        self.beginResetModel()
        if not self._search_query:
            self._visible_indices = list(range(len(self._all_entries)))
        else:
            q = self._search_query
            self._visible_indices = [
                i
                for i, (name, _, display_name) in enumerate(self._all_entries)
                if q in name.lower() or q in (display_name or name).lower()
            ]
        self.endResetModel()

    def load(self, entries: list[tuple[str, str] | tuple[str, str, str]], checked_names: set[str]) -> None:
        normalized: list[tuple[str, str, str]] = [
            (e[0], e[1], e[2] if len(e) > 2 else e[0]) for e in entries
        ]
        self._all_entries = sorted(normalized, key=lambda item: (item[2] or item[0]).lower())
        self._checked_names = set(checked_names)
        self._search_query = ""
        self._rebuild_visible()

    def set_search(self, query: str) -> None:
        normalized = (query or "").strip().lower()
        if normalized == self._search_query:
            return
        self._search_query = normalized
        self._rebuild_visible()

    def toggle_row(self, row: int) -> None:
        if row < 0 or row >= len(self._visible_indices):
            return
        name, _, _ = self._all_entries[self._visible_indices[row]]
        if name in self._checked_names:
            self._checked_names.remove(name)
        else:
            self._checked_names.add(name)
        idx = self.index(row, 0)
        self.dataChanged.emit(idx, idx, [self.CheckedRole])

    def selected_names(self) -> list[str]:
        return [name for name, _, _ in self._all_entries if name in self._checked_names]


class CollectionsViewModel(QObject):
    """收藏夹视图模型：列表、当前收藏夹详情与游戏排序、自定义封面与偏好持久化。"""

    currentCollectionChanged = Signal()
    searchTextChanged = Signal()
    viewModeChanged = Signal()
    sidebarCollapsedChanged = Signal()
    foldersChanged = Signal()
    errorOccurred = Signal(str, str)

    def __init__(
        self,
        *,
        game_list_model: Optional[GameListModel] = None,
        ui_settings_file: Optional[Path | str] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._folder_mgr = FolderManager()
        self._explicit_ui_settings_path = (
            Path(ui_settings_file) if ui_settings_file is not None else None
        )
        self._owns_game_list = game_list_model is None
        self._game_list: GameListModel = (
            game_list_model if game_list_model is not None else GameListModel(self)
        )
        self._collections_model = CollectionsListModel(self)
        self._current_games_model = CollectionGamesModel(self._game_list, parent=self)
        self._picker_model = CollectionGamePickerModel(self)
        self._picker_collection_id = ""
        self._pending_new_game_collection_id = ""

        self._all_items: list[dict[str, Any]] = []
        self._raw_by_id: dict[str, dict[str, Any]] = {}
        self._current_id = ""
        self._search_text = ""
        self._view_mode = self._load_view_mode()
        self._sidebar_collapsed = bool(
            self._ui_settings().value(_UI_KEY_SIDEBAR_COLLAPSED, False, type=bool)
        )
        self._refreshing = False

        self._folder_mgr.ensure_favorites()

        self._game_list.modelReset.connect(self._on_game_list_changed)
        self._game_list.rowsInserted.connect(self._on_game_list_changed)
        self._game_list.rowsRemoved.connect(self._on_game_list_changed)
        self._game_list.dataChanged.connect(self._on_game_list_changed)
        LanguageManager.get_instance().languageChanged.connect(self.refresh)

        if self._owns_game_list:
            self._game_list.reload()
        self.refresh()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("CollectionsViewModel", text)

    @staticmethod
    def translate_error(exc: BaseException) -> str:
        code = getattr(exc, "code", "")
        params = getattr(exc, "params", {}) or {}
        if code == "empty_name":
            return CollectionsViewModel._tr("Collection name cannot be empty.")
        if code == "name_too_long":
            return CollectionsViewModel._tr("Collection name cannot exceed %1 characters.").replace(
                "%1", str(params.get("max_length", 64))
            )
        if code == "reserved_name":
            return CollectionsViewModel._tr("Collection name \"%1\" is reserved for the built-in Favorites.").replace(
                "%1", str(params.get("name", ""))
            )
        if code == "duplicate_name":
            return CollectionsViewModel._tr("A collection named \"%1\" already exists.").replace(
                "%1", str(params.get("name", ""))
            )
        if code == "not_found":
            return CollectionsViewModel._tr("Collection not found.")
        if code == "builtin_rename":
            return CollectionsViewModel._tr("Built-in collection cannot be renamed.")
        if code == "description_too_long":
            return CollectionsViewModel._tr("Description cannot exceed %1 characters.").replace(
                "%1", str(params.get("max_length", 500))
            )
        if code == "invalid_description":
            return CollectionsViewModel._tr("Description must be valid text.")
        if code == "cover_missing":
            return CollectionsViewModel._tr("Selected image file does not exist.")
        if code == "cover_unsupported":
            return CollectionsViewModel._tr("Unsupported image format: %1").replace(
                "%1", str(params.get("ext", ""))
            )
        if code == "cover_copy_failed":
            return CollectionsViewModel._tr("Failed to copy cover image: %1").replace(
                "%1", str(params.get("error", ""))
            )
        return str(exc)

    def _ui_settings(self) -> QSettings:
        path = self._explicit_ui_settings_path or config.UI_SETTINGS
        return QSettings(str(path), QSettings.Format.IniFormat)

    def _load_view_mode(self) -> str:
        raw = str(self._ui_settings().value(_UI_KEY_VIEW_MODE, "wall") or "").strip()
        return raw if raw in _VALID_VIEW_MODES else "wall"

    def _save_ui_value(self, key: str, value: Any) -> None:
        ui = self._ui_settings()
        ui.setValue(key, value)
        ui.sync()

    def _resolve_cover_url(self, folder: dict[str, Any], valid_entries: list[GameEntry]) -> QUrl:
        custom_path = self._folder_mgr.resolve_cover_path(folder.get("cover", ""))
        if custom_path is not None:
            return QUrl.fromLocalFile(str(custom_path))
        for entry in valid_entries:
            if entry.cover_url and not entry.cover_url.isEmpty():
                return entry.cover_url
        return QUrl()

    def _display_name(self, folder: dict[str, Any]) -> str:
        if folder["id"] == FAVORITES_ID:
            return self._tr("Favorite Games")
        return folder["name"]

    def _on_game_list_changed(self, *_args: Any) -> None:
        self.refresh()

    def _rebuild_models(self) -> None:
        folders = self._folder_mgr.list_folders()
        self._raw_by_id = {f["id"]: f for f in folders}

        items: list[dict[str, Any]] = []
        min_move_idx = 1 if folders and folders[0]["id"] == FAVORITES_ID else 0
        query = self._search_text.strip().lower()
        searching_collections = self._current_id == "" and query != ""

        for idx, folder in enumerate(folders):
            fid = folder["id"]
            is_builtin = fid == FAVORITES_ID
            valid_entries = [
                entry
                for gname in folder["games"]
                if (entry := self._game_list.entry_by_name(gname)) is not None
            ]
            item = {
                "collectionId": fid,
                "name": self._display_name(folder),
                "description": folder["description"],
                "coverUrl": self._resolve_cover_url(folder, valid_entries),
                "hasCustomCover": self._folder_mgr.resolve_cover_path(folder.get("cover", "")) is not None,
                "count": len(valid_entries),
                "isBuiltin": is_builtin,
                "canMoveUp": (not is_builtin) and (not searching_collections) and idx > min_move_idx,
                "canMoveDown": (not is_builtin) and (not searching_collections) and idx < len(folders) - 1,
            }
            items.append(item)

        self._all_items = items

        if self._current_id and self._current_id not in self._raw_by_id:
            self._current_id = ""

        if searching_collections:
            visible_items = [it for it in items if query in it["name"].lower()]
        else:
            visible_items = items
        self._collections_model.sync_rows(visible_items)

        if self._current_id:
            raw_cur = self._raw_by_id[self._current_id]
            entries = [
                entry
                for gname in raw_cur["games"]
                if (entry := self._game_list.entry_by_name(gname)) is not None
            ]
            if query:
                entries = [
                    e
                    for e in entries
                    if query in e.name.lower() or query in (e.display_name or e.name).lower()
                ]
            self._current_games_model.set_entries(self._current_id, entries)
        else:
            self._current_games_model.set_entries("", [])

        self.currentCollectionChanged.emit()

    def _notify_mutation(self) -> None:
        self.refresh()
        self.foldersChanged.emit()

    def get_collections_model(self) -> CollectionsListModel:
        return self._collections_model

    collectionsModel = Property(QObject, get_collections_model, constant=True)

    def get_current_games_model(self) -> CollectionGamesModel:
        return self._current_games_model

    currentGamesModel = Property(QObject, get_current_games_model, constant=True)

    def get_picker_model(self) -> CollectionGamePickerModel:
        return self._picker_model

    pickerModel = Property(QObject, get_picker_model, constant=True)

    def get_current_id(self) -> str:
        return self._current_id

    def set_current_id(self, collection_id: str) -> None:
        target = (collection_id or "").strip()
        if target and target not in self._raw_by_id:
            target = ""
        if target == self._current_id:
            return
        self._current_id = target
        # 搜索词在收藏夹名称与游戏之间含义不同，切换时不沿用
        if self._search_text:
            self._search_text = ""
            self.searchTextChanged.emit()
        self._rebuild_models()

    currentId = Property(str, get_current_id, set_current_id, notify=currentCollectionChanged)

    @Slot()
    def ensureSelection(self) -> None:
        """未选中收藏夹时选中首项。"""
        if not self._current_id and self._all_items:
            self.set_current_id(self._all_items[0]["collectionId"])

    def get_current_collection(self) -> dict[str, Any]:
        if not self._current_id:
            return {}
        for item in self._all_items:
            if item["collectionId"] == self._current_id:
                return dict(item)
        return {}

    currentCollection = Property("QVariantMap", get_current_collection, notify=currentCollectionChanged)

    def get_search_text(self) -> str:
        return self._search_text

    def set_search_text(self, text: str) -> None:
        val = text or ""
        if val == self._search_text:
            return
        self._search_text = val
        self.searchTextChanged.emit()
        self._rebuild_models()

    searchText = Property(str, get_search_text, set_search_text, notify=searchTextChanged)

    def get_can_reorder_games(self) -> bool:
        return self._search_text.strip() == ""

    canReorderGames = Property(bool, get_can_reorder_games, notify=searchTextChanged)

    def get_view_mode(self) -> str:
        return self._view_mode

    def set_view_mode(self, mode: str) -> None:
        clean = (mode or "").strip()
        if clean not in _VALID_VIEW_MODES or clean == self._view_mode:
            return
        self._view_mode = clean
        self._save_ui_value(_UI_KEY_VIEW_MODE, clean)
        self.viewModeChanged.emit()

    viewMode = Property(str, get_view_mode, set_view_mode, notify=viewModeChanged)

    def get_sidebar_collapsed(self) -> bool:
        return self._sidebar_collapsed

    def set_sidebar_collapsed(self, collapsed: bool) -> None:
        val = bool(collapsed)
        if val == self._sidebar_collapsed:
            return
        self._sidebar_collapsed = val
        self._save_ui_value(_UI_KEY_SIDEBAR_COLLAPSED, val)
        self.sidebarCollapsedChanged.emit()

    sidebarCollapsed = Property(
        bool, get_sidebar_collapsed, set_sidebar_collapsed, notify=sidebarCollapsedChanged
    )

    @Slot()
    def refresh(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            self._folder_mgr.ensure_favorites()
            self._rebuild_models()
        finally:
            self._refreshing = False

    @Slot(str, result=str)
    @Slot(str, str, result=str)
    def create(self, name: str, description: str = "") -> str:
        try:
            created = self._folder_mgr.create(name, description=description)
        except ValueError as exc:
            self.errorOccurred.emit(self._tr("Collection Error"), self.translate_error(exc))
            return ""
        self._notify_mutation()
        return created["id"]

    @Slot(str, str, str, result=bool)
    def updateDetails(self, collection_id: str, name: str = "", description: str = "") -> bool:
        try:
            is_builtin = collection_id == FAVORITES_ID
            self._folder_mgr.update_details(
                collection_id,
                name=None if is_builtin else name,
                description=description,
            )
        except ValueError as exc:
            self.errorOccurred.emit(self._tr("Collection Error"), self.translate_error(exc))
            return False
        self._notify_mutation()
        return True

    @Slot(str, result=bool)
    def remove(self, collection_id: str) -> bool:
        if not self._folder_mgr.delete(collection_id):
            if collection_id == FAVORITES_ID:
                self.errorOccurred.emit(
                    self._tr("Collection Error"),
                    self._tr("Built-in collection cannot be deleted."),
                )
            return False
        if self._current_id == collection_id:
            self._current_id = ""
        self._notify_mutation()
        return True

    @Slot(str, int, result=bool)
    def moveCollection(self, collection_id: str, offset: int) -> bool:
        if not self._folder_mgr.move(collection_id, offset):
            return False
        self._notify_mutation()
        return True

    @Slot(str, str, result=bool)
    def setCover(self, collection_id: str, file_url: str) -> bool:
        local_path = _local_path_from_url(file_url)
        if not local_path:
            self.errorOccurred.emit(
                self._tr("Cover Error"),
                self._tr("Please select a valid image file."),
            )
            return False
        try:
            self._folder_mgr.set_cover(collection_id, local_path)
        except (ValueError, RuntimeError) as exc:
            self.errorOccurred.emit(self._tr("Cover Error"), self.translate_error(exc))
            return False
        self._notify_mutation()
        return True

    @Slot(str, result=bool)
    def clearCover(self, collection_id: str) -> bool:
        if not self._folder_mgr.clear_cover(collection_id):
            return False
        self._notify_mutation()
        return True

    @Slot(str, str, int, result=bool)
    def moveGame(self, collection_id: str, game_name: str, target_index: int) -> bool:
        if not self.get_can_reorder_games():
            return False
        folder = self._raw_by_id.get(collection_id)
        if folder is None:
            return False
        # 界面索引不含已失效的成员，需按可见顺序换算
        visible = [g for g in folder["games"] if self._game_list.entry_by_name(g) is not None]
        if game_name not in visible:
            return False
        visible.remove(game_name)
        visible.insert(max(0, min(len(visible), target_index)), game_name)
        if not self._folder_mgr.reorder_games(collection_id, visible):
            return False
        self._notify_mutation()
        return True

    @Slot(str, str, result=bool)
    def removeGame(self, collection_id: str, game_name: str) -> bool:
        if not self._folder_mgr.remove_game(collection_id, game_name):
            return False
        self._notify_mutation()
        return True

    @Slot(str, result=bool)
    def toggleFavorite(self, game_name: str) -> bool:
        if not game_name:
            return False
        self._folder_mgr.ensure_favorites()
        if FAVORITES_ID in self._folder_mgr.folders_of(game_name):
            self._folder_mgr.remove_game(FAVORITES_ID, game_name)
            in_fav = False
        else:
            if self._game_list.entry_by_name(game_name) is None and GameManager.get_game(game_name) is None:
                return False
            try:
                self._folder_mgr.add_game(FAVORITES_ID, game_name)
            except ValueError as exc:
                self.errorOccurred.emit(self._tr("Collection Error"), self.translate_error(exc))
                return False
            in_fav = True
        self._notify_mutation()
        return in_fav

    @Slot(str)
    def openPicker(self, collection_id: str) -> None:
        self._picker_collection_id = collection_id or ""
        entries = [
            (entry.name, entry.prefix, entry.display_name or entry.name)
            for row in range(self._game_list.rowCount())
            if (entry := self._game_list.item_at(row)) is not None
        ]
        target = self._raw_by_id.get(self._picker_collection_id)
        checked = set(target["games"]) if target is not None else set()
        self._picker_model.load(entries, checked)

    @Slot(str)
    def setPickerSearch(self, query: str) -> None:
        self._picker_model.set_search(query)

    @Slot(int)
    def togglePickerRow(self, row: int) -> None:
        self._picker_model.toggle_row(row)

    @Slot(result=bool)
    def commitPicker(self) -> bool:
        if not self._picker_collection_id:
            return False
        target = self._raw_by_id.get(self._picker_collection_id)
        current = target["games"] if target is not None else []
        selected = self._picker_model.selected_names()
        chosen = set(selected)
        # 保留手动排序，新勾选的追加到末尾
        kept = [g for g in current if g in chosen or self._game_list.entry_by_name(g) is None]
        ok = self._folder_mgr.set_games(self._picker_collection_id, kept + selected)
        self._picker_collection_id = ""
        if not ok:
            return False
        self._notify_mutation()
        return True

    @Slot(str)
    def setPendingNewGameCollection(self, collection_id: str) -> None:
        self._pending_new_game_collection_id = str(collection_id or "").strip()

    @Slot()
    def clearPendingNewGameCollection(self) -> None:
        self._pending_new_game_collection_id = ""

    @Slot(str, str)
    def onGameSaved(self, original_name: str, new_name: str) -> None:
        pending = self._pending_new_game_collection_id
        if original_name == "" and pending and new_name:
            self._pending_new_game_collection_id = ""
            try:
                self._folder_mgr.add_game(pending, new_name)
            except ValueError:
                pass
            self._notify_mutation()
