from datetime import date, datetime

from core.timetracker.play_habits import compute_play_habits
from core.timetracker.play_stats import PlaySession


def test_overnight_hour_distribution_conserves_total_and_no_end_fallback():
    today = date(2026, 12, 25)
    sessions = [
        # 23:30 到次日 00:30，共 3600 秒活跃，应均分到 23 点和 0 点
        PlaySession("a", "Game A", datetime(2026, 12, 24, 23, 30), 3600, datetime(2026, 12, 25, 0, 30)),
        # end 缺失，回退为 start + active_seconds (14:00 -> 15:00)
        PlaySession("b", "Game B", datetime(2026, 12, 25, 14, 0), 3600, None),
    ]
    habits = compute_play_habits(sessions, today)
    assert abs(habits.hour_seconds[23] - 1800.0) < 1e-6
    assert abs(habits.hour_seconds[0] - 1800.0) < 1e-6
    assert abs(habits.hour_seconds[14] - 3600.0) < 1e-6
    assert abs(sum(habits.hour_seconds) - 7200.0) < 1e-6
    assert abs(sum(item.seconds for item in habits.by_hour[23]) - habits.hour_seconds[23]) < 1e-6


def test_streak_tie_breaks_latest_and_late_night_6am_cutoff():
    today = date(2026, 12, 25)
    sessions = [
        # 早一段 2 天连续：12/10, 12/11
        PlaySession("a", "A", datetime(2026, 12, 10, 20, 0), 600),
        PlaySession("a", "A", datetime(2026, 12, 11, 20, 0), 600),
        # 晚一段 2 天连续：12/20, 12/21（并列 2 天取最近，与 12/25 断开）
        PlaySession("a", "A", datetime(2026, 12, 20, 20, 0), 600),
        PlaySession("a", "A", datetime(2026, 12, 21, 20, 0), 600),
        # 零碎记录（30s）不应计入最晚一次
        PlaySession("s", "Short", datetime(2026, 12, 25, 5, 50), 30),
        # 凌晨 04:30 才结束，算前一天的最晚
        PlaySession("n", "Night", datetime(2026, 12, 25, 2, 0), 9000, datetime(2026, 12, 25, 4, 30)),
        # 早上 6 点开始的算新的一天
        PlaySession("m", "Morning", datetime(2026, 12, 25, 6, 0), 1800, datetime(2026, 12, 25, 6, 30)),
    ]
    habits = compute_play_habits(sessions, today)
    assert habits.longest_streak is not None
    assert habits.longest_streak.days == 2
    assert habits.longest_streak.start == date(2026, 12, 20)
    assert habits.longest_streak.end == date(2026, 12, 21)
    assert habits.has_pattern is False

    assert habits.latest_night is not None
    assert habits.latest_night.app == "n"
    assert habits.latest_night.display_date == date(2026, 12, 24)
    assert habits.latest_night.end_time == datetime(2026, 12, 25, 4, 30)


def test_calendar_length_future_cells_and_pattern_threshold():
    today = date(2026, 12, 25)
    sessions = [
        PlaySession("a", "A", datetime(2026, 12, 25 - i, 21, 0), 3600)
        for i in range(7)
    ]
    habits = compute_play_habits(sessions, today, first_day_of_week=0)
    assert habits.has_pattern is True
    assert len(habits.heatmap) == 53 * 7
    assert any(cell.is_future for cell in habits.heatmap)
    assert all(cell.level == 0 for cell in habits.heatmap if cell.is_future)


def test_latest_night_keeps_all_nighters_and_skips_forgotten_sessions():
    def session(app, start, end):
        return PlaySession(app=app, title=app, start=start, active_seconds=3600, end=end)

    all_nighter = session("night", datetime(2026, 12, 20, 23, 0), datetime(2026, 12, 21, 6, 10))
    afternoon = session("day", datetime(2026, 12, 22, 13, 0), datetime(2026, 12, 22, 14, 0))
    forgotten = session("idle", datetime(2026, 12, 23, 20, 0), datetime(2026, 12, 24, 18, 0))
    latest = compute_play_habits([afternoon, forgotten, all_nighter], date(2026, 12, 25)).latest_night
    assert latest.app == "night"
    assert latest.end_time == datetime(2026, 12, 21, 6, 10)
    assert latest.display_date == date(2026, 12, 20)
