import logging
import pytest

from core import config
from core.folder_manager import MAX_FOLDER_NAME_LENGTH, FolderManager
from core.game_manager import GameManager
from core.settings_manager import SettingsManager


def test_folder_crud_and_validation():
    mgr = FolderManager()
    assert mgr.list_folders() == []

    f1 = mgr.create("  Favorites  ")
    f2 = mgr.create("Key Works")
    assert f1["name"] == "Favorites"
    assert f1["games"] == []
    assert [f["name"] for f in mgr.list_folders()] == ["Favorites", "Key Works"]

    with pytest.raises(ValueError):
        mgr.create("   ")
    with pytest.raises(ValueError):
        mgr.create("Favorites")
    with pytest.raises(ValueError):
        mgr.create("x" * (MAX_FOLDER_NAME_LENGTH + 1))

    renamed = mgr.rename(f1["id"], "  Top Picks  ")
    assert renamed["name"] == "Top Picks"
    assert [f["name"] for f in mgr.list_folders()] == ["Top Picks", "Key Works"]

    # 改名为自身允许，改名为已存在的其他文件夹拒绝
    assert mgr.rename(f1["id"], "Top Picks")["name"] == "Top Picks"
    with pytest.raises(ValueError):
        mgr.rename(f1["id"], "Key Works")
    with pytest.raises(ValueError):
        mgr.rename("nonexistent", "Other")

    assert mgr.delete(f2["id"]) is True
    assert mgr.delete(f2["id"]) is False
    assert [f["id"] for f in mgr.list_folders()] == [f1["id"]]


def test_folder_membership_and_multi_folder():
    mgr = FolderManager()
    f1 = mgr.create("Folder A")
    f2 = mgr.create("Folder B")

    assert mgr.add_game(f1["id"], "CLANNAD") is True
    assert mgr.add_game(f1["id"], "CLANNAD") is False
    assert mgr.add_game(f2["id"], "CLANNAD") is True
    assert mgr.add_game(f1["id"], "") is False

    assert mgr.folders_of("CLANNAD") == [f1["id"], f2["id"]]
    assert mgr.folders_of("Unknown") == []

    with pytest.raises(ValueError):
        mgr.add_game("missing-id", "CLANNAD")

    assert mgr.remove_game(f1["id"], "CLANNAD") is True
    assert mgr.remove_game(f1["id"], "CLANNAD") is False
    assert mgr.remove_game("missing-id", "CLANNAD") is False
    assert mgr.folders_of("CLANNAD") == [f2["id"]]


def test_folder_syncs_on_game_rename_and_delete(tmp_path):
    mgr = FolderManager()
    f1 = mgr.create("Reading")
    f2 = mgr.create("Classic")

    exe = tmp_path / "clannad.exe"
    exe.write_bytes(b"1")
    GameManager.add_game(str(exe), "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")
    GameManager.add_game(str(exe), "CLANNAD HD", config.NATIVE_PREFIX_NAME, "v5")

    mgr.add_game(f1["id"], "CLANNAD")
    mgr.add_game(f2["id"], "CLANNAD")
    mgr.add_game(f2["id"], "CLANNAD HD")

    # 改名为已在 f2 中存在的名字时应去重保序
    GameManager.update_game("CLANNAD", {"name": "CLANNAD HD"})
    assert mgr.folders_of("CLANNAD") == []
    assert mgr.folders_of("CLANNAD HD") == [f1["id"], f2["id"]]
    f2_data = next(f for f in mgr.list_folders() if f["id"] == f2["id"])
    assert f2_data["games"] == ["CLANNAD HD"]

    # 删除游戏后从所有文件夹中清理
    GameManager.delete_game("CLANNAD HD")
    assert mgr.folders_of("CLANNAD HD") == []
    assert all(f["games"] == [] for f in mgr.list_folders())


def test_folder_corrupted_data_fallback_and_logging(caplog):
    settings = SettingsManager()
    mgr = FolderManager(settings=settings)

    with caplog.at_level(logging.WARNING, logger="core.folder_manager"):
        settings.set(config.USER_CONF_GAME_FOLDERS, "not-a-list")
        assert mgr.list_folders() == []

        settings.set(
            config.USER_CONF_GAME_FOLDERS,
            [
                "bad-entry",
                {"id": "", "name": "NoId", "games": []},
                {"id": "ok1", "name": "  ", "games": []},
                {"id": "ok1", "name": "Valid", "games": ["GameA", 123, "GameA", ""]},
                {"id": "ok1", "name": "DupId", "games": []},
                {"id": "ok2", "name": "Valid", "games": []},
                {"id": "ok3", "name": "BadGames", "games": "oops"},
            ],
        )
        loaded = mgr.list_folders()

    assert loaded == [
        {"id": "ok1", "name": "Valid", "games": ["GameA"]},
        {"id": "ok3", "name": "BadGames", "games": []},
    ]
    assert len(caplog.records) >= 5


def test_folder_set_games_move_and_reorder():
    mgr = FolderManager()
    f1 = mgr.create("First")
    f2 = mgr.create("Second")
    f3 = mgr.create("Third")

    # 批量设置成员去重保序，非法文件夹返回 False
    assert mgr.set_games("missing", ["A"]) is False
    assert mgr.set_games(f1["id"], ["GameB", "GameA", "GameB", ""]) is True
    assert mgr.folders_of("GameA") == [f1["id"]]
    assert next(f for f in mgr.list_folders() if f["id"] == f1["id"])["games"] == ["GameB", "GameA"]

    # move 越界与非法 id 兜底
    assert mgr.move("missing", 1) is False
    assert mgr.move(f1["id"], 0) is False
    assert mgr.move(f1["id"], -1) is False
    assert mgr.move(f3["id"], 1) is False
    assert mgr.move(f1["id"], 1) is True
    assert [f["id"] for f in mgr.list_folders()] == [f2["id"], f1["id"], f3["id"]]

    # reorder 重排、忽略非法 id 与无效输入兜底
    assert mgr.reorder([]) is False
    assert mgr.reorder(["unknown"]) is False
    assert mgr.reorder([f2["id"], f1["id"], f3["id"]]) is False
    assert mgr.reorder([f3["id"], "unknown", f1["id"]]) is True
    assert [f["id"] for f in mgr.list_folders()] == [f3["id"], f1["id"], f2["id"]]

