import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from core import config
from core.gdrive_manager import GdriveManager
from core.savedata_manager import SavedataManager, SyncSafetyError
from core.settings_manager import SettingsManager


def _write_prefixes(data: dict):
    config.PREFIXES_DATA.write_text(json.dumps(data, indent=4), encoding="utf-8")


def test_get_savedata_config_legacy_and_modern():
    legacy = SavedataManager.get_savedata_config({"savedata_path": "/saves/legacy"})
    assert legacy == {
        "version": 1,
        "mode": "folders",
        "folders": [{"path": "/saves/legacy", "excluded": [], "source_id": "primary"}],
        "file_groups": [],
    }
    assert SavedataManager.has_savedata({"savedata_path": "/saves/legacy"}) is True
    assert SavedataManager.has_savedata({}) is False

    invalid_mode = SavedataManager.get_savedata_config(
        {"savedata": {"mode": "weird", "folders": [{"path": "/a"}]}}
    )
    assert invalid_mode["mode"] == "folders"


def test_safe_relative_path_rejects_traversal_and_absolute_paths():
    assert SavedataManager._safe_relative_path("sub\\slot1.dat") == Path("sub/slot1.dat")
    for bad in ("", "/etc/passwd", "../secret", "a/../../b", "C:\\Windows\\win.ini"):
        with pytest.raises(ValueError, match="Invalid savedata relative path"):
            SavedataManager._safe_relative_path(bad)


def test_collect_managed_files_folders_exclusions_and_secondary_sources(tmp_path):
    primary = tmp_path / "primary_save"
    secondary = tmp_path / "extra_save"
    primary.mkdir()
    secondary.mkdir()
    (primary / "slot1.dat").write_text("s1", encoding="utf-8")
    (primary / "cache.tmp").write_text("tmp", encoding="utf-8")
    (primary / "sub").mkdir()
    (primary / "sub" / "slot2.dat").write_text("s2", encoding="utf-8")
    (secondary / "cfg.ini").write_text("cfg", encoding="utf-8")

    cfg = {
        "version": 1,
        "mode": "folders",
        "folders": [
            {"path": str(primary), "excluded": ["cache.tmp"], "source_id": "primary"},
            {"path": str(secondary), "excluded": [], "source_id": "config"},
        ],
        "file_groups": [],
    }

    collected = SavedataManager.collect_managed_files(cfg)
    assert set(collected.keys()) == {
        "slot1.dat",
        "sub/slot2.dat",
        ".vnmanager_sources/config/cfg.ini",
    }

    target = SavedataManager._local_target_for_cloud_path(cfg, ".vnmanager_sources/config/cfg.ini")
    assert target == secondary / "cfg.ini"
    assert SavedataManager._local_target_for_cloud_path(cfg, "cache.tmp") is None


def test_collect_managed_files_files_mode_and_duplicate_source_id(tmp_path):
    root = tmp_path / "game_dir"
    root.mkdir()
    (root / "save1.bin").write_text("1", encoding="utf-8")
    (root / "readme.txt").write_text("ignored", encoding="utf-8")

    cfg = {
        "version": 1,
        "mode": "files",
        "folders": [],
        "file_groups": [{"root": str(root), "files": ["save1.bin", "missing.bin"], "source_id": "primary"}],
    }
    collected = SavedataManager.collect_managed_files(cfg)
    assert list(collected.keys()) == ["save1.bin"]

    dup_cfg = {
        "version": 1,
        "mode": "folders",
        "folders": [
            {"path": str(root), "excluded": [], "source_id": "primary"},
            {"path": str(root), "excluded": [], "source_id": "primary"},
        ],
    }
    with pytest.raises(ValueError, match="unique"):
        SavedataManager.collect_managed_files(dup_cfg)


def test_portable_path_reference_windows_user_folder_and_linux_absolute(tmp_path):
    src_prefix = tmp_path / "prefixes" / "src"
    dst_prefix = tmp_path / "prefixes" / "dst"
    (src_prefix / "drive_c" / "users" / "lin" / "AppData" / "Roaming" / "Studio" / "Game").mkdir(parents=True)
    (dst_prefix / "drive_c" / "users" / "steamuser" / "AppData" / "Roaming").mkdir(parents=True)
    _write_prefixes(
        {
            "src": {"path": str(src_prefix), "runner": "/r", "type": "wine"},
            "dst": {"path": str(dst_prefix), "runner": "/r", "type": "proton"},
        }
    )

    game_src = {
        "name": "Game",
        "path": str(tmp_path / "games" / "Game" / "game.exe"),
        "prefix": "src",
        "savedata": {
            "mode": "folders",
            "folders": [
                {
                    "path": str(src_prefix / "drive_c" / "users" / "lin" / "AppData" / "Roaming" / "Studio" / "Game"),
                    "excluded": ["log.txt"],
                    "source_id": "primary",
                }
            ],
        },
    }

    ref = SavedataManager._compute_portable_location_reference(game_src)
    assert ref["version"] == 2
    assert ref["sources"][0]["location"] == {
        "kind": "windows_user_folder",
        "folder": "roaming_app_data",
        "rel_path": "Studio/Game",
    }

    game_dst = {
        "name": "Game",
        "path": str(tmp_path / "other" / "game.exe"),
        "prefix": "dst",
    }
    resolved = SavedataManager._resolve_portable_location(game_dst, ref)
    assert resolved["folders"][0]["path"] == str(
        dst_prefix / "drive_c" / "users" / "steamuser" / "AppData" / "Roaming" / "Studio" / "Game"
    )
    assert resolved["folders"][0]["excluded"] == ["log.txt"]

    # Linux 绝对路径（既不在安装目录也不在 prefix 内）无法可移植映射，返回 None
    outside_game = {
        "name": "Outside",
        "path": str(tmp_path / "games" / "Game" / "game.exe"),
        "prefix": "src",
        "savedata_path": "/var/tmp/external_saves",
    }
    assert SavedataManager._compute_portable_location_reference(outside_game) is None


def test_portable_path_reference_install_and_prefix_fallback(tmp_path):
    prefix = tmp_path / "prefixes" / "p1"
    (prefix / "drive_c" / "users" / "steamuser").mkdir(parents=True)
    (prefix / "drive_c" / "ProgramData" / "Key").mkdir(parents=True)
    _write_prefixes({"p1": {"path": str(prefix), "runner": "/r", "type": "proton"}})

    install_save = tmp_path / "games" / "MyVN" / "savedata"
    install_ref = SavedataManager._compute_portable_path_reference(
        {"path": str(tmp_path / "games" / "MyVN" / "myvn.exe"), "prefix": "p1"},
        str(install_save),
    )
    assert install_ref == {"kind": "install", "rel_path": "savedata"}

    progdata_ref = SavedataManager._compute_portable_path_reference(
        {"path": str(tmp_path / "games" / "MyVN" / "myvn.exe"), "prefix": "p1"},
        str(prefix / "drive_c" / "ProgramData" / "Key"),
    )
    assert progdata_ref == {"kind": "prefix", "rel_path": "drive_c/ProgramData/Key"}


def test_copy_savedata_to_prefix_remaps_user_and_guards_overwrite(tmp_path):
    src_prefix = tmp_path / "prefixes" / "src"
    dst_prefix = tmp_path / "prefixes" / "dst"
    src_save = src_prefix / "drive_c" / "users" / "alice" / "Documents" / "Save"
    src_save.mkdir(parents=True)
    (src_save / "save01.dat").write_text("data", encoding="utf-8")
    (dst_prefix / "drive_c" / "users" / "steamuser").mkdir(parents=True)

    _write_prefixes(
        {
            "src": {"path": str(src_prefix), "runner": "/r", "type": "wine"},
            "dst": {"path": str(dst_prefix), "runner": "/r", "type": "proton"},
        }
    )
    game_data = {"name": "VN", "prefix": "src", "savedata_path": str(src_save)}
    assert SavedataManager.is_savedata_inside_prefix(game_data) is True

    assert SavedataManager.copy_savedata_to_prefix(game_data, "dst", overwrite=False) is True
    copied = dst_prefix / "drive_c" / "users" / "steamuser" / "Documents" / "Save" / "save01.dat"
    assert copied.read_text(encoding="utf-8") == "data"

    with pytest.raises(FileExistsError):
        SavedataManager.copy_savedata_to_prefix(game_data, "dst", overwrite=False)


def test_deletion_safety_threshold():
    # 7/10 = 0.7 >= 0.7 -> 触发保护
    with pytest.raises(SyncSafetyError, match="7/10"):
        SavedataManager._check_deletion_safety(7, 10, "locally", "VN")
    # 6/10 = 0.6 < 0.7 -> 放行
    SavedataManager._check_deletion_safety(6, 10, "locally", "VN")


def test_sync_savedata_to_gdrive_conflict_modes_and_deletion_propagation(tmp_path, monkeypatch):
    SettingsManager().set(
        config.USER_CONF_SAVEDATA,
        {config.USER_CONF_SAVEDATA_ENABLED: True},
    )

    save_dir = tmp_path / "games" / "VN" / "savedata"
    save_dir.mkdir(parents=True)
    local_file = save_dir / "slot1.dat"
    local_file2 = save_dir / "slot2.dat"
    local_file.write_text("local-newer", encoding="utf-8")
    local_file2.write_text("local-keep", encoding="utf-8")
    now_ts = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc).timestamp()
    os.utime(local_file, (now_ts, now_ts))
    os.utime(local_file2, (now_ts, now_ts))

    remote_older_iso = datetime(2026, 5, 1, 11, 0, 0, tzinfo=timezone.utc).isoformat()
    remote_tree = {
        "slot1.dat": {"id": "file-1", "modifiedTime": remote_older_iso},
        "slot2.dat": {"id": "file-2", "modifiedTime": datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc).isoformat()},
    }

    uploads = []
    downloads = []
    deleted_remote = []

    monkeypatch.setattr(GdriveManager, "get_root_folder_id", lambda: "root-id")
    monkeypatch.setattr(GdriveManager, "find_folder", lambda name, parent_id=None: "game-folder-id")
    monkeypatch.setattr(GdriveManager, "create_folder", lambda name, parent_id=None: "game-folder-id")
    monkeypatch.setattr(GdriveManager, "build_remote_tree", lambda fid: (dict(remote_tree), {}))
    monkeypatch.setattr(GdriveManager, "ensure_folder_path", lambda fid, rel_dir, rf: fid)
    monkeypatch.setattr(
        GdriveManager,
        "upload_file",
        lambda path, parent_id, existing_file_id=None: uploads.append((path.name, existing_file_id)),
    )
    monkeypatch.setattr(
        GdriveManager,
        "download_file",
        lambda file_id, target, mtime: downloads.append((file_id, target.name)),
    )
    monkeypatch.setattr(GdriveManager, "delete_file", lambda file_id: deleted_remote.append(file_id))

    game_data = {
        "name": "VN",
        "path": str(tmp_path / "games" / "VN" / "vn.exe"),
        "prefix": "",
        "gdrive": True,
        "savedata_path": str(save_dir),
    }

    # 1. 首次同步且无 manifest、本地比远端新：defer 应保留冲突且不上传存档文件、不写入 manifest
    res_defer = SavedataManager.sync_savedata_to_gdrive(game_data, conflict_resolution="defer")
    assert len(res_defer["deferred_conflicts"]) == 1
    assert res_defer["deferred_conflicts"][0]["rel_path"] == "slot1.dat"
    assert all(name != "slot1.dat" for name, _ in uploads)
    assert "slot1.dat" not in SavedataManager._get_sync_manifest("VN")

    # 2. prefer_local 应上传覆盖并记录到 manifest
    res_local = SavedataManager.sync_savedata_to_gdrive(game_data, conflict_resolution="prefer_local")
    assert res_local["uploaded"] == ["slot1.dat"]
    assert ("slot1.dat", "file-1") in uploads
    assert "slot1.dat" in SavedataManager._get_sync_manifest("VN")

    # 3. 已知文件之一从远端消失 (1/2 = 0.5 < 0.7) -> 删除本地对应文件
    remote_tree.pop("slot1.dat")
    res_del = SavedataManager.sync_savedata_to_gdrive(game_data, conflict_resolution="defer")
    assert res_del["deleted_local"] == ["slot1.dat"]
    assert not local_file.exists()
    assert local_file2.exists()

    # 4. 全部已知文件从远端消失 (1/1 >= 0.7) -> 触发 SyncSafetyError 保护
    remote_tree.clear()
    with pytest.raises(SyncSafetyError):
        SavedataManager.sync_savedata_to_gdrive(game_data, conflict_resolution="defer")


def test_sync_savedata_to_gdrive_disabled_or_unconfigured(tmp_path):
    assert SavedataManager.sync_savedata_to_gdrive({"name": "VN", "gdrive": True}) is False

    SettingsManager().set(config.USER_CONF_SAVEDATA, {config.USER_CONF_SAVEDATA_ENABLED: True})
    with pytest.raises(ValueError, match="not enabled"):
        SavedataManager.sync_savedata_to_gdrive({"name": "VN", "gdrive": False})
