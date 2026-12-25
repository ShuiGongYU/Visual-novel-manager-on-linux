from __future__ import annotations

import logging
import time
from types import SimpleNamespace

import pytest

from core import config
from core.game_log import iter_run_lines, list_game_runs
from core.launchers.launcher_native_game import LauncherNativeGame
from core.model.game_card import GameCard
from core.settings_manager import SettingsManager


def _make_native_launcher(tmp_path) -> LauncherNativeGame:
    exe = tmp_path / "demo.sh"
    exe.write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
    exe.chmod(0o755)
    card = GameCard(name="NativeDemo", path=str(exe), prefix=config.NATIVE_PREFIX_NAME, vndb="")
    launcher = LauncherNativeGame("NativeDemo", card_override=card)
    launcher.prefix_info = {"type": config.NATIVE, "path": str(exe)}
    launcher.cmd = [str(exe)]
    launcher.env = {}
    launcher.game_dir = str(tmp_path)
    return launcher


def test_disabled_file_logging_creates_no_game_log(tmp_path, monkeypatch):
    SettingsManager().set(config.USER_CONF_LOG_TO_FILE, False)
    launcher = _make_native_launcher(tmp_path)
    monkeypatch.setattr(
        "core.launchers.launcher_base_game.ExecutionManager.run",
        lambda *a, **kw: SimpleNamespace(pid=1, returncode=0, poll=lambda: 0),
    )
    launcher.run()
    assert list_game_runs("NativeDemo") == []


def test_unwritable_game_log_dir_does_not_block_launch(tmp_path, monkeypatch, caplog):
    blocker = tmp_path / "blocker"
    blocker.write_text("file", encoding="utf-8")
    monkeypatch.setattr(config, "GAME_LOGS_DIR", blocker / "games")
    SettingsManager().set(config.USER_CONF_LOG_TO_FILE, True)

    launcher = _make_native_launcher(tmp_path)
    monkeypatch.setattr(
        "core.launchers.launcher_base_game.ExecutionManager.run",
        lambda *a, **kw: SimpleNamespace(pid=1, returncode=0, poll=lambda: 0),
    )
    with caplog.at_level(logging.WARNING):
        assert launcher.run() is True
    assert "无法创建游戏日志文件" in caplog.text


def test_launch_exception_finishes_recorder_without_leaving_lock(tmp_path, monkeypatch):
    SettingsManager().set(config.USER_CONF_LOG_TO_FILE, True)
    launcher = _make_native_launcher(tmp_path)

    def _fail_run(*_a, **_kw):
        raise OSError("exec failed")

    monkeypatch.setattr("core.launchers.launcher_base_game.ExecutionManager.run", _fail_run)
    with pytest.raises(OSError, match="exec failed"):
        launcher.run()

    runs = list_game_runs("NativeDemo")
    assert len(runs) == 1
    assert runs[0].running is False
    assert runs[0].exit_code is None


def test_final_output_and_exit_code_are_recorded(tmp_path, monkeypatch):
    SettingsManager().set(config.USER_CONF_LOG_TO_FILE, True)
    launcher = _make_native_launcher(tmp_path)
    (tmp_path / "demo.sh").write_text("#!/bin/sh\necho last line\nexit 3\n", encoding="utf-8")

    original = launcher._add_log_line

    def _slow_add(line):
        time.sleep(0.05)
        original(line)

    monkeypatch.setattr(launcher, "_add_log_line", _slow_add)
    assert launcher.run() is True
    launcher.process.wait(timeout=10)

    launcher.finish_game_log()
    assert any("last line" in line for line in iter_run_lines(list_game_runs("NativeDemo")[0]))
    runs = list_game_runs("NativeDemo")
    assert len(runs) == 1
    assert runs[0].running is False
    assert runs[0].exit_code == 3


def test_stopped_game_records_exit_code_and_last_output(tmp_path):
    SettingsManager().set(config.USER_CONF_LOG_TO_FILE, True)
    launcher = _make_native_launcher(tmp_path)
    (tmp_path / "demo.sh").write_text(
        "#!/bin/sh\ntrap 'sleep 0.5; echo saved; exit 5' TERM\necho ready\nwhile :; do sleep 0.05; done\n",
        encoding="utf-8",
    )
    assert launcher.run() is True
    deadline = time.monotonic() + 10
    while "ready" not in launcher.get_full_log() and time.monotonic() < deadline:
        time.sleep(0.02)

    launcher.stop()
    launcher.finish_game_log(exit_timeout=10)

    run = list_game_runs("NativeDemo")[0]
    assert run.exit_code == 5
    assert any("saved" in line for line in iter_run_lines(run))
