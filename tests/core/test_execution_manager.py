from __future__ import annotations

import sys
import threading

import pytest

from core import config, logging_manager
from core.execution_manager import ExecutionManager
from core.game_log import GameLogRecorder
from core.settings_manager import SettingsManager


@pytest.mark.parametrize("level", ["DEBUG", "INFO", "WARNING", "ERROR"])
def test_verbosity_env_preserves_caller_values(level):
    SettingsManager().set(config.USER_CONF_LOG_LEVEL, level)
    base_env = {"UMU_LOG": "custom", "DXVK_LOG_LEVEL": "none"}

    result = ExecutionManager._get_verbosity_env(base_env)
    assert result["UMU_LOG"] == "custom"
    assert result["DXVK_LOG_LEVEL"] == "none"


def test_verbosity_env_fills_defaults_including_warning():
    SettingsManager().set(config.USER_CONF_LOG_LEVEL, "WARNING")
    result = ExecutionManager._get_verbosity_env({})
    assert result["UMU_LOG"] == "0"
    assert result["STEAM_LINUX_RUNTIME_VERBOSE"] == "0"

    SettingsManager().set(config.USER_CONF_LOG_LEVEL, "DEBUG")
    debug_result = ExecutionManager._get_verbosity_env({})
    assert debug_result["UMU_LOG"] == "1"
    assert debug_result["DXVK_LOG_LEVEL"] == "info"


def test_game_output_goes_to_game_log_only_not_app_log():
    orig_sys, orig_thread = sys.excepthook, threading.excepthook
    SettingsManager().set(config.USER_CONF_LOG_TO_FILE, True)
    SettingsManager().set(config.USER_CONF_LOGS_WINE, True)
    try:
        logging_manager.setup_logging("INFO")
        app_log = logging_manager.current_log_file()
        assert app_log is not None

        recorder = GameLogRecorder("SubprocGame")
        proc = ExecutionManager.run(
            [sys.executable, "-c", "print('game-' + 'only-output')"],
            {},
            wait=False,
            log_callback=recorder.write_line,
        )
        assert proc.wait(timeout=10) == 0
        ExecutionManager.wait_for_output(proc, timeout=10)
        recorder.finish(0)

        # 没有回调，或回调没能写入游戏日志时，输出必须留在应用日志
        for name, callback in (("tool", None), ("late", recorder.write_line)):
            proc = ExecutionManager.run(
                [sys.executable, "-c", f"print('{name}-' + 'app-log-output')"],
                {},
                wait=False,
                log_callback=callback,
            )
            assert proc.wait(timeout=10) == 0
            ExecutionManager.wait_for_output(proc, timeout=10)

        app_text = app_log.read_text(encoding="utf-8")
        game_text = recorder.path.read_text(encoding="utf-8")
        assert "game-only-output" in game_text
        assert "game-only-output" not in app_text
        assert "game.output" not in app_text
        assert "tool-app-log-output" in app_text
        assert "late-app-log-output" in app_text
    finally:
        logging_manager.shutdown_logging()
        sys.excepthook = orig_sys
        threading.excepthook = orig_thread
