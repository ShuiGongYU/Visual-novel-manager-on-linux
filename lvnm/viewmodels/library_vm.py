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

from core import config
from core.game_manager import GameManager
from core.launchers.launcher_wine_game import LauncherWineGame
from core.platform_profile import CURRENT_PLATFORM, Feature, PlatformProfile
from core.prefix_manager import PrefixManager
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils
from services.desktop_service import DesktopService
from services.game_metadata_service import GameMetadataService
from services.game_process_manager import GameProcessManager
from services.game_session_service import GameSessionService
from viewmodels.game_list_model import GameListModel

logger = logging.getLogger(__name__)

_LABEL_ORDER_KEY = "GameTab/LabelOrder"
_VALID_SORT_KEYS = ("latest", "playtime", "prefix", "name")


class GameProxyModel(QSortFilterProxyModel):
    """按搜索词、标签过滤并支持按分组内规则排序的代理模型。"""

    def __init__(
        self,
        source_model: GameListModel,
        *,
        section_only: Optional[str] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._section_only = section_only
        self._search_query = ""
        self._label_filter = ""
        self._sort_key = "latest"
        self._section_rank: dict[str, int] = {}
        self._group_by_section = False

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

    def set_label_filter(self, label_filter: str) -> None:
        if label_filter == self._label_filter:
            return
        self.beginFilterChange()
        self._label_filter = label_filter
        self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def set_sort_state(
        self,
        sort_key: str,
        section_rank: dict[str, int],
        group_by_section: bool,
    ) -> None:
        self._sort_key = sort_key if sort_key in _VALID_SORT_KEYS else "latest"
        self._section_rank = dict(section_rank)
        self._group_by_section = group_by_section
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

        if self._section_only is not None:
            return entry.section == self._section_only

        if self._label_filter == "__none__":
            return entry.section == ""
        if self._label_filter:
            return entry.section == self._label_filter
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

        if self._group_by_section and self._section_rank:
            default_rank = len(self._section_rank)
            left_rank = self._section_rank.get(left.section, default_rank)
            right_rank = self._section_rank.get(right.section, default_rank)
            if left_rank != right_rank:
                return left_rank < right_rank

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


class SectionListModel(QAbstractListModel):
    """按标签分段展示的模型，每段持有一个过滤到该标签的 GameProxyModel。"""

    LabelRole = Qt.ItemDataRole.UserRole + 1
    TitleRole = Qt.ItemDataRole.UserRole + 2
    ExpandedRole = Qt.ItemDataRole.UserRole + 3
    CanMoveUpRole = Qt.ItemDataRole.UserRole + 4
    CanMoveDownRole = Qt.ItemDataRole.UserRole + 5
    CountRole = Qt.ItemDataRole.UserRole + 6
    GamesModelRole = Qt.ItemDataRole.UserRole + 7

    def __init__(self, list_model: GameListModel, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._list_model = list_model
        self._sections: list[dict[str, Any]] = []
        self._proxies: dict[str, GameProxyModel] = {}

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._sections)

    def roleNames(self) -> dict[int, Any]:
        return {
            self.LabelRole: b"label",
            self.TitleRole: b"title",
            self.ExpandedRole: b"expanded",
            self.CanMoveUpRole: b"canMoveUp",
            self.CanMoveDownRole: b"canMoveDown",
            self.CountRole: b"count",
            self.GamesModelRole: b"gamesModel",
        }

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._sections):
            return None
        item = self._sections[row]
        if role == self.LabelRole:
            return item["label"]
        if role in (self.TitleRole, Qt.ItemDataRole.DisplayRole):
            return item["title"]
        if role == self.ExpandedRole:
            return item["expanded"]
        if role == self.CanMoveUpRole:
            return item["canMoveUp"]
        if role == self.CanMoveDownRole:
            return item["canMoveDown"]
        if role == self.CountRole:
            return item["proxy"].rowCount()
        if role == self.GamesModelRole:
            return item["proxy"]
        return None

    def _get_or_create_proxy(self, label: str, search_query: str, sort_key: str) -> GameProxyModel:
        proxy = self._proxies.get(label)
        if proxy is None:
            proxy = GameProxyModel(self._list_model, section_only=label, parent=self)
            self._proxies[label] = proxy
        proxy.set_search_query(search_query)
        proxy.set_sort_state(sort_key, {}, False)
        return proxy

    def rebuild(
        self,
        ordered_labels: list[str],
        expanded_map: dict[str, bool],
        search_query: str,
        sort_key: str,
    ) -> None:
        new_sections: list[dict[str, Any]] = []
        active_labels = set(ordered_labels)
        if ordered_labels:
            active_labels.add("")
            for idx, lbl in enumerate(ordered_labels):
                proxy = self._get_or_create_proxy(lbl, search_query, sort_key)
                new_sections.append(
                    {
                        "label": lbl,
                        "title": lbl,
                        "expanded": expanded_map.get(lbl, True),
                        "canMoveUp": idx > 0,
                        "canMoveDown": idx < len(ordered_labels) - 1,
                        "proxy": proxy,
                    }
                )
            uncat_proxy = self._get_or_create_proxy("", search_query, sort_key)
            new_sections.append(
                {
                    "label": "",
                    "title": QCoreApplication.translate("LibraryViewModel", "Uncategorized"),
                    "expanded": expanded_map.get("", True),
                    "canMoveUp": False,
                    "canMoveDown": False,
                    "proxy": uncat_proxy,
                }
            )

        self.beginResetModel()
        self._sections = new_sections
        for stale_lbl in list(self._proxies.keys()):
            if stale_lbl not in active_labels:
                stale = self._proxies.pop(stale_lbl)
                stale.deleteLater()
        self.endResetModel()

    def update_query_and_sort(self, search_query: str, sort_key: str) -> None:
        for row, sec in enumerate(self._sections):
            proxy: GameProxyModel = sec["proxy"]
            proxy.set_search_query(search_query)
            proxy.set_sort_state(sort_key, {}, False)
            idx = self.index(row, 0)
            self.dataChanged.emit(idx, idx, [self.CountRole])

    def set_expanded(self, label: str, expanded: bool) -> None:
        for row, sec in enumerate(self._sections):
            if sec["label"] == label:
                sec["expanded"] = expanded
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx, [self.ExpandedRole])
                return

    def refresh_counts(self) -> None:
        if not self._sections:
            return
        top = self.index(0, 0)
        bottom = self.index(len(self._sections) - 1, 0)
        self.dataChanged.emit(top, bottom, [self.CountRole])


class LibraryViewModel(QObject):
    """游戏库页面视图模型：过滤、排序、分组标签、会话启停与过渡入口。"""

    searchTextChanged = Signal()
    sortKeyChanged = Signal()
    labelFilterChanged = Signal()
    labelsChanged = Signal()
    selectedNameChanged = Signal()
    selectedGameChanged = Signal()
    countsChanged = Signal()
    availablePrefixesChanged = Signal()
    gameDeleted = Signal(str)

    errorOccurred = Signal(str, str)
    toastRequested = Signal(str, str)
    desktopShortcutNeedsPath = Signal(str, str)
    failurePrompt = Signal(str, str)
    conflictPrompt = Signal(str, str, list)
    syncProgress = Signal(str, str)
    runtimeSetup = Signal(str, bool)

    def __init__(
        self,
        *,
        bridge: Optional[Any] = None,
        platform: PlatformProfile = CURRENT_PLATFORM,
        ui_settings_file: Optional[Path | str] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._bridge = bridge
        self._platform = platform
        self._explicit_ui_settings_path = (
            Path(ui_settings_file) if ui_settings_file is not None else None
        )
        self._session = GameSessionService.get_instance()
        self._process_mgr = GameProcessManager.get_instance()
        self._metadata_service = GameMetadataService.get_instance()

        self._list_model = GameListModel(self)
        self._proxy = GameProxyModel(self._list_model, parent=self)
        self._sections_model = SectionListModel(self._list_model, parent=self)

        self._search_text = ""
        self._debounced_query = ""
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self._apply_search)

        saved_sort = self._user_settings.get(config.USER_CONF_SORT_BY_LIST, "latest")
        self._sort_key = saved_sort if saved_sort in _VALID_SORT_KEYS else "latest"
        self._label_filter = ""
        self._selected_name = ""
        self._labels: list[dict[str, Any]] = []
        self._ordered_labels: list[str] = []
        self._session_stats: dict[str, dict[str, str]] = {}

        self._proxy.rowsInserted.connect(self._emit_counts)
        self._proxy.rowsRemoved.connect(self._emit_counts)
        self._proxy.modelReset.connect(self._emit_counts)
        self._proxy.layoutChanged.connect(self._emit_counts)

        self._process_mgr.game_started.connect(self._on_game_started)
        self._process_mgr.game_stopped.connect(self._on_game_stopped)
        self._process_mgr.tracking_updated.connect(self._on_tracking_updated)
        self._metadata_service.metadata_updated.connect(self._on_metadata_updated)

        self._session.launch_requested_prompt.connect(self.failurePrompt)
        self._session.conflict_prompt.connect(self.conflictPrompt)
        self._session.sync_progress.connect(self.syncProgress)
        self._session.launch_failed.connect(self._on_launch_failed)
        self._session.runtime_setup.connect(self.runtimeSetup)
        self._session.background_sync_result.connect(self._on_background_sync_result)

        self._connect_bridge_signals()

        self.refresh()

    def _connect_bridge_signals(self) -> None:
        if self._bridge is None:
            return
        if hasattr(self._bridge, "legacyGamesChanged"):
            self._bridge.legacyGamesChanged.connect(self.refresh)
        if hasattr(self._bridge, "trackingStopped"):
            self._bridge.trackingStopped.connect(self._on_tracking_stopped)

    def _disconnect_bridge_signals(self) -> None:
        if self._bridge is None:
            return
        for sig_name, handler in (
            ("legacyGamesChanged", self.refresh),
            ("trackingStopped", self._on_tracking_stopped),
        ):
            sig = getattr(self._bridge, sig_name, None)
            if sig is not None:
                try:
                    sig.disconnect(handler)
                except (TypeError, RuntimeError):
                    pass

    def set_bridge(self, bridge: Optional[Any]) -> None:
        self._disconnect_bridge_signals()
        self._bridge = bridge
        self._connect_bridge_signals()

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

    def get_sections_model(self) -> SectionListModel:
        return self._sections_model

    sectionsModel = Property(QObject, get_sections_model, constant=True)

    def get_show_sections(self) -> bool:
        return self._label_filter == "" and len(self._ordered_labels) > 0

    showSections = Property(bool, get_show_sections, notify=labelsChanged)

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
        self._sections_model.update_query_and_sort(self._debounced_query, self._sort_key)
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
        self._sections_model.update_query_and_sort(self._debounced_query, self._sort_key)
        self.sortKeyChanged.emit()

    sortKey = Property(str, get_sort_key, set_sort_key, notify=sortKeyChanged)

    def get_label_filter(self) -> str:
        return self._label_filter

    def set_label_filter(self, label_filter: str) -> None:
        val = label_filter or ""
        if val == self._label_filter:
            return
        self._label_filter = val
        self._proxy.set_label_filter(val)
        self._sync_proxy_sort()
        self.labelFilterChanged.emit()
        self.labelsChanged.emit()
        self.countsChanged.emit()

    labelFilter = Property(str, get_label_filter, set_label_filter, notify=labelFilterChanged)

    def get_labels(self) -> list[dict[str, Any]]:
        return list(self._labels)

    labels = Property("QVariantList", get_labels, notify=labelsChanged)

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
        return {
            "name": entry.name,
            "coverUrl": entry.cover_url,
            "prefix": entry.prefix,
            "path": entry.path,
            "label": entry.label,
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

    def _get_ordered_labels(self, saved_labels: list[str]) -> list[str]:
        ui_settings = self._ui_settings()
        stored_order = ui_settings.value(_LABEL_ORDER_KEY, [])
        if isinstance(stored_order, str):
            stored_order = [stored_order] if stored_order else []
        else:
            stored_order = list(stored_order or [])

        unique_labels = list(dict.fromkeys(saved_labels))
        ordered_labels = [lbl for lbl in stored_order if lbl in unique_labels]
        missing_labels = sorted(
            (lbl for lbl in unique_labels if lbl not in ordered_labels),
            key=str.lower,
        )
        ordered_labels.extend(missing_labels)

        if ordered_labels != stored_order:
            ui_settings.setValue(_LABEL_ORDER_KEY, ordered_labels)
            ui_settings.sync()

        return ordered_labels

    def _sync_proxy_sort(self) -> None:
        rank = {lbl: idx for idx, lbl in enumerate(self._ordered_labels)}
        group_by_section = self._label_filter == "" and bool(self._ordered_labels)
        self._proxy.set_sort_state(self._sort_key, rank, group_by_section)

    def _rebuild_labels_and_sections(self, *, rebuild_sections_model: bool = True) -> None:
        saved_labels = list(self._user_settings.get(config.USER_CONF_SAVED_LABELS, []) or [])
        ordered_labels = self._get_ordered_labels(saved_labels)
        self._ordered_labels = ordered_labels

        counts: dict[str, int] = {lbl: 0 for lbl in ordered_labels}
        counts[""] = 0
        for row in range(self._list_model.rowCount()):
            entry = self._list_model.item_at(row)
            if entry is not None:
                sec = entry.section if entry.section in counts else ""
                counts[sec] += 1

        expanded_map: dict[str, bool] = {}
        label_entries: list[dict[str, Any]] = []
        for idx, lbl in enumerate(ordered_labels):
            expanded = bool(self._user_settings.get(f"section_expanded_{lbl}", True))
            expanded_map[lbl] = expanded
            label_entries.append(
                {
                    "name": lbl,
                    "count": counts[lbl],
                    "expanded": expanded,
                    "canMoveUp": idx > 0,
                    "canMoveDown": idx < len(ordered_labels) - 1,
                }
            )
        expanded_map[""] = bool(self._user_settings.get("section_expanded_", True))

        self._labels = label_entries
        self._sync_proxy_sort()
        if rebuild_sections_model:
            self._sections_model.rebuild(
                ordered_labels,
                expanded_map,
                self._debounced_query,
                self._sort_key,
            )
        else:
            self._sections_model.refresh_counts()
        self.labelsChanged.emit()

    @Slot()
    def refresh(self) -> None:
        self._search_timer.stop()
        saved_labels = list(self._user_settings.get(config.USER_CONF_SAVED_LABELS, []) or [])
        self._list_model.reload(saved_labels=saved_labels)
        if self._selected_name and self._list_model.entry_by_name(self._selected_name) is None:
            self._selected_name = ""
            self.selectedNameChanged.emit()
        self._rebuild_labels_and_sections(rebuild_sections_model=True)
        self.availablePrefixesChanged.emit()
        self.selectedGameChanged.emit()
        self.countsChanged.emit()

    @Slot(str, int)
    def moveLabel(self, name: str, offset: int) -> None:
        saved_labels = list(self._user_settings.get(config.USER_CONF_SAVED_LABELS, []) or [])
        ordered = self._get_ordered_labels(saved_labels)
        if name not in ordered:
            return
        idx = ordered.index(name)
        new_idx = idx + offset
        if new_idx < 0 or new_idx >= len(ordered):
            return
        ordered[idx], ordered[new_idx] = ordered[new_idx], ordered[idx]
        ui_settings = self._ui_settings()
        ui_settings.setValue(_LABEL_ORDER_KEY, ordered)
        ui_settings.sync()
        self._rebuild_labels_and_sections(rebuild_sections_model=True)

    @Slot(str, bool)
    def toggleSection(self, name: str, expanded: bool) -> None:
        self._user_settings.set(f"section_expanded_{name}", bool(expanded))
        self._sections_model.set_expanded(name, bool(expanded))
        for item in self._labels:
            if item["name"] == name:
                item["expanded"] = bool(expanded)
        self.labelsChanged.emit()

    @Slot(str)
    def deleteLabel(self, name: str) -> None:
        saved_labels = list(self._user_settings.get(config.USER_CONF_SAVED_LABELS, []) or [])
        if name in saved_labels:
            saved_labels.remove(name)
            self._user_settings.set(config.USER_CONF_SAVED_LABELS, saved_labels)

        self._get_ordered_labels(saved_labels)
        self._user_settings.remove(f"section_expanded_{name}")

        all_games = GameManager.list_games()
        for gname, card in all_games.items():
            if getattr(card, "label", "") == name:
                card.label = ""
                GameManager.update_game(gname, card.to_dict())

        if self._label_filter == name:
            self._label_filter = ""
            self._proxy.set_label_filter("")
            self.labelFilterChanged.emit()

        self.refresh()

    @Slot(str, result=bool)
    def addLabel(self, name: str) -> bool:
        clean = (name or "").strip()
        if not clean:
            return False
        saved_labels = list(self._user_settings.get(config.USER_CONF_SAVED_LABELS, []) or [])
        if clean not in saved_labels:
            saved_labels.append(clean)
            self._user_settings.set(config.USER_CONF_SAVED_LABELS, saved_labels)
            self._list_model.updateSections(saved_labels)
            self._rebuild_labels_and_sections(rebuild_sections_model=True)
            self.countsChanged.emit()
        return True

    @Slot(str, str)
    def setGameLabel(self, game: str, label: str) -> None:
        card = GameManager.get_game(game)
        if card is None:
            return
        clean = (label or "").strip()
        current = (getattr(card, "label", "") or "").strip()
        card.label = "" if current == clean else clean
        GameManager.update_game(game, card.to_dict())

        saved_labels = list(self._user_settings.get(config.USER_CONF_SAVED_LABELS, []) or [])
        self._list_model.refreshGame(game, saved_labels=saved_labels)
        self._rebuild_labels_and_sections(rebuild_sections_model=False)
        self.countsChanged.emit()
        if game == self._selected_name:
            self.selectedGameChanged.emit()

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
            "currentLabel": entry.label if entry is not None else "",
            "labels": [item["name"] for item in self._labels],
        }

    @Slot(str)
    def launch(self, name: str) -> None:
        self._session.launch(name)

    @Slot(str)
    def stop(self, name: str) -> None:
        self._session.stop(name)

    @Slot(str)
    def toggleRun(self, name: str) -> None:
        if self._session.is_running(name):
            self._session.stop(name)
        else:
            self._session.launch(name)

    @Slot(str, bool)
    def answerFailure(self, request_id: str, proceed: bool) -> None:
        self._session.answer_failure(request_id, proceed)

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

    @Slot(str)
    def delete(self, name: str) -> None:
        try:
            if GameManager.delete_game(name):
                if self._selected_name == name:
                    self._selected_name = ""
                    self.selectedNameChanged.emit()
                self.refresh()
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
                default_path = str(Path.home() / f"lvnm-{card.name}.desktop")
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
    def onGameSaved(self, _original_name: str, new_name: str) -> None:
        self.refresh()
        if new_name:
            self.set_selected_name(new_name)

    @Slot(str)
    def onGameDeleted(self, name: str) -> None:
        if self._selected_name == name:
            self._selected_name = ""
            self.selectedNameChanged.emit()
        self.refresh()

    @Slot()
    def openLegacyImport(self) -> None:
        if self._bridge is not None and hasattr(self._bridge, "open_import_game"):
            self._bridge.open_import_game()

    @Slot(str)
    def openLegacyImages(self, name: str) -> None:
        if self._bridge is not None and hasattr(self._bridge, "open_image_management"):
            self._bridge.open_image_management(name)

    @Slot(str)
    def openLegacyAdvanced(self, name: str) -> None:
        if self._bridge is not None and hasattr(self._bridge, "open_advanced_settings"):
            self._bridge.open_advanced_settings(name)

    @Slot(str)
    def showLegacyLogs(self, name: str) -> None:
        if self._bridge is not None and hasattr(self._bridge, "show_logs"):
            self._bridge.show_logs(name)

    def _on_metadata_updated(self, name: str) -> None:
        saved_labels = list(self._user_settings.get(config.USER_CONF_SAVED_LABELS, []) or [])
        self._list_model.refreshGame(name, saved_labels=saved_labels)
        if name == self._selected_name:
            self.selectedGameChanged.emit()

    def _on_tracking_stopped(self, name: str) -> None:
        self._session_stats.pop(name, None)
        if name == self._selected_name:
            self.selectedGameChanged.emit()

    def _on_game_started(self, name: str) -> None:
        self._list_model.setRunning(name, True)
        if name == self._selected_name:
            self.selectedGameChanged.emit()

    def _on_game_stopped(self, name: str) -> None:
        self._session_stats.pop(name, None)
        saved_labels = list(self._user_settings.get(config.USER_CONF_SAVED_LABELS, []) or [])
        self._list_model.refreshGame(name, saved_labels=saved_labels)
        if self._sort_key in ("latest", "playtime"):
            self._sync_proxy_sort()
            self._sections_model.update_query_and_sort(self._debounced_query, self._sort_key)
        if name == self._selected_name:
            self.selectedGameChanged.emit()

    def _on_tracking_updated(self, name: str, stats: dict) -> None:
        self._session_stats[name] = dict(stats)
        if name == self._selected_name:
            self.selectedGameChanged.emit()

    def _on_launch_failed(self, _name: str, error: str) -> None:
        self.errorOccurred.emit(self._tr("Error"), error)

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
