import os
import struct
import subprocess
import zlib
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.game_manager import GameManager
from core.screenshot_storage import (
    GAME_SCREENSHOTS_SUBDIR,
    app_screenshots_dir,
    is_allowed_screenshot_file,
    is_valid_png,
    list_screenshots,
    migrate_game_screenshots,
    resolve_save_dir,
    safe_game_dir_name,
    save_png_atomic,
)
from core.timetracker.hyprland_utils import HyprlandUtils
from core.timetracker.system_utils import SystemUtils as TimeTrackSystemUtils
from services import screenshot_service
from services.screenshot_service import ScreenshotService


def _make_png(width: int = 1, height: int = 1) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\x00\x00\x00" * width for _ in range(height))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class _FakeProcessManager:
    def __init__(self, running: dict[str, object] | None = None, trackers: dict[str, object] | None = None):
        self.active_runners = dict(running or {})
        self.active_trackers = dict(trackers or {})

    def is_game_running(self, name: str) -> bool:
        return name in self.active_runners


def _setup_game(tmp_path: Path, name: str = "DemoVN") -> Path:
    exe = tmp_path / "games" / "demo" / "game.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"exe")
    GameManager.add_game(exe, name, "default", "v1")
    return exe


def test_safe_game_dir_name_avoids_collisions():
    a = safe_game_dir_name("A:B")
    b = safe_game_dir_name("A/B")
    assert a != b
    assert "/" not in a and ":" not in a
    assert "/" not in b and ":" not in b
    assert safe_game_dir_name("   ").startswith("game-")
    assert len(safe_game_dir_name("x" * 200)) <= 64 + 9


def test_is_valid_png_rejects_corrupt_and_truncated():
    valid = _make_png()
    assert is_valid_png(valid) is True
    assert is_valid_png(b"not a png") is False
    assert is_valid_png(valid[:-4]) is False
    assert is_valid_png(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20) is False


def test_save_png_atomic_deduplicates_and_cleans_invalid(tmp_path):
    target_dir = tmp_path / "shots"
    ts = datetime(2026, 12, 22, 19, 30, 0)
    first = save_png_atomic(_make_png(), target_dir, now=ts)
    second = save_png_atomic(_make_png(), target_dir, now=ts)
    assert first.name == "20261222_193000.png"
    assert second.name == "20261222_193000-1.png"

    with pytest.raises(ValueError):
        save_png_atomic(b"corrupt", target_dir, now=ts)
    assert not list(target_dir.glob(".tmp_*.png"))


def test_resolve_save_dir_falls_back_when_game_dir_unwritable(tmp_path, monkeypatch):
    base_dir = tmp_path / "app_shots"
    exe = _setup_game(tmp_path)
    target, location, fallback = resolve_save_dir("DemoVN", str(exe), "game", base_dir=base_dir)
    assert target == exe.parent / GAME_SCREENSHOTS_SUBDIR
    assert location == "game"
    assert fallback is False

    monkeypatch.setattr("core.screenshot_storage.is_dir_writable", lambda _p: False)
    target, location, fallback = resolve_save_dir("DemoVN", str(exe), "game", base_dir=base_dir)
    assert target == app_screenshots_dir("DemoVN", base_dir=base_dir)
    assert location == "app"
    assert fallback is True


def test_rename_migrates_and_delete_preserves_screenshots(tmp_path):
    base_dir = tmp_path / "app_shots"
    exe = _setup_game(tmp_path, "OldName")
    old_dir = app_screenshots_dir("OldName", base_dir=base_dir)
    saved = save_png_atomic(_make_png(), old_dir, now=datetime(2026, 12, 22, 10, 0, 0))

    moved = migrate_game_screenshots("OldName", "NewName", base_dir=base_dir)
    assert moved == 1
    assert not saved.exists()
    listed = list_screenshots("NewName", str(exe), base_dir=base_dir)
    assert len(listed) == 1
    assert listed[0]["name"] == saved.name

    # 从资料库删除游戏不会删除截图
    GameManager.delete_game("OldName")
    assert len(list_screenshots("NewName", str(exe), base_dir=base_dir)) == 1


def test_is_allowed_screenshot_file_blocks_escape_and_symlink(tmp_path):
    base_dir = tmp_path / "app_shots"
    exe = _setup_game(tmp_path)
    app_dir = app_screenshots_dir("DemoVN", base_dir=base_dir)
    good = save_png_atomic(_make_png(), app_dir)
    outside = tmp_path / "secret.png"
    outside.write_bytes(_make_png())

    escape_rel = app_dir / ".." / ".." / "secret.png"
    symlink = app_dir / "link.png"
    os.symlink(outside, symlink)

    assert is_allowed_screenshot_file(str(good), "DemoVN", str(exe), base_dir=base_dir) is True
    assert is_allowed_screenshot_file(str(outside), "DemoVN", str(exe), base_dir=base_dir) is False
    assert is_allowed_screenshot_file(str(escape_rel), "DemoVN", str(exe), base_dir=base_dir) is False
    assert is_allowed_screenshot_file(str(symlink), "DemoVN", str(exe), base_dir=base_dir) is False
    assert is_allowed_screenshot_file(str(app_dir), "DemoVN", str(exe), base_dir=base_dir) is False


def test_hyprland_utils_preserves_stable_id():
    def requester(cmd: str):
        if cmd == "clients":
            return [
                {
                    "address": "0xabc",
                    "mapped": True,
                    "size": [1280, 720],
                    "pid": 1234,
                    "title": "DemoVN",
                    "class": "game.exe",
                    "initialClass": "game.exe",
                    "xwayland": True,
                    "stableId": "deadbeef1234",
                }
            ]
        return {"address": "0xabc"}

    HyprlandUtils._instance = None
    utils = HyprlandUtils(socket_dir="/tmp", requester=requester, start_listener=False)
    try:
        assert utils.get_window_stable_id("0xabc") == "deadbeef1234"
    finally:
        utils.shutdown()


def test_hyprland_capture_uses_grim_and_never_falls_back(tmp_path):
    exe = _setup_game(tmp_path)
    pm = _FakeProcessManager(running={"DemoVN": SimpleNamespace()})
    calls = []
    portal_called = []

    class _FakeHyprland:
        def find_window_by_pid(self, _pids, _path):
            return "0xabc", "DemoVN"

        def get_window_stable_id(self, _wid):
            return "stable-42"

    def _ok_runner(cmd, **_kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout=_make_png(), stderr=b"")

    svc = ScreenshotService(
        process_manager=pm,
        desktop_utils_factory=lambda: _FakeHyprland(),
        subprocess_runner=_ok_runner,
        tool_finder=lambda t: "/usr/bin/grim" if t == "grim" else None,
        is_hyprland_fn=lambda: True,
        portal_capturer=lambda: (portal_called.append(1) or (_make_png(), "")),
        base_dir=tmp_path / "app_shots",
    )
    pm.active_trackers["DemoVN"] = SimpleNamespace(
        tracker=SimpleNamespace(
            desktop_utils=_FakeHyprland(),
            worker=SimpleNamespace(window_id="0xabc"),
        )
    )
    res = svc.capture("DemoVN", "app")
    assert res.ok is True
    assert res.backend == "hyprland-grim"
    assert calls == [["grim", "-T", "stable-42", "-"]]
    assert portal_called == []

    # 超时必须失败且不走 portal
    def _timeout_runner(_cmd, **_kwargs):
        raise subprocess.TimeoutExpired(cmd="grim", timeout=15)

    svc_timeout = ScreenshotService(
        process_manager=pm,
        desktop_utils_factory=lambda: _FakeHyprland(),
        subprocess_runner=_timeout_runner,
        tool_finder=lambda t: "/usr/bin/grim" if t == "grim" else None,
        is_hyprland_fn=lambda: True,
        portal_capturer=lambda: (portal_called.append(1) or (_make_png(), "")),
        base_dir=tmp_path / "app_shots",
    )
    res_timeout = svc_timeout.capture("DemoVN", "app")
    assert res_timeout.ok is False
    assert "timed out" in res_timeout.error.lower()
    assert portal_called == []

    # 坏图必须失败且不走 portal
    svc_bad = ScreenshotService(
        process_manager=pm,
        desktop_utils_factory=lambda: _FakeHyprland(),
        subprocess_runner=lambda _cmd, **_kw: SimpleNamespace(returncode=0, stdout=b"broken", stderr=b""),
        tool_finder=lambda t: "/usr/bin/grim" if t == "grim" else None,
        is_hyprland_fn=lambda: True,
        portal_capturer=lambda: (portal_called.append(1) or (_make_png(), "")),
        base_dir=tmp_path / "app_shots",
    )
    res_bad = svc_bad.capture("DemoVN", "app")
    assert res_bad.ok is False
    assert "invalid png" in res_bad.error.lower()
    assert portal_called == []


def test_hyprland_missing_grim_fails_without_portal(tmp_path):
    _setup_game(tmp_path)
    pm = _FakeProcessManager(running={"DemoVN": SimpleNamespace()})
    portal_called = []
    svc = ScreenshotService(
        process_manager=pm,
        tool_finder=lambda _t: None,
        is_hyprland_fn=lambda: True,
        portal_capturer=lambda: (portal_called.append(1) or (_make_png(), "")),
        base_dir=tmp_path / "app_shots",
    )
    res = svc.capture("DemoVN", "app")
    assert res.ok is False
    assert "grim" in res.error.lower()
    assert portal_called == []


def test_x11_backend_selects_import(tmp_path, monkeypatch):
    _setup_game(tmp_path)
    monkeypatch.setattr(
        TimeTrackSystemUtils, "get_pids_by_name", lambda *_a, **_k: ["42"]
    )
    # 计时器里是 KWin 窗口号，不能直接交给 X11 工具
    pm = _FakeProcessManager(
        running={"DemoVN": SimpleNamespace()},
        trackers={
            "DemoVN": SimpleNamespace(
                tracker=SimpleNamespace(
                    desktop_utils=SimpleNamespace(),
                    worker=SimpleNamespace(window_id="{kwin-id}"),
                )
            )
        },
    )
    calls = []

    def _runner(cmd, **_kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout=_make_png(), stderr=b"")

    svc = ScreenshotService(
        process_manager=pm,
        subprocess_runner=_runner,
        x11_utils_factory=lambda: SimpleNamespace(find_window_by_pid=lambda *_a: (98765, "Demo")),
        tool_finder=lambda t: "/usr/bin/import" if t == "import" else None,
        is_hyprland_fn=lambda: False,
        base_dir=tmp_path / "app_shots",
    )
    res = svc.capture("DemoVN", "app")
    assert res.ok is True
    assert res.backend == "import"
    assert calls == [["import", "-window", "98765", "png:-"]]


def test_portal_fallback_emits_fullscreen_notice(tmp_path):
    _setup_game(tmp_path)
    pm = _FakeProcessManager(running={"DemoVN": SimpleNamespace()})
    svc = ScreenshotService(
        process_manager=pm,
        x11_utils_factory=lambda: (_ for _ in ()).throw(RuntimeError("no x server")),
        is_hyprland_fn=lambda: False,
        portal_capturer=lambda: (_make_png(), ""),
        base_dir=tmp_path / "app_shots",
    )
    res = svc.capture("DemoVN", "app")
    assert res.ok is True
    assert res.backend == "portal"
    assert "entire screen" in res.notice.lower()


def test_build_host_command_flatpak_and_appimage(monkeypatch):
    monkeypatch.setattr(screenshot_service.MainSystemUtils, "get_runtime_type", staticmethod(lambda: "flatpak"))
    cmd, env = screenshot_service._build_host_command(["grim", "-T", "1", "-"])
    assert cmd == ["flatpak-spawn", "--host", "grim", "-T", "1", "-"]
    assert env is None

    monkeypatch.setattr(screenshot_service.MainSystemUtils, "get_runtime_type", staticmethod(lambda: "appimage"))
    monkeypatch.setattr(
        screenshot_service.MainSystemUtils,
        "get_clean_env",
        staticmethod(lambda: {"LD_LIBRARY_PATH": "/tmp/appimage", "PATH": "/usr/bin"}),
    )
    cmd, env = screenshot_service._build_host_command(["grim", "-T", "1", "-"])
    assert cmd == ["grim", "-T", "1", "-"]
    assert env is not None and "LD_LIBRARY_PATH" not in env


def test_move_to_trash_refuses_escape_and_symlink(tmp_path):
    base_dir = tmp_path / "app_shots"
    exe = _setup_game(tmp_path)
    outside = tmp_path / "outside.png"
    outside.write_bytes(_make_png())
    app_dir = app_screenshots_dir("DemoVN", base_dir=base_dir)
    app_dir.mkdir(parents=True, exist_ok=True)
    link = app_dir / "escape.png"
    os.symlink(outside, link)

    assert ScreenshotService.move_to_trash(str(outside), "DemoVN", str(exe), base_dir=base_dir) is False
    assert ScreenshotService.move_to_trash(str(link), "DemoVN", str(exe), base_dir=base_dir) is False
    assert outside.exists()
