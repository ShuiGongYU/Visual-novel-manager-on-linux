from __future__ import annotations

import logging
import os
from pathlib import Path
import subprocess
import sys
import threading

from PySide6.QtCore import QEventLoop, QTimer

from core import config
from core import logging_manager
from core.launchers.launcher_emulator_game import LauncherEmulatorGame
from core.launchers.launcher_wine_game import LauncherWineGame
from core.log_redaction import REDACTED
from core.log_store import APP_KEEP_SESSIONS, list_sessions
from core.model.game_card import GameCard
from core.prefix_manager import PrefixManager
from core.settings_manager import SettingsManager


def _restore_hooks(orig_sys, orig_thread):
    sys.excepthook = orig_sys
    threading.excepthook = orig_thread


def test_setup_logging_preserves_external_handlers_and_cleans_legacy_file(caplog):
    orig_sys, orig_thread = sys.excepthook, threading.excepthook
    legacy = config.DATA_DIR / "timetracker_test.log"
    legacy.write_text("old legacy log", encoding="utf-8")
    external = logging.NullHandler()
    logging.root.addHandler(external)
    try:
        logging_manager.setup_logging("INFO")
        assert external in logging.root.handlers
        assert not legacy.exists()
        log_path = logging_manager.current_log_file()
        assert log_path is not None and log_path.exists()

        # 重复调用等同于 set_log_level，不新建文件也不清空旧日志
        logging.getLogger("test.lm").info("before-second-setup")
        logging_manager.setup_logging("DEBUG")
        assert logging_manager.current_log_file() == log_path
        logging.getLogger("test.lm").debug("after-second-setup")
        content = log_path.read_text(encoding="utf-8")
        assert "before-second-setup" in content
        assert "after-second-setup" in content

        for name in ("urllib3", "googleapiclient", "google", "google_auth_httplib2"):
            assert logging.getLogger(name).level == logging.WARNING
    finally:
        logging_manager.shutdown_logging()
        logging.root.removeHandler(external)
        _restore_hooks(orig_sys, orig_thread)


def test_level_and_file_toggle_preserve_existing_logs():
    orig_sys, orig_thread = sys.excepthook, threading.excepthook
    try:
        logging_manager.setup_logging("INFO")
        first_path = logging_manager.current_log_file()
        assert first_path is not None
        logging.getLogger("test.toggle").info("line-one")

        logging_manager.set_log_level("DEBUG")
        logging.getLogger("test.toggle").debug("line-two")
        assert "line-one" in first_path.read_text(encoding="utf-8")
        assert "line-two" in first_path.read_text(encoding="utf-8")

        logging_manager.set_file_logging(False)
        assert logging_manager.current_log_file() is None
        assert not first_path.with_suffix(".crash").exists()

        logging_manager.set_file_logging(True)
        second_path = logging_manager.current_log_file()
        assert second_path is not None and second_path != first_path
        logging.getLogger("test.toggle").info("line-three")
        assert "line-one" in first_path.read_text(encoding="utf-8")
        assert "line-three" in second_path.read_text(encoding="utf-8")
    finally:
        logging_manager.shutdown_logging()
        _restore_hooks(orig_sys, orig_thread)


def test_startup_keeps_ten_sessions_including_current():
    orig_sys, orig_thread = sys.excepthook, threading.excepthook
    config.APP_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    for i in range(12):
        (config.APP_LOGS_DIR / f"20200101-0000{i:02d}-1.log").write_text("old", encoding="utf-8")
    try:
        logging_manager.setup_logging("INFO")
        sessions = list_sessions(config.APP_LOGS_DIR)
        assert len(sessions) == APP_KEEP_SESSIONS
        assert sessions[0].segments == (logging_manager.current_log_file(),)
    finally:
        logging_manager.shutdown_logging()
        _restore_hooks(orig_sys, orig_thread)


def test_file_logging_keeps_writing_after_slot_exception(qapp):
    orig_sys, orig_thread = sys.excepthook, threading.excepthook
    try:
        logging_manager.setup_logging("INFO")
        log_path = logging_manager.current_log_file()
        assert log_path is not None

        loop = QEventLoop()

        def _boom():
            raise ValueError("slot boom")

        def _after():
            logging.getLogger("test.slot").info("still-writing-after-exception")
            loop.quit()

        QTimer.singleShot(0, _boom)
        QTimer.singleShot(20, _after)
        loop.exec()

        content = log_path.read_text(encoding="utf-8")
        assert "slot boom" in content
        assert "still-writing-after-exception" in content
    finally:
        logging_manager.shutdown_logging()
        _restore_hooks(orig_sys, orig_thread)


def test_logs_from_exit_callbacks_reach_file(tmp_path):
    app_dir = Path(__file__).resolve().parent.parent.parent / "vnmanager"
    script = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "import atexit, logging;"
        "from core.logging_manager import setup_logging;"
        "setup_logging('INFO');"
        "atexit.register(lambda: logging.getLogger('exit').info('from-exit-callback'));"
        "sys.exit(0)"
    )
    result = subprocess.run(
        [sys.executable, "-c", script, str(app_dir)],
        env={**os.environ, "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    logs_dir = tmp_path / ".local" / "share" / "vn-manager" / "logs" / "app"
    sessions = list_sessions(logs_dir)
    assert len(sessions) == 1
    assert "from-exit-callback" in sessions[0].segments[0].read_text(encoding="utf-8")
    assert sessions[0].crash_path is None


def test_unwritable_log_dir_falls_back_to_console_only(tmp_path, monkeypatch):
    orig_sys, orig_thread = sys.excepthook, threading.excepthook
    blocked = tmp_path / "not_a_dir"
    blocked.write_text("file blocking mkdir", encoding="utf-8")
    monkeypatch.setattr(config, "APP_LOGS_DIR", blocked / "app")
    try:
        logging_manager.setup_logging("INFO")
        assert logging_manager.current_log_file() is None
    finally:
        logging_manager.shutdown_logging()
        _restore_hooks(orig_sys, orig_thread)


def test_launchers_and_prefix_manager_log_filtered_and_redacted_env(caplog, monkeypatch, tmp_path):
    monkeypatch.setenv("UNRELATED_HOST_SECRET_ENV", "do-not-print")
    SettingsManager().set(config.USER_CONF_LOG_LEVEL, "DEBUG")

    game = GameCard(
        name="Test",
        path=str(tmp_path / "game.exe"),
        prefix="pfx",
        vndb="",
        envvar={"CUSTOM_API_TOKEN": "custom-tok-secret", "NORMAL_VAR": "ok"},
    )
    wine_launcher = LauncherWineGame.__new__(LauncherWineGame)
    wine_launcher.name = "Test"
    wine_launcher.game = game
    wine_launcher.settings = SettingsManager()
    wine_launcher.env = {**os.environ, "WINEPREFIX": str(tmp_path / "pfx"), "DXVK_HUD": "1"}
    wine_launcher.cmd = ["wine", game.path]

    with caplog.at_level(logging.DEBUG):
        wine_launcher._log_run_command(tmp_path / "wine")
    assert "do-not-print" not in caplog.text
    assert "custom-tok-secret" not in caplog.text
    assert "CUSTOM_API_TOKEN" in caplog.text
    assert REDACTED in caplog.text

    caplog.clear()
    emu_launcher = LauncherEmulatorGame.__new__(LauncherEmulatorGame)
    emu_launcher.name = "TestEmu"
    emu_launcher.game = game
    emu_launcher.prefix_info = {"path": "/usr/bin/emu", "type": "emulation-psx"}
    emu_launcher.env = {**os.environ, "LANG": "ja_JP.UTF-8"}
    emu_launcher.cmd = ["emu", game.path]
    with caplog.at_level(logging.DEBUG):
        emu_launcher._log_run_command()
    assert "do-not-print" not in caplog.text
    assert "custom-tok-secret" not in caplog.text

    caplog.clear()
    pm = PrefixManager.__new__(PrefixManager)
    pm.name = "pfx"
    pm.env = {**os.environ, "WINEPREFIX": str(tmp_path / "pfx"), "MY_SECRET_KEY": "pm-secret"}
    monkeypatch.setattr("core.prefix_manager.SystemUtils.get_tool_path", lambda _name: "/usr/bin/winetricks")
    monkeypatch.setattr("core.prefix_manager.ExecutionManager.run", lambda *a, **kw: None)
    pm.winetricks = ""
    with caplog.at_level(logging.DEBUG):
        pm.install_winetricks("")
    assert "do-not-print" not in caplog.text
    assert "pm-secret" not in caplog.text
