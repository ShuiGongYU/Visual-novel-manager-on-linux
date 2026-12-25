from datetime import date
import math
from typing import Any, Optional, Sequence

from PySide6.QtCore import (
    QAbstractListModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QUrl,
    Qt,
    Property,
    Signal,
    Slot,
)

from core.config import QT_TRANSLATE_NOOP
from core.game_manager import GameManager
from core.metadata.detail_store import DetailStore
from core.timetracker.log_manager import LogManager
from core.timetracker.play_stats import (
    RANGE_KEYS,
    SHORT_SESSION_SECONDS,
    Bucket,
    PlaySession,
    RankEntry,
    axis_scale,
    daily_buckets,
    summarize,
)
from services.game_metadata_service import GameMetadataService
from viewmodels.game_list_model import GameListModel, format_duration
from viewmodels.language_manager import LanguageManager
from viewmodels.tracking_entries_vm import TrackingEntriesViewModel, format_day_label

_VIEW_MODES = ("playtime", "profile")
_RANGE_OPTIONS: tuple[tuple[str, str], ...] = (
    ("last7", QT_TRANSLATE_NOOP("StatsViewModel", "Last 7 Days")),
    ("last30", QT_TRANSLATE_NOOP("StatsViewModel", "Last 30 Days")),
    ("year", QT_TRANSLATE_NOOP("StatsViewModel", "This Year")),
    ("all", QT_TRANSLATE_NOOP("StatsViewModel", "All Time")),
)
_DEFAULT_RANK_LIMIT = 10


def _format_date(target: date, pattern: str) -> str:
    return LanguageManager.get_instance().locale().toString(target, pattern)


def _clean_title(title: str) -> str:
    raw = (title or "").strip()
    if " — " in raw:
        return raw.split(" — ")[0].strip()
    return raw


def _bucket_axis_label(bucket: Bucket, total: int, today: date) -> str:
    d = bucket.start
    if bucket.unit == "day":
        if total <= 7:
            if d == today:
                return QCoreApplication.translate("StatsViewModel", "Today")
            return _format_date(d, "ddd")
        days_ago = (today - d).days
        if days_ago % 5 == 0:
            return f"{d.month}/{d.day}"
        return ""
    if bucket.unit == "month":
        return _format_date(d, QCoreApplication.translate("StatsViewModel", "MMM"))
    return str(d.year)


def _bucket_tooltip_date(bucket: Bucket, today: date) -> str:
    d = bucket.start
    if bucket.unit == "day":
        return format_day_label(d, today)
    if bucket.unit == "month":
        return _format_date(d, QCoreApplication.translate("StatsViewModel", "MMM yyyy"))
    return str(d.year)


class ChartSeries(QObject):
    """统一的柱状图数据对象，供总览与单游戏视图共享。"""

    changed = Signal()

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._labels: list[str] = []
        self._categories: list[str] = []
        self._values: list[float] = []
        self._secondary_values: list[float] = []
        self._tooltips: list[str] = []
        self._max_value = 60.0
        self._tick_interval = 15.0
        self._label_format = "%.0fm"
        self._has_data = False
        self._snapshot: Optional[tuple[Any, ...]] = None

    def get_labels(self) -> list[str]:
        return list(self._labels)

    labels = Property("QStringList", get_labels, notify=changed)

    def get_categories(self) -> list[str]:
        return list(self._categories)

    categories = Property("QStringList", get_categories, notify=changed)

    def get_values(self) -> list[float]:
        return list(self._values)

    values = Property("QVariantList", get_values, notify=changed)

    def get_secondary_values(self) -> list[float]:
        return list(self._secondary_values)

    secondaryValues = Property("QVariantList", get_secondary_values, notify=changed)

    def get_max_value(self) -> float:
        return self._max_value

    maxValue = Property(float, get_max_value, notify=changed)

    def get_tick_interval(self) -> float:
        return self._tick_interval

    tickInterval = Property(float, get_tick_interval, notify=changed)

    def get_label_format(self) -> str:
        return self._label_format

    labelFormat = Property(str, get_label_format, notify=changed)

    def get_has_data(self) -> bool:
        return self._has_data

    hasData = Property(bool, get_has_data, notify=changed)

    @Slot(int, result=str)
    def tooltip(self, index: int) -> str:
        idx = int(index)
        if idx < 0 or idx >= len(self._tooltips):
            return ""
        return self._tooltips[idx]

    def update_from_buckets(self, buckets: list[Bucket], today: date) -> None:
        no_play = QCoreApplication.translate("StatsViewModel", "No playtime")
        self.update_from_seconds(
            [_bucket_axis_label(b, len(buckets), today) for b in buckets],
            [f"{b.unit}:{b.start.isoformat()}" for b in buckets],
            [b.seconds for b in buckets],
            [
                f"{_bucket_tooltip_date(b, today)} · {format_duration(b.seconds) if b.seconds > 0 else no_play}"
                for b in buckets
            ],
        )

    def update_from_seconds(
        self,
        labels: list[str],
        categories: list[str],
        seconds: Sequence[float],
        tooltips: list[str],
    ) -> None:
        """按秒数更新，纵轴自动取分钟或小时。"""
        max_seconds = int(max(seconds, default=0))
        scale = axis_scale(max_seconds)
        self._apply(
            labels,
            categories,
            [s / scale.unit_seconds for s in seconds],
            [],
            tooltips,
            top=scale.top,
            step=scale.step,
            label_format="%.0fm" if scale.unit_seconds == 60 else "%.0fh",
            has_data=max_seconds > 0,
        )

    def update_from_counts(
        self,
        labels: list[str],
        categories: list[str],
        values: Sequence[int],
        secondary_values: Sequence[int],
        tooltips: list[str],
    ) -> None:
        """按数量更新两组对比值，纵轴只取整数刻度。"""
        max_count = max((*values, *secondary_values), default=0)
        step = max(1, math.ceil(max_count / 4))
        self._apply(
            labels,
            categories,
            [float(v) for v in values],
            [float(v) for v in secondary_values],
            tooltips,
            top=max(1, math.ceil(max_count / step)) * step,
            step=step,
            label_format="%.0f",
            has_data=max_count > 0,
        )

    def _apply(
        self,
        labels: list[str],
        categories: list[str],
        values: list[float],
        secondary_values: list[float],
        tooltips: list[str],
        *,
        top: int,
        step: int,
        label_format: str,
        has_data: bool,
    ) -> None:
        # 数据没变就不发信号，避免重新进页时柱子再次升起
        snapshot = (labels, categories, values, secondary_values, tooltips, top, step, label_format)
        if snapshot == self._snapshot:
            return
        self._snapshot = snapshot
        self._labels = labels
        self._categories = categories
        self._values = values
        self._secondary_values = secondary_values
        self._tooltips = tooltips
        self._max_value = float(top)
        self._tick_interval = float(step)
        self._label_format = label_format
        self._has_data = has_data
        self.changed.emit()


class RankingListModel(QAbstractListModel):
    """游戏排行列表模型。"""

    AppRole = Qt.ItemDataRole.UserRole + 1
    NameRole = Qt.ItemDataRole.UserRole + 2
    CoverUrlRole = Qt.ItemDataRole.UserRole + 3
    DurationTextRole = Qt.ItemDataRole.UserRole + 4
    RatioRole = Qt.ItemDataRole.UserRole + 5

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._rows: list[dict[str, Any]] = []

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._rows)

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.AppRole: b"app",
            self.NameRole: b"name",
            self.CoverUrlRole: b"coverUrl",
            self.DurationTextRole: b"durationText",
            self.RatioRole: b"ratio",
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
        if role == self.AppRole:
            return item["app"]
        if role in (self.NameRole, Qt.ItemDataRole.DisplayRole):
            return item["name"]
        if role == self.CoverUrlRole:
            return item["coverUrl"]
        if role == self.DurationTextRole:
            return item["durationText"]
        if role == self.RatioRole:
            return item["ratio"]
        return None

    def set_rows(self, rows: list[dict[str, Any]]) -> None:
        if rows == self._rows:
            return
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()


class StatsViewModel(QObject):
    """统计页视图模型：承载总览图表、游戏排行与单游戏下钻统计。"""

    rangeOptionsChanged = Signal()
    rangeKeyChanged = Signal()
    viewModeChanged = Signal()
    overviewChanged = Signal()
    rankingChanged = Signal()
    gameChanged = Signal()
    sessionsUpdated = Signal()

    def __init__(
        self,
        log_manager: Optional[LogManager] = None,
        entries: Optional[TrackingEntriesViewModel] = None,
        game_list_model: Optional[GameListModel] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._log_manager = log_manager or LogManager()
        self._entries = entries
        self._game_list = game_list_model
        self._chart = ChartSeries(self)
        self._game_chart = ChartSeries(self)
        self._ranking_model = RankingListModel(self)

        self._sessions_cache: list[PlaySession] = []
        self._display_by_log_key: dict[str, str] = {}
        self._full_ranking: list[RankEntry] = []
        self._view_mode = "playtime"
        self._range_key = "last7"
        self._show_all_ranking = False
        self._hidden_ranking_count = 0

        self._has_any_data = False
        self._has_period_data = False
        self._period_title = ""
        self._total_hours = 0
        self._total_minutes = 0
        self._compare_text = ""
        self._active_days_text = ""
        self._daily_average_text = ""
        self._longest_text = ""
        self._longest_date_text = ""

        self._game_opened = False
        self._current_game_app = ""
        self._game_name = ""
        self._game_cover_url = QUrl()
        self._game_total_hours = 0
        self._game_total_minutes = 0
        self._game_summary_text = ""

        if self._entries is not None:
            self._entries.changed.connect(self._on_entries_changed)
            self._entries.currentAppChanged.connect(self._on_entries_app_changed)
        if self._game_list is not None:
            self._game_list.modelReset.connect(self._on_game_list_changed)
            self._game_list.rowsInserted.connect(self._on_game_list_changed)
            self._game_list.rowsRemoved.connect(self._on_game_list_changed)
            self._game_list.dataChanged.connect(self._on_game_list_changed)
        LanguageManager.get_instance().languageChanged.connect(self._on_language_changed)

        self.refresh()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("StatsViewModel", text)

    def _today(self) -> date:
        return date.today()

    def _on_language_changed(self) -> None:
        self.rangeOptionsChanged.emit()
        self._recompute_overview()
        if self._game_opened:
            self._recompute_game()

    def _on_entries_changed(self) -> None:
        self._reload_cache()
        self._recompute_overview()
        # 删除日志后页面正在淡出，保留旧数据避免闪空
        if self._game_opened:
            self._recompute_game()

    def _on_entries_app_changed(self) -> None:
        if self._game_opened and self._entries is not None and not self._entries.currentApp:
            self.closeGame()

    def _on_game_list_changed(self, *_args: Any) -> None:
        # 游戏库改名/换封面时仅更新展示元数据，不重读磁盘 CSV
        self._rebuild_ranking()
        if self._game_opened:
            self._update_game_identity()
            self.gameChanged.emit()

    def resolve_game_meta(self, app: str, fallback_title: str = "") -> tuple[str, QUrl]:
        if self._game_list is not None:
            entry = self._game_list.entry_by_log_name(app)
            if entry is not None:
                return (entry.display_name or entry.name), entry.cover_url
        else:
            mapped = self._display_by_log_key.get((app or "").lower(), "")
            if mapped:
                return mapped, QUrl()
        cleaned = _clean_title(fallback_title)
        return (cleaned or app), QUrl()

    def _latest_session_title(self, app: str) -> str:
        for s in self._sessions_cache:
            if s.app == app and s.title:
                return s.title
        return ""

    # ---- View mode & range properties ----

    def get_view_mode(self) -> str:
        return self._view_mode

    viewMode = Property(str, get_view_mode, notify=viewModeChanged)

    @Slot(str)
    def setViewMode(self, mode: str) -> None:
        if mode not in _VIEW_MODES or mode == self._view_mode:
            return
        self._view_mode = mode
        self.viewModeChanged.emit()

    def get_range_options(self) -> list[dict[str, str]]:
        return [{"key": key, "label": self._tr(label)} for key, label in _RANGE_OPTIONS]

    rangeOptions = Property("QVariantList", get_range_options, notify=rangeOptionsChanged)

    def get_range_key(self) -> str:
        return self._range_key

    rangeKey = Property(str, get_range_key, notify=rangeKeyChanged)

    @Slot(str)
    def setRange(self, key: str) -> None:
        if key not in RANGE_KEYS or key == self._range_key:
            return
        self._range_key = key
        self._show_all_ranking = False
        self.rangeKeyChanged.emit()
        self._recompute_overview()

    # ---- Overview properties ----

    def get_has_any_data(self) -> bool:
        return self._has_any_data

    hasAnyData = Property(bool, get_has_any_data, notify=overviewChanged)

    def get_has_period_data(self) -> bool:
        return self._has_period_data

    hasPeriodData = Property(bool, get_has_period_data, notify=overviewChanged)

    def get_period_title(self) -> str:
        return self._period_title

    periodTitle = Property(str, get_period_title, notify=overviewChanged)

    def get_total_hours(self) -> int:
        return self._total_hours

    totalHours = Property(int, get_total_hours, notify=overviewChanged)

    def get_total_minutes(self) -> int:
        return self._total_minutes

    totalMinutes = Property(int, get_total_minutes, notify=overviewChanged)

    def get_compare_text(self) -> str:
        return self._compare_text

    compareText = Property(str, get_compare_text, notify=overviewChanged)

    def get_active_days_text(self) -> str:
        return self._active_days_text

    activeDaysText = Property(str, get_active_days_text, notify=overviewChanged)

    def get_daily_average_text(self) -> str:
        return self._daily_average_text

    dailyAverageText = Property(str, get_daily_average_text, notify=overviewChanged)

    def get_longest_text(self) -> str:
        return self._longest_text

    longestText = Property(str, get_longest_text, notify=overviewChanged)

    def get_longest_date_text(self) -> str:
        return self._longest_date_text

    longestDateText = Property(str, get_longest_date_text, notify=overviewChanged)

    def get_chart(self) -> ChartSeries:
        return self._chart

    chart = Property(QObject, get_chart, constant=True)

    # ---- Ranking properties ----

    def get_ranking(self) -> RankingListModel:
        return self._ranking_model

    ranking = Property(QObject, get_ranking, constant=True)

    def get_hidden_ranking_count(self) -> int:
        return self._hidden_ranking_count

    hiddenRankingCount = Property(int, get_hidden_ranking_count, notify=rankingChanged)

    @Slot()
    def showAllRanking(self) -> None:
        if self._show_all_ranking:
            return
        self._show_all_ranking = True
        self._rebuild_ranking()

    # ---- Game detail properties ----

    def get_game_opened(self) -> bool:
        return self._game_opened

    gameOpened = Property(bool, get_game_opened, notify=gameChanged)

    def get_game_name(self) -> str:
        return self._game_name

    gameName = Property(str, get_game_name, notify=gameChanged)

    def get_game_cover_url(self) -> QUrl:
        return self._game_cover_url

    gameCoverUrl = Property(QUrl, get_game_cover_url, notify=gameChanged)

    def get_game_total_hours(self) -> int:
        return self._game_total_hours

    gameTotalHours = Property(int, get_game_total_hours, notify=gameChanged)

    def get_game_total_minutes(self) -> int:
        return self._game_total_minutes

    gameTotalMinutes = Property(int, get_game_total_minutes, notify=gameChanged)

    def get_game_summary_text(self) -> str:
        return self._game_summary_text

    gameSummaryText = Property(str, get_game_summary_text, notify=gameChanged)

    def get_game_chart(self) -> ChartSeries:
        return self._game_chart

    gameChart = Property(QObject, get_game_chart, constant=True)

    @Slot(str)
    def openGame(self, app: str) -> None:
        target = str(app or "").strip()
        if not target:
            return
        self._current_game_app = target
        # 记录列表每次直接读盘，汇总一并重读，避免两边对不上
        self._reload_cache()
        self._recompute_overview()
        self._recompute_game()
        if self._entries is not None:
            self._entries.selectApp(target)
        if not self._game_opened:
            self._game_opened = True
            self.gameChanged.emit()

    @Slot()
    def closeGame(self) -> None:
        # 仅切换可见标志，保留当前数据避免淡出期间闪空
        if self._game_opened:
            self._game_opened = False
            self.gameChanged.emit()

    # ---- Refresh & computation ----

    def _reload_cache(self) -> None:
        self._sessions_cache = self._log_manager.get_all_sessions()
        self._has_any_data = bool(self._sessions_cache)
        if self._game_list is None:
            self._display_by_log_key = self._build_display_name_map()
        self.sessionsUpdated.emit()

    def cached_sessions(self) -> list[PlaySession]:
        return list(self._sessions_cache)

    def _build_display_name_map(self) -> dict[str, str]:
        games = GameManager.list_games()
        if not games:
            return {}
        context = GameMetadataService.read_title_display_context()
        store = DetailStore()
        mapping: dict[str, str] = {}
        for card in games.values():
            display = GameMetadataService.resolve_card_display_title(
                card, context=context, detail_store=store
            )
            if not display:
                continue
            log_name = self._log_manager.get_log_name_from_path(card)
            if log_name:
                mapping[log_name.lower()] = display
        return mapping

    @Slot()
    def refresh(self) -> None:
        """重新读取磁盘日志并刷新总览与当前下钻游戏数据。"""
        self._reload_cache()
        self._recompute_overview()
        if self._game_opened:
            self._recompute_game()
            if self._entries is not None:
                self._entries.refreshEntries()

    def _period_title_for(self, key: str) -> str:
        if key == "last7":
            return self._tr("Last 7 days playtime")
        if key == "last30":
            return self._tr("Last 30 days playtime")
        if key == "year":
            return self._tr("This year playtime")
        return self._tr("All time playtime")

    def _compare_text_for(self, key: str, total_sec: int, prev_sec: Optional[int]) -> str:
        if prev_sec is None or key not in ("last7", "last30"):
            return ""
        days = 7 if key == "last7" else 30
        diff = total_sec - prev_sec
        if abs(diff) < 60:
            return self._tr("About the same as previous %1 days").replace("%1", str(days))
        diff_text = format_duration(abs(diff))
        if diff > 0:
            return (
                self._tr("%1 more than previous %2 days")
                .replace("%1", diff_text)
                .replace("%2", str(days))
            )
        return (
            self._tr("%1 less than previous %2 days")
            .replace("%1", diff_text)
            .replace("%2", str(days))
        )

    def _recompute_overview(self) -> None:
        today = self._today()
        summary = summarize(self._sessions_cache, self._range_key, today)

        self._has_period_data = bool(summary.ranking)
        self._period_title = self._period_title_for(self._range_key)
        self._total_hours = summary.total_seconds // 3600
        self._total_minutes = (summary.total_seconds % 3600) // 60
        self._compare_text = self._compare_text_for(
            self._range_key, summary.total_seconds, summary.previous_seconds
        )
        self._active_days_text = self._tr("%1 days").replace("%1", str(summary.active_days))
        if summary.active_days > 0:
            avg_sec = summary.total_seconds // summary.active_days
            self._daily_average_text = format_duration(avg_sec)
        else:
            self._daily_average_text = "—"

        if summary.longest is not None and summary.longest.active_seconds > 0:
            self._longest_text = format_duration(summary.longest.active_seconds)
            self._longest_date_text = format_day_label(summary.longest.start.date(), today)
        else:
            self._longest_text = "—"
            self._longest_date_text = ""

        self._chart.update_from_buckets(summary.buckets, today)
        self._full_ranking = summary.ranking
        self._rebuild_ranking()
        self.overviewChanged.emit()

    def _rebuild_ranking(self) -> None:
        full = self._full_ranking
        if self._show_all_ranking or len(full) <= _DEFAULT_RANK_LIMIT:
            shown = full
            self._hidden_ranking_count = 0
        else:
            shown = full[:_DEFAULT_RANK_LIMIT]
            self._hidden_ranking_count = len(full) - _DEFAULT_RANK_LIMIT

        max_sec = full[0].seconds if full else 0
        rows: list[dict[str, Any]] = []
        for entry in shown:
            name, cover_url = self.resolve_game_meta(entry.app, entry.title)
            ratio = (entry.seconds / max_sec) if max_sec > 0 else 0.0
            rows.append(
                {
                    "app": entry.app,
                    "name": name,
                    "coverUrl": cover_url,
                    "durationText": format_duration(entry.seconds),
                    "ratio": float(ratio),
                }
            )
        self._ranking_model.set_rows(rows)
        self.rankingChanged.emit()

    def _update_game_identity(self) -> None:
        fallback = self._latest_session_title(self._current_game_app)
        name, cover_url = self.resolve_game_meta(self._current_game_app, fallback)
        self._game_name = name
        self._game_cover_url = cover_url

    def _recompute_game(self) -> None:
        today = self._today()
        app = self._current_game_app
        app_sessions = [s for s in self._sessions_cache if s.app == app]
        self._update_game_identity()

        total_sec = sum(max(0, s.active_seconds) for s in app_sessions)
        self._game_total_hours = total_sec // 3600
        self._game_total_minutes = (total_sec % 3600) // 60

        daily_totals: dict[date, int] = {}
        normal_count = 0
        for s in app_sessions:
            sec = max(0, s.active_seconds)
            d = s.start.date()
            daily_totals[d] = daily_totals.get(d, 0) + sec
            if sec >= SHORT_SESSION_SECONDS:
                normal_count += 1
        active_days = sum(1 for sec in daily_totals.values() if sec >= SHORT_SESSION_SECONDS)

        if app_sessions:
            latest_day = max(s.start.date() for s in app_sessions)
            last_text = format_day_label(latest_day, today)
            self._game_summary_text = (
                self._tr("%1 days, %2 sessions, last played %3")
                .replace("%1", str(active_days))
                .replace("%2", str(normal_count))
                .replace("%3", last_text)
            )
        else:
            self._game_summary_text = self._tr("No sessions yet")

        buckets = daily_buckets(app_sessions, today, 30)
        self._game_chart.update_from_buckets(buckets, today)
        self.gameChanged.emit()
