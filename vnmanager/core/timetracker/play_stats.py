from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import math
from typing import Literal, Sequence

SHORT_SESSION_SECONDS = 60
RANGE_KEYS: tuple[str, ...] = ("last7", "last30", "year", "all")

BucketUnit = Literal["day", "month", "year"]


@dataclass(frozen=True, slots=True)
class PlaySession:
    app: str
    title: str
    start: datetime
    active_seconds: int
    end: datetime | None = None


@dataclass(frozen=True, slots=True)
class Bucket:
    start: date
    unit: BucketUnit
    seconds: int


@dataclass(frozen=True, slots=True)
class RankEntry:
    app: str
    title: str
    seconds: int
    last_played: datetime


@dataclass(frozen=True, slots=True)
class PeriodSummary:
    total_seconds: int
    previous_seconds: int | None
    active_days: int
    longest: PlaySession | None
    buckets: list[Bucket]
    ranking: list[RankEntry]


@dataclass(frozen=True, slots=True)
class AxisScale:
    unit_seconds: Literal[60, 3600]
    step: int
    top: int


def _month_index(d: date) -> int:
    """自公元元年起的连续月序号，便于跨年加减。"""
    return d.year * 12 + (d.month - 1)


def daily_buckets(
    sessions: Sequence[PlaySession],
    today: date,
    days: int,
) -> list[Bucket]:
    """返回以 today 结尾、长度为 days 的连续按日时长桶。"""
    if days <= 0:
        return []
    start_day = today - timedelta(days=days - 1)
    totals: dict[date, int] = {}
    for s in sessions:
        d = s.start.date()
        if start_day <= d <= today:
            totals[d] = totals.get(d, 0) + max(0, int(s.active_seconds))
    return [
        Bucket(
            start=start_day + timedelta(days=i),
            unit="day",
            seconds=totals.get(start_day + timedelta(days=i), 0),
        )
        for i in range(days)
    ]


def _month_buckets(
    sessions: Sequence[PlaySession],
    start_idx: int,
    end_idx: int,
) -> list[Bucket]:
    totals: dict[int, int] = {}
    for s in sessions:
        idx = _month_index(s.start.date())
        if start_idx <= idx <= end_idx:
            totals[idx] = totals.get(idx, 0) + max(0, int(s.active_seconds))
    result: list[Bucket] = []
    for idx in range(start_idx, end_idx + 1):
        y, m0 = divmod(idx, 12)
        result.append(Bucket(start=date(y, m0 + 1, 1), unit="month", seconds=totals.get(idx, 0)))
    return result


def _year_buckets(
    sessions: Sequence[PlaySession],
    start_year: int,
    end_year: int,
) -> list[Bucket]:
    totals: dict[int, int] = {}
    for s in sessions:
        y = s.start.year
        if start_year <= y <= end_year:
            totals[y] = totals.get(y, 0) + max(0, int(s.active_seconds))
    return [
        Bucket(start=date(y, 1, 1), unit="year", seconds=totals.get(y, 0))
        for y in range(start_year, end_year + 1)
    ]


def _build_ranking(sessions: Sequence[PlaySession]) -> list[RankEntry]:
    by_app: dict[str, tuple[int, datetime, str]] = {}
    for s in sessions:
        if not s.app:
            continue
        sec = max(0, int(s.active_seconds))
        prev = by_app.get(s.app)
        if prev is None:
            by_app[s.app] = (sec, s.start, s.title)
        else:
            prev_sec, prev_last, prev_title = prev
            if s.start >= prev_last:
                title = s.title or prev_title
                by_app[s.app] = (prev_sec + sec, s.start, title)
            else:
                by_app[s.app] = (prev_sec + sec, prev_last, prev_title or s.title)

    entries = [
        RankEntry(app=app, title=title, seconds=sec, last_played=last_played)
        for app, (sec, last_played, title) in by_app.items()
    ]
    entries.sort(key=lambda e: (e.seconds, e.last_played), reverse=True)
    return entries


def summarize(
    sessions: Sequence[PlaySession],
    range_key: str,
    today: date,
) -> PeriodSummary:
    """按指定时间范围聚合游玩会话，保证桶之和与排行之和均等于 total_seconds。"""
    key = range_key if range_key in RANGE_KEYS else "last7"
    previous_seconds: int | None = None

    if key in ("last7", "last30"):
        days = 7 if key == "last7" else 30
        start_day = today - timedelta(days=days - 1)
        prev_start = start_day - timedelta(days=days)
        prev_end = start_day - timedelta(days=1)

        in_period = [s for s in sessions if start_day <= s.start.date() <= today]
        prev_period = [s for s in sessions if prev_start <= s.start.date() <= prev_end]
        if prev_period:
            previous_seconds = sum(max(0, int(s.active_seconds)) for s in prev_period)
        buckets = daily_buckets(in_period, today, days)
    elif key == "year":
        in_period = [s for s in sessions if s.start.year == today.year]
        january = _month_index(date(today.year, 1, 1))
        buckets = _month_buckets(in_period, january, january + 11)
    else:
        in_period = list(sessions)
        this_month = _month_index(today)
        months = [_month_index(s.start.date()) for s in in_period]
        start_idx = min([this_month - 11, *months])
        end_idx = max([this_month, *months])
        if end_idx - start_idx >= 24:
            buckets = _year_buckets(in_period, start_idx // 12, end_idx // 12)
        else:
            buckets = _month_buckets(in_period, start_idx, end_idx)

    daily_totals: dict[date, int] = {}
    total_seconds = 0
    longest: PlaySession | None = None
    for s in in_period:
        sec = max(0, int(s.active_seconds))
        total_seconds += sec
        d = s.start.date()
        daily_totals[d] = daily_totals.get(d, 0) + sec
        if longest is None or sec > max(0, int(longest.active_seconds)) or (
            sec == max(0, int(longest.active_seconds)) and s.start > longest.start
        ):
            longest = s

    active_days = sum(1 for sec in daily_totals.values() if sec >= SHORT_SESSION_SECONDS)
    ranking = _build_ranking(in_period)

    return PeriodSummary(
        total_seconds=total_seconds,
        previous_seconds=previous_seconds,
        active_days=active_days,
        longest=longest,
        buckets=buckets,
        ranking=ranking,
    )


def axis_scale(max_seconds: int) -> AxisScale:
    """计算图表 Y 轴刻度：≤120 分钟用分钟单位，否则用小时，刻度段数 ≤4。"""
    sec = max(0, int(max_seconds))
    if sec == 0:
        return AxisScale(unit_seconds=60, step=15, top=60)

    if sec <= 120 * 60:
        max_minutes = sec / 60.0
        for step in (5, 10, 15, 30):
            segments = math.ceil(max_minutes / step)
            if segments <= 4:
                return AxisScale(unit_seconds=60, step=step, top=segments * step)
        return AxisScale(unit_seconds=60, step=30, top=120)

    max_hours = sec / 3600.0
    power = 1
    while True:
        for base in (1, 2, 5):
            step = base * power
            segments = math.ceil(max_hours / step)
            if segments <= 4:
                return AxisScale(unit_seconds=3600, step=step, top=segments * step)
        power *= 10
