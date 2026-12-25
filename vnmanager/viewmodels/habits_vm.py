from __future__ import annotations

from datetime import date
from typing import Any, Optional

from PySide6.QtCore import (
    QCoreApplication,
    QLocale,
    QObject,
    Property,
    Signal,
    Slot,
)

from core.timetracker.play_habits import (
    CALENDAR_WEEKS,
    AppDuration,
    PlayHabits,
    StreakRecord,
    compute_play_habits,
)
from viewmodels.game_list_model import format_duration
from viewmodels.language_manager import LanguageManager
from viewmodels.profile_vm import ProfileViewModel
from viewmodels.stats_vm import ChartSeries, RankingListModel, StatsViewModel
from viewmodels.tracking_entries_vm import format_day_label


def _first_day_of_week_py(locale: QLocale) -> int:
    """将 Qt DayOfWeek (1=周一..7=周日) 转为 Python weekday (0=周一..6=周日)。"""
    return locale.firstDayOfWeek().value - 1


class HabitsViewModel(QObject):
    """游玩习惯视图模型：复用 StatsViewModel 会话缓存，提供日历、时段、星期、纪录与弹窗明细。"""

    changed = Signal()
    popupChanged = Signal()

    def __init__(
        self,
        *,
        stats_vm: StatsViewModel,
        profile_vm: Optional[ProfileViewModel] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._stats = stats_vm
        self._profile = profile_vm

        self._habits: Optional[PlayHabits] = None
        self._hour_chart = ChartSeries(self)
        self._weekday_chart = ChartSeries(self)
        self._popup_model = RankingListModel(self)
        self._popup_title = ""
        self._last_inputs: Optional[tuple[PlayHabits, str]] = None

        self._heatmap_cells: list[dict[str, Any]] = []
        self._heatmap_months: list[dict[str, Any]] = []
        self._weekday_row_labels: list[str] = []
        self._hour_subtitle = ""
        self._weekday_subtitle = ""
        self._streak_value = ""
        self._streak_detail = ""
        self._best_day_value = ""
        self._best_day_detail = ""
        self._latest_night_value = ""
        self._latest_night_detail = ""
        self._latest_night_app = ""

        self._stats.sessionsUpdated.connect(self.recompute)
        LanguageManager.get_instance().languageChanged.connect(self.recompute)
        self.recompute()

    @staticmethod
    def _tr(text: str, n: int = -1) -> str:
        return QCoreApplication.translate("HabitsViewModel", text, None, n)

    def _today(self) -> date:
        return date.today()

    def _streak_range(self, streak: StreakRecord) -> str:
        today = self._today()
        end = format_day_label(streak.end, today)
        return end if streak.days == 1 else f"{format_day_label(streak.start, today)} – {end}"

    @Slot()
    def recompute(self) -> None:
        today = self._today()
        locale = LanguageManager.get_instance().locale()
        first_wd = _first_day_of_week_py(locale)
        habits = compute_play_habits(self._stats.cached_sessions(), today, first_day_of_week=first_wd)
        inputs = (habits, locale.name())
        if inputs == self._last_inputs:
            return
        self._last_inputs = inputs
        self._habits = habits

        if self._profile is not None:
            self._profile.set_pace_stats(
                habits.recent_28d_seconds,
                habits.recent_28d_active_days,
                habits.earliest_session_age_days,
            )

        cells: list[dict[str, Any]] = []
        for c in habits.heatmap:
            if c.is_future:
                tip = ""
            elif c.seconds > 0:
                tip = f"{format_day_label(c.day, today)} · {format_duration(c.seconds)}"
            else:
                tip = f"{format_day_label(c.day, today)} · {self._tr('No playtime')}"
            cells.append(
                {
                    "level": c.level,
                    "isFuture": c.is_future,
                    "tooltip": tip,
                    "seconds": c.seconds,
                }
            )
        self._heatmap_cells = cells

        # 首尾月份可能不足 3 周，标签放不下就略去
        first_weeks: list[int] = []
        for week in range(CALENDAR_WEEKS):
            day = habits.heatmap[week * 7].day
            if week == 0 or day.month != habits.heatmap[(week - 1) * 7].day.month:
                first_weeks.append(week)
        self._heatmap_months = [
            {"week": week, "label": locale.toString(habits.heatmap[week * 7].day, self._tr("MMM"))}
            for week, next_week in zip(first_weeks, [*first_weeks[1:], CALENDAR_WEEKS])
            if next_week - week >= 3
        ]

        self._weekday_row_labels = [
            locale.toString(date(2026, 1, 5 + ((first_wd + row) % 7)), "ddd")
            for row in range(7)
        ]

        h_labels = [
            self._tr("%1h").replace("%1", str(h)) if h % 6 == 0 else ""
            for h in range(24)
        ]
        h_cats = [f"hour:{h}" for h in range(24)]
        h_tips = [
            f"{h:02d}:00–{(h + 1) % 24:02d}:00 · {format_duration(int(round(sec)))}"
            for h, sec in enumerate(habits.hour_seconds)
        ]
        self._hour_chart.update_from_seconds(h_labels, h_cats, list(habits.hour_seconds), h_tips)

        w_labels = [locale.toString(date(2026, 1, 5 + wd), "ddd") for wd in range(7)]
        w_cats = [f"wd:{wd}" for wd in range(7)]
        w_tips = [
            f"{w_labels[wd]} · {format_duration(sec)}"
            for wd, sec in enumerate(habits.weekday_seconds)
        ]
        self._weekday_chart.update_from_seconds(
            w_labels, w_cats, [float(s) for s in habits.weekday_seconds], w_tips
        )

        if not habits.has_pattern:
            hint = self._tr("Not enough history yet. A few more days of play will show a pattern.")
            self._hour_subtitle = hint
            self._weekday_subtitle = hint
        else:
            start_h = habits.peak_window_start
            end_h = (start_h + 6) % 24
            pct = int(round(habits.peak_window_ratio * 100))
            self._hour_subtitle = (
                self._tr("%1% between %2:00 and %3:00")
                .replace("%1", str(pct))
                .replace("%2", f"{start_h:02d}")
                .replace("%3", f"{end_h:02d}")
            )
            self._weekday_subtitle = self._tr("Most active on %1").replace(
                "%1", w_labels[habits.peak_weekday]
            )

        if habits.longest_streak is not None:
            self._streak_value = self._tr("%n days", habits.longest_streak.days)
            self._streak_detail = self._streak_range(habits.longest_streak)
        else:
            self._streak_value = "—"
            self._streak_detail = ""

        if habits.best_day is not None:
            bd = habits.best_day
            self._best_day_value = format_duration(bd.seconds)
            self._best_day_detail = format_day_label(bd.day, today)
        else:
            self._best_day_value = "—"
            self._best_day_detail = ""

        if habits.latest_night is not None:
            ln = habits.latest_night
            self._latest_night_value = ln.end_time.strftime("%H:%M")
            self._latest_night_detail = format_day_label(ln.display_date, today)
            self._latest_night_app = ln.app
        else:
            self._latest_night_value = "—"
            self._latest_night_detail = ""
            self._latest_night_app = ""

        self.changed.emit()

    # ---- Properties ----

    def get_has_data(self) -> bool:
        return bool(self._habits and self._habits.has_data)

    hasData = Property(bool, get_has_data, notify=changed)

    def get_heatmap_cells(self) -> list[dict[str, Any]]:
        return list(self._heatmap_cells)

    heatmapCells = Property("QVariantList", get_heatmap_cells, notify=changed)

    def get_heatmap_months(self) -> list[dict[str, Any]]:
        return list(self._heatmap_months)

    heatmapMonths = Property("QVariantList", get_heatmap_months, notify=changed)

    def get_weekday_row_labels(self) -> list[str]:
        return list(self._weekday_row_labels)

    weekdayRowLabels = Property("QStringList", get_weekday_row_labels, notify=changed)

    def get_hour_chart(self) -> ChartSeries:
        return self._hour_chart

    hourChart = Property(QObject, get_hour_chart, constant=True)

    def get_weekday_chart(self) -> ChartSeries:
        return self._weekday_chart

    weekdayChart = Property(QObject, get_weekday_chart, constant=True)

    def get_hour_subtitle(self) -> str:
        return self._hour_subtitle

    hourSubtitle = Property(str, get_hour_subtitle, notify=changed)

    def get_weekday_subtitle(self) -> str:
        return self._weekday_subtitle

    weekdaySubtitle = Property(str, get_weekday_subtitle, notify=changed)

    def get_streak_value(self) -> str:
        return self._streak_value

    streakValue = Property(str, get_streak_value, notify=changed)

    def get_streak_detail(self) -> str:
        return self._streak_detail

    streakDetail = Property(str, get_streak_detail, notify=changed)

    def get_best_day_value(self) -> str:
        return self._best_day_value

    bestDayValue = Property(str, get_best_day_value, notify=changed)

    def get_best_day_detail(self) -> str:
        return self._best_day_detail

    bestDayDetail = Property(str, get_best_day_detail, notify=changed)

    def get_latest_night_value(self) -> str:
        return self._latest_night_value

    latestNightValue = Property(str, get_latest_night_value, notify=changed)

    def get_latest_night_detail(self) -> str:
        return self._latest_night_detail

    latestNightDetail = Property(str, get_latest_night_detail, notify=changed)

    def get_latest_night_app(self) -> str:
        return self._latest_night_app

    latestNightApp = Property(str, get_latest_night_app, notify=changed)

    def get_popup_title(self) -> str:
        return self._popup_title

    popupTitle = Property(str, get_popup_title, notify=popupChanged)

    def get_popup_model(self) -> RankingListModel:
        return self._popup_model

    popupModel = Property(QObject, get_popup_model, constant=True)

    # ---- Drilldown popup builders ----

    def _populate_popup(self, title: str, apps: tuple[AppDuration, ...]) -> bool:
        if not apps:
            return False
        rows = []
        for item in apps:
            name, cover_url = self._stats.resolve_game_meta(item.app, item.title)
            rows.append(
                {
                    "app": item.app,
                    "name": name,
                    "coverUrl": cover_url,
                    "durationText": format_duration(int(round(item.seconds))),
                    "ratio": item.seconds / apps[0].seconds,
                }
            )
        self._popup_title = title
        self._popup_model.set_rows(rows)
        self.popupChanged.emit()
        return True

    @Slot(int, result=bool)
    def openDay(self, cell_index: int) -> bool:
        if self._habits is None or not (0 <= cell_index < len(self._habits.heatmap)):
            return False
        cell = self._habits.heatmap[cell_index]
        if cell.is_future or cell.seconds <= 0:
            return False
        title = format_day_label(cell.day, self._today())
        return self._populate_popup(title, self._habits.by_day.get(cell.day, ()))

    @Slot(int, result=bool)
    def openHour(self, hour: int) -> bool:
        if self._habits is None or not (0 <= hour < 24):
            return False
        title = f"{hour:02d}:00 – {(hour + 1) % 24:02d}:00"
        return self._populate_popup(title, self._habits.by_hour[hour])

    @Slot(int, result=bool)
    def openWeekday(self, weekday: int) -> bool:
        if self._habits is None or not (0 <= weekday < 7):
            return False
        locale = LanguageManager.get_instance().locale()
        title = locale.toString(date(2026, 1, 5 + weekday), "dddd")
        return self._populate_popup(title, self._habits.by_weekday[weekday])

    @Slot(result=bool)
    def openStreak(self) -> bool:
        if self._habits is None or self._habits.longest_streak is None:
            return False
        streak = self._habits.longest_streak
        return self._populate_popup(self._streak_range(streak), streak.apps)

    @Slot(result=bool)
    def openBestDay(self) -> bool:
        if self._habits is None or self._habits.best_day is None:
            return False
        bd = self._habits.best_day
        title = format_day_label(bd.day, self._today())
        return self._populate_popup(title, bd.apps)
