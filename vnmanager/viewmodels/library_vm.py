import json
import logging
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import (
    QAbstractListModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QSettings,
    QSortFilterProxyModel,
    QTimer,
    QUrl,
    Qt,
    Property,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QImage

from core import config
from core.config import QT_TRANSLATE_NOOP
from core.folder_manager import FolderManager
from core.game_manager import GameManager
from core.importing import SourceRepository, resolve_source_id
from core.launchers.launcher_wine_game import LauncherWineGame
from core.model.game_card import VALID_STATUSES, normalize_str_list
from core.platform_profile import CURRENT_PLATFORM, Feature, PlatformProfile
from core.prefix_manager import PrefixManager
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils
from services.cover_blur_service import CoverBlurService
from services.desktop_service import DesktopService
from services.game_metadata_service import GameMetadataService
from services.game_process_manager import GameProcessManager
from services.game_session_service import GameSessionService
from services.workers.vndb_workers import VndbDevelopersBatchWorker
from viewmodels.game_events import GameEvents
from viewmodels.game_list_model import ContinueGamesModel, GameListModel
from viewmodels.language_manager import LanguageManager

logger = logging.getLogger(__name__)

_VALID_SORT_KEYS = ("latest", "playtime", "prefix", "name")
_VALID_FILTER_KINDS = ("all", "status", "source", "ungrouped", "folder", "developer")
# 启动中状态兜底清除超时（毫秒），防止外部异常未发信号导致转圈卡死
_LAUNCHING_CLEAR_TIMEOUT_MS = 15000

_STATUS_SPECS = (
    ("not_started", QT_TRANSLATE_NOOP("LibraryViewModel", "Not Started"), "clock"),
    ("playing", QT_TRANSLATE_NOOP("LibraryViewModel", "Playing"), "play"),
    ("completed", QT_TRANSLATE_NOOP("LibraryViewModel", "Completed"), "check"),
    ("on_hold", QT_TRANSLATE_NOOP("LibraryViewModel", "On Hold"), "pause"),
)

_GROUP_EXPANDED_DEFAULTS = {
    "status": True,
    "sources": True,
    "folders": True,
    "developers": False,
}


class GameProxyModel(QSortFilterProxyModel):
    """按搜索词与分类条件过滤并平铺排序的游戏代理模型。"""

    def __init__(
        self,
        source_model: GameListModel,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._search_query = ""
        self._filter_kind = "all"
        self._filter_value = ""
        self._sort_key = "latest"
        self._game_sources: dict[str, str] = {}
        self._folder_games: dict[str, set[str]] = {}

        self.setSourceModel(source_model)
        self.setDynamicSortFilter(True)
        self.sort(0, Qt.SortOrder.AscendingOrder)

    def set_search_query(self, query: str) -> None:
        normalized = (query or "").strip().lower()
        if normalized == self._search_query:
            return
        self.beginFilterChange()
        self._search_query = normalized
        self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def set_filter_context(
        self,
        game_sources: dict[str, str],
        folder_games: dict[str, set[str]],
    ) -> None:
        self.beginFilterChange()
        self._game_sources = dict(game_sources)
        self._folder_games = {k: set(v) for k, v in folder_games.items()}
        self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def set_filter(self, kind: str, value: str = "") -> None:
        if kind == self._filter_kind and value == self._filter_value:
            return
        self.beginFilterChange()
        self._filter_kind = kind
        self._filter_value = value
        self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def set_sort_state(self, sort_key: str) -> None:
        self._sort_key = sort_key if sort_key in _VALID_SORT_KEYS else "latest"
        self.invalidate()
        self.sort(0, Qt.SortOrder.AscendingOrder)

    def filterAcceptsRow(
        self,
        source_row: int,
        source_parent: QModelIndex | QPersistentModelIndex,
    ) -> bool:
        model = self.sourceModel()
        if not isinstance(model, GameListModel):
            return False
        entry = model.item_at(source_row)
        if entry is None:
            return False

        if self._search_query and self._search_query not in entry.name.lower():
            return False

        if self._filter_kind == "all":
            return True
        if self._filter_kind == "status":
            return entry.status == self._filter_value
        if self._filter_kind == "source":
            return self._game_sources.get(entry.name, "") == self._filter_value
        if self._filter_kind == "ungrouped":
            return self._game_sources.get(entry.name, "") == ""
        if self._filter_kind == "folder":
            return entry.name in self._folder_games.get(self._filter_value, set())
        if self._filter_kind == "developer":
            return self._filter_value in entry.developers
        return True

    def lessThan(
        self,
        source_left: QModelIndex | QPersistentModelIndex,
        source_right: QModelIndex | QPersistentModelIndex,
    ) -> bool:
        model = self.sourceModel()
        if not isinstance(model, GameListModel):
            return False
        left = model.item_at(source_left.row())
        right = model.item_at(source_right.row())
        if left is None or right is None:
            return False

        if self._sort_key == "name":
            return left.name.lower() < right.name.lower()
        if self._sort_key == "prefix":
            return (left.prefix.lower(), left.name.lower()) < (
                right.prefix.lower(),
                right.name.lower(),
            )
        if self._sort_key == "playtime":
            if left.total_seconds != right.total_seconds:
                return left.total_seconds > right.total_seconds
            return left.name.lower() < right.name.lower()

        left_date = left.last_played or "0"
        right_date = right.last_played or "0"
        if left_date != right_date:
            return left_date > right_date
        return left.name.lower() < right.name.lower()


class FolderGamePickerModel(QAbstractListModel):
    """文件夹成员选择面板列表模型：支持名称搜索过滤与多选勾选。"""

    NameRole = Qt.ItemDataRole.UserRole + 1
    PrefixRole = Qt.ItemDataRole.UserRole + 2
    CheckedRole = Qt.ItemDataRole.UserRole + 3

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._all_entries: list[tuple[str, str]] = []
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
        name, prefix = self._all_entries[self._visible_indices[row]]
        if role in (self.NameRole, Qt.ItemDataRole.DisplayRole):
            return name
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
                i for i, (name, _) in enumerate(self._all_entries) if q in name.lower()
            ]
        self.endResetModel()

    def load(self, entries: list[tuple[str, str]], checked_names: set[str]) -> None:
        self._all_entries = sorted(entries, key=lambda item: item[0].lower())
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
        name, _ = self._all_entries[self._visible_indices[row]]
        if name in self._checked_names:
            self._checked_names.remove(name)
        else:
            self._checked_names.add(name)
        idx = self.index(row, 0)
        self.dataChanged.emit(idx, idx, [self.CheckedRole])

    def selected_names(self) -> list[str]:
        return [name for name, _ in self._all_entries if name in self._checked_names]


_COVER_ACCENT_CACHE: dict[str, QColor] = {}


def _extract_cover_accent(cover_url: Any) -> QColor:
    """从封面缩略图提取柔和氛围主色并缓存，无有效封面或纯灰图返回透明色。"""
    if not cover_url:
        return QColor(0, 0, 0, 0)
    if isinstance(cover_url, QUrl):
        cache_key = cover_url.toString()
        local_path = cover_url.toLocalFile() if cover_url.isLocalFile() else ""
    else:
        raw = str(cover_url)
        cache_key = raw
        local_path = QUrl(raw).toLocalFile() if raw.startswith("file:") else raw

    if not cache_key:
        return QColor(0, 0, 0, 0)
    cached = _COVER_ACCENT_CACHE.get(cache_key)
    if cached is not None:
        return cached

    if not local_path or not Path(local_path).is_file():
        return QColor(0, 0, 0, 0)

    img = QImage(local_path)
    if img.isNull():
        return QColor(0, 0, 0, 0)

    thumb = img.scaled(16, 16, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
    r_sum = 0.0
    g_sum = 0.0
    b_sum = 0.0
    w_sum = 0.0
    for y in range(thumb.height()):
        for x in range(thumb.width()):
            c = thumb.pixelColor(x, y)
            if c.alpha() < 128:
                continue
            sat = c.hslSaturationF()
            lig = c.lightnessF()
            # 过滤近黑、近白与极低饱和灰区，优先提取有氛围感的色彩
            if sat < 0.12 or lig < 0.10 or lig > 0.92:
                continue
            weight = sat * (1.0 - abs(lig - 0.5) * 1.4)
            if weight <= 0.0:
                continue
            r_sum += c.redF() * weight
            g_sum += c.greenF() * weight
            b_sum += c.blueF() * weight
            w_sum += weight

    result = QColor(0, 0, 0, 0)
    if w_sum > 0.0:
        result = QColor.fromRgbF(
            min(1.0, max(0.0, r_sum / w_sum)),
            min(1.0, max(0.0, g_sum / w_sum)),
            min(1.0, max(0.0, b_sum / w_sum)),
            1.0,
        )
    if len(_COVER_ACCENT_CACHE) >= 128:
        _COVER_ACCENT_CACHE.clear()
    _COVER_ACCENT_CACHE[cache_key] = result
    return result


class LibraryViewModel(QObject):
    """游戏库页面视图模型：过滤、平铺排序、状态/标签/开发商分类、会话启停。"""

    searchTextChanged = Signal()
    sortKeyChanged = Signal()
    filterChanged = Signal()
    sidebarGroupsChanged = Signal()
    selectedNameChanged = Signal()
    selectedGameChanged = Signal()
    selectedCoverBlurUrlChanged = Signal()
    launchingNameChanged = Signal()
    countsChanged = Signal()
    availablePrefixesChanged = Signal()
    fillingDevelopersChanged = Signal()
    gameDeleted = Signal(str)
    logsRequested = Signal(str)

    errorOccurred = Signal(str, str)
    launchCrashOccurred = Signal(str, str, str)
    toastRequested = Signal(str, str)
    desktopShortcutNeedsPath = Signal(str, str)
    failurePrompt = Signal(str, str)
    preflightWarningPrompt = Signal(str, str, str)
    conflictPrompt = Signal(str, str, list)
    syncProgress = Signal(str, str)
    runtimeSetup = Signal(str, bool)
    rematchFailed = Signal(str, str)

    def __init__(
        self,
        *,
        events: Optional[GameEvents] = None,
        platform: PlatformProfile = CURRENT_PLATFORM,
        ui_settings_file: Optional[Path | str] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._events = events
        self._platform = platform
        self._explicit_ui_settings_path = (
            Path(ui_settings_file) if ui_settings_file is not None else None
        )
        self._session = GameSessionService.get_instance()
        self._process_mgr = GameProcessManager.get_instance()
        self._metadata_service = GameMetadataService.get_instance()
        self._cover_blur_service = CoverBlurService.get_instance()
        self._folder_mgr = FolderManager()

        self._list_model = GameListModel(self)
        self._proxy = GameProxyModel(self._list_model, parent=self)
        self._continue_model = ContinueGamesModel(self._list_model, limit=3, parent=self)
        self._folder_picker_model = FolderGamePickerModel(self)
        self._folder_picker_id = ""
        self._pending_new_game_folder_id = ""

        self._search_text = ""
        self._debounced_query = ""
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self._apply_search)

        saved_sort = self._user_settings.get(config.USER_CONF_SORT_BY_LIST, "latest")
        self._sort_key = saved_sort if saved_sort in _VALID_SORT_KEYS else "latest"
        self._filter_kind = "all"
        self._filter_value = ""
        self._selected_name = ""
        self._preview_name = ""
        self._launching_name = ""
        self._launch_clear_timer = QTimer(self)
        self._launch_clear_timer.setSingleShot(True)
        self._launch_clear_timer.setInterval(_LAUNCHING_CLEAR_TIMEOUT_MS)
        self._launch_clear_timer.timeout.connect(self._clear_launching_name)
        self._ordered_tags: list[str] = []
        self._sidebar_groups: list[dict[str, Any]] = []
        self._session_stats: dict[str, dict[str, str]] = {}
        self._fill_dev_worker: Optional[VndbDevelopersBatchWorker] = None
        self._retired_dev_workers: set[VndbDevelopersBatchWorker] = set()
        self._fill_dev_targets: list[tuple[str, str]] = []
        self._fill_dev_no_id_skipped: int = 0

        self._proxy.rowsInserted.connect(self._emit_counts)
        self._proxy.rowsRemoved.connect(self._emit_counts)
        self._proxy.modelReset.connect(self._emit_counts)
        self._proxy.layoutChanged.connect(self._emit_counts)

        self._process_mgr.game_started.connect(self._on_game_started)
        self._process_mgr.game_stopped.connect(self._on_game_stopped)
        self._process_mgr.tracking_updated.connect(self._on_tracking_updated)
        self._metadata_service.metadata_updated.connect(self._on_metadata_updated)
        self._cover_blur_service.blur_ready.connect(self._on_cover_blur_ready)
        self.selectedGameChanged.connect(self.selectedCoverBlurUrlChanged)

        self._session.launch_requested_prompt.connect(self.failurePrompt)
        self._session.preflight_warning_prompt.connect(self.preflightWarningPrompt)
        self._session.conflict_prompt.connect(self.conflictPrompt)
        self._session.sync_progress.connect(self.syncProgress)
        self._session.launch_failed.connect(self._on_launch_failed)
        self._session.launch_crashed.connect(self._on_launch_crashed)
        self._session.runtime_setup.connect(self.runtimeSetup)
        self._session.background_sync_result.connect(self._on_background_sync_result)

        self._connect_events()
        LanguageManager.get_instance().languageChanged.connect(self.refresh)

        self.refresh()

    def _connect_events(self) -> None:
        if self._events is not None:
            self._events.gamesChanged.connect(self.refresh)
        else:
            self._process_mgr.gamesChanged.connect(self.refresh)

    def _disconnect_events(self) -> None:
        if self._events is not None:
            try:
                self._events.gamesChanged.disconnect(self.refresh)
            except (TypeError, RuntimeError):
                pass
        else:
            try:
                self._process_mgr.gamesChanged.disconnect(self.refresh)
            except (TypeError, RuntimeError):
                pass

    def set_events(self, events: Optional[GameEvents]) -> None:
        self._disconnect_events()
        self._events = events
        self._connect_events()

    @property
    def _user_settings(self) -> SettingsManager:
        return SettingsManager()

    def _ui_settings(self) -> QSettings:
        path = self._explicit_ui_settings_path or config.UI_SETTINGS
        return QSettings(str(path), QSettings.Format.IniFormat)

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("LibraryViewModel", text)

    def _emit_counts(self, *_args) -> None:
        self.countsChanged.emit()

    def get_model(self) -> GameProxyModel:
        return self._proxy

    model = Property(QObject, get_model, constant=True)

    def get_continue_model(self) -> ContinueGamesModel:
        return self._continue_model

    continueModel = Property(QObject, get_continue_model, constant=True)

    def get_launching_name(self) -> str:
        return self._launching_name

    def _set_launching_name(self, name: str) -> None:
        val = name or ""
        if val == self._launching_name:
            return
        self._launching_name = val
        if val:
            self._launch_clear_timer.start()
        else:
            self._launch_clear_timer.stop()
        self.launchingNameChanged.emit()

    def _clear_launching_name(self) -> None:
        self._set_launching_name("")

    launchingName = Property(str, get_launching_name, notify=launchingNameChanged)

    def get_folder_picker_model(self) -> FolderGamePickerModel:
        return self._folder_picker_model

    folderPickerModel = Property(QObject, get_folder_picker_model, constant=True)

    def get_total_count(self) -> int:
        return self._list_model.rowCount()

    totalCount = Property(int, get_total_count, notify=countsChanged)

    def get_filtered_count(self) -> int:
        return self._proxy.rowCount()

    filteredCount = Property(int, get_filtered_count, notify=countsChanged)

    def get_has_prefixes(self) -> bool:
        return self._platform.supports(Feature.PREFIXES)

    hasPrefixes = Property(bool, get_has_prefixes, constant=True)

    def get_available_prefixes(self) -> list[str]:
        prefixes = PrefixManager.get_prefix_json()
        return list(reversed(prefixes.keys())) if prefixes else []

    availablePrefixes = Property("QStringList", get_available_prefixes, notify=availablePrefixesChanged)

    def get_search_text(self) -> str:
        return self._search_text

    def set_search_text(self, text: str) -> None:
        val = text or ""
        if val == self._search_text:
            return
        self._search_text = val
        self.searchTextChanged.emit()
        self._search_timer.start()

    searchText = Property(str, get_search_text, set_search_text, notify=searchTextChanged)

    def _apply_search(self) -> None:
        self._debounced_query = self._search_text
        self._proxy.set_search_query(self._debounced_query)
        self.countsChanged.emit()

    def get_sort_key(self) -> str:
        return self._sort_key

    def set_sort_key(self, sort_key: str) -> None:
        normalized = sort_key if sort_key in _VALID_SORT_KEYS else "latest"
        if normalized == self._sort_key:
            return
        self._sort_key = normalized
        self._user_settings.set(config.USER_CONF_SORT_BY_LIST, normalized)
        self._sync_proxy_sort()
        self.sortKeyChanged.emit()

    sortKey = Property(str, get_sort_key, set_sort_key, notify=sortKeyChanged)

    def get_filter_kind(self) -> str:
        return self._filter_kind

    def set_filter_kind(self, kind: str) -> None:
        norm = kind if kind in _VALID_FILTER_KINDS else "all"
        next_val = "" if norm in ("all", "ungrouped") else self._filter_value
        if norm == self._filter_kind and next_val == self._filter_value:
            return
        self._filter_kind = norm
        self._filter_value = next_val
        self._proxy.set_filter(norm, next_val)
        self.filterChanged.emit()
        self.countsChanged.emit()

    filterKind = Property(str, get_filter_kind, set_filter_kind, notify=filterChanged)

    def get_filter_value(self) -> str:
        return self._filter_value

    def set_filter_value(self, value: str) -> None:
        next_val = "" if self._filter_kind in ("all", "ungrouped") else (value or "").strip()
        if next_val == self._filter_value:
            return
        self._filter_value = next_val
        self._proxy.set_filter(self._filter_kind, next_val)
        self.filterChanged.emit()
        self.countsChanged.emit()

    filterValue = Property(str, get_filter_value, set_filter_value, notify=filterChanged)

    @Slot(str)
    @Slot(str, str)
    def setFilter(self, kind: str, value: str = "") -> None:
        """原子切换当前侧栏分类筛选条件。"""
        norm_kind = kind if kind in _VALID_FILTER_KINDS else "all"
        norm_val = "" if norm_kind in ("all", "ungrouped") else (value or "").strip()
        if norm_kind in ("status", "source", "folder", "developer") and not norm_val:
            norm_kind = "all"
            norm_val = ""
        if norm_kind == self._filter_kind and norm_val == self._filter_value:
            return
        self._filter_kind = norm_kind
        self._filter_value = norm_val
        self._proxy.set_filter(norm_kind, norm_val)
        self.filterChanged.emit()
        self.countsChanged.emit()

    def get_sidebar_groups(self) -> list[dict[str, Any]]:
        return [dict(group) for group in self._sidebar_groups]

    sidebarGroups = Property("QVariantList", get_sidebar_groups, notify=sidebarGroupsChanged)

    def get_all_tags(self) -> list[str]:
        return list(self._ordered_tags)

    allTags = Property("QStringList", get_all_tags, notify=sidebarGroupsChanged)

    def get_filling_developers(self) -> bool:
        return self._fill_dev_worker is not None

    fillingDevelopers = Property(
        bool,
        get_filling_developers,
        notify=fillingDevelopersChanged,
    )

    def get_selected_name(self) -> str:
        return self._selected_name

    def set_selected_name(self, name: str) -> None:
        val = name or ""
        if val == self._selected_name:
            return
        self._selected_name = val
        self.selectedNameChanged.emit()
        self.selectedGameChanged.emit()

    selectedName = Property(str, get_selected_name, set_selected_name, notify=selectedNameChanged)

    def get_selected_game(self) -> dict[str, Any]:
        if not self._selected_name:
            return {}
        entry = self._list_model.entry_by_name(self._selected_name)
        if entry is None:
            return {}
        timetracker_cfg = self._user_settings.get(config.USER_CONF_TIMETRACKER, {})
        timetracker_enabled = bool(timetracker_cfg.get("timetracking", False))
        stats = self._session_stats.get(entry.name, {})
        folder_names = [
            f["name"]
            for f in self._folder_mgr.list_folders()
            if entry.name in f.get("games", [])
        ]
        return {
            "name": entry.name,
            "coverUrl": entry.cover_url,
            "prefix": entry.prefix,
            "path": entry.path,
            "status": entry.status,
            "tags": list(entry.tags),
            "developers": list(entry.developers),
            "folders": folder_names,
            "lastPlayed": entry.last_played,
            "lastPlayedText": entry.last_played if entry.last_played else self._tr("Never"),
            "totalSeconds": entry.total_seconds,
            "playtimeText": entry.playtime_text,
            "isRunning": entry.is_running,
            "isWine": entry.is_wine,
            "vndb": entry.vndb,
            "sessionLength": stats.get("session_length", "00:00:00"),
            "sessionPlaytime": stats.get("session_playtime", "00:00:00"),
            "sessionTotalPlaytime": stats.get("total_playtime", "00:00:00"),
            "trackingActive": bool(entry.is_running and timetracker_enabled),
        }

    selectedGame = Property("QVariantMap", get_selected_game, notify=selectedGameChanged)

    def get_selected_cover_accent(self) -> QColor:
        if not self._selected_name:
            return QColor(0, 0, 0, 0)
        entry = self._list_model.entry_by_name(self._selected_name)
        if entry is None or not entry.cover_url:
            return QColor(0, 0, 0, 0)
        return _extract_cover_accent(entry.cover_url)

    selectedCoverAccent = Property(QColor, get_selected_cover_accent, notify=selectedGameChanged)

    def _cover_local_path_for(self, name: str) -> str:
        if not name:
            return ""
        entry = self._list_model.entry_by_name(name)
        if entry is None or not entry.cover_url:
            return ""
        if isinstance(entry.cover_url, QUrl):
            return entry.cover_url.toLocalFile() if entry.cover_url.isLocalFile() else ""
        raw = str(entry.cover_url)
        return QUrl(raw).toLocalFile() if raw.startswith("file:") else raw

    def _active_backdrop_name(self) -> str:
        return self._preview_name if self._preview_name else self._selected_name

    def _selected_cover_local_path(self) -> str:
        return self._cover_local_path_for(self._active_backdrop_name())

    @Slot(str)
    def setBackdropPreview(self, name: str) -> None:
        val = (name or "").strip()
        if val == self._preview_name:
            return
        self._preview_name = val
        self.selectedCoverBlurUrlChanged.emit()

    @Slot()
    def clearBackdropPreview(self) -> None:
        if not self._preview_name:
            return
        self._preview_name = ""
        self.selectedCoverBlurUrlChanged.emit()

    def get_selected_cover_blur_url(self) -> str:
        local_path = self._selected_cover_local_path()
        if not local_path:
            return ""
        cached_url = self._cover_blur_service.get_cached_url(local_path)
        if cached_url:
            return cached_url
        self._cover_blur_service.request_blur(local_path)
        return ""

    selectedCoverBlurUrl = Property(str, get_selected_cover_blur_url, notify=selectedCoverBlurUrlChanged)

    def _on_cover_blur_ready(self, source_path: str, _blur_path: str) -> None:
        local_path = self._selected_cover_local_path()
        if not local_path:
            return
        try:
            if Path(source_path).resolve() == Path(local_path).resolve():
                self.selectedCoverBlurUrlChanged.emit()
        except OSError:
            pass

    def _group_expanded(self, group_id: str) -> bool:
        default = _GROUP_EXPANDED_DEFAULTS.get(group_id, True)
        val = self._ui_settings().value(f"Sidebar/GroupExpanded_{group_id}", default)
        if isinstance(val, str):
            return val.lower() not in ("false", "0", "no", "")
        return bool(val)

    @Slot(str, bool)
    def setGroupExpanded(self, group_id: str, expanded: bool) -> None:
        if group_id not in _GROUP_EXPANDED_DEFAULTS:
            return
        ui_settings = self._ui_settings()
        ui_settings.setValue(f"Sidebar/GroupExpanded_{group_id}", bool(expanded))
        ui_settings.sync()
        for group in self._sidebar_groups:
            if group["id"] == group_id:
                group["expanded"] = bool(expanded)
        self.sidebarGroupsChanged.emit()

    @Slot(str)
    def toggleGroupExpanded(self, group_id: str) -> None:
        if group_id not in _GROUP_EXPANDED_DEFAULTS:
            return
        self.setGroupExpanded(group_id, not self._group_expanded(group_id))

    def _sync_saved_tags(self) -> list[str]:
        """以 saved_labels 为顺序基准，将游戏中出现但不在表中的标签追加到表尾。"""
        raw_saved = self._user_settings.get(config.USER_CONF_SAVED_LABELS, [])
        ordered = normalize_str_list(raw_saved)
        seen = set(ordered)
        for row in range(self._list_model.rowCount()):
            entry = self._list_model.item_at(row)
            if entry is None:
                continue
            for tag in entry.tags:
                if tag not in seen:
                    seen.add(tag)
                    ordered.append(tag)
        if ordered != list(raw_saved or []):
            self._user_settings.set(config.USER_CONF_SAVED_LABELS, ordered)
        return ordered

    def _sync_proxy_sort(self) -> None:
        self._proxy.set_sort_state(self._sort_key)

    def _rebuild_sidebar_groups(self) -> None:
        self._ordered_tags = self._sync_saved_tags()

        sources = SourceRepository.list_sources()
        folders = self._folder_mgr.list_folders()

        status_counts: dict[str, int] = {key: 0 for key in VALID_STATUSES}
        source_counts: dict[str, int] = {src.id: 0 for src in sources}
        ungrouped_count = 0
        dev_counts: dict[str, int] = {}
        game_sources: dict[str, str] = {}
        valid_game_names: set[str] = set()

        for row in range(self._list_model.rowCount()):
            entry = self._list_model.item_at(row)
            if entry is None:
                continue
            valid_game_names.add(entry.name)
            st = entry.status if entry.status in status_counts else "not_started"
            status_counts[st] += 1

            src_id = resolve_source_id(entry.path, sources)
            game_sources[entry.name] = src_id
            if src_id and src_id in source_counts:
                source_counts[src_id] += 1
            else:
                ungrouped_count += 1

            for dev in entry.developers:
                dev_counts[dev] = dev_counts.get(dev, 0) + 1

        folder_games_map: dict[str, set[str]] = {
            f["id"]: {g for g in f["games"] if g in valid_game_names}
            for f in folders
        }
        self._proxy.set_filter_context(game_sources, folder_games_map)

        groups: list[dict[str, Any]] = [
            {
                "id": "status",
                "title": self._tr("Play Status"),
                "expanded": self._group_expanded("status"),
                "items": [
                    {
                        "filterKind": "status",
                        "filterValue": key,
                        "text": self._tr(label),
                        "icon": icon,
                        "count": status_counts[key],
                    }
                    for key, label, icon in _STATUS_SPECS
                ],
            }
        ]

        source_items: list[dict[str, Any]] = [
            {
                "filterKind": "source",
                "filterValue": src.id,
                "text": src.name or src.path,
                "icon": "hard-drive",
                "count": source_counts.get(src.id, 0),
            }
            for src in sources
        ]
        source_items.append(
            {
                "filterKind": "ungrouped",
                "filterValue": "",
                "text": self._tr("Ungrouped"),
                "icon": "ellipsis",
                "count": ungrouped_count,
            }
        )
        groups.append(
            {
                "id": "sources",
                "title": self._tr("Directories"),
                "expanded": self._group_expanded("sources"),
                "items": source_items,
            }
        )

        folder_items: list[dict[str, Any]] = [
            {
                "filterKind": "folder",
                "filterValue": f["id"],
                "text": f["name"],
                "icon": "folder",
                "count": len(folder_games_map.get(f["id"], set())),
                "canMoveUp": idx > 0,
                "canMoveDown": idx < len(folders) - 1,
            }
            for idx, f in enumerate(folders)
        ]
        groups.append(
            {
                "id": "folders",
                "title": self._tr("Folders"),
                "expanded": self._group_expanded("folders"),
                "items": folder_items,
            }
        )

        if dev_counts:
            sorted_devs = sorted(dev_counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))
            groups.append(
                {
                    "id": "developers",
                    "title": self._tr("Developers"),
                    "expanded": self._group_expanded("developers"),
                    "items": [
                        {
                            "filterKind": "developer",
                            "filterValue": dev,
                            "text": dev,
                            "icon": "layers",
                            "count": count,
                        }
                        for dev, count in sorted_devs
                    ],
                }
            )

        self._sidebar_groups = groups
        self.sidebarGroupsChanged.emit()

    @Slot()
    def refresh(self) -> None:
        self._search_timer.stop()
        self._list_model.reload()
        if self._selected_name and self._list_model.entry_by_name(self._selected_name) is None:
            self._selected_name = ""
            self.selectedNameChanged.emit()
        self._sync_proxy_sort()
        self._rebuild_sidebar_groups()
        self.availablePrefixesChanged.emit()
        self.selectedGameChanged.emit()
        self.countsChanged.emit()

    @Slot(str, str)
    def setGameStatus(self, game: str, status: str) -> None:
        if status not in VALID_STATUSES:
            return
        card = GameManager.get_game(game)
        if card is None:
            return
        if card.status == status:
            return
        GameManager.update_game(game, {"status": status})
        self._list_model.refreshGame(game)
        self._rebuild_sidebar_groups()
        self.countsChanged.emit()
        if game == self._selected_name:
            self.selectedGameChanged.emit()

    @Slot(str, "QVariantList")
    def setGameTags(self, game: str, tags: list[Any]) -> None:
        card = GameManager.get_game(game)
        if card is None:
            return
        cleaned = normalize_str_list(tags)
        GameManager.update_game(game, {"tags": cleaned})
        self._list_model.refreshGame(game)
        self._rebuild_sidebar_groups()
        self.countsChanged.emit()
        if game == self._selected_name:
            self.selectedGameChanged.emit()

    @Slot(str, str)
    def toggleGameTag(self, game: str, tag: str) -> None:
        clean = (tag or "").strip()
        if not clean:
            return
        card = GameManager.get_game(game)
        if card is None:
            return
        next_tags = list(card.tags)
        if clean in next_tags:
            next_tags.remove(clean)
        else:
            next_tags.append(clean)
        self.setGameTags(game, next_tags)

    @Slot(str, result=str)
    def createFolder(self, name: str) -> str:
        try:
            created = self._folder_mgr.create(name)
        except ValueError as exc:
            self.toastRequested.emit(str(exc), "warning")
            return ""
        self._rebuild_sidebar_groups()
        self.countsChanged.emit()
        return created["id"]

    @Slot(str, str, result=bool)
    def renameFolder(self, folder_id: str, new_name: str) -> bool:
        try:
            self._folder_mgr.rename(folder_id, new_name)
        except ValueError as exc:
            self.toastRequested.emit(str(exc), "warning")
            return False
        self._rebuild_sidebar_groups()
        self.countsChanged.emit()
        return True

    @Slot(str, result=bool)
    def deleteFolder(self, folder_id: str) -> bool:
        if not self._folder_mgr.delete(folder_id):
            return False
        if self._filter_kind == "folder" and self._filter_value == folder_id:
            self._filter_kind = "all"
            self._filter_value = ""
            self._proxy.set_filter("all", "")
            self.filterChanged.emit()
        self._rebuild_sidebar_groups()
        self.countsChanged.emit()
        return True

    @Slot(str, str, result=bool)
    def toggleGameFolder(self, game: str, folder_id: str) -> bool:
        if self._list_model.entry_by_name(game) is None and GameManager.get_game(game) is None:
            return False
        if folder_id in self._folder_mgr.folders_of(game):
            self._folder_mgr.remove_game(folder_id, game)
            in_folder = False
        else:
            try:
                self._folder_mgr.add_game(folder_id, game)
            except ValueError:
                return False
            in_folder = True
        self._rebuild_sidebar_groups()
        self.countsChanged.emit()
        return in_folder

    @Slot(str, str, result=bool)
    def addGameToFolder(self, game: str, folder_id: str) -> bool:
        if self._list_model.entry_by_name(game) is None and GameManager.get_game(game) is None:
            return False
        try:
            added = self._folder_mgr.add_game(folder_id, game)
        except ValueError:
            return False
        if added:
            self._rebuild_sidebar_groups()
            self.countsChanged.emit()
        return added

    @Slot(str, result="QStringList")
    def foldersOfGame(self, game: str) -> list[str]:
        return self._folder_mgr.folders_of(game)

    @Slot(str, int, result=bool)
    def moveFolder(self, folder_id: str, offset: int) -> bool:
        if not self._folder_mgr.move(folder_id, offset):
            return False
        self._rebuild_sidebar_groups()
        return True

    @Slot(str, int, result=bool)
    def reorderFolder(self, folder_id: str, target_index: int) -> bool:
        folders = self._folder_mgr.list_folders()
        ids = [f["id"] for f in folders]
        if folder_id not in ids or len(ids) <= 1:
            return False
        clamped = max(0, min(len(ids) - 1, int(target_index)))
        cur_idx = ids.index(folder_id)
        if cur_idx == clamped:
            return False
        ids.pop(cur_idx)
        ids.insert(clamped, folder_id)
        if not self._folder_mgr.reorder(ids):
            return False
        self._rebuild_sidebar_groups()
        return True

    @Slot(str)
    def openFolderPicker(self, folder_id: str) -> None:
        self._folder_picker_id = folder_id or ""
        entries = [
            (entry.name, entry.prefix)
            for row in range(self._list_model.rowCount())
            if (entry := self._list_model.item_at(row)) is not None
        ]
        folders = self._folder_mgr.list_folders()
        target = next((f for f in folders if f["id"] == self._folder_picker_id), None)
        checked = set(target["games"]) if target is not None else set()
        self._folder_picker_model.load(entries, checked)

    @Slot(str)
    def setFolderPickerSearch(self, query: str) -> None:
        self._folder_picker_model.set_search(query)

    @Slot(int)
    def toggleFolderPickerRow(self, row: int) -> None:
        self._folder_picker_model.toggle_row(row)

    @Slot(result=bool)
    def commitFolderPicker(self) -> bool:
        if not self._folder_picker_id:
            return False
        ok = self._folder_mgr.set_games(
            self._folder_picker_id,
            self._folder_picker_model.selected_names(),
        )
        self._folder_picker_id = ""
        if not ok:
            return False
        self._rebuild_sidebar_groups()
        self.countsChanged.emit()
        return True

    @Slot(str)
    def setPendingNewGameFolder(self, folder_id: str) -> None:
        self._pending_new_game_folder_id = str(folder_id or "").strip()

    @Slot()
    def clearPendingNewGameFolder(self) -> None:
        self._pending_new_game_folder_id = ""

    @Slot(str, result="QVariantMap")
    def menuStateFor(self, name: str) -> dict[str, Any]:
        entry = self._list_model.entry_by_name(name)
        is_wine = entry.is_wine if entry is not None else False
        is_running = self._session.is_running(name)
        th_settings = self._user_settings.get(config.USER_CONF_TEXTHOOKER, {})
        return {
            "name": name,
            "isRunning": is_running,
            "isWine": is_wine,
            "texthookerEnabled": bool(th_settings.get("enabled", False)) and is_wine,
            "advancedSupported": self._platform.supports(Feature.ADVANCED_SETTINGS),
            "steamSupported": self._platform.supports(Feature.STEAM_SHORTCUTS),
            "status": entry.status if entry is not None else "not_started",
            "folders": self._folder_mgr.folders_of(name),
            "allFolders": [
                {"id": f["id"], "name": f["name"]}
                for f in self._folder_mgr.list_folders()
            ],
        }

    @Slot(str)
    def launch(self, name: str) -> None:
        self._set_launching_name(name)
        self._session.launch(name)

    @Slot(str)
    def stop(self, name: str) -> None:
        if self._launching_name == name:
            self._clear_launching_name()
        self._session.stop(name)

    @Slot(str)
    def toggleRun(self, name: str) -> None:
        if self._session.is_running(name):
            self.stop(name)
        else:
            self.launch(name)

    @Slot(str, bool)
    def answerFailure(self, request_id: str, proceed: bool) -> None:
        if not proceed:
            self._clear_launching_name()
        self._session.answer_failure(request_id, proceed)

    @Slot(str, bool)
    def answerPreflightWarning(self, request_id: str, proceed: bool) -> None:
        if not proceed:
            self._clear_launching_name()
        self._session.answer_preflight_warning(request_id, proceed)

    @Slot(str, str)
    def answerConflict(self, request_id: str, resolution: str) -> None:
        self._session.answer_conflict(request_id, resolution)

    @Slot(str)
    def duplicate(self, name: str) -> None:
        try:
            if GameManager.duplicate_game(name):
                self.refresh()
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))

    def _prune_cover_blur_orphans(self) -> None:
        # 从 GameManager 读取全量游戏，避免过滤/搜索状态下误删其他游戏的缓存
        valid_paths = []
        for card in GameManager.list_games().values():
            local_cover = SystemUtils.get_cover_path(card.cover_path, card.vndb)
            if local_cover:
                valid_paths.append(local_cover)
        self._cover_blur_service.schedule_prune_orphans(valid_paths)

    @Slot(str)
    def delete(self, name: str) -> None:
        try:
            if GameManager.delete_game(name):
                if self._selected_name == name:
                    self._selected_name = ""
                    self.selectedNameChanged.emit()
                self.refresh()
                self._prune_cover_blur_orphans()
                self.gameDeleted.emit(name)
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))

    @Slot(str, str)
    def exportTo(self, name: str, file_url: str) -> None:
        save_path = QUrl(file_url).toLocalFile() or file_url
        if not save_path:
            return
        if not save_path.lower().endswith(".json"):
            save_path += ".json"
        try:
            json_data = GameManager.export_game(name)
            with open(save_path, "w", encoding="utf-8") as handle:
                json.dump(json_data, handle, indent=4, ensure_ascii=False)
            self.toastRequested.emit(
                self._tr("Game '{}' exported").format(name),
                "success",
            )
        except Exception as exc:
            logger.error("导出游戏 '%s' 失败: %s", name, exc)
            self.errorOccurred.emit(self._tr("Failed to export"), str(exc))

    @Slot(str)
    def browseFiles(self, name: str) -> None:
        card = GameManager.get_game(name)
        if card is None:
            return
        try:
            DesktopService.browse_files(card.path)
        except ValueError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))

    @Slot(str)
    def openTexthooker(self, name: str) -> None:
        card = GameManager.get_game(name)
        if card is None:
            return
        th_settings = self._user_settings.get(config.USER_CONF_TEXTHOOKER, {})
        texthooker_path = th_settings.get("path", "")
        if not texthooker_path:
            self.errorOccurred.emit(
                self._tr("Error"),
                self._tr("Texthooker path missing. Set it up in settings."),
            )
            return
        try:
            runner = LauncherWineGame("texthook")
            runner.run_texthooker(
                texthooker_path,
                card.prefix,
                gamescope=card.gamescope,
                target_exe_path=card.path,
            )
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))

    @Slot(str, str)
    def runWineTool(self, name: str, tool: str) -> None:
        card = GameManager.get_game(name)
        if card is None:
            return
        try:
            LauncherWineGame("UtilityMode").run_in_prefix(tool, card.prefix)
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))

    @Slot(str)
    def openBash(self, name: str) -> None:
        card = GameManager.get_game(name)
        if card is None:
            return
        try:
            LauncherWineGame("UtilityMode").open_terminal(card.prefix)
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))

    @Slot(str)
    @Slot(str, str)
    def addDesktopShortcut(self, name: str, file_url: str = "") -> None:
        card = GameManager.get_game(name)
        if card is None:
            return
        target_path = QUrl(file_url).toLocalFile() or file_url
        if not target_path:
            try:
                SystemUtils.create_desktop_shortcut(card.name, card.cover_path)
            except FileNotFoundError:
                default_path = str(Path.home() / f"vn-manager-{card.name}.desktop")
                self.desktopShortcutNeedsPath.emit(name, default_path)
            except RuntimeError as exc:
                self.errorOccurred.emit(self._tr("Error"), str(exc))
            return

        if not target_path.lower().endswith(".desktop"):
            target_path += ".desktop"
        try:
            SystemUtils.create_desktop_shortcut(card.name, card.cover_path, target_path=target_path)
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))

    @Slot(str)
    def addSteamShortcut(self, name: str) -> None:
        card = GameManager.get_game(name)
        if card is None:
            return
        try:
            SystemUtils.add_to_steam(card)
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))

    @Slot(str, str)
    def runInPrefix(self, exe_url: str, prefix: str) -> None:
        exe_path = (QUrl(exe_url).toLocalFile() or exe_url or "").strip()
        prefix_name = (prefix or "").strip()
        if not exe_path or not prefix_name:
            return
        try:
            LauncherWineGame("Temp_Installer").run_in_prefix(exe_path, prefix_name)
        except Exception as exc:
            logger.error("在 Prefix '%s' 中运行 '%s' 失败: %s", prefix_name, exe_path, exc)
            self.errorOccurred.emit(self._tr("Error"), str(exc))

    @Slot(str, str)
    def onGameSaved(self, original_name: str, new_name: str) -> None:
        pending_folder = self._pending_new_game_folder_id
        if original_name == "" and pending_folder and new_name:
            self._pending_new_game_folder_id = ""
            try:
                self._folder_mgr.add_game(pending_folder, new_name)
            except ValueError:
                pass
        self.refresh()
        if new_name:
            self.set_selected_name(new_name)

    @Slot(str)
    def onGameDeleted(self, name: str) -> None:
        if self._selected_name == name:
            self._selected_name = ""
            self.selectedNameChanged.emit()
        self.refresh()
        self._prune_cover_blur_orphans()

    @Slot(str)
    def openLogs(self, name: str) -> None:
        if name:
            self.logsRequested.emit(name)

    @Slot(str)
    def clearSessionStats(self, name: str) -> None:
        self._on_tracking_stopped(name)

    @staticmethod
    def _valid_vndb_id(raw: Any) -> str:
        val = str(raw or "").strip()
        if not val or val.lower().startswith("sgdb"):
            return ""
        return val

    @Slot()
    def fillDevelopers(self) -> None:
        """后台批量补全所有含有效 VNDB ID 游戏的开发商。"""
        if self._fill_dev_worker is not None:
            return
        games = GameManager.list_games()
        targets: list[tuple[str, str]] = []
        no_id_skipped = 0
        for game_name, card in games.items():
            vid = self._valid_vndb_id(card.vndb)
            if vid:
                targets.append((game_name, vid))
            else:
                no_id_skipped += 1
        self._start_fill_developers(targets, no_id_skipped)

    @Slot(str)
    def fillGameDeveloper(self, name: str) -> None:
        """仅针对指定游戏从 VNDB 补全开发商。"""
        if self._fill_dev_worker is not None:
            return
        card = GameManager.get_game(name)
        if card is None:
            return
        vid = self._valid_vndb_id(card.vndb)
        if not vid:
            self.toastRequested.emit(self._tr("No VNDB ID set for this game"), "warning")
            return
        self._start_fill_developers([(name, vid)], 0)

    def _start_fill_developers(
        self,
        targets: list[tuple[str, str]],
        no_id_skipped: int,
    ) -> None:
        if not targets:
            self.toastRequested.emit(
                self._tr("Filled {filled}, skipped {skipped}").format(
                    filled=0,
                    skipped=no_id_skipped,
                ),
                "success",
            )
            return

        worker = VndbDevelopersBatchWorker([vid for _, vid in targets])
        self._fill_dev_worker = worker
        self._fill_dev_targets = targets
        self._fill_dev_no_id_skipped = no_id_skipped
        self.fillingDevelopersChanged.emit()
        worker.batch_finished.connect(
            lambda res, w=worker: self._on_fill_developers_finished(w, res)
        )
        worker.finished.connect(
            lambda w=worker: self._retired_dev_workers.discard(w)
        )
        worker.start()

    def _on_fill_developers_finished(
        self,
        worker: VndbDevelopersBatchWorker,
        mapped: Optional[dict[str, list[str]]],
    ) -> None:
        if worker is not self._fill_dev_worker:
            return
        targets = self._fill_dev_targets
        no_id_skipped = self._fill_dev_no_id_skipped
        self._retired_dev_workers.add(worker)
        self._fill_dev_worker = None
        self._fill_dev_targets = []
        self._fill_dev_no_id_skipped = 0
        self.fillingDevelopersChanged.emit()

        if mapped is None:
            self.toastRequested.emit(
                self._tr("Failed to fetch developers from VNDB"),
                "error",
            )
            return

        by_lower = {k.lower(): v for k, v in mapped.items()}
        filled = 0
        skipped = no_id_skipped
        for game_name, vid in targets:
            devs = mapped.get(vid) if vid in mapped else by_lower.get(vid.lower())
            if devs is None:
                skipped += 1
                continue
            card = GameManager.get_game(game_name)
            if card is None:
                skipped += 1
                continue
            card.developers = list(devs)
            GameManager.update_game(game_name, card.to_dict())
            filled += 1

        if filled > 0:
            self.refresh()
        self.toastRequested.emit(
            self._tr("Filled {filled}, skipped {skipped}").format(
                filled=filled,
                skipped=skipped,
            ),
            "success",
        )

    def _on_metadata_updated(self, name: str) -> None:
        self._list_model.refreshGame(name)
        self._rebuild_sidebar_groups()
        if name == self._selected_name:
            self.selectedGameChanged.emit()

    def _on_tracking_stopped(self, name: str) -> None:
        self._session_stats.pop(name, None)
        if name == self._selected_name:
            self.selectedGameChanged.emit()

    def _on_game_started(self, name: str) -> None:
        if self._launching_name == name:
            self._clear_launching_name()
        self._list_model.setRunning(name, True)
        if name == self._selected_name:
            self.selectedGameChanged.emit()

    def _on_game_stopped(self, name: str) -> None:
        if self._launching_name == name:
            self._clear_launching_name()
        self._session_stats.pop(name, None)
        self._list_model.refreshGame(name)
        self._rebuild_sidebar_groups()
        if self._sort_key in ("latest", "playtime"):
            self._sync_proxy_sort()
        if name == self._selected_name:
            self.selectedGameChanged.emit()

    def _on_tracking_updated(self, name: str, stats: dict) -> None:
        self._session_stats[name] = dict(stats)
        if name == self._selected_name:
            self.selectedGameChanged.emit()

    def _on_launch_failed(self, name: str, error: str) -> None:
        if self._launching_name == name or not name:
            self._clear_launching_name()
        self.errorOccurred.emit(self._tr("Error"), error)

    def _on_launch_crashed(self, name: str, summary: str, _returncode: int) -> None:
        if self._launching_name == name:
            self._clear_launching_name()
        title = self._tr("Launch Failed: %1").replace("%1", name)
        self.launchCrashOccurred.emit(name, title, summary)

    def _on_background_sync_result(self, kind: str, name: str, ok: bool, message: str) -> None:
        if kind == "savedata":
            if ok:
                self.toastRequested.emit(self._tr("Gdrive synced successfully"), "success")
            else:
                self.errorOccurred.emit(
                    self._tr("Savedata Cloud Sync Failed"),
                    self._tr(
                        "Background save backup failed for '{name}':\n{error_message}\n\n"
                        "You can sync the data manually from settings."
                    ).format(name=name, error_message=message),
                )
        elif kind == "tracking" and not ok:
            self.errorOccurred.emit(
                self._tr("Timetracking Cloud Sync Failed"),
                self._tr(
                    "Background timetracking backup failed for {app_name}:\n{error_message}"
                ).format(app_name=name, error_message=message),
            )

    # --- VNDB 自动匹配与重新匹配独立区块 ---

    def _ensure_auto_match_connected(self) -> None:
        if getattr(self, "_auto_match_connected", False):
            return
        from services.metadata.auto_match_service import AutoMatchService

        svc = AutoMatchService.get_instance()
        svc.matched.connect(self._on_auto_match_matched)
        svc.skipped.connect(self._on_auto_match_skipped)
        svc.finished.connect(self._on_auto_match_finished)
        self._auto_match_connected = True
        self._rematch_pending: set[str] = set()

    @Slot(str)
    def rematch(self, name: str) -> None:
        """为指定游戏重新执行高置信度 VNDB/Bangumi 自动匹配。"""
        clean_name = str(name or "").strip()
        if not clean_name or GameManager.get_game(clean_name) is None:
            return
        self._ensure_auto_match_connected()
        self._rematch_pending.add(clean_name)

        from services.metadata.auto_match_service import AutoMatchService

        AutoMatchService.get_instance().enqueue_names(
            [clean_name],
            overwrite_vndb=True,
            overwrite_bangumi=True,
        )

    def _on_auto_match_matched(self, name: str, item_id: str) -> None:
        self._list_model.refreshGame(name)
        if name == self._selected_name:
            self.selectedGameChanged.emit()
        pending = getattr(self, "_rematch_pending", None)
        if pending is not None and name in pending:
            pending.discard(name)
            self.toastRequested.emit(
                self._tr("Matched metadata entry: {item_id}").format(item_id=item_id),
                "success",
            )

    def _on_auto_match_skipped(self, name: str) -> None:
        pending = getattr(self, "_rematch_pending", None)
        if pending is not None and name in pending:
            pending.discard(name)
            msg = self._tr("No high-confidence match found")
            self.toastRequested.emit(msg, "warning")
            self.rematchFailed.emit(name, msg)

    def _on_auto_match_finished(self) -> None:
        pending = getattr(self, "_rematch_pending", None)
        if pending is not None:
            pending.clear()
