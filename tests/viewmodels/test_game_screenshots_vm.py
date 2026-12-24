import os
import struct
import time
import zlib
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, Signal

from core import config
from core.game_manager import GameManager
from core.screenshot_storage import app_screenshots_dir, game_screenshots_dir, save_png_atomic
from core.settings_manager import SettingsManager
from services.screenshot_service import CaptureResult
from viewmodels.app_settings_vm import AppSettingsModel
from viewmodels.game_screenshots_vm import GameScreenshots


def _make_png() -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    raw = b"\x00\x00\x00\x00"
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class _FakeProcessManager(QObject):
    game_started = Signal(str)
    game_stopped = Signal(str)

    def __init__(self):
        super().__init__()
        self.active_runners = {}

    def is_game_running(self, name: str) -> bool:
        return name in self.active_runners


class _FakeService:
    def __init__(self, handler=None, trash_ok: bool = True):
        self.handler = handler
        self.trash_ok = trash_ok
        self.trashed: list[str] = []

    def capture(self, game_name: str, preferred_location: str) -> CaptureResult:
        if self.handler is not None:
            return self.handler(game_name, preferred_location)
        return CaptureResult(ok=True, path="/tmp/fake.png", location=preferred_location)

    def move_to_trash(self, raw_path: str, game_name: str, game_path: str, *, base_dir=None) -> bool:
        if not self.trash_ok:
            return False
        self.trashed.append(raw_path)
        return True


def _setup_game(tmp_path: Path, name: str) -> Path:
    exe = tmp_path / "games" / name / "game.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"exe")
    GameManager.add_game(exe, name, "default", "v1")
    return exe


def test_app_settings_screenshot_location(qapp):
    settings = SettingsManager()
    pm = _FakeProcessManager()
    vm = AppSettingsModel(settings=settings, process_manager=pm)
    notified = []
    vm.screenshotLocationChanged.connect(lambda: notified.append(vm.screenshotLocation))

    assert vm.screenshotLocation == "app"
    vm.setScreenshotLocation = vm.set_screenshot_location
    vm.set_screenshot_location("game")
    assert vm.screenshotLocation == "game"
    assert settings.get(config.USER_CONF_SCREENSHOT_LOCATION) == "game"
    assert notified == ["game"]

    errors = []
    vm.errorOccurred.connect(lambda _t, msg: errors.append(msg))
    vm.set_screenshot_location("invalid")
    assert vm.screenshotLocation == "game"
    assert errors


def test_game_screenshots_lists_both_locations_sorted_desc(qapp, tmp_path):
    base_dir = tmp_path / "app_shots"
    exe = _setup_game(tmp_path, "Alpha")
    app_dir = app_screenshots_dir("Alpha", base_dir=base_dir)
    game_dir = game_screenshots_dir(str(exe))
    assert game_dir is not None

    older = save_png_atomic(_make_png(), app_dir)
    newer = save_png_atomic(_make_png(), game_dir)
    os.utime(older, (1000, 1000))
    os.utime(newer, (2000, 2000))

    pm = _FakeProcessManager()
    vm = GameScreenshots(
        service=_FakeService(),
        process_manager=pm,
        folder_opener=lambda _p: None,
        base_dir=base_dir,
    )
    vm.open("Alpha")
    assert len(vm.items) == 2
    assert vm.items[0]["location"] == "game"
    assert vm.items[0]["name"] == newer.name
    assert vm.items[0]["url"].startswith("file://")
    assert vm.items[1]["location"] == "app"
    assert vm.items[1]["name"] == older.name
    assert vm.canCapture is False

    pm.active_runners["Alpha"] = object()
    pm.game_started.emit("Alpha")
    assert vm.canCapture is True


def test_game_screenshots_capture_emits_signals(qapp, tmp_path):
    base_dir = tmp_path / "app_shots"
    _setup_game(tmp_path, "Beta")
    pm = _FakeProcessManager()
    pm.active_runners["Beta"] = object()
    app_dir = app_screenshots_dir("Beta", base_dir=base_dir)
    saved_path = save_png_atomic(_make_png(), app_dir)

    svc = _FakeService(
        handler=lambda _name, _loc: CaptureResult(
            ok=True, path=str(saved_path), location="app", notice="fallback notice"
        )
    )
    vm = GameScreenshots(
        service=svc,
        process_manager=pm,
        folder_opener=lambda _p: None,
        base_dir=base_dir,
    )
    captured = []
    notices = []
    vm.captured.connect(captured.append)
    vm.notice.connect(notices.append)

    vm.open("Beta")
    vm.capture()
    deadline = time.monotonic() + 3.0
    while vm.capturing and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)

    assert captured == [str(saved_path)]
    assert notices == ["fallback notice"]


def test_game_screenshots_discards_late_result_after_switch(qapp, tmp_path):
    base_dir = tmp_path / "app_shots"
    _setup_game(tmp_path, "GameOne")
    _setup_game(tmp_path, "GameTwo")
    pm = _FakeProcessManager()
    pm.active_runners["GameOne"] = object()

    vm = GameScreenshots(
        service=_FakeService(),
        process_manager=pm,
        folder_opener=lambda _p: None,
        base_dir=base_dir,
    )
    captured = []
    failed = []
    vm.captured.connect(captured.append)
    vm.captureFailed.connect(failed.append)

    vm.open("GameOne")
    stale_generation = vm._generation
    vm.open("GameTwo")
    vm._on_capture_completed(stale_generation, CaptureResult(ok=True, path="/tmp/stale.png"))
    assert captured == []
    assert failed == []


def test_game_screenshots_open_folder_and_remove(qapp, tmp_path):
    base_dir = tmp_path / "app_shots"
    exe = _setup_game(tmp_path, "Gamma")
    opened = []
    svc = _FakeService()
    vm = GameScreenshots(
        service=svc,
        process_manager=_FakeProcessManager(),
        folder_opener=opened.append,
        base_dir=base_dir,
    )
    vm.open("Gamma")
    vm.openFolder()
    assert opened == [str(app_screenshots_dir("Gamma", base_dir=base_dir))]

    target = save_png_atomic(_make_png(), game_screenshots_dir(str(exe)))
    assert vm.remove(str(target)) is True
    assert svc.trashed == [str(target)]
