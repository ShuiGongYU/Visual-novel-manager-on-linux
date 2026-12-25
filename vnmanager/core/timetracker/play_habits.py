from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Sequence

from core.timetracker.play_stats import SHORT_SESSION_SECONDS, PlaySession

MIN_DAYS_FOR_PATTERN = 7
CALENDAR_WEEKS = 53
_DAY_START = timedelta(hours=6)
# 到次日中午还没结束的多半是忘了关
_LATEST_PLAUSIBLE = timedelta(hours=30)


@dataclass(frozen=True, slots=True)
class AppDuration:
    app: str
    title: str
    seconds: float


@dataclass(frozen=True, slots=True)
class HeatmapCell:
    day: date
    seconds: int
    level: int
    is_future: bool


@dataclass(frozen=True, slots=True)
class StreakRecord:
    days: int
    start: date
    end: date
    apps: tuple[AppDuration, ...]


@dataclass(frozen=True, slots=True)
class DayRecord:
    day: date
    seconds: int
    apps: tuple[AppDuration, ...]


@dataclass(frozen=True, slots=True)
class LateNightRecord:
    app: str
    end_time: datetime
    display_date: date


@dataclass(frozen=True, slots=True)
class PlayHabits:
    has_data: bool
    has_pattern: bool
    recent_28d_seconds: int
    recent_28d_active_days: int
    earliest_session_age_days: int | None
    heatmap: tuple[HeatmapCell, ...]
    hour_seconds: tuple[float, ...]       # 24 小时，总和等于总有效秒数
    weekday_seconds: tuple[int, ...]      # 0=周一..6=周日
    peak_window_start: int                # 0..23
    peak_window_ratio: float
    peak_weekday: int                     # 0..6
    longest_streak: StreakRecord | None
    best_day: DayRecord | None
    latest_night: LateNightRecord | None
    by_day: dict[date, tuple[AppDuration, ...]]
    by_hour: tuple[tuple[AppDuration, ...], ...]
    by_weekday: tuple[tuple[AppDuration, ...], ...]


def _effective_end(s: PlaySession) -> datetime:
    if s.end is not None and s.end > s.start:
        return s.end
    return s.start + timedelta(seconds=max(0, int(s.active_seconds)))


def _heatmap_level(seconds: int) -> int:
    if seconds <= 0:
        return 0
    if seconds < 1800:
        return 1
    if seconds < 7200:
        return 2
    if seconds < 14400:
        return 3
    return 4


def _sorted_apps(
    totals: dict[str, float],
    titles: dict[str, str],
) -> tuple[AppDuration, ...]:
    items = [
        AppDuration(app=app, title=titles.get(app, ""), seconds=sec)
        for app, sec in totals.items()
        if sec > 0
    ]
    items.sort(key=lambda item: (-item.seconds, item.app))
    return tuple(items)


def _distribute_hours(
    s: PlaySession,
    hour_seconds: list[float],
    hour_app_totals: list[dict[str, float]],
) -> None:
    sec = float(max(0, int(s.active_seconds)))
    if sec <= 0.0:
        return
    start = s.start
    end = _effective_end(s)
    span = (end - start).total_seconds()
    if span <= 0.0:
        h = start.hour
        hour_seconds[h] += sec
        hour_app_totals[h][s.app] = hour_app_totals[h].get(s.app, 0.0) + sec
        return

    cur = start
    while cur < end:
        next_hour = cur.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        seg_end = min(end, next_hour)
        overlap = (seg_end - cur).total_seconds()
        share = sec * (overlap / span)
        h = cur.hour
        hour_seconds[h] += share
        hour_app_totals[h][s.app] = hour_app_totals[h].get(s.app, 0.0) + share
        cur = seg_end


def _calendar_start(today: date, first_day_of_week: int) -> date:
    """返回以 today 所在周结尾、共 53 周的第一天。first_day_of_week: 0=周一..6=周日。"""
    offset = (today.weekday() - first_day_of_week) % 7
    week_start = today - timedelta(days=offset)
    return week_start - timedelta(weeks=CALENDAR_WEEKS - 1)


def _longest_streak(
    active_dates: list[date],
    day_app_totals: dict[date, dict[str, float]],
    titles: dict[str, str],
) -> StreakRecord | None:
    if not active_dates:
        return None
    best_len = run_len = 1
    best_end = active_dates[0]
    for prev, d in zip(active_dates, active_dates[1:]):
        run_len = run_len + 1 if d - prev == timedelta(days=1) else 1
        if run_len >= best_len:
            best_len = run_len
            best_end = d
    best_start = best_end - timedelta(days=best_len - 1)

    totals: dict[str, float] = {}
    for i in range(best_len):
        for app, sec in day_app_totals[best_start + timedelta(days=i)].items():
            totals[app] = totals.get(app, 0.0) + sec

    return StreakRecord(
        days=best_len,
        start=best_start,
        end=best_end,
        apps=_sorted_apps(totals, titles),
    )


def compute_play_habits(
    sessions: Sequence[PlaySession],
    today: date,
    first_day_of_week: int = 0,
) -> PlayHabits:
    """聚合 53 周游玩日历、24 小时与星期分布及个人纪录。"""
    day_seconds: dict[date, int] = {}
    day_app_totals: dict[date, dict[str, float]] = {}
    hour_seconds = [0.0] * 24
    hour_app_totals: list[dict[str, float]] = [{} for _ in range(24)]
    weekday_seconds = [0] * 7
    weekday_app_totals: list[dict[str, float]] = [{} for _ in range(7)]
    latest_titles: dict[str, str] = {}
    latest_times: dict[str, datetime] = {}

    recent_start = today - timedelta(days=27)
    recent_28d_seconds = 0
    earliest_day: date | None = None
    latest_night: LateNightRecord | None = None
    latest_offset = timedelta(0)

    for s in sessions:
        sec = max(0, int(s.active_seconds))
        d = s.start.date()
        if earliest_day is None or d < earliest_day:
            earliest_day = d

        if s.title and (s.app not in latest_times or s.start >= latest_times[s.app]):
            latest_times[s.app] = s.start
            latest_titles[s.app] = s.title

        day_seconds[d] = day_seconds.get(d, 0) + sec
        d_bucket = day_app_totals.setdefault(d, {})
        d_bucket[s.app] = d_bucket.get(s.app, 0.0) + float(sec)

        if recent_start <= d <= today:
            recent_28d_seconds += sec

        wd = d.weekday()
        weekday_seconds[wd] += sec
        weekday_app_totals[wd][s.app] = weekday_app_totals[wd].get(s.app, 0.0) + float(sec)

        _distribute_hours(s, hour_seconds, hour_app_totals)

        if sec >= SHORT_SESSION_SECONDS:
            end = _effective_end(s)
            play_day = (s.start - _DAY_START).date()
            offset = end - datetime.combine(play_day, time()) - _DAY_START
            is_later = latest_night is None or (offset, end) > (latest_offset, latest_night.end_time)
            if offset <= _LATEST_PLAUSIBLE and is_later:
                latest_offset = offset
                latest_night = LateNightRecord(app=s.app, end_time=end, display_date=play_day)

    active_dates = sorted(
        d for d, sec in day_seconds.items() if sec >= SHORT_SESSION_SECONDS
    )
    recent_28d_active_days = sum(1 for d in active_dates if recent_start <= d <= today)
    earliest_age = (today - earliest_day).days if earliest_day is not None else None

    cal_start = _calendar_start(today, first_day_of_week % 7)
    heatmap = tuple(
        HeatmapCell(
            day=(cell_day := cal_start + timedelta(days=i)),
            seconds=day_seconds.get(cell_day, 0),
            level=0 if cell_day > today else _heatmap_level(day_seconds.get(cell_day, 0)),
            is_future=cell_day > today,
        )
        for i in range(CALENDAR_WEEKS * 7)
    )

    total_hour_sec = sum(hour_seconds)
    windows = [sum(hour_seconds[(h + i) % 24] for i in range(6)) for h in range(24)]
    peak_window_start = max(range(24), key=windows.__getitem__)
    peak_window_ratio = windows[peak_window_start] / total_hour_sec if total_hour_sec > 0 else 0.0

    peak_weekday = max(range(7), key=weekday_seconds.__getitem__)

    best_day: DayRecord | None = None
    if day_seconds:
        best_d, best_sec = max(day_seconds.items(), key=lambda kv: (kv[1], kv[0]))
        if best_sec > 0:
            best_day = DayRecord(
                day=best_d,
                seconds=best_sec,
                apps=_sorted_apps(day_app_totals.get(best_d, {}), latest_titles),
            )

    by_day = {
        d: _sorted_apps(app_map, latest_titles)
        for d, app_map in day_app_totals.items()
    }
    by_hour = tuple(_sorted_apps(m, latest_titles) for m in hour_app_totals)
    by_weekday = tuple(_sorted_apps(m, latest_titles) for m in weekday_app_totals)

    return PlayHabits(
        has_data=bool(sessions),
        has_pattern=len(active_dates) >= MIN_DAYS_FOR_PATTERN,
        recent_28d_seconds=recent_28d_seconds,
        recent_28d_active_days=recent_28d_active_days,
        earliest_session_age_days=earliest_age,
        heatmap=heatmap,
        hour_seconds=tuple(hour_seconds),
        weekday_seconds=tuple(weekday_seconds),
        peak_window_start=peak_window_start,
        peak_window_ratio=peak_window_ratio,
        peak_weekday=peak_weekday,
        longest_streak=_longest_streak(active_dates, day_app_totals, latest_titles),
        best_day=best_day,
        latest_night=latest_night,
        by_day=by_day,
        by_hour=by_hour,
        by_weekday=by_weekday,
    )
