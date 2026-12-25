from datetime import date, datetime, timedelta

from core.timetracker.play_stats import (
    SHORT_SESSION_SECONDS,
    AxisScale,
    PlaySession,
    axis_scale,
    daily_buckets,
    summarize,
)


def _s(app: str, dt: datetime, sec: int, title: str = "") -> PlaySession:
    return PlaySession(app=app, title=title or app, start=dt, active_seconds=sec)


def test_summarize_last7_last30_year_all_buckets_and_totals():
    today = date(2026, 12, 25)
    sessions = [
        _s("a", datetime(2026, 12, 25, 20, 0), 3600, "A"),
        _s("b", datetime(2026, 12, 23, 14, 0), 1800, "B"),
        _s("a", datetime(2026, 12, 18, 10, 0), 900, "A"),  # 上一 7 天周期
        _s("c", datetime(2026, 12, 1, 9, 0), 1200, "C"),
        _s("d", datetime(2026, 3, 10, 9, 0), 600, "D"),
        _s("e", datetime(2025, 11, 20, 9, 0), 300, "E"),
    ]

    # last7
    s7 = summarize(sessions, "last7", today)
    assert len(s7.buckets) == 7
    assert s7.buckets[0].start == date(2026, 12, 19)
    assert s7.buckets[-1].start == today
    assert all(b.unit == "day" for b in s7.buckets)
    assert sum(b.seconds for b in s7.buckets) == s7.total_seconds == 5400
    assert sum(r.seconds for r in s7.ranking) == s7.total_seconds
    assert s7.previous_seconds == 900
    assert s7.active_days == 2
    assert s7.longest == sessions[0]
    assert [r.app for r in s7.ranking] == ["a", "b"]

    # last30
    s30 = summarize(sessions, "last30", today)
    assert len(s30.buckets) == 30
    assert s30.buckets[0].start == today - timedelta(days=29)
    assert s30.buckets[-1].start == today
    assert sum(b.seconds for b in s30.buckets) == s30.total_seconds == 7500
    assert sum(r.seconds for r in s30.ranking) == s30.total_seconds
    assert s30.previous_seconds is None

    # year: 固定 1-12 月
    sy = summarize(sessions, "year", today)
    assert len(sy.buckets) == 12
    assert [b.start.month for b in sy.buckets] == list(range(1, 13))
    assert all(b.unit == "month" for b in sy.buckets)
    assert sum(b.seconds for b in sy.buckets) == sy.total_seconds == 8100
    assert sum(r.seconds for r in sy.ranking) == sy.total_seconds
    assert sy.previous_seconds is None

    # all: 最早记录在 2025-11，早于默认 12 个月起点(2026-01)，按月连续到 2026-12（14 个月）
    sa = summarize(sessions, "all", today)
    assert len(sa.buckets) == 14
    assert sa.buckets[0].start == date(2025, 11, 1)
    assert sa.buckets[-1].start == date(2026, 12, 1)
    assert all(b.unit == "month" for b in sa.buckets)
    assert sum(b.seconds for b in sa.buckets) == sa.total_seconds == 8400
    assert sum(r.seconds for r in sa.ranking) == sa.total_seconds
    assert sa.previous_seconds is None


def test_summarize_all_switches_to_yearly_over_24_months():
    today = date(2026, 12, 25)
    sessions = [
        _s("a", datetime(2024, 1, 1, 12, 0), 600),
        _s("b", datetime(2026, 6, 1, 12, 0), 1200),
    ]
    sa = summarize(sessions, "all", today)
    assert all(b.unit == "year" for b in sa.buckets)
    assert [b.start.year for b in sa.buckets] == [2024, 2025, 2026]
    assert sum(b.seconds for b in sa.buckets) == sa.total_seconds == 1800


def test_active_days_and_zero_second_ranking():
    today = date(2026, 12, 25)
    sessions = [
        # 同一天两笔零碎记录合计 50s < 60s -> 不计活跃天
        _s("short1", datetime(2026, 12, 25, 10, 0), 20),
        _s("short1", datetime(2026, 12, 25, 11, 0), 30),
        # 同一天两笔零碎记录合计 60s >= 60s -> 计入活跃天
        _s("short2", datetime(2026, 12, 24, 10, 0), 30),
        _s("short2", datetime(2026, 12, 24, 11, 0), 30),
        # 0 秒应用也保留在排行中
        _s("zero_old", datetime(2026, 12, 22, 10, 0), 0),
        _s("zero_new", datetime(2026, 12, 23, 10, 0), 0),
    ]
    assert SHORT_SESSION_SECONDS == 60
    summary = summarize(sessions, "last7", today)
    assert summary.total_seconds == 110
    assert summary.active_days == 1
    assert [r.app for r in summary.ranking] == ["short2", "short1", "zero_new", "zero_old"]
    assert sum(r.seconds for r in summary.ranking) == summary.total_seconds


def test_daily_buckets_continuity():
    today = date(2026, 12, 25)
    sessions = [
        _s("a", datetime(2026, 12, 25, 9, 0), 120),
        _s("a", datetime(2026, 12, 20, 9, 0), 60),
        _s("a", datetime(2026, 11, 1, 9, 0), 999),
    ]
    buckets = daily_buckets(sessions, today, 30)
    assert len(buckets) == 30
    assert buckets[0].start == today - timedelta(days=29)
    assert buckets[-1].start == today
    assert sum(b.seconds for b in buckets) == 180


def test_axis_scale_boundaries():
    s0 = axis_scale(0)
    assert s0.unit_seconds == 60 and s0.top > 0 and s0.top % s0.step == 0 and s0.top // s0.step <= 4

    s59 = axis_scale(59)
    assert s59 == AxisScale(unit_seconds=60, step=5, top=5)

    s120m = axis_scale(120 * 60)
    assert s120m == AxisScale(unit_seconds=60, step=30, top=120)

    s121m = axis_scale(121 * 60)
    assert s121m == AxisScale(unit_seconds=3600, step=1, top=3)

    s_big = axis_scale(1500 * 3600)
    assert s_big.unit_seconds == 3600
    assert s_big.top >= 1500
    assert s_big.top % s_big.step == 0
    assert s_big.top // s_big.step <= 4
