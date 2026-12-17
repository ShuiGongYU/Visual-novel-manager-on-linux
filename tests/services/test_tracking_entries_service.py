from datetime import datetime
import pytest

from core.timetracker.log_manager import LogManager
from services.tracking_entries_service import TrackingEntriesService


def test_validate_row_positive_and_all_negative_rules():
    lm = LogManager()
    valid = {
        "Timestamp_Start": "2026-12-16 20:00:00",
        "Timestamp_End": "2026-12-16 21:30:00",
        "Duration": "1:30:00",
        "ActiveTime": "1:15:00",
        "App": "game.exe_100",
        "Title": "CLANNAD",
        "Status": "Tracked",
        "Tags": "vn",
    }
    TrackingEntriesService.validate_row(valid, "game.exe_100", lm)

    # 非法开始/结束时间格式或未补零
    bad_start = dict(valid, Timestamp_Start="2026-12-16 20:0:00")
    with pytest.raises(ValueError, match="Timestamp_Start must use YYYY-MM-DD HH:MM:SS"):
        TrackingEntriesService.validate_row(bad_start, "game.exe_100", lm)

    bad_end = dict(valid, Timestamp_End="not-a-date")
    with pytest.raises(ValueError, match="Timestamp_End must use YYYY-MM-DD HH:MM:SS"):
        TrackingEntriesService.validate_row(bad_end, "game.exe_100", lm)

    # 结束早于开始
    reversed_range = dict(valid, Timestamp_End="2026-12-16 19:00:00")
    with pytest.raises(ValueError, match="End time must be after start time"):
        TrackingEntriesService.validate_row(reversed_range, "game.exe_100", lm)

    # 时长格式错误
    bad_dur = dict(valid, Duration="01:75:00")
    with pytest.raises(ValueError, match="Duration must use H:MM:SS"):
        TrackingEntriesService.validate_row(bad_dur, "game.exe_100", lm)

    bad_active = dict(valid, ActiveTime="15m")
    with pytest.raises(ValueError, match="ActiveTime must use H:MM:SS"):
        TrackingEntriesService.validate_row(bad_active, "game.exe_100", lm)

    # 活跃时间大于总时长
    active_exceeds = dict(valid, ActiveTime="2:00:00")
    with pytest.raises(ValueError, match="Active time cannot exceed duration"):
        TrackingEntriesService.validate_row(active_exceeds, "game.exe_100", lm)

    # 分号或换行
    with_semi = dict(valid, Title="Bad;Title")
    with pytest.raises(ValueError, match="semicolons or line breaks"):
        TrackingEntriesService.validate_row(with_semi, "game.exe_100", lm)

    with_nl = dict(valid, Tags="a\nb")
    with pytest.raises(ValueError, match="semicolons or line breaks"):
        TrackingEntriesService.validate_row(with_nl, "game.exe_100", lm)

    # 修改 App 列
    changed_app = dict(valid, App="other.exe_200")
    with pytest.raises(ValueError, match="app column cannot be changed"):
        TrackingEntriesService.validate_row(changed_app, "game.exe_100", lm)


def test_build_manual_session_parity_and_validation():
    lm = LogManager()
    start = datetime(2026, 12, 16, 18, 0, 0)
    end = datetime(2026, 12, 16, 20, 0, 0)

    # 正例：空标题回退到 app 名，输出结构与旧 AddTrackingSessionDialog 一致
    session = TrackingEntriesService.build_manual_session(
        "sp.exe_500",
        start,
        end,
        "1:30:00",
        "   ",
        " route-a ",
        log_manager=lm,
    )
    assert session == {
        "start": start,
        "end": end,
        "duration": 7200,
        "active_time": 5400,
        "app": "sp.exe_500",
        "title": "sp.exe_500",
        "status": "Manual",
        "tags": "route-a",
    }

    # 字符串时间也受支持
    session_str = TrackingEntriesService.build_manual_session(
        "sp.exe_500",
        "2026-12-16 18:00:00",
        "2026-12-16 20:00:00",
        "1:00:00",
        "Summer Pockets",
        "",
        log_manager=lm,
    )
    assert session_str["duration"] == 7200
    assert session_str["title"] == "Summer Pockets"

    # 负时间范围或错误 active 格式
    with pytest.raises(ValueError, match="valid time range"):
        TrackingEntriesService.build_manual_session("sp.exe_500", end, start, "0:10:00", "T", "", lm)

    with pytest.raises(ValueError, match="valid time range"):
        TrackingEntriesService.build_manual_session("sp.exe_500", start, end, "bad", "T", "", lm)

    # 活跃时间大于间隔
    with pytest.raises(ValueError, match="cannot exceed the time between start and end"):
        TrackingEntriesService.build_manual_session("sp.exe_500", start, end, "3:00:00", "T", "", lm)

    # 标题或标签含分号或换行
    with pytest.raises(ValueError, match="semicolons or line breaks"):
        TrackingEntriesService.build_manual_session("sp.exe_500", start, end, "0:30:00", "A;B", "", lm)
    with pytest.raises(ValueError, match="semicolons or line breaks"):
        TrackingEntriesService.build_manual_session("sp.exe_500", start, end, "0:30:00", "A", "t\n1", lm)


def test_validate_app_name_and_group_by_day():
    assert TrackingEntriesService.validate_app_name("  clannad.exe_12  ") == "clannad.exe_12"

    for bad in ("", "   ", "bad;name", "bad\nname", "bad\rname"):
        with pytest.raises(ValueError, match="semicolons or line breaks"):
            TrackingEntriesService.validate_app_name(bad)

    sessions = [
        {"Timestamp_Start": "2026-12-10 10:00:00", "Title": "early"},
        {"Timestamp_Start": "", "Title": "missing"},
        {"Timestamp_Start": "2026-12-15 20:00:00", "Title": "latest"},
        {"Timestamp_Start": "2026-12-15 09:00:00", "Title": "same-day-am"},
    ]
    grouped = TrackingEntriesService.group_by_day(sessions)
    assert [day for day, _ in grouped] == ["2026-12-15", "2026-12-10", "Unknown date"]
    assert grouped[0][1] == [
        (2, sessions[2]),
        (3, sessions[3]),
    ]
    assert grouped[1][1] == [(0, sessions[0])]
    assert grouped[2][1] == [(1, sessions[1])]
