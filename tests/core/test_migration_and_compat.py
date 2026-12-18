import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import config
from core.game_manager import GameManager
from core.gdrive_manager import GdriveManager
from core.platform_profile import migrate_data_dir
from core.savedata_manager import SavedataManager
from core.settings_manager import SettingsManager
from core.timetracker import linux_system_utils as lsu_mod
from core.timetracker.linux_system_utils import LinuxSystemUtils


def test_migrate_data_dir_scenarios(tmp_path, monkeypatch, caplog):
    # 新目录不存在且旧目录存在 -> 原子重命名迁移到 ~/.local/share/vn-manager
    home1 = tmp_path / "h1"
    old1 = home1 / ".local" / "share" / "lvnm"
    old1.mkdir(parents=True)
    (old1 / ".games.json").write_text(
        json.dumps({"a": {"cover": f"{old1}/covers/a.png", "other": f"{old1}2/x"}}),
        encoding="utf-8",
    )

    res1 = migrate_data_dir(home=home1)
    new1 = home1 / ".local" / "share" / "vn-manager"
    assert res1 == new1
    assert new1.is_dir()
    games = json.loads((new1 / ".games.json").read_text(encoding="utf-8"))
    assert games["a"]["cover"] == f"{new1}/covers/a.png"
    assert games["a"]["other"] == f"{old1}2/x"
    assert old1.is_symlink() and old1.resolve() == new1.resolve()

    # 新旧目录都存在 -> 直接使用新目录，不覆盖或删除旧目录
    home2 = tmp_path / "h2"
    old2 = home2 / ".local" / "share" / "lvnm"
    new2 = home2 / ".local" / "share" / "vn-manager"
    old2.mkdir(parents=True)
    new2.mkdir(parents=True)
    (old2 / "old.txt").write_text("old", encoding="utf-8")
    (new2 / "new.txt").write_text("new", encoding="utf-8")

    res2 = migrate_data_dir(home=home2)
    assert res2 == new2
    assert (old2 / "old.txt").read_text(encoding="utf-8") == "old"
    assert (new2 / "new.txt").read_text(encoding="utf-8") == "new"

    # rename 失败 -> 记日志并继续返回旧目录
    home3 = tmp_path / "h3"
    old3 = home3 / ".local" / "share" / "lvnm"
    old3.mkdir(parents=True)

    def _fail_rename(*_a, **_kw):
        raise PermissionError("denied")

    monkeypatch.setattr("core.platform_profile.os.rename", _fail_rename)
    with caplog.at_level("WARNING"):
        res3 = migrate_data_dir(home=home3)
    assert res3 == old3
    assert any("迁移失败" in r.message for r in caplog.records)


def test_gdrive_root_folder_migration_and_fallback(monkeypatch, caplog):
    GdriveManager._root_folder_id = None
    calls = []

    def _fake_find(name, parent_id=None):
        calls.append(("find", name))
        return "legacy-root-id" if name == "LVNM" else None

    def _fake_rename(folder_id, new_name):
        calls.append(("rename", folder_id, new_name))

    monkeypatch.setattr(GdriveManager, "find_folder", staticmethod(_fake_find))
    monkeypatch.setattr(GdriveManager, "rename_folder", staticmethod(_fake_rename))

    assert GdriveManager.get_root_folder_id() == "legacy-root-id"
    assert ("find", "VN Manager") in calls
    assert ("find", "LVNM") in calls
    assert ("rename", "legacy-root-id", "VN Manager") in calls

    # 重命名 API 异常时仍继续使用旧文件夹 ID
    GdriveManager._root_folder_id = None

    def _fail_rename(*_a, **_kw):
        raise RuntimeError("api error")

    monkeypatch.setattr(GdriveManager, "rename_folder", staticmethod(_fail_rename))
    with caplog.at_level("WARNING"):
        assert GdriveManager.get_root_folder_id() == "legacy-root-id"
    assert any("Failed to rename legacy Drive folder" in r.message for r in caplog.records)

    # 两者均不存在时创建新目录 VN Manager
    GdriveManager._root_folder_id = None
    created = []
    monkeypatch.setattr(GdriveManager, "find_folder", staticmethod(lambda *_a, **_kw: None))
    monkeypatch.setattr(
        GdriveManager,
        "create_folder",
        staticmethod(lambda name, parent_id=None: created.append(name) or "new-root-id"),
    )
    assert GdriveManager.get_root_folder_id() == "new-root-id"
    assert created == ["VN Manager"]


def test_savedata_legacy_location_and_sources_migration(tmp_path, monkeypatch):
    # _source_relative_cloud_path 新名缺失时可回退读取旧前缀，primary 两者都拒绝
    primary = {"source_id": "primary"}
    cfg_src = {"source_id": "config"}
    assert SavedataManager._source_relative_cloud_path(primary, ".vnmanager_sources/config/a.ini") is None
    assert SavedataManager._source_relative_cloud_path(primary, ".lvnm_sources/config/a.ini") is None
    assert SavedataManager._source_relative_cloud_path(cfg_src, ".vnmanager_sources/config/a.ini") == "a.ini"
    assert SavedataManager._source_relative_cloud_path(cfg_src, ".lvnm_sources/config/a.ini") == "a.ini"

    # get_savedata_config_from_gdrive 缺失新名时回退读取 .lvnm_savedata_location.json
    save_dir = tmp_path / "game" / "saves"
    save_dir.mkdir(parents=True)
    game_data = {"name": "GameX", "path": str(tmp_path / "game" / "game.exe"), "prefix": "", "savedata_path": ""}

    monkeypatch.setattr(GdriveManager, "get_root_folder_id", staticmethod(lambda: "root-id"))
    monkeypatch.setattr(GdriveManager, "find_folder", staticmethod(lambda *_a, **_kw: "game-folder"))
    monkeypatch.setattr(
        GdriveManager,
        "build_remote_tree",
        staticmethod(lambda _fid: ({".lvnm_savedata_location.json": {"id": "legacy-loc-id"}}, {})),
    )

    def _fake_download(_fid, local_target: Path, _mtime):
        local_target.write_text(
            json.dumps(
                {
                    "version": 2,
                    "mode": "folders",
                    "sources": [
                        {
                            "source_id": "primary",
                            "excluded": [],
                            "location": {"kind": "install", "rel_path": "saves"},
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

    monkeypatch.setattr(GdriveManager, "download_file", staticmethod(_fake_download))
    restored = SavedataManager.get_savedata_config_from_gdrive(game_data)
    assert restored is not None
    assert restored["folders"][0]["path"] == str(save_dir)

    # sync_savedata_to_gdrive：写入新 .vnmanager_savedata_location.json 并删除旧文件，同时迁移 .lvnm_sources 目录
    SettingsManager().set(config.USER_CONF_SAVEDATA, {config.USER_CONF_SAVEDATA_ENABLED: True})
    sec_dir = tmp_path / "game" / "cfg"
    sec_dir.mkdir()
    (sec_dir / "opt.ini").write_text("v=1", encoding="utf-8")
    GameManager.add_game(str(tmp_path / "game" / "game.exe"), "GameX", config.NATIVE_PREFIX_NAME, "")
    sync_game = {
        "name": "GameX",
        "path": str(tmp_path / "game" / "game.exe"),
        "prefix": config.NATIVE_PREFIX_NAME,
        "gdrive": True,
        "savedata": {
            "version": 1,
            "mode": "folders",
            "folders": [
                {"path": str(save_dir), "excluded": [], "source_id": "primary"},
                {"path": str(sec_dir), "excluded": [], "source_id": "config"},
            ],
            "file_groups": [],
        },
    }

    renamed_folders = []
    uploaded_names = []
    deleted_ids = []
    monkeypatch.setattr(
        GdriveManager,
        "build_remote_tree",
        staticmethod(
            lambda _fid: (
                {
                    ".lvnm_savedata_location.json": {"id": "legacy-loc-id"},
                    ".lvnm_sources/config/opt.ini": {
                        "id": "opt-id",
                        "modifiedTime": "2020-01-01T00:00:00+00:00",
                    },
                },
                {".lvnm_sources": "legacy-src-dir-id", ".lvnm_sources/config": "legacy-cfg-dir-id"},
            )
        ),
    )
    monkeypatch.setattr(
        GdriveManager,
        "rename_folder",
        staticmethod(lambda fid, new_name: renamed_folders.append((fid, new_name))),
    )
    monkeypatch.setattr(
        GdriveManager,
        "upload_file",
        staticmethod(lambda path, parent_id, existing_file_id=None: uploaded_names.append((Path(path).name, existing_file_id))),
    )
    monkeypatch.setattr(GdriveManager, "delete_file", staticmethod(lambda fid: deleted_ids.append(fid)))
    monkeypatch.setattr(
        GdriveManager,
        "ensure_folder_path",
        staticmethod(lambda root_id, rel_dir, cache: "cfg-dir"),
    )

    SavedataManager.sync_savedata_to_gdrive(sync_game)
    assert ("legacy-src-dir-id", ".vnmanager_sources") in renamed_folders
    assert (".vnmanager_savedata_location.json", None) in uploaded_names
    assert "legacy-loc-id" in deleted_ids


def test_legacy_sources_rename_failure_keeps_manifest(monkeypatch):
    def _fail(*_a):
        raise RuntimeError("offline")

    monkeypatch.setattr(GdriveManager, "rename_folder", staticmethod(_fail))
    manifest = {".lvnm_sources/config/opt.ini": 1.0}
    remote_files = {".lvnm_sources/config/opt.ini": {"id": "f"}}
    remote_folders = {".lvnm_sources": "d"}
    with pytest.raises(RuntimeError):
        SavedataManager._migrate_legacy_cloud_sources(remote_files, remote_folders, manifest)
    assert manifest == {".lvnm_sources/config/opt.ini": 1.0}


def test_legacy_sources_ignored_when_new_folder_exists():
    manifest = {".lvnm_sources/config/a.ini": 1.0}
    remote_files = {
        ".lvnm_sources/config/a.ini": {"id": "old"},
        ".vnmanager_sources/config/a.ini": {"id": "new"},
    }
    remote_folders = {".lvnm_sources": "d1", ".vnmanager_sources": "d2"}
    SavedataManager._migrate_legacy_cloud_sources(remote_files, remote_folders, manifest)
    assert remote_files == {".vnmanager_sources/config/a.ini": {"id": "new"}}
    assert manifest == {".vnmanager_sources/config/a.ini": 1.0}


def test_gnome_extension_uninstalls_legacy_uuid_and_ignores_failure(monkeypatch):
    monkeypatch.setattr(lsu_mod.MainSystemUtils, "is_gnome_desktop", staticmethod(lambda: True))
    monkeypatch.setattr(
        lsu_mod.MainSystemUtils,
        "get_clean_env",
        staticmethod(lambda: {}),
    )
    orig_exists = Path.exists
    monkeypatch.setattr(
        lsu_mod.Path,
        "exists",
        lambda self: False if str(self) == "/.flatpak-info" else orig_exists(self),
    )

    calls = []

    def _fake_run(cmd, **_kwargs):
        calls.append(list(cmd))
        if cmd[:2] == ["gnome-extensions", "uninstall"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="ignored error")
        return SimpleNamespace(returncode=0, stdout="Installed ok", stderr="")

    monkeypatch.setattr(lsu_mod.subprocess, "run", _fake_run)
    out = LinuxSystemUtils.install_gnome_shell_extension()
    assert out == "Installed ok"
    assert ["gnome-extensions", "info", config.LEGACY_GNOME_EXTENSION_UUID] in calls
    assert ["gnome-extensions", "uninstall", config.LEGACY_GNOME_EXTENSION_UUID] in calls
    assert calls[-1][0] == "sh"


def test_launcher_load_app_icon_falls_back_to_dev_icon(qapp, monkeypatch):
    import launcher as launcher_mod

    monkeypatch.delenv("APPDIR", raising=False)
    monkeypatch.setattr(launcher_mod.SystemUtils, "get_runtime_type", staticmethod(lambda: "native"))
    # 屏蔽系统 /usr hicolor 路径，确保走到开发环境主题图标回退分支
    orig_is_file = Path.is_file

    def _fake_is_file(self):
        if str(self).startswith("/usr/"):
            return False
        return orig_is_file(self)

    monkeypatch.setattr(Path, "is_file", _fake_is_file)
    icon = launcher_mod._load_app_icon()
    assert not icon.isNull()
