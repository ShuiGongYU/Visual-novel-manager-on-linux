import os
import signal
from pathlib import Path

from core.launchers.launcher_wine_game import LauncherWineGame
from core.model.game_card import GameCard


def _make_fake_proc(tmp_path: Path, entries: dict[int, tuple[bytes | Exception, bytes | Exception]]) -> Path:
    proc_root = tmp_path / "proc"
    proc_root.mkdir(parents=True, exist_ok=True)
    for pid, (cmdline, environ) in entries.items():
        pid_dir = proc_root / str(pid)
        pid_dir.mkdir()
        if isinstance(cmdline, bytes):
            (pid_dir / "cmdline").write_bytes(cmdline)
        if isinstance(environ, bytes):
            (pid_dir / "environ").write_bytes(environ)
    return proc_root


def _build_launcher(prefix_path: str, exe_path: str = "/games/game.exe") -> LauncherWineGame:
    launcher = LauncherWineGame("TestGame")
    launcher.game = GameCard(name="TestGame", path=exe_path, prefix="p1", vndb="")
    launcher.env = {"WINEPREFIX": prefix_path}
    return launcher


def test_get_game_pids_matches_prefix_and_proton_pfx_with_trailing_slash(tmp_path, monkeypatch):
    proc_root = _make_fake_proc(
        tmp_path,
        {
            1001: (b"Z:\\games\\game.exe\x00", b"FOO=1\x00WINEPREFIX=/prefixes/a\x00"),
            1002: (b"Z:\\games\\game.exe\x00", b"WINEPREFIX=/prefixes/a/\x00"),
            1003: (b"Z:\\games\\game.exe\x00", b"WINEPREFIX=/prefixes/a/pfx\x00"),
            1004: (b"Z:\\games\\game.exe\x00", b"WINEPREFIX=/prefixes/a/pfx/\x00"),
            # 其他容器的同名游戏不应匹配
            2001: (b"Z:\\games\\game.exe\x00", b"WINEPREFIX=/prefixes/b\x00"),
            2002: (b"Z:\\games\\game.exe\x00", b"WINEPREFIX=/prefixes/ab\x00"),
            # environ 不可读（缺少文件）不应匹配
            3001: (b"Z:\\games\\game.exe\x00", PermissionError("denied")),
            # 同一容器但不同 exe 不应匹配
            4001: (b"Z:\\games\\other.exe\x00", b"WINEPREFIX=/prefixes/a\x00"),
        },
    )

    real_path = Path

    def _patched_path(arg):
        if arg == "/proc":
            return proc_root
        return real_path(arg)

    monkeypatch.setattr("core.launchers.launcher_wine_game.Path", _patched_path)

    launcher = _build_launcher("/prefixes/a/")
    pids = sorted(launcher._get_game_pids())
    assert pids == [1001, 1002, 1003, 1004]
    assert launcher._is_game_process_in_proc() is True
    assert launcher.has_prefix_processes() is True


def test_kill_specific_prefix_processes_only_kills_matching_prefix_and_skips_unreadable(tmp_path, monkeypatch):
    proc_root = _make_fake_proc(
        tmp_path,
        {
            5001: (b"game.exe\x00", b"WINEPREFIX=/prefixes/target\x00"),
            5002: (b"game.exe\x00", b"WINEPREFIX=/prefixes/target/pfx/\x00"),
            5003: (b"game.exe\x00", b"WINEPREFIX=/prefixes/other\x00"),
            5004: (b"game.exe\x00", PermissionError("denied")),
        },
    )

    real_path = Path

    def _patched_path(arg):
        if arg == "/proc":
            return proc_root
        return real_path(arg)

    monkeypatch.setattr("core.launchers.launcher_wine_game.Path", _patched_path)

    killed = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: killed.append((pid, sig)))

    launcher = _build_launcher("/prefixes/target")
    launcher._kill_specific_prefix_processes()

    assert sorted(killed) == [(5001, signal.SIGKILL), (5002, signal.SIGKILL)]


def test_running_check_rescans_only_after_known_process_is_gone(tmp_path, monkeypatch):
    proc_root = _make_fake_proc(
        tmp_path,
        {
            6001: (b"game.exe\x00", b"WINEPREFIX=/prefixes/a\x00"),
        },
    )
    real_path = Path
    monkeypatch.setattr(
        "core.launchers.launcher_wine_game.Path",
        lambda arg: proc_root if arg == "/proc" else real_path(arg),
    )
    launcher = _build_launcher("/prefixes/a")
    scans = []
    scan = launcher._get_game_pids
    monkeypatch.setattr(launcher, "_get_game_pids", lambda: scans.append(True) or scan())

    assert launcher._is_game_process_in_proc() is True
    assert launcher._is_game_process_in_proc() is True
    assert len(scans) == 1

    # 同一 PID 被其他程序复用时须重新扫描
    (proc_root / "6001" / "cmdline").write_bytes(b"other.exe\x00")
    assert launcher._is_game_process_in_proc() is False
    assert len(scans) == 2
