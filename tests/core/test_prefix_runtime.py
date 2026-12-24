import os
from pathlib import Path

import pytest

from core.launchers.launch_preflight import LaunchPreflight
from core.model.game_card import GameCard
from core.prefix_runtime import (
    PrefixBusyError,
    is_prefix_busy,
    is_prefix_running,
    pid_in_prefix,
    prefix_busy,
    wanted_prefix_entries,
)


def test_is_prefix_running_matches_prefix_and_proton_pfx(tmp_path):
    proc_root = tmp_path / "proc"
    proc_root.mkdir()
    p1 = proc_root / "1234"
    p1.mkdir()
    (p1 / "environ").write_bytes(b"FOO=1\x00WINEPREFIX=/pfx/a/pfx/\x00")
    p2 = proc_root / "5678"
    p2.mkdir()
    # 缺少 environ 视为不可读
    p3 = proc_root / str(os.getpid())
    p3.mkdir()
    (p3 / "environ").write_bytes(b"WINEPREFIX=/pfx/self\x00")

    assert is_prefix_running("/pfx/a", proc_root=proc_root) is True
    assert is_prefix_running("/pfx/a/", proc_root=proc_root) is True
    assert is_prefix_running("/pfx/b", proc_root=proc_root) is False
    assert is_prefix_running("/pfx/self", proc_root=proc_root) is False
    assert pid_in_prefix(p2, wanted_prefix_entries("/pfx/a")) is False


def test_prefix_busy_registry_and_launch_preflight(tmp_path):
    prefix_dir = tmp_path / "pfx"
    prefix_dir.mkdir()
    runner_dir = tmp_path / "wine-10"
    (runner_dir / "bin").mkdir(parents=True)
    (runner_dir / "bin" / "wine").touch()
    exe_file = tmp_path / "game.exe"
    exe_file.write_bytes(b"MZ")

    game = GameCard(name="G1", path=str(exe_file), prefix="p1", vndb="")
    prefix_info = {"type": "wine", "path": str(prefix_dir), "runner": str(runner_dir)}

    with prefix_busy(prefix_dir, reason="backup"):
        assert is_prefix_busy(prefix_dir) is True
        with pytest.raises(PrefixBusyError):
            with prefix_busy(str(prefix_dir) + "/", reason="restore"):
                pass

        issues = LaunchPreflight.check(game, prefix_info, available_locales=[])
        assert any(i.code == "prefix_busy" and i.severity == "error" for i in issues)

    assert is_prefix_busy(prefix_dir) is False
    assert LaunchPreflight.check(game, prefix_info, available_locales=[]) == []

    # 存在但不是有效运行器目录时也必须拦截
    bad_runner = tmp_path / "empty-runner"
    bad_runner.mkdir()
    bad_info = {"type": "wine", "path": str(prefix_dir), "runner": str(bad_runner)}
    issues = LaunchPreflight.check(game, bad_info, available_locales=[])
    assert any(i.code == "missing_runner" and i.severity == "error" for i in issues)
