import json
import os
import shutil
import threading
from pathlib import Path

import pytest

from core import config
from core.game_manager import GameManager
from core.prefix_backup import (
    BACKUP_TYPE_AUTO,
    BACKUP_TYPE_MANUAL,
    PrefixBackupCancelled,
    check_free_space,
    clone_prefix,
    create_backup,
    delete_backup,
    get_directory_size,
    get_prefix_backups_dir,
    list_backups,
    restore_backup,
)
from core.prefix_manager import PrefixManager
from core.prefix_runtime import prefix_busy


def _seed_prefix(base_dir: Path, name: str = "pfx1") -> tuple[Path, dict]:
    p = base_dir / name
    (p / "drive_c").mkdir(parents=True, exist_ok=True)
    (p / "drive_c" / "data.txt").write_text("hello", encoding="utf-8")
    meta = {
        "name": name,
        "path": str(p),
        "runner": "/r/wine-10",
        "type": "wine",
        "dxvk": "v2.4",
    }
    return p, meta


def test_get_directory_size_does_not_follow_symlinks(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "big.bin").write_bytes(b"x" * 1024)

    pfx = tmp_path / "pfx"
    (pfx / "dosdevices").mkdir(parents=True)
    (pfx / "small.txt").write_bytes(b"abc")
    os.symlink(outside, pfx / "dosdevices" / "z:")

    assert get_directory_size(pfx) == 3


def test_check_free_space_reports_required_and_available(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "disk_usage", lambda path: type("U", (), {"free": 100})())
    with pytest.raises(RuntimeError, match="Insufficient disk space"):
        check_free_space(tmp_path, 2048)


def test_backup_rejects_running_prefix_and_cleans_on_failure_or_cancel(tmp_path, monkeypatch):
    pfx, meta = _seed_prefix(config.PREFIXES_DIR, "run-p")
    monkeypatch.setattr("core.prefix_backup.is_prefix_running", lambda path: True)
    with pytest.raises(RuntimeError, match="running"):
        create_backup("run-p", pfx, meta)

    monkeypatch.setattr("core.prefix_backup.is_prefix_running", lambda path: False)

    def _fail_copy(src, dst, cancel_event=None):
        Path(dst).mkdir(parents=True, exist_ok=True)
        (Path(dst) / "partial").write_text("x", encoding="utf-8")
        raise RuntimeError("disk error")

    monkeypatch.setattr("core.prefix_backup.copy_tree_reflink", _fail_copy)
    with pytest.raises(RuntimeError, match="disk error"):
        create_backup("run-p", pfx, meta)
    assert list(get_prefix_backups_dir(pfx).glob(".tmp-*")) == []
    assert list_backups(pfx) == []

    def _cancel_copy(src, dst, cancel_event=None):
        raise PrefixBackupCancelled("cancelled")

    monkeypatch.setattr("core.prefix_backup.copy_tree_reflink", _cancel_copy)
    with pytest.raises(PrefixBackupCancelled):
        create_backup("run-p", pfx, meta, cancel_event=threading.Event())
    assert list(get_prefix_backups_dir(pfx).glob(".tmp-*")) == []


def test_auto_backup_prunes_old_auto_only_and_keeps_manual(tmp_path, monkeypatch):
    pfx, meta = _seed_prefix(config.PREFIXES_DIR, "prune-p")
    monkeypatch.setattr("core.prefix_backup.is_prefix_running", lambda path: False)

    b_manual = create_backup("prune-p", pfx, meta, backup_type=BACKUP_TYPE_MANUAL)
    b_auto1 = create_backup("prune-p", pfx, meta, backup_type=BACKUP_TYPE_AUTO)
    b_auto2 = create_backup("prune-p", pfx, meta, backup_type=BACKUP_TYPE_AUTO)

    assert b_manual.exists()
    assert not b_auto1.exists()
    assert b_auto2.exists()
    items = list_backups(pfx, include_size=True)
    assert {item["type"] for item in items} == {BACKUP_TYPE_MANUAL, BACKUP_TYPE_AUTO}
    assert len(items) == 2

    delete_backup(pfx, b_manual.name)
    assert len(list_backups(pfx)) == 1


def test_restore_backup_preserves_usable_copy_on_each_failure_step(tmp_path, monkeypatch):
    pfx, meta = _seed_prefix(config.PREFIXES_DIR, "res-p")
    monkeypatch.setattr("core.prefix_backup.is_prefix_running", lambda path: False)
    b_dir = create_backup("res-p", pfx, meta, backup_type=BACKUP_TYPE_MANUAL)
    backup_id = b_dir.name

    # 修改当前目录内容以验证恢复/回滚结果
    (pfx / "drive_c" / "data.txt").write_text("current", encoding="utf-8")

    # 1) 元数据写回失败：目录必须还原为 current
    def _fail_meta(restored_meta):
        raise OSError("meta write failed")

    with pytest.raises(OSError, match="meta write failed"):
        restore_backup("res-p", pfx, backup_id, update_metadata_fn=_fail_meta)
    assert (pfx / "drive_c" / "data.txt").read_text(encoding="utf-8") == "current"
    assert list(config.PREFIXES_DIR.glob(".restore-*")) == []
    assert list(config.PREFIXES_DIR.glob(".old-*")) == []

    # 2) 第二次 os.replace 失败：旧目录必须还原为 current
    real_replace = os.replace
    count = {"n": 0}

    def _fail_second_replace(src, dst):
        count["n"] += 1
        if count["n"] == 2:
            raise OSError("replace failed")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", _fail_second_replace)
    with pytest.raises(OSError, match="replace failed"):
        restore_backup("res-p", pfx, backup_id)
    assert (pfx / "drive_c" / "data.txt").read_text(encoding="utf-8") == "current"
    monkeypatch.setattr(os, "replace", real_replace)

    # 3) 正常恢复：保留当前容器名与路径，文件内容恢复为 hello
    saved = {}
    restore_backup("res-p", pfx, backup_id, update_metadata_fn=lambda m: saved.update(m))
    assert (pfx / "drive_c" / "data.txt").read_text(encoding="utf-8") == "hello"
    assert saved["name"] == "res-p"
    assert saved["path"] == str(pfx)
    assert saved["dxvk"] == "v2.4"


def test_clone_rename_and_delete_backup_lifecycle(tmp_path, monkeypatch):
    pfx, meta = _seed_prefix(config.PREFIXES_DIR, "src-p")
    config.PREFIXES_DATA.write_text(json.dumps({"src-p": meta}), encoding="utf-8")
    GameManager.add_game("/games/g.exe", "G1", "src-p", "v1")
    monkeypatch.setattr("core.prefix_backup.is_prefix_running", lambda path: False)
    monkeypatch.setattr("core.prefix_manager.is_prefix_running", lambda path: False)

    create_backup("src-p", pfx, meta)
    assert get_prefix_backups_dir(pfx).exists()

    cloned_meta = {}
    cloned_path = clone_prefix(
        "src-p",
        pfx,
        "cloned-p",
        meta,
        write_metadata_fn=lambda m: cloned_meta.update(m),
    )
    assert cloned_path.exists()
    assert cloned_meta["name"] == "cloned-p"
    assert cloned_meta["dxvk"] == "v2.4"
    # 克隆不继承游戏关联
    assert GameManager.get_game("G1").prefix == "src-p"

    # 容器改名时备份目录随之改名
    pm = PrefixManager("src-p")
    assert pm.rename_prefix("renamed-p") is True
    assert not get_prefix_backups_dir(pfx).exists()
    assert get_prefix_backups_dir(config.PREFIXES_DIR / "renamed-p").exists()

    # 删除容器时一并删除备份目录
    assert pm.delete_prefix() is True
    assert not get_prefix_backups_dir(config.PREFIXES_DIR / "renamed-p").exists()
