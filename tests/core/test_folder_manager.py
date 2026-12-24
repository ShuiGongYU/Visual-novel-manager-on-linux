import logging
import pytest

from core import config
from core.folder_manager import (
    BUILTIN_FAVORITES_NAME_EN,
    BUILTIN_FAVORITES_NAME_ZH,
    FAVORITES_ID,
    MAX_FOLDER_DESCRIPTION_LENGTH,
    MAX_FOLDER_NAME_LENGTH,
    FolderManager,
)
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

    renamed = mgr.update_details(f1["id"], name="  Top Picks  ")
    assert renamed["name"] == "Top Picks"
    assert [f["name"] for f in mgr.list_folders()] == ["Top Picks", "Key Works"]

    # 改名为自身允许，改名为已存在的其他文件夹拒绝
    assert mgr.update_details(f1["id"], name="Top Picks")["name"] == "Top Picks"
    with pytest.raises(ValueError):
        mgr.update_details(f1["id"], name="Key Works")
    with pytest.raises(ValueError):
        mgr.update_details("nonexistent", name="Other")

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
        {"id": "ok1", "name": "Valid", "description": "", "cover": "", "games": ["GameA"]},
        {"id": "ok3", "name": "BadGames", "description": "", "cover": "", "games": []},
    ]
    assert len(caplog.records) >= 5


def test_folder_set_games_and_move():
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


def test_folder_ensure_favorites_and_builtin_protections(monkeypatch):
    settings = SettingsManager()
    mgr = FolderManager(settings=settings)

    save_calls = []
    orig_save = mgr._save_folders

    def tracked_save(folders):
        save_calls.append(len(folders))
        orig_save(folders)

    monkeypatch.setattr(mgr, "_save_folders", tracked_save)

    # 首次创建并置于首位
    fav = mgr.ensure_favorites()
    assert fav["id"] == FAVORITES_ID
    assert fav["name"] == BUILTIN_FAVORITES_NAME_EN
    assert len(save_calls) == 1

    # 幂等：无变化不写盘
    mgr.ensure_favorites()
    assert len(save_calls) == 1

    # 已有中文同名普通文件夹转为内置并保留内容
    settings.set(
        config.USER_CONF_GAME_FOLDERS,
        [
            {"id": "other", "name": "Other", "games": ["X"]},
            {
                "id": "old-fav",
                "name": BUILTIN_FAVORITES_NAME_ZH,
                "description": "My favs",
                "cover": "keep.png",
                "games": ["A", "B"],
            },
        ],
    )
    converted = mgr.ensure_favorites()
    assert converted["id"] == FAVORITES_ID
    assert converted["description"] == "My favs"
    assert converted["cover"] == "keep.png"
    assert converted["games"] == ["A", "B"]
    assert [f["id"] for f in mgr.list_folders()] == [FAVORITES_ID, "other"]

    # 内置项不可删除、不可改名、不可移动；其他项不可移到它前面
    assert mgr.delete(FAVORITES_ID) is False
    with pytest.raises(ValueError):
        mgr.update_details(FAVORITES_ID, name="New Name")
    with pytest.raises(ValueError):
        mgr.update_details(FAVORITES_ID, name="Another Name")
    assert mgr.move(FAVORITES_ID, 1) is False
    assert mgr.move("other", -1) is False

    # 保留名称禁止新建或改名冲突
    with pytest.raises(ValueError):
        mgr.create(BUILTIN_FAVORITES_NAME_EN)
    with pytest.raises(ValueError):
        mgr.create(BUILTIN_FAVORITES_NAME_ZH)
    with pytest.raises(ValueError):
        mgr.update_details("other", name=BUILTIN_FAVORITES_NAME_ZH)

    # 内置项可以更新简介
    updated = mgr.update_details(FAVORITES_ID, description="Updated desc")
    assert updated["description"] == "Updated desc"
    with pytest.raises(ValueError):
        mgr.update_details(FAVORITES_ID, description="x" * (MAX_FOLDER_DESCRIPTION_LENGTH + 1))


def test_folder_cover_lifecycle_and_traversal_protection(tmp_path, monkeypatch, caplog):
    mgr = FolderManager()
    folder = mgr.create("Art")
    fid = folder["id"]

    img1 = tmp_path / "cover1.png"
    img2 = tmp_path / "cover2.jpg"
    bad = tmp_path / "notes.txt"
    img1.write_bytes(b"png1")
    img2.write_bytes(b"jpg2")
    bad.write_text("not an image", encoding="utf-8")

    # 校验非法文件
    with pytest.raises(ValueError):
        mgr.set_cover(fid, tmp_path / "missing.png")
    with pytest.raises(ValueError):
        mgr.set_cover(fid, tmp_path)
    with pytest.raises(ValueError):
        mgr.set_cover(fid, bad)

    # 设置封面使用新文件名并复制到专用目录
    c1 = mgr.set_cover(fid, img1)
    assert c1
    p1 = config.COLLECTION_COVERS_DIR / c1
    assert p1.is_file()

    # 更换封面后删除旧图
    c2 = mgr.set_cover(fid, img2)
    assert c2 and c2 != c1
    assert not p1.exists()
    assert (config.COLLECTION_COVERS_DIR / c2).is_file()

    # 复制失败时记录日志，原封面保持不变
    def _boom(_src, _dst):
        raise OSError("disk full")

    monkeypatch.setattr("core.folder_manager.shutil.copy2", _boom)
    with caplog.at_level("ERROR", logger="core.folder_manager"):
        with pytest.raises(RuntimeError):
            mgr.set_cover(fid, img1)
    assert any("复制收藏夹封面失败" in r.message for r in caplog.records)
    cur = next(f for f in mgr.list_folders() if f["id"] == fid)
    assert cur["cover"] == c2
    assert (config.COLLECTION_COVERS_DIR / c2).is_file()

    # 路径穿越防护
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"keep")
    assert mgr.resolve_cover_path("../outside.png") is None
    assert mgr._delete_cover_file("../outside.png") is False
    assert outside.is_file()

    # 删除收藏夹时清理其自定义封面
    assert mgr.delete(fid) is True
    assert not (config.COLLECTION_COVERS_DIR / c2).exists()


def test_folder_reorder_games():
    mgr = FolderManager()
    folder = mgr.create("Order")
    fid = folder["id"]
    for g in ("A", "B", "C", "D"):
        mgr.add_game(fid, g)

    # 未列出的成员保留在末尾，未知成员忽略，重复项去重
    assert mgr.reorder_games(fid, ["C", "Unknown", "C", "A"]) is True
    assert next(f for f in mgr.list_folders() if f["id"] == fid)["games"] == ["C", "A", "B", "D"]

    # 顺序无变化返回 False
    assert mgr.reorder_games(fid, ["C", "A", "B", "D"]) is False
