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

from core.game_manager import GameManager
from core.metadata.detail_store import DetailStore
from core.metadata.user_overrides import format_display_subtitle
from core.model.game_card import GameCard
from core.prefix_manager import PrefixManager
from core.system_utils import SystemUtils
from core.timetracker.log_manager import LogManager
from services.game_metadata_service import GameMetadataService
from services.game_process_manager import GameProcessManager

logger = logging.getLogger(__name__)


def format_duration(seconds: int) -> str:
    """将秒数向下取整格式化为 10h 50m / 30m / <1m / 0m。"""
    sec = max(0, int(seconds))
    if sec == 0:
        return QCoreApplication.translate("GameListModel", "{}m").format(0)
    if sec < 60:
        return QCoreApplication.translate("GameListModel", "<1m")
    h = sec // 3600
    m = (sec % 3600) // 60
    if h > 0:
        return QCoreApplication.translate("GameListModel", "{h}h {m}m").format(h=h, m=m)
    return QCoreApplication.translate("GameListModel", "{}m").format(m)


def format_playtime(seconds: int) -> str:
    """将累计秒数格式化为 10h 50m 或 30m；不超过 60 秒返回空串，与旧列表一致。"""
    if seconds <= 60:
        return ""
    return format_duration(seconds)


@dataclass
class GameEntry:
    """列表模型内部缓存条目。"""

    name: str
    cover_url: QUrl
    prefix: str
    path: str
    status: str
    tags: list[str]
    developers: list[str]
    last_played: str
    total_seconds: int
    playtime_text: str
    is_running: bool
    is_wine: bool
    vndb: str
    display_name: str = ""
    subtitle: str = ""
    log_name: str = ""


class GameListModel(QAbstractListModel):
    """游戏库基础列表模型，支持全量重载与按名称增量刷新。"""

    NameRole = Qt.ItemDataRole.UserRole + 1
    CoverUrlRole = Qt.ItemDataRole.UserRole + 2
    PrefixRole = Qt.ItemDataRole.UserRole + 3
    PathRole = Qt.ItemDataRole.UserRole + 4
    StatusRole = Qt.ItemDataRole.UserRole + 5
    TagsRole = Qt.ItemDataRole.UserRole + 6
    DevelopersRole = Qt.ItemDataRole.UserRole + 7
    LastPlayedRole = Qt.ItemDataRole.UserRole + 8
    TotalSecondsRole = Qt.ItemDataRole.UserRole + 9
    PlaytimeTextRole = Qt.ItemDataRole.UserRole + 10
    IsRunningRole = Qt.ItemDataRole.UserRole + 11
    IsWineRole = Qt.ItemDataRole.UserRole + 12
    DisplayNameRole = Qt.ItemDataRole.UserRole + 13
    SubtitleRole = Qt.ItemDataRole.UserRole + 14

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
            self.StatusRole: b"status",
            self.TagsRole: b"tags",
            self.DevelopersRole: b"developers",
            self.LastPlayedRole: b"lastPlayed",
            self.TotalSecondsRole: b"totalSeconds",
            self.PlaytimeTextRole: b"playtimeText",
            self.IsRunningRole: b"isRunning",
            self.IsWineRole: b"isWine",
            self.DisplayNameRole: b"displayName",
            self.SubtitleRole: b"subtitle",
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
        if role == self.StatusRole:
            return entry.status
        if role == self.TagsRole:
            return list(entry.tags)
        if role == self.DevelopersRole:
            return list(entry.developers)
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
        if role == self.DisplayNameRole:
            return entry.display_name or entry.name
        if role == self.SubtitleRole:
            return entry.subtitle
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

    def entry_by_log_name(self, log_name: str) -> Optional[GameEntry]:
        """按日志标识查找第一个匹配的游戏条目，空串返回 None。"""
        if not log_name:
            return None
        for entry in self._items:
            if entry.log_name == log_name:
                return entry
        return None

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
        log_mgr: LogManager,
        playtime_cache: dict[str, int],
        process_mgr: GameProcessManager,
        title_context: tuple[str, str, list[str]],
        detail_store: DetailStore,
    ) -> GameEntry:
        log_name = log_mgr.get_log_name_from_path(card)
        if log_name not in playtime_cache:
            playtime_cache[log_name] = log_mgr.get_total_app_playtime(log_name)
        total_seconds = playtime_cache[log_name]
        display_name = GameMetadataService.resolve_card_display_title(
            card, context=title_context, detail_store=detail_store
        )
        prefix = card.prefix or ""
        return GameEntry(
            name=card.name,
            cover_url=self._build_cover_url(card),
            prefix=prefix,
            path=card.path or "",
            status=card.status,
            tags=list(card.tags),
            developers=list(card.developers),
            last_played=card.last_played or "",
            total_seconds=total_seconds,
            playtime_text=format_playtime(total_seconds),
            is_running=process_mgr.is_game_running(card.name),
            is_wine=PrefixManager.is_wine_game(card),
            vndb=card.vndb or "",
            display_name=display_name,
            subtitle=format_display_subtitle(card.developers, prefix),
            log_name=log_name,
        )

    def _rebuild_index(self) -> None:
        self._index_by_name = {entry.name: i for i, entry in enumerate(self._items)}

    def reload(self) -> None:
        games = GameManager.list_games()
        log_mgr = LogManager()
        playtime_cache: dict[str, int] = {}
        process_mgr = GameProcessManager.get_instance()
        title_context = GameMetadataService.read_title_display_context()
        detail_store = DetailStore()

        new_items = [
            self._build_entry(
                card, log_mgr, playtime_cache, process_mgr, title_context, detail_store
            )
            for card in games.values()
        ]

        self.beginResetModel()
        self._items = new_items
        self._rebuild_index()
        self.endResetModel()

    def refreshGame(self, name: str) -> bool:
        card = GameManager.get_game(name)
        if card is None:
            self.removeGame(name)
            return False

        log_mgr = LogManager()
        process_mgr = GameProcessManager.get_instance()
        title_context = GameMetadataService.read_title_display_context()
        detail_store = DetailStore()
        entry = self._build_entry(card, log_mgr, {}, process_mgr, title_context, detail_store)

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


class ContinueGamesModel(QAbstractListModel):
    """「继续游玩」横向卡片模型：从 GameListModel 按最近游玩时间与总时长选出前 N 项。"""

    def __init__(
        self,
        source_model: GameListModel,
        limit: int = 3,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._source = source_model
        self._limit = max(1, int(limit))
        self._rows: list[GameEntry] = []

        self._source.modelReset.connect(self.rebuild)
        self._source.rowsInserted.connect(self.rebuild)
        self._source.rowsRemoved.connect(self.rebuild)
        self._source.dataChanged.connect(self.rebuild)
        self.rebuild()

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._rows)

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

    def rebuild(self, *_args: Any) -> None:
        items: list[GameEntry] = []
        for row in range(self._source.rowCount()):
            entry = self._source.item_at(row)
            if entry is not None:
                items.append(entry)

        # 最近游玩时间优先（字符串 ISO/YYYY-MM-DD HH:MM:SS 可直接字典序比较），其次总时长与名称
        items.sort(
            key=lambda e: (
                e.last_played or "",
                e.total_seconds,
                "" if e.last_played else e.name.lower(),
            ),
            reverse=True,
        )
        selected = items[: self._limit]
        self.beginResetModel()
        self._rows = selected
        self.endResetModel()
