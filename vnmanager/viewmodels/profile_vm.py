from __future__ import annotations

from typing import Any, Optional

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

from core.library_insights import (
    RATING_DIFF_NEUTRAL,
    CountEntry,
    LibraryInsights,
    RatingComparison,
    TagAffinity,
    estimate_backlog_time,
)
from core.metadata.detail import GameDetail
from core.metadata.detail_store import DetailStore
from core.metadata.tag_translation import translate_tag
from services.profile_loader import ProfileLoadWorker
from viewmodels.game_events import GameEvents
from viewmodels.game_list_model import GameListModel
from viewmodels.language_manager import LanguageManager
from viewmodels.stats_vm import ChartSeries


class InsightBarListModel(QAbstractListModel):
    """通用条形列表模型：供标签、会社、声优与待玩长度四组复用。"""

    NameRole = Qt.ItemDataRole.UserRole + 1
    ValueTextRole = Qt.ItemDataRole.UserRole + 2
    RatioRole = Qt.ItemDataRole.UserRole + 3
    HiddenRole = Qt.ItemDataRole.UserRole + 4
    KeyRole = Qt.ItemDataRole.UserRole + 5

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
            self.NameRole: b"name",
            self.ValueTextRole: b"valueText",
            self.RatioRole: b"ratio",
            self.HiddenRole: b"hidden",
            self.KeyRole: b"key",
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
        if role in (self.NameRole, Qt.ItemDataRole.DisplayRole):
            return item["name"]
        if role == self.ValueTextRole:
            return item["valueText"]
        if role == self.RatioRole:
            return item["ratio"]
        if role == self.HiddenRole:
            return item["hidden"]
        if role == self.KeyRole:
            return item["key"]
        return None

    def set_rows(self, rows: list[dict[str, Any]]) -> None:
        if rows == self._rows:
            return
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()


class ProfileViewModel(QObject):
    """画像视图模型：口味偏好、评分对比、会社/声优排行、通关进度与待玩估算。"""

    changed = Signal()
    tagsChanged = Signal()
    navigateToGames = Signal(str, list)   # (title, game_names)
    navigateToFilter = Signal(str, str)   # (kind, value)

    def __init__(
        self,
        *,
        game_list_model: Optional[GameListModel] = None,
        events: Optional[GameEvents] = None,
        detail_store: Optional[DetailStore] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._game_list = game_list_model
        self._events = events
        self._store = detail_store or DetailStore()
        self._detail_cache: dict[str, tuple[int, GameDetail]] = {}

        self._worker: Optional[ProfileLoadWorker] = None
        self._pending_reload = False
        self._insights: Optional[LibraryInsights] = None
        self._pace_args: tuple[int, int, int | None] = (0, 0, None)

        self._tag_tab = "theme"
        self._revealed_tags: set[str] = set()
        self._active = False

        self._tag_model = InsightBarListModel(self)
        self._dev_model = InsightBarListModel(self)
        self._va_model = InsightBarListModel(self)
        self._length_model = InsightBarListModel(self)
        self._rating_chart = ChartSeries(self)

        self._tag_subtitle = ""
        self._rating_avg_text = ""
        self._rating_compare_text = ""
        self._has_hidden_tags = False
        self._all_hidden_revealed = False
        self._status_segments: list[dict[str, Any]] = []
        self._backlog_hours = 0
        self._backlog_estimate_text = ""
        self._backlog_known_text = ""
        self._backlog_unknown_text = ""

        if self._events is not None:
            self._events.gamesChanged.connect(self._on_library_changed)
        if self._game_list is not None:
            self._game_list.modelReset.connect(self._on_library_changed)
            self._game_list.rowsInserted.connect(self._on_library_changed)
            self._game_list.rowsRemoved.connect(self._on_library_changed)
            self._game_list.dataChanged.connect(self._on_library_changed)
        LanguageManager.get_instance().languageChanged.connect(self._on_language_changed)

    @staticmethod
    def _tr(text: str, n: int = -1) -> str:
        return QCoreApplication.translate("ProfileViewModel", text, None, n)

    def _games_text(self, count: int) -> str:
        return self._tr("%n games", count)

    def _lang(self) -> str:
        return LanguageManager.get_instance().resolvedCode

    def set_pace_stats(
        self,
        recent_28d_seconds: int,
        recent_28d_active_days: int,
        earliest_session_age_days: int | None,
    ) -> None:
        next_args = (int(recent_28d_seconds), int(recent_28d_active_days), earliest_session_age_days)
        if next_args == self._pace_args:
            return
        self._pace_args = next_args
        if self._insights is not None:
            self._rebuild_backlog_texts()
            self.changed.emit()

    @Slot(bool)
    def setActive(self, active: bool) -> None:
        self._active = bool(active)
        if self._active:
            self.requestRefresh()

    def _on_library_changed(self, *_args: Any) -> None:
        if self._active:
            self.requestRefresh()

    def _on_language_changed(self) -> None:
        if self._insights is not None:
            self._rebuild_all()

    @Slot()
    def requestRefresh(self) -> None:
        """发起一次后台加载；运行中再次请求仅标记补跑一次，不并发。"""
        # 以 finished 是否送达为准：线程已停但信号还在排队时新建，会被旧信号误清掉
        if self._worker is not None:
            self._pending_reload = True
            return
        worker = ProfileLoadWorker(detail_store=self._store, detail_cache=self._detail_cache)
        worker.insightsReady.connect(self._on_insights_ready)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    def _on_insights_ready(self, insights: LibraryInsights, cache: dict[str, tuple[int, GameDetail]]) -> None:
        self._detail_cache = cache
        if insights == self._insights:
            return
        self._insights = insights
        self._rebuild_all()

    def _on_worker_finished(self) -> None:
        self._worker = None
        if self._pending_reload:
            self._pending_reload = False
            self.requestRefresh()

    # ---- Properties ----

    def get_loaded(self) -> bool:
        return self._insights is not None

    loaded = Property(bool, get_loaded, notify=changed)

    def get_total_games(self) -> int:
        return self._insights.total_games if self._insights is not None else 0

    totalGames = Property(int, get_total_games, notify=changed)

    def get_tag_tab(self) -> str:
        return self._tag_tab

    tagTab = Property(str, get_tag_tab, notify=tagsChanged)

    @Slot(str)
    def setTagTab(self, tab: str) -> None:
        if tab not in ("theme", "character") or tab == self._tag_tab:
            return
        self._tag_tab = tab
        self._rebuild_tags()

    def get_tag_model(self) -> InsightBarListModel:
        return self._tag_model

    tagModel = Property(QObject, get_tag_model, constant=True)

    def get_dev_model(self) -> InsightBarListModel:
        return self._dev_model

    devModel = Property(QObject, get_dev_model, constant=True)

    def get_va_model(self) -> InsightBarListModel:
        return self._va_model

    vaModel = Property(QObject, get_va_model, constant=True)

    def get_length_model(self) -> InsightBarListModel:
        return self._length_model

    lengthModel = Property(QObject, get_length_model, constant=True)

    def get_rating_chart(self) -> ChartSeries:
        return self._rating_chart

    ratingChart = Property(QObject, get_rating_chart, constant=True)

    def get_tag_subtitle(self) -> str:
        return self._tag_subtitle

    tagSubtitle = Property(str, get_tag_subtitle, notify=tagsChanged)

    def get_has_tags(self) -> bool:
        return self._tag_model.rowCount() > 0

    hasTags = Property(bool, get_has_tags, notify=tagsChanged)

    def get_has_developers(self) -> bool:
        return self._dev_model.rowCount() > 0

    hasDevelopers = Property(bool, get_has_developers, notify=changed)

    def get_has_voice_actors(self) -> bool:
        return self._va_model.rowCount() > 0

    hasVoiceActors = Property(bool, get_has_voice_actors, notify=changed)

    def get_has_tag_data(self) -> bool:
        return self._insights is not None and self._insights.has_tag_data

    hasTagData = Property(bool, get_has_tag_data, notify=changed)

    def get_has_hidden_tags(self) -> bool:
        return self._has_hidden_tags

    hasHiddenTags = Property(bool, get_has_hidden_tags, notify=tagsChanged)

    def get_all_hidden_revealed(self) -> bool:
        return self._all_hidden_revealed

    allHiddenRevealed = Property(bool, get_all_hidden_revealed, notify=tagsChanged)

    def get_has_ratings(self) -> bool:
        return self._insights is not None and self._insights.rating.rated_count > 0

    hasRatings = Property(bool, get_has_ratings, notify=changed)

    def get_rating_avg_text(self) -> str:
        return self._rating_avg_text

    ratingAvgText = Property(str, get_rating_avg_text, notify=changed)

    def get_rating_compare_text(self) -> str:
        return self._rating_compare_text

    ratingCompareText = Property(str, get_rating_compare_text, notify=changed)

    def get_status_segments(self) -> list[dict[str, Any]]:
        return list(self._status_segments)

    statusSegments = Property("QVariantList", get_status_segments, notify=changed)

    def get_has_backlog(self) -> bool:
        return self._insights is not None and self._insights.backlog.all_backlog_count > 0

    hasBacklog = Property(bool, get_has_backlog, notify=changed)

    def get_has_backlog_lengths(self) -> bool:
        return self._insights is not None and self._insights.backlog.known_count > 0

    hasBacklogLengths = Property(bool, get_has_backlog_lengths, notify=changed)

    def get_backlog_hours(self) -> int:
        return self._backlog_hours

    backlogHours = Property(int, get_backlog_hours, notify=changed)

    def get_backlog_estimate_text(self) -> str:
        return self._backlog_estimate_text

    backlogEstimateText = Property(str, get_backlog_estimate_text, notify=changed)

    def get_backlog_known_text(self) -> str:
        return self._backlog_known_text

    backlogKnownText = Property(str, get_backlog_known_text, notify=changed)

    def get_backlog_unknown_text(self) -> str:
        return self._backlog_unknown_text

    backlogUnknownText = Property(str, get_backlog_unknown_text, notify=changed)

    # ---- Helpers ----

    def _current_tags(self) -> tuple[TagAffinity, ...]:
        if self._insights is None:
            return ()
        return self._insights.theme_tags if self._tag_tab == "theme" else self._insights.character_tags

    def _people_rows(self, entries: tuple[CountEntry, ...]) -> list[dict[str, Any]]:
        top = entries[0].count if entries else 1
        return [
            {
                "name": e.name,
                "valueText": self._games_text(e.count),
                "ratio": e.count / top,
                "hidden": False,
                "key": e.name,
            }
            for e in entries
        ]

    def _rebuild_all(self) -> None:
        ins = self._insights
        if ins is None:
            return
        self._rebuild_tags()
        self._dev_model.set_rows(self._people_rows(ins.developers))
        self._va_model.set_rows(self._people_rows(ins.voice_actors))
        self._rebuild_rating(ins.rating)
        self._status_segments = [
            {"key": key, "label": label, "count": ins.status_counts[key]}
            for key, label in (
                ("completed", self._tr("Completed")),
                ("playing", self._tr("Playing")),
                ("on_hold", self._tr("On Hold")),
                ("not_started", self._tr("Not Started")),
            )
        ]
        self._rebuild_backlog_texts()
        self.changed.emit()

    def _rebuild_rating(self, rating: RatingComparison) -> None:
        self._rating_avg_text = f"{rating.average_mine:.1f}"
        if rating.compared_count == 0:
            self._rating_compare_text = ""
        else:
            if abs(rating.diff) < RATING_DIFF_NEUTRAL:
                text = self._tr("Same %1 games, public avg %2, about the same")
            elif rating.diff > 0:
                text = self._tr("Same %1 games, public avg %2, you're %3 higher")
            else:
                text = self._tr("Same %1 games, public avg %2, you're %3 lower")
            self._rating_compare_text = (
                text.replace("%1", str(rating.compared_count))
                .replace("%2", f"{rating.average_public:.1f}")
                .replace("%3", f"{abs(rating.diff):.1f}")
            )

        tip = self._tr("%1/10 · You: %2, Public: %3")
        self._rating_chart.update_from_counts(
            [str(score) for score in range(1, 11)],
            [f"score:{score}" for score in range(1, 11)],
            rating.counts_mine,
            rating.counts_public,
            [
                tip.replace("%1", str(i + 1)).replace("%2", str(mine)).replace("%3", str(public))
                for i, (mine, public) in enumerate(zip(rating.counts_mine, rating.counts_public))
            ],
        )

    def _rebuild_tags(self) -> None:
        ins = self._insights
        if ins is not None:
            tags = self._current_tags()
            subtitle = (
                self._tr("More common in the %n games you've played than across your library", ins.played_tagged_count)
                if ins.use_lift
                else self._tr("From the %n games you've played", ins.played_tagged_count)
            )
            self._tag_subtitle = subtitle
            top = max((t.lift or t.count for t in tags), default=1)
            lang = self._lang()
            self._tag_model.set_rows(
                [
                    {
                        "name": translate_tag(t.name, lang),
                        "valueText": self._games_text(t.count) + (f" · {t.lift:.1f}×" if t.lift else ""),
                        "ratio": (t.lift or t.count) / top,
                        "hidden": t.hidden and t.name not in self._revealed_tags,
                        "key": t.name,
                    }
                    for t in tags
                ]
            )
            hidden_names = {t.name for t in tags if t.hidden}
            self._has_hidden_tags = bool(hidden_names)
            self._all_hidden_revealed = hidden_names <= self._revealed_tags
        self.tagsChanged.emit()

    def _rebuild_backlog_texts(self) -> None:
        ins = self._insights
        if ins is None:
            return
        bl = ins.backlog
        self._backlog_hours = bl.total_minutes // 60

        est = estimate_backlog_time(bl.total_minutes, *self._pace_args)
        if est.unit == "weeks":
            dur = self._tr("about %n weeks", est.primary)
        elif est.unit == "months":
            dur = self._tr("about %n months", est.primary)
        elif est.secondary == 0:
            dur = self._tr("about %n years", est.primary)
        else:
            dur = (
                self._tr("about %1 yr %2 mo")
                .replace("%1", str(est.primary))
                .replace("%2", str(est.secondary))
            )

        if est.uses_user_pace:
            self._backlog_estimate_text = (
                self._tr("At your recent pace (%1h/week), %2")
                .replace("%1", f"{est.minutes_per_week / 60.0:.1f}")
                .replace("%2", dur)
            )
        else:
            self._backlog_estimate_text = self._tr("At 5h/week, %1").replace("%1", dur)

        self._backlog_known_text = self._tr(
            "Based on the %1 games with a known length"
        ).replace("%1", str(bl.known_count))
        self._backlog_unknown_text = (
            self._tr("%n more unknown", bl.unknown_count) if bl.unknown_count > 0 else ""
        )

        buckets = (
            ("short", self._tr("Under 10h"), len(bl.short_names)),
            ("medium", self._tr("10–30h"), len(bl.medium_names)),
            ("long", self._tr("30h+"), len(bl.long_names)),
        )
        top = max(count for _, _, count in buckets) or 1
        self._length_model.set_rows(
            [
                {
                    "name": label,
                    "valueText": self._games_text(count),
                    "ratio": count / top,
                    "hidden": False,
                    "key": key,
                }
                for key, label, count in buckets
            ]
        )

    # ---- Interactions ----

    @Slot()
    def toggleAllHiddenTags(self) -> None:
        hidden_names = {t.name for t in self._current_tags() if t.hidden}
        if self._all_hidden_revealed:
            self._revealed_tags -= hidden_names
        else:
            self._revealed_tags |= hidden_names
        self._rebuild_tags()

    @Slot(str)
    def clickTag(self, key: str) -> None:
        target = next((t for t in self._current_tags() if t.name == key), None)
        if target is None:
            return
        if target.hidden and target.name not in self._revealed_tags:
            self._revealed_tags.add(target.name)
            self._rebuild_tags()
            return
        title = translate_tag(target.name, self._lang())
        self.navigateToGames.emit(title, list(target.game_names))

    @Slot(str)
    def clickDeveloper(self, name: str) -> None:
        if name:
            self.navigateToFilter.emit("developer", name)

    @Slot(str)
    def clickVoiceActor(self, key: str) -> None:
        if self._insights is None:
            return
        entry = next((v for v in self._insights.voice_actors if v.name == key), None)
        if entry is not None:
            self.navigateToGames.emit(entry.name, list(entry.game_names))

    @Slot(str)
    def clickStatus(self, status_key: str) -> None:
        if status_key in ("completed", "playing", "on_hold", "not_started"):
            self.navigateToFilter.emit("status", status_key)

    @Slot(int)
    def clickRatingColumn(self, index: int) -> None:
        if self._insights is None or not (0 <= index < 10):
            return
        names = self._insights.rating.games_by_score[index]
        if names:
            title = self._tr("Rated %1/10").replace("%1", str(index + 1))
            self.navigateToGames.emit(title, list(names))

    @Slot(str)
    def clickBacklogBucket(self, bucket_key: str) -> None:
        if self._insights is None:
            return
        bl = self._insights.backlog
        if bucket_key == "short":
            self.navigateToGames.emit(self._tr("Backlog: Under 10h"), list(bl.short_names))
        elif bucket_key == "medium":
            self.navigateToGames.emit(self._tr("Backlog: 10–30h"), list(bl.medium_names))
        elif bucket_key == "long":
            self.navigateToGames.emit(self._tr("Backlog: 30h+"), list(bl.long_names))
        elif bucket_key == "unknown":
            self.navigateToGames.emit(self._tr("Backlog: Unknown length"), list(bl.unknown_names))
        elif bucket_key == "known":
            names = list(bl.short_names) + list(bl.medium_names) + list(bl.long_names)
            self.navigateToGames.emit(self._tr("Backlog"), names)
