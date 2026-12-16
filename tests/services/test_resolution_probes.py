import subprocess

from core.launchers.launcher_base_game import LauncherBaseGame
from core.system_utils import SystemUtils
from services.desktop_service import DesktopService


class _DummyLauncher(LauncherBaseGame):
    def run(self):
        return False

    def stop(self):
        return None

    def is_running(self):
        return False


def test_get_mainscreen_resolution_returns_none_without_probes(monkeypatch):
    monkeypatch.setattr(SystemUtils, "flatpak_edid_resolution_probe", None)
    monkeypatch.setattr(SystemUtils, "qt_resolution_probe", None)
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: "")
    monkeypatch.setattr(SystemUtils, "get_runtime_type", lambda: "native")
    monkeypatch.setattr(SystemUtils, "get_mainscreen_resolution_xrandr", lambda: None)

    assert SystemUtils.get_mainscreen_resolution() is None


def test_get_mainscreen_resolution_flatpak_probe_order(monkeypatch):
    calls = []

    def edid_none():
        calls.append("edid")
        return None

    def qt_res():
        calls.append("qt")
        return (1920, 1080)

    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: "")
    monkeypatch.setattr(SystemUtils, "get_runtime_type", lambda: "flatpak")
    monkeypatch.setattr(SystemUtils, "is_desktop_environment", lambda de: False)
    monkeypatch.setattr(SystemUtils, "flatpak_edid_resolution_probe", staticmethod(edid_none))
    monkeypatch.setattr(SystemUtils, "qt_resolution_probe", staticmethod(qt_res))

    assert SystemUtils.get_mainscreen_resolution() == (1920, 1080)
    assert calls == ["edid", "qt"]

    calls.clear()
    monkeypatch.setattr(
        SystemUtils,
        "flatpak_edid_resolution_probe",
        staticmethod(lambda: (calls.append("edid"), (2560, 1440))[1]),
    )
    assert SystemUtils.get_mainscreen_resolution() == (2560, 1440)
    assert calls == ["edid"]


def test_get_mainscreen_resolution_native_falls_back_to_qt(monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: "")
    monkeypatch.setattr(SystemUtils, "get_runtime_type", lambda: "native")
    monkeypatch.setattr(SystemUtils, "get_mainscreen_resolution_xrandr", lambda: None)
    monkeypatch.setattr(
        SystemUtils,
        "qt_resolution_probe",
        staticmethod(lambda: (calls.append("qt"), (1280, 720))[1]),
    )

    assert SystemUtils.get_mainscreen_resolution() == (1280, 720)
    assert calls == ["qt"]


def test_desktop_service_register_resolution_probes(monkeypatch):
    monkeypatch.setattr(SystemUtils, "flatpak_edid_resolution_probe", None)
    monkeypatch.setattr(SystemUtils, "qt_resolution_probe", None)

    DesktopService.register_resolution_probes()

    assert SystemUtils.flatpak_edid_resolution_probe == DesktopService.get_mainscreen_resolution_flatpak_edid
    assert SystemUtils.qt_resolution_probe == DesktopService.get_mainscreen_resolution_qt


def test_launcher_base_game_desktop_utils_provider_none(monkeypatch):
    monkeypatch.setattr(LauncherBaseGame, "desktop_utils_provider", None)
    launcher = _DummyLauncher("test-game")
    launcher.env = {"PROTON_ENABLE_WAYLAND": "1"}

    captured = {}

    def fake_poll(target_process, on_found, cmdline_hint=None, fallback_check=None, **kwargs):
        captured["fallback_check"] = fallback_check

    monkeypatch.setattr(launcher, "_poll_for_window_and_execute", fake_poll)
    launcher._wait_for_process_then_run_script("hook.sh", "game.exe")

    assert captured["fallback_check"] is None
