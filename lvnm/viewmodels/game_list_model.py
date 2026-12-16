from dataclasses import dataclass
import logging
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import (
    QAbstractListModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    QUrl,
)

from core import config
from core.game_manager import GameManager
from core.model.game_card import GameCard
from core.prefix_manager import PrefixManager
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils
from core.timetracker.log_manager import LogManager
from services.game_process_manager import GameProcessManager

logger = logging.getLogger(__name__)


def format_playtime(seconds: int) -> str:
    """将累计秒数格式化为 10h 50m 或 30m；不超过 60 秒返回空串，与旧列表一致。"""
    if seconds <= 60:
        return ""
    h = seconds // 3600
    m = (seconds % 3600) // 60
    if h > 0:
        return QCoreApplication.translate("GameListModel", "{h}h {m}m").format(h=h, m=m)
    return QCoreApplication.translate("GameListModel", "{}m").format(m)


@dataclass
class GameEntry:
    """列表模型内部缓存条目。"""

    name: str
    cover_url: QUrl
    prefix: str
    path: str
    label: str
    last_played: str
    total_seconds: int
    playtime_text: str
    is_running: bool
    is_wine: bool
    section: str
    vndb: str


class GameListModel(QAbstractListModel):
    """游戏库基础列表模型，支持全量重载与按名称增量刷新。"""

    NameRole = Qt.ItemDataRole.UserRole + 1
    CoverUrlRole = Qt.ItemDataRole.UserRole + 2
    PrefixRole = Qt.ItemDataRole.UserRole + 3
    PathRole = Qt.ItemDataRole.UserRole + 4
    LabelRole = Qt.ItemDataRole.UserRole + 5
    LastPlayedRole = Qt.ItemDataRole.UserRole + 6
    TotalSecondsRole = Qt.ItemDataRole.UserRole + 7
    PlaytimeTextRole = Qt.ItemDataRole.UserRole + 8
    IsRunningRole = Qt.ItemDataRole.UserRole + 9
    IsWineRole = Qt.ItemDataRole.UserRole + 10
    SectionRole = Qt.ItemDataRole.UserRole + 11

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._items: list[GameEntry] = []
        self._index_by_name: dict[str, int] = {}

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._items)

    def roleNames(self) -> dict[int, Any]:
        return {
            self.NameRole: b"name",
            self.CoverUrlRole: b"coverUrl",
            self.PrefixRole: b"prefix",
            self.PathRole: b"path",
            self.LabelRole: b"label",
            self.LastPlayedRole: b"lastPlayed",
            self.TotalSecondsRole: b"totalSeconds",
            self.PlaytimeTextRole: b"playtimeText",
            self.IsRunningRole: b"isRunning",
            self.IsWineRole: b"isWine",
            self.SectionRole: b"section",
        }

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._items):
            return None
        entry = self._items[row]
        if role in (self.NameRole, Qt.ItemDataRole.DisplayRole):
            return entry.name
        if role == self.CoverUrlRole:
            return entry.cover_url
        if role == self.PrefixRole:
            return entry.prefix
        if role == self.PathRole:
            return entry.path
        if role == self.LabelRole:
            return entry.label
        if role == self.LastPlayedRole:
            return entry.last_played
        if role == self.TotalSecondsRole:
            return entry.total_seconds
        if role == self.PlaytimeTextRole:
            return entry.playtime_text
        if role == self.IsRunningRole:
            return entry.is_running
        if role == self.IsWineRole:
            return entry.is_wine
        if role == self.SectionRole:
            return entry.section
        return None

    def item_at(self, row: int) -> Optional[GameEntry]:
        if 0 <= row < len(self._items):
            return self._items[row]
        return None

    def entry_by_name(self, name: str) -> Optional[GameEntry]:
        row = self._index_by_name.get(name)
        if row is None:
            return None
        return self._items[row]

    @staticmethod
    def _build_cover_url(card: GameCard) -> QUrl:
        local_cover = SystemUtils.get_cover_path(card.cover_path, card.vndb)
        if not local_cover:
            return QUrl()
        cover_path = Path(local_cover)
        try:
            stat = cover_path.stat()
        except OSError:
            return QUrl()
        base = QUrl.fromLocalFile(str(cover_path.resolve())).toString()
        # 附加文件修改时间版本号，防止同名封面覆盖后 QML Image 沿用旧缓存
        return QUrl(f"{base}?v={stat.st_mtime_ns}")

    def _build_entry(
        self,
        card: GameCard,
        saved_labels_set: set[str],
        log_mgr: LogManager,
        playtime_cache: dict[str, int],
        process_mgr: GameProcessManager,
    ) -> GameEntry:
        log_name = log_mgr.get_log_name_from_path(card)
        if log_name not in playtime_cache:
            playtime_cache[log_name] = log_mgr.get_total_app_playtime(log_name)
        total_seconds = playtime_cache[log_name]
        raw_label = getattr(card, "label", "") or ""
        section = raw_label if raw_label in saved_labels_set else ""
        return GameEntry(
            name=card.name,
            cover_url=self._build_cover_url(card),
            prefix=card.prefix or "",
            path=card.path or "",
            label=raw_label,
            last_played=card.last_played or "",
            total_seconds=total_seconds,
            playtime_text=format_playtime(total_seconds),
            is_running=process_mgr.is_game_running(card.name),
            is_wine=PrefixManager.is_wine_game(card),
            section=section,
            vndb=card.vndb or "",
        )

    def _rebuild_index(self) -> None:
        self._index_by_name = {entry.name: i for i, entry in enumerate(self._items)}

    @staticmethod
    def _resolve_saved_labels(saved_labels: Optional[list[str]]) -> set[str]:
        if saved_labels is None:
            saved_labels = SettingsManager().get(config.USER_CONF_SAVED_LABELS, [])
        return set(saved_labels or [])

    def reload(self, saved_labels: Optional[list[str]] = None) -> None:
        games = GameManager.list_games()
        saved_set = self._resolve_saved_labels(saved_labels)
        log_mgr = LogManager()
        playtime_cache: dict[str, int] = {}
        process_mgr = GameProcessManager.get_instance()

        new_items = [
            self._build_entry(card, saved_set, log_mgr, playtime_cache, process_mgr)
            for card in games.values()
        ]

        self.beginResetModel()
        self._items = new_items
        self._rebuild_index()
        self.endResetModel()

    def refreshGame(self, name: str, saved_labels: Optional[list[str]] = None) -> bool:
        card = GameManager.get_game(name)
        if card is None:
            self.removeGame(name)
            return False

        saved_set = self._resolve_saved_labels(saved_labels)
        log_mgr = LogManager()
        process_mgr = GameProcessManager.get_instance()
        entry = self._build_entry(card, saved_set, log_mgr, {}, process_mgr)

        row = self._index_by_name.get(name)
        if row is not None:
            self._items[row] = entry
            idx = self.index(row, 0)
            self.dataChanged.emit(idx, idx)
            return True

        pos = len(self._items)
        self.beginInsertRows(QModelIndex(), pos, pos)
        self._items.append(entry)
        self._index_by_name[name] = pos
        self.endInsertRows()
        return True

    def removeGame(self, name: str) -> bool:
        row = self._index_by_name.get(name)
        if row is None:
            return False
        self.beginRemoveRows(QModelIndex(), row, row)
        self._items.pop(row)
        self._rebuild_index()
        self.endRemoveRows()
        return True

    def setRunning(self, name: str, running: bool) -> bool:
        row = self._index_by_name.get(name)
        if row is None:
            return False
        entry = self._items[row]
        if entry.is_running == running:
            return False
        entry.is_running = running
        idx = self.index(row, 0)
        self.dataChanged.emit(idx, idx, [self.IsRunningRole])
        return True

    def updateSections(self, saved_labels: list[str]) -> None:
        saved_set = set(saved_labels)
        for row, entry in enumerate(self._items):
            next_section = entry.label if entry.label in saved_set else ""
            if next_section != entry.section:
                entry.section = next_section
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx, [self.SectionRole])
