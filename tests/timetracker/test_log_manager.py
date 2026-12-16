import json
import os
from datetime import datetime, timedelta, timezone

import pytest
from core import config
from core.gdrive_manager import GdriveManager
from core.model.game_card import GameCard
from core.settings_manager import SettingsManager
from core.timetracker import log_manager as log_manager_mod
from core.timetracker.log_manager import LogManager


def test_format_duration_and_duration_to_seconds(qapp):
    lm = LogManager()
    assert lm.format_duration(0) == "0:00:00"
    assert lm.format_duration(3661) == "1:01:01"

    assert lm._duration_to_seconds("1:01:01") == 3661
    assert lm._duration_to_seconds("02:05") == 125
    assert lm._duration_to_seconds("None") == 0
    assert lm._duration_to_seconds("bad") == 0


def test_save_get_update_and_delete_sessions(qapp):
    lm = LogManager()
    start1 = datetime(2026, 5, 1, 10, 0, 0)
    end1 = datetime(2026, 5, 1, 10, 10, 0)
    lm.save_session(
        {
            "start": start1,
            "end": end1,
            "duration": 600,
            "active_time": 500,
            "app": "vn.exe_123",
            "title": "VN Title",
            "status": "OK",
            "tags": "tag1",
        }
    )

    # is_update=True 且 start 相同 -> 原地替换最后一行
    lm.save_session(
        {
            "start": start1,
            "end": datetime(2026, 5, 1, 10, 20, 0),
            "duration": 1200,
            "active_time": 1100,
            "app": "vn.exe_123",
            "title": "VN Title Updated",
            "status": "OK",
            "tags": "tag1",
        },
        is_update=True,
    )

    sessions = lm.get_sessions("vn.exe_123")
    assert len(sessions) == 1
    assert sessions[0]["ActiveTime"] == "0:18:20"
    assert sessions[0]["Title"] == "VN Title Updated"

    # 追加第二条会话
    lm.save_session(
        {
            "start": datetime(2026, 5, 2, 20, 0, 0),
            "end": datetime(2026, 5, 2, 20, 5, 0),
            "duration": 300,
            "active_time": 300,
            "app": "vn.exe_123",
            "title": "VN Chapter 2",
            "status": "OK",
            "tags": "",
        }
    )
    assert lm.get_total_app_playtime("vn.exe_123") == 1400

    rows = lm.get_sessions("vn.exe_123")
    updated_row = dict(rows[0], Title="Edited Title")
    lm.update_sessions("vn.exe_123", [(0, rows[0], updated_row)])
    assert lm.get_sessions("vn.exe_123")[0]["Title"] == "Edited Title"

    # 分号校验与预期行校验
    with pytest.raises(ValueError, match="semicolons"):
        lm.update_sessions("vn.exe_123", [(0, updated_row, dict(updated_row, Title="bad;title"))])
    with pytest.raises(ValueError, match="changed"):
        lm.update_sessions("vn.exe_123", [(0, rows[0], updated_row)])

    # 删除第一条会话
    lm.delete_session("vn.exe_123", 0, expected_row=updated_row)
    remaining = lm.get_sessions("vn.exe_123")
    assert len(remaining) == 1
    assert remaining[0]["Title"] == "VN Chapter 2"


def test_delete_log_file_clears_csv_and_last_played_cache(qapp):
    lm = LogManager()
    lm.save_session(
        {
            "start": datetime(2026, 5, 1, 10, 0, 0),
            "end": datetime(2026, 5, 1, 10, 5, 0),
            "duration": 300,
            "active_time": 300,
            "app": "app1",
            "title": "App One",
            "status": "OK",
            "tags": "",
        }
    )
    assert lm.get_app_file("app1").exists()
    assert "app1" in json.loads(lm.metadata_file.read_text(encoding="utf-8"))

    lm.delete_log_file("app1")
    assert not lm.get_app_file("app1").exists()
    assert "app1" not in json.loads(lm.metadata_file.read_text(encoding="utf-8"))

    with pytest.raises(ValueError, match="no longer exists"):
        lm.delete_log_file("app1")


def test_get_global_summary_timeframes(qapp, monkeypatch):
    lm = LogManager()
    fixed_now = datetime(2026, 6, 15, 12, 0, 0)

    class _FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now if tz is None else fixed_now.replace(tzinfo=tz)

    monkeypatch.setattr(log_manager_mod, "datetime", _FakeDatetime)

    sessions = [
        (datetime(2026, 6, 15, 9, 0, 0), 100, "today_app"),
        (datetime(2026, 6, 10, 9, 0, 0), 200, "week_app"),
        (datetime(2026, 5, 25, 9, 0, 0), 300, "month_app"),
        (datetime(2026, 2, 1, 9, 0, 0), 400, "year_app"),
        (datetime(2025, 12, 1, 9, 0, 0), 500, "old_app"),
    ]
    for start_dt, secs, app in sessions:
        lm.save_session(
            {
                "start": start_dt,
                "end": start_dt + timedelta(seconds=secs),
                "duration": secs,
                "active_time": secs,
                "app": app,
                "title": app.upper(),
                "status": "OK",
                "tags": "",
            }
        )

    assert [a for a, _, _ in lm.get_global_summary("Today")] == ["today_app"]
    assert {a for a, _, _ in lm.get_global_summary("Last 7 Days")} == {"today_app", "week_app"}
    assert {a for a, _, _ in lm.get_global_summary("Last 30 Days")} == {"today_app", "week_app", "month_app"}
    assert {a for a, _, _ in lm.get_global_summary("Current Year")} == {
        "today_app",
        "week_app",
        "month_app",
        "year_app",
    }
    all_time = lm.get_global_summary("All Time")
    assert all_time[0][0] == "old_app"
    assert len(all_time) == 5


def test_get_log_name_from_path_and_last_played_sorting(qapp, tmp_path):
    lm = LogManager()
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"1234567")

    assert lm.get_log_name_from_path(str(exe)) == "game.exe_7"
    assert lm.get_log_name_from_path(str(tmp_path / "missing.exe")) == ""
    assert lm.get_log_name_from_path(GameCard(name="MuvLuv", path="/iso/ml.iso", prefix="PC-98", vndb="")) == "PC-98_MuvLuv"

    lm.metadata_file.write_text(
        json.dumps(
            {
                "older_app": {"time": "2026-01-01T10:00:00", "last_title": "Older"},
                "newer_app": {"time": "2026-02-01T10:00:00", "last_title": "Newer"},
            }
        ),
        encoding="utf-8",
    )
    assert lm.get_apps_sorted_by_latest() == ["Newer - newer_app", "Older - older_app"]


def test_sync_tracking_to_gdrive_upload_download_and_skip(qapp, tmp_path, monkeypatch):
    lm = LogManager()
    exe = tmp_path / "vn.exe"
    exe.write_bytes(b"abcd")

    # 未启用时跳过
    assert lm.sync_tracking_to_gdrive(str(exe)) == {"status": "skipped", "reason": "not configured"}

    SettingsManager().set(config.USER_CONF_SAVEDATA, {config.USER_CONF_SAVEDATA_ENABLED: True})
    SettingsManager().set(config.USER_CONF_TIMETRACKER, {config.USER_CONF_TIMETRACKER_GDRIVE_SYNC: True})

    remote_files = {}
    uploads = []
    downloads = []

    monkeypatch.setattr(GdriveManager, "get_root_folder_id", lambda: "root")
    monkeypatch.setattr(GdriveManager, "find_folder", lambda name, parent_id=None: "tt-folder")
    monkeypatch.setattr(GdriveManager, "build_remote_tree", lambda fid: (dict(remote_files), {}))
    monkeypatch.setattr(
        GdriveManager,
        "upload_file",
        lambda local_path, folder_id, existing_file_id=None: uploads.append((local_path.name, existing_file_id)),
    )
    monkeypatch.setattr(
        GdriveManager,
        "download_file",
        lambda file_id, local_path, mtime: downloads.append((file_id, local_path.name)),
    )

    # 无本地无远端 -> skipped no_data
    assert lm.sync_tracking_to_gdrive(str(exe)) == {"status": "skipped", "reason": "no_data"}

    # 仅本地存在 -> upload
    log_name = lm.get_log_name_from_path(str(exe))
    local_csv = lm.get_app_file(log_name)
    local_csv.write_text(lm.header + "2026-05-01 10:00:00;2026-05-01 10:01:00;0:01:00;0:01:00;vn.exe_4;VN;OK;\n", encoding="utf-8")
    old_ts = datetime(2026, 5, 1, 10, 0, 0, tzinfo=timezone.utc).timestamp()
    os.utime(local_csv, (old_ts, old_ts))

    assert lm.sync_tracking_to_gdrive(str(exe)) == {"status": "uploaded"}
    assert uploads == [(f"{log_name}.csv", None)]

    # 远端更新 -> download
    remote_files[f"{log_name}.csv"] = {
        "id": "remote-1",
        "modifiedTime": datetime(2026, 5, 2, 10, 0, 0, tzinfo=timezone.utc).isoformat(),
    }
    assert lm.sync_tracking_to_gdrive(str(exe)) == {"status": "downloaded"}
    assert downloads == [("remote-1", f"{log_name}.csv")]


def test_start_gdrive_sync_duplicate_worker_logs_without_name_error(qapp, monkeypatch):
    from services.tracking_sync_service import TrackingSyncService

    service = TrackingSyncService()
    service._gdrive_sync_workers["vn.exe"] = object()
    service.start_gdrive_sync("vn.exe")
