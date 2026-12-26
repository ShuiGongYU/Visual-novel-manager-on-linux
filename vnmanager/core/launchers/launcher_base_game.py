import os
import re
import json
import shlex
import shutil
import subprocess
import logging
from core import config
import time
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from datetime import datetime
from collections import deque
from core.model.game_card import GameCard
from core.display_params import TOOL_GAMESCOPE, resolve_active_tool, split_params_safe
from core.execution_manager import ExecutionManager
from core.game_log import GameLogRecorder
from core.log_redaction import format_command
from core.prefix_manager import PrefixManager
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils

logger = logging.getLogger(__name__)

class LauncherBaseGame(ABC):
    # 由 services 层注入的桌面窗口探测工厂
    desktop_utils_provider = None
    PREFIXES_DATA = Path(config.PREFIXES_DATA)
    GAME_DATA = Path(config.GAMES_DATA)

    def __init__(self, name: str, card_override: GameCard = None):
        self.name = name
        self.game: GameCard = card_override
        self.prefix_info: dict = None
        self.env: dict = {}
        self.cmd: list = []
        self.process = None
        self.logs = deque(maxlen=2000)
        self._log_recorder: GameLogRecorder | None = None
        self.settings = SettingsManager()

    @abstractmethod
    def run(self, is_headless: bool = False) -> bool: ...

    @abstractmethod
    def is_running(self) -> bool: ...

    @abstractmethod
    def stop(self, running_prefix_count: int = 1): ...

    def load_data(self):
        """Loads game and prefix data into the instance."""
        # Only fetch from the json if we didn't provide a card manually
        if not self.game:
            self.game = self._get_game_card(self.name)

        if not self.game:
            raise ValueError(f"Game '{self.name}' not found in registry.")

        self.prefix_info = self._get_prefix_info(self.game.prefix)
        if not self.prefix_info:
            raise ValueError(f"Prefix for {self.name} not found.")
        if not self.game.path or not os.path.isfile(self.game.path):
            raise ValueError(f"Path for {self.name} not found.")

    def _get_game_card(self, name: str):
        if not self.GAME_DATA.exists():
            return None
        with open(self.GAME_DATA, "r", encoding="utf-8") as f:
            data = json.load(f)
            if name in data:
                return GameCard.from_dict(name, data[name])
        return None

    def _get_prefix_info(self, prefix_name: str):
        return PrefixManager.resolve_prefix_info(prefix_name)

    def resolve_display_tool(self) -> str:
        """判定本次启动实际生效的画面增强工具，确保两者互斥。"""
        return resolve_active_tool(
            self.game.gamescope.enabled.lower() == "true",
            self.game.rtUpscaler.enabled.lower() == "true",
            gamescope_available=bool(shutil.which("gamescope")),
            upscaler_available=bool(SystemUtils.get_upscaler_path()),
        )

    def apply_gamescope(self, cmd: list) -> list:
        """Wraps a command with gamescope if enabled"""
        if self.resolve_display_tool() == TOOL_GAMESCOPE:
            gs_params, _valid = split_params_safe(self.game.gamescope.parameters)
            # 重复的分隔符会被 Gamescope 当成程序名
            while gs_params and gs_params[-1] == "--":
                gs_params.pop()
            return ["gamescope"] + gs_params + ["--"] + self.wrap_gamescope_child(cmd)
        return cmd

    def wrap_gamescope_child(self, cmd: list) -> list:
        """Hook for launchers whose main process can exit before the game does."""
        return cmd

    def find_game_pids(self) -> list[int]:
        """PIDs of the running game that cannot be found by its executable name alone."""
        return []

    def apply_pre_launch_args(self, cmd: list) -> list:
        """Prepends pre-launch wrapper args."""
        if self.game.pre_launch_args.strip():
            pre_args = shlex.split(self.game.pre_launch_args.strip())
            return pre_args + cmd
        return cmd

    def apply_game_arguments(self, cmd: list, posix: bool = False) -> list:
        """Appends per-game arguments"""
        if self.game.arguments.strip():
            extra_args = shlex.split(self.game.arguments.strip(), posix=posix)
            return cmd + extra_args
        return cmd

    def run_external_script(self, script_path: str):
        """Executes a script in a fully detached state."""
        if not script_path or not os.path.exists(script_path.split()[0]):
            logger.error(f"run_external_script script_path: {script_path}")
            return

        logger.info(f"Executing external script: {script_path}")

        try:
            cmd = ["bash"] + shlex.split(script_path)
            logger.debug(f"run_external_script raw input : '{script_path}'")
            logger.debug(f"run_external_script shlex tokens: {shlex.split(script_path)}")
            logger.debug(f"run_external_script final cmd  : {cmd}")

            # Remove LD_PRELOAD to avoid issues with steam. Should not be needed for scripts
            env = self.env
            env.pop("LD_PRELOAD", None)

            ExecutionManager.run_detached(cmd, env, cwd=getattr(self, "game_dir", None), suppress_stdout=False)
        except Exception as e:
            logger.error(f"Failed to launch script {script_path}: {e}", exc_info=True)

    def _wait_for_process_then_run_script(self, script_path: str, target_process: str, cmdline_hint: str = None):
        """Calls _poll_for_window_and_execute to poll until the game window is opened then runs the script"""
        from core.timetracker.x11_utils import X11Utils

        is_proton_wayland = self.env.get("PROTON_ENABLE_WAYLAND") == "1"
        utils = LauncherBaseGame.desktop_utils_provider() if LauncherBaseGame.desktop_utils_provider else None
        is_x11_utils = isinstance(utils, X11Utils)

        def on_found(wid, title):
            if wid:
                time.sleep(0.5)
            self.run_external_script(script_path)

        fallback_check = self.is_running if (is_proton_wayland and is_x11_utils) else None
        self._poll_for_window_and_execute(target_process, on_found, cmdline_hint=cmdline_hint, fallback_check=fallback_check, label="pre_launch_script_wait")

    def _launch_linux_rt_upscaler(self, target_process: str, cmdline_hint: str = None):
        """Calls _poll_for_window_and_execute to poll until the game window is opened then attaches linux-rt-upscaler to it."""
        upscale_params = self.game.rtUpscaler.parameters
        upscale_path = SystemUtils.get_upscaler_path()
        if not upscale_path:
            logger.error("_launch_linux_rt_upscaler: linux-rt-upscaler not found. Install it with 'pipx install linux-rt-upscaler'.")
            return

        def on_found(wid, title):
            parsed_params, _valid = split_params_safe(upscale_params)
            cmd = [upscale_path, "--target-title-regex", f"^{re.escape(title)}$"] + parsed_params
            logger.info(f"_launch_linux_rt_upscaler: Launching linux-rt-upscaler: {format_command(cmd)}.")

            proc = ExecutionManager.run(cmd, self.env, wait=False, cwd=self.game_dir, log_callback=self._add_log_line, detached=True)
            exit_code = proc.wait()
            if exit_code != 0:
                logger.error(f"_launch_linux_rt_upscaler: linux-rt-upscaler exited with code {exit_code}, see the game log for its output.")

        self._poll_for_window_and_execute(target_process, on_found, cmdline_hint=cmdline_hint, label="launch_linux_rt_upscaler")

    def _poll_for_window_and_execute(self, target_process: str, on_found, cmdline_hint: str = None, 
            max_attempts: int = 20, poll_interval: float = 2.0, fallback_check=None, label: str = "poll"):
        """Spawns a background thread that polls  for a window owned by target_process, then calls on_found"""
        from core.timetracker.system_utils import collect_game_pids

        utils = LauncherBaseGame.desktop_utils_provider() if LauncherBaseGame.desktop_utils_provider else None

        def _poll():
            for attempt in range(1, max_attempts + 1):
                logger.info(f"{label}: Waiting for game process... attempt {attempt}/{max_attempts}")

                if fallback_check:
                    if fallback_check():
                        logger.info(f"{label}: Fallback condition met after {attempt} attempt(s).")
                        time.sleep(2)
                        on_found(None, None)
                        return
                else:
                    pids = collect_game_pids(target_process, cmdline_hint, self.find_game_pids)
                    if pids:
                        wid, title = utils.find_window_by_pid(pids, target_process)
                        if wid and title:
                            logger.info(f"{label}: Window detected '{title}' (WID: {wid}) after {attempt} attempt(s).")
                            on_found(wid, title)
                            return

                time.sleep(poll_interval)

            logger.error(f"{label}: Game process not found after {max_attempts} attempts. Action NOT executed.")

        threading.Thread(target=_poll, daemon=True, name=label).start()

    def _start_game_log(self, runner: str) -> None:
        if not self.settings.get(config.USER_CONF_LOG_TO_FILE, True):
            return
        try:
            self._log_recorder = GameLogRecorder(
                self.name, prefix=self.game.prefix, runner=runner, command=self.cmd
            )
        except OSError as exc:
            logger.warning("无法创建游戏日志文件 '%s': %s", self.name, exc)

    def finish_game_log(self, exit_timeout: float = 0) -> None:
        """收齐剩余输出，写入退出信息并关闭本次游戏日志。"""
        exit_code = None
        if self.process is not None:
            try:
                exit_code = self.process.wait(exit_timeout)
            except subprocess.TimeoutExpired:
                logger.info("'%s' 尚未退出，游戏日志不记录退出码", self.name)
            ExecutionManager.wait_for_output(self.process)
        if self._log_recorder is not None:
            self._log_recorder.finish(exit_code)
            self._log_recorder = None

    def _add_log_line(self, line) -> bool:
        """供 ExecutionManager 回调，返回是否已写入游戏日志文件。"""
        entry = f"{datetime.today().strftime('%Y-%m-%d %H:%M:%S')} - {line}"
        self.logs.append(entry)
        # 由读取线程调用，finish_game_log 可能同时置空
        recorder = self._log_recorder
        return recorder is not None and recorder.write_line(entry)

    def get_full_log(self):
        """Returns the entire buffer as a single string for a UI text box"""
        return "\n".join(self.logs)

    def _run_game_process(self, cmd, env, **kwargs):
        """Launch the main game process with optional desktop integration."""
        from taskbar_audio_entry import TaskbarAudioEntry

        taskbar_audio = TaskbarAudioEntry(self)
        taskbar_audio.prepare()
        try:
            self.process = ExecutionManager.run(cmd, env, **kwargs)
        except Exception:
            taskbar_audio.launch_failed()
            self.finish_game_log()
            raise
        taskbar_audio.started()
        return self.process
