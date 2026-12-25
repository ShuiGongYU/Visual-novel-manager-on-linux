import logging
import time
from core import config
from typing import Callable
from datetime import datetime
from PySide6.QtCore import QCoreApplication, QObject, Signal, QTimer
from core.game_manager import GameManager
from services.timetracker.tracking_controller import TrackingController
from core.savedata_manager import SavedataManager
from services.savedata_sync_service import SavedataSyncService
from services.tracking_sync_service import TrackingSyncService
from core.launchers.launch_preflight import detect_launch_crash
from core.launchers.launcher_factory import create_launcher
from core.launchers.launcher_base_game import LauncherBaseGame

logger = logging.getLogger(__name__)

class GameProcessManager(QObject):
    """ Manager handling all active game processes and time trackers """
    
    _instance = None
    
    # Signals to communicate with the UI
    game_started = Signal(str)
    game_stopped = Signal(str)
    game_launch_crashed = Signal(str, str, int)
    gamesChanged = Signal()
    tracking_updated = Signal(str, dict)

    @classmethod
    def get_instance(cls):
        # Singleton class
        if cls._instance is None:
            cls._instance = GameProcessManager()
        return cls._instance

    def __init__(self):
        super().__init__()
        self.active_runners = {}
        self.runner_start_times: dict[str, float] = {}
        self.runners_logs = {}
        self.active_trackers = {}
        self._active_sync_workers = {}
        self._crashed_exits: set[str] = set()
        self._user_stopped: set[str] = set()

        # Polling loop to check if games were closed
        self.monitor_timer = QTimer(self)
        self.monitor_timer.timeout.connect(self._check_active_runners)
        self.monitor_timer.setInterval(1000)

        self._exit_hooks: list[Callable[[str, LauncherBaseGame], None]] = [
            self._capture_final_log,
            self._run_exit_script,
            self._stop_tracking_hook,
            self._update_game_metadata,
            self._sync_savedata_and_tracking,
        ]

    def is_game_running(self, name: str) -> bool:
        """Check if game is currently running"""
        return name in self.active_runners

    def start_game(self, name: str, timetracker_settings: dict) -> bool:
        """Initializes the runner and starts the process."""
        if name in self.active_runners:
            logger.info(f"{name} is already running. Ignoring launch request.")
            raise RuntimeError("Game is already running.")

        try:
            game_card = GameManager.get_game(name)
            runner = create_launcher(name)
            if runner.run():
                self.active_runners[name] = runner
                self.runner_start_times[name] = time.monotonic()
                self._crashed_exits.discard(name)
                self._user_stopped.discard(name)
                self.monitor_timer.start()
                logger.debug(f"Started {name}. Total running: {len(self.active_runners)}")

                # Initialize Time tracking if enabled
                if timetracker_settings.get("timetracking", False) and self._should_autostart_timetracker(game_card, timetracker_settings):
                    try:
                        self.start_timetracker(name, game_card, timetracker_settings)
                    except Exception as e:
                        logger.error(f"Could not start time tracking for {name}: {e}", exc_info=True)

                # Notify the UI
                self.game_started.emit(name)
                return True
        except Exception as e:
            logger.error(f"Failed to start {name}: {e}", exc_info=True)
            raise RuntimeError(f"Could not start {name}: {str(e)}")
            
        raise RuntimeError("The game runner failed to execute.")

    def stop_game(self, name: str):
        runner = self.active_runners.get(name)
        if runner:
            self._user_stopped.add(name)
            # Calculate how many games are running in the exact same prefix
            target_prefix_path = runner.prefix_info.get("path")
            prefix_count = sum(
                1 for r in self.active_runners.values() 
                if r.prefix_info.get("path") == target_prefix_path
            )
            runner.stop(prefix_count)

    def start_timetracker(self, name: str, game_card, timetracker_settings: dict) -> TrackingController:
        """Creates a tracker manually if one doesn't exist."""
        if name in self.active_trackers:
            return self.active_trackers[name]
            
        save_interval = timetracker_settings.get(config.USER_CONF_TIMETRACKER_PERIODIC_SAVE, 3)
        afk_timer = timetracker_settings.get(config.USER_CONF_TIMETRACKER_AFK_TIMER, 0)
        
        runner = self.active_runners.get(name)
        is_emulated = bool(runner and runner.prefix_info.get("type", "").startswith("emulation-"))

        if is_emulated:
            # The tracked OS process is the emulator binary in this case
            emulator_path = runner.prefix_info["path"]
            log_name = game_card.prefix + "_" + name
            tracking = TrackingController(None, emulator_path, save_interval=save_interval, afk_timer=afk_timer, emulator_hint=runner.cmdline_hint, log_name=log_name)
        else:
            tracking = TrackingController(None, game_card.path, save_interval=save_interval, afk_timer=afk_timer, pid_provider=runner.find_game_pids if runner else None)
        
        # Route tracking stats to signal
        tracking.stats_received.connect(lambda stats, n=name: self.tracking_updated.emit(n, stats))
        
        # Start tracking if autostart
        if self._should_autostart_timetracker(game_card, timetracker_settings):
            tracking.start_auto_tracking()
            
        self.active_trackers[name] = tracking
        return tracking

    @staticmethod
    def _should_autostart_timetracker(game_card, timetracker_settings: dict) -> bool:
        override = getattr(game_card, "timetracker_autostart", None)
        return timetracker_settings.get(config.USER_CONF_TIMETRACKER_AUTOSTART, True) if override is None else override

    def get_tracker(self, name: str):
        return self.active_trackers.get(name)

    def start_manual_tracking(self, name: str, wid, title):
        tracker = self.active_trackers.get(name)
        if tracker:
            tracker.stop_tracking()
            tracker.start_manual_tracking(wid, title)

    def stop_tracking(self, name: str):
        tracker = self.active_trackers.get(name)
        if tracker:
            logger.debug(f"Stopping background tracking for {name}")
            tracker.stop_tracking()
            self.active_trackers.pop(name, None) 

    def register_exit_hook(self, hook: Callable[[str, LauncherBaseGame], None]):
        """Allows other components to plug into the game-exit lifecycle"""
        self._exit_hooks.append(hook)

    def _check_active_runners(self):
        """Polls ALL active runners. Cleans up those that finished."""
        finished_games = []
        for name, runner in self.active_runners.items():
            # logger.debug(f"check_active_runners {name}")
            if not runner.is_running():
                finished_games.append(name)

        for name in finished_games:
            logger.debug(f"[Game {name} exited. Cleaning up...]")
            runner = self.active_runners.pop(name, None)
            start_time = self.runner_start_times.pop(name, None)
            if not runner:
                continue

            user_stopped = name in self._user_stopped
            self._user_stopped.discard(name)

            runner.finish_game_log()
            log_text = runner.get_full_log()
            process = getattr(runner, "process", None)
            returncode = getattr(process, "returncode", None)
            elapsed = (time.monotonic() - start_time) if start_time is not None else float("inf")
            crash_info = None if user_stopped else detect_launch_crash(log_text, returncode, elapsed)
            crash_summary = self._format_crash_summary(crash_info) if crash_info else None
            if crash_summary:
                self._crashed_exits.add(name)
                logger.warning("游戏 '%s' 启动后异常退出: %s", name, crash_summary)
            else:
                self._crashed_exits.discard(name)

            for hook in self._exit_hooks:
                try:
                    hook(name, runner)
                except Exception as e:
                    logger.error(f"Exit hook {hook.__name__} failed for {name}: {e}", exc_info=True)

            self.game_stopped.emit(name)
            if crash_summary:
                rc_value = -1 if returncode is None else int(returncode)
                self.game_launch_crashed.emit(name, crash_summary, rc_value)
            self._crashed_exits.discard(name)

        if not self.active_runners:
            self.monitor_timer.stop()

    @staticmethod
    def _format_crash_summary(crash_info) -> str:
        if crash_info.returncode is not None:
            exit_label = QCoreApplication.translate(
                "GameProcessManager", "exit code %1"
            ).replace("%1", str(crash_info.returncode))
        else:
            exit_label = QCoreApplication.translate("GameProcessManager", "abnormal exit")

        details = [
            QCoreApplication.translate(
                "GameProcessManager",
                "Process exited %1s after launch (%2).",
            )
            .replace("%1", f"{crash_info.elapsed_seconds:.1f}")
            .replace("%2", exit_label)
        ]

        if crash_info.log_line:
            if crash_info.is_fatal_log:
                line_tpl = QCoreApplication.translate("GameProcessManager", "Key log: %1")
            else:
                line_tpl = QCoreApplication.translate("GameProcessManager", "Last log: %1")
            details.append(line_tpl.replace("%1", crash_info.log_line))
            if crash_info.is_failed_to_open:
                details.append(
                    QCoreApplication.translate(
                        "GameProcessManager",
                        "Hint: verify the executable path and ensure the configured locale is installed.",
                    )
                )
        return "\n".join(details)

    ### Post exit methods

    def _capture_final_log(self, name, runner):
        self.runners_logs[name] = runner.get_full_log()
        runner.logs.clear()

    def _run_exit_script(self, name, runner):
        if runner.game.exit_script.strip():
            runner.run_external_script(runner.game.exit_script.strip())

    def _stop_tracking_hook(self, name, runner):
        self.stop_tracking(name)

    def _update_game_metadata(self, name, runner):
        # 启动秒退时不污染最近游玩时间与游玩状态
        if name in self._crashed_exits:
            logger.info("跳过异常秒退游戏 '%s' 的游玩记录更新", name)
            return
        game = GameManager.get_game(name)
        if game:
            SavedataManager.try_auto_detect_savedata(name, game)
            game.last_played = datetime.today().strftime('%Y-%m-%d %H:%M:%S')
            if game.status == "not_started":
                game.status = "playing"
            GameManager.update_game(name, game.to_dict())
            self.gamesChanged.emit()

    def _sync_savedata_and_tracking(self, name, runner):
        if name in self._crashed_exits:
            logger.info("跳过异常秒退游戏 '%s' 的退出后云同步", name)
            return
        game = GameManager.get_game(name)
        if game and game.gdrive:
            SavedataSyncService.get_instance().start_gdrive_sync(name, game.to_dict())
            TrackingSyncService.get_instance().start_gdrive_sync(game)