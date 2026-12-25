import json
import os

from core import config
from core.game_manager import GameManager
from core.timetracker.log_manager import LogManager
from services.game_process_manager import GameProcessManager
from viewmodels.game_list_model import GameListModel, format_duration, format_playtime


def test_format_duration_and_playtime_thresholds():
    assert format_duration(0) == "0m"
    assert format_duration(1) == "<1m"
    assert format_duration(59) == "<1m"
    assert format_duration(60) == "1m"
    assert format_duration(119) == "1m"
    assert format_duration(3660) == "1h 1m"
    assert format_playtime(0) == ""
    assert format_playtime(59) == ""
    assert format_playtime(60) == ""
    assert format_playtime(61) == "1m"
    assert format_playtime(1800) == "30m"
    assert format_playtime(3660) == "1h 1m"


def test_game_list_model_roles_cover_version_and_incremental_updates(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(GameProcessManager, "_instance", None)
    config.PREFIXES_DATA.write_text(
        json.dumps({"wine-p": {"name": "wine-p", "type": "wine", "path": "/tmp/p", "runner": "/tmp/r"}}),
        encoding="utf-8",
    )
    exe_a = tmp_path / "game_a.exe"
    exe_a.write_bytes(b"1234")
    cover_a = config.COVERS_DIR / "cover_a.png"
    cover_a.write_bytes(b"png1")

    GameManager.add_game(str(exe_a), "Alpha", "wine-p", "v1")
    GameManager.update_game(
        "Alpha",
        {
            "cover_path": str(cover_a),
            "status": "completed",
            "tags": ["Pure", "Drama"],
            "developers": ["Key"],
            "last_played": "2026-10-01 12:00:00",
        },
    )

    log_mgr = LogManager()
    log_name = log_mgr.get_log_name_from_path(GameManager.get_game("Alpha"))
    log_file = log_mgr.get_app_file(log_name)
    log_file.write_text(
        "Timestamp_Start;Timestamp_End;Duration;ActiveTime;App;Title;Status;Tags\n"
        "2026-10-01 10:00:00;2026-10-01 11:05:00;1:05:00;1:05:00;game_a.exe;Alpha;ok;\n",
        encoding="utf-8",
    )

    model = GameListModel()
    model.reload()
    assert model.rowCount() == 1

    roles = model.roleNames()
    assert set(roles.values()) == {
        b"name",
        b"coverUrl",
        b"prefix",
        b"path",
        b"status",
        b"tags",
        b"developers",
        b"lastPlayed",
        b"totalSeconds",
        b"playtimeText",
        b"isRunning",
        b"isWine",
        b"displayName",
        b"subtitle",
    }

    idx = model.index(0, 0)
    assert model.data(idx, GameListModel.NameRole) == "Alpha"
    assert model.data(idx, GameListModel.PrefixRole) == "wine-p"
    assert model.data(idx, GameListModel.StatusRole) == "completed"
    assert model.data(idx, GameListModel.TagsRole) == ["Pure", "Drama"]
    assert model.data(idx, GameListModel.DevelopersRole) == ["Key"]
    assert model.data(idx, GameListModel.TotalSecondsRole) == 3900
    assert model.data(idx, GameListModel.PlaytimeTextRole) == "1h 5m"
    assert model.data(idx, GameListModel.IsWineRole) is True
    assert model.data(idx, GameListModel.IsRunningRole) is False
    assert model.entry_by_log_name("") is None
    assert model.entry_by_log_name(log_name).name == "Alpha"
    assert model.entry_by_log_name("nonexistent.exe_999") is None
    url_v1 = model.data(idx, GameListModel.CoverUrlRole).toString()
    assert url_v1.startswith("file://")
    assert "?v=" in url_v1

    # 封面 mtime 变化后增量 refreshGame 应更新版本号且触发 dataChanged
    changed_events = []
    model.dataChanged.connect(lambda tl, br, r: changed_events.append((tl.row(), list(r))))
    stat = cover_a.stat()
    os.utime(cover_a, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    assert model.refreshGame("Alpha") is True
    url_v2 = model.data(idx, GameListModel.CoverUrlRole).toString()
    assert url_v2 != url_v1
    assert len(changed_events) == 1

    # setRunning 仅更新 IsRunningRole
    changed_events.clear()
    assert model.setRunning("Alpha", True) is True
    assert model.data(idx, GameListModel.IsRunningRole) is True
    assert changed_events == [(0, [GameListModel.IsRunningRole])]

    # 增量插入新游戏与删除
    GameManager.add_game("/games/b.exe", "Beta", config.NATIVE_PREFIX_NAME, "")
    assert model.refreshGame("Beta") is True
    assert model.rowCount() == 2
    assert model.data(model.index(1, 0), GameListModel.IsWineRole) is False

    GameManager.delete_game("Alpha")
    assert model.refreshGame("Alpha") is False
    assert model.rowCount() == 1
    assert model.removeGame("Beta") is True
    assert model.rowCount() == 0
