import logging
import uuid
from typing import Callable, Optional

from PySide6.QtCore import QCoreApplication, QObject, Signal

from core import config
from core.game_manager import GameManager
from core.launchers.launch_preflight import LaunchIssue, LaunchPreflight
from core.prefix_manager import PrefixManager
from core.prefix_runtime import collect_global_env_vars
from core.settings_manager import SettingsManager
from services.game_process_manager import GameProcessManager
from services.pregame_sync_pipeline import (
    PreLaunchSyncPipeline,
    SavedataSyncStep,
    TrackingSyncStep,
)
from services.savedata_sync_service import SavedataSyncService
from services.tracking_sync_service import TrackingSyncService
from services.umu_runtime_service import UmuRuntimeService

logger = logging.getLogger(__name__)


class GameSessionService(QObject):
    """封装游戏启动前同步、进程启停、运行时准备与后台同步结果转发的单例服务。"""

    _instance: Optional["GameSessionService"] = None

    launch_requested_prompt = Signal(str, str)
    preflight_warning_prompt = Signal(str, str, str)
    conflict_prompt = Signal(str, str, list)
    sync_progress = Signal(str, str)
    launch_failed = Signal(str, str)
    launch_crashed = Signal(str, str, int)
    background_sync_result = Signal(str, str, bool, str)
    runtime_setup = Signal(str, bool)

    @classmethod
    def get_instance(cls) -> "GameSessionService":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._pipelines: dict[str, PreLaunchSyncPipeline] = {}
        self._pending_savedata_names: set[str] = set()
        self._pending_tracking_games: dict[str, object] = {}
        self._failure_requests: dict[str, tuple[str, Callable[[bool], None]]] = {}
        self._preflight_requests: dict[str, str] = {}
        self._conflict_requests: dict[str, tuple[str, Callable[[str], None]]] = {}
        self._runtime_setups: set[str] = set()

        self._process_manager = GameProcessManager.get_instance()
        self._process_manager.game_stopped.connect(self._on_game_stopped)
        self._process_manager.game_launch_crashed.connect(self.launch_crashed.emit)

        umu_service = UmuRuntimeService.get_instance()
        umu_service.setup_started.connect(self._on_runtime_started)
        umu_service.setup_finished.connect(self._on_runtime_finished)

        savedata_sync = SavedataSyncService.get_instance()
        savedata_sync.gdrive_sync_succeeded.connect(self._on_savedata_sync_succeeded)
        savedata_sync.gdrive_sync_failed.connect(self._on_savedata_sync_failed)

        tracking_sync = TrackingSyncService.get_instance()
        tracking_sync.gdrive_sync_succeeded.connect(self._on_tracking_sync_succeeded)
        tracking_sync.gdrive_sync_failed.connect(self._on_tracking_sync_failed)

    def is_running(self, name: str) -> bool:
        return self._process_manager.is_game_running(name)

    def stop(self, name: str) -> None:
        self._process_manager.stop_game(name)

    def launch(self, name: str) -> None:
        if not name:
            return
        if name in self._pipelines or name in self._preflight_requests.values() or self.is_running(name):
            logger.info("游戏 '%s' 已在运行或启动管线进行中，忽略重复启动", name)
            return

        try:
            user_settings = SettingsManager()
            savedata_settings = user_settings.get(config.USER_CONF_SAVEDATA, {})
            timetracker_settings = user_settings.get(config.USER_CONF_TIMETRACKER, {})

            game = GameManager.get_game(name)
            if game is None:
                msg = QCoreApplication.translate("GameSessionService", "Game '{}' not found.").format(name)
                self.launch_failed.emit(name, msg)
                return

            savedata_enabled = bool(savedata_settings.get(config.USER_CONF_SAVEDATA_ENABLED, False))
            tracking_sync_enabled = bool(
                timetracker_settings.get(config.USER_CONF_TIMETRACKER_GDRIVE_SYNC, False)
            )
            steps = []

            if savedata_enabled and game.gdrive:
                self._pending_savedata_names.add(name)
                steps.append(
                    SavedataSyncStep(
                        name,
                        game.to_dict(),
                        QCoreApplication.translate(
                            "GameSessionService", "Syncing save data with Google Drive..."
                        ),
                        conflict_prompt=lambda conflicts, respond, gname=name: self._request_conflict_answer(
                            gname, conflicts, respond
                        ),
                    )
                )

            if tracking_sync_enabled and savedata_enabled and game.gdrive:
                self._pending_tracking_games[name] = game
                steps.append(
                    TrackingSyncStep(
                        game,
                        QCoreApplication.translate(
                            "GameSessionService", "Syncing time tracking data..."
                        ),
                    )
                )

            if not steps:
                self._execute_launch(name)
                return

            pipeline = PreLaunchSyncPipeline(steps, parent=self)
            self._pipelines[name] = pipeline
            pipeline.step_changed.connect(lambda text, gname=name: self.sync_progress.emit(gname, text))
            pipeline.progress_closed.connect(lambda gname=name: self.sync_progress.emit(gname, ""))
            pipeline.set_failure_handler(
                lambda err, respond, gname=name: self._request_failure_answer(gname, err, respond)
            )
            pipeline.finished.connect(
                lambda proceed, gname=name, pl=pipeline: self._on_pipeline_finished(gname, pl, proceed)
            )
            pipeline.start()
        except Exception as exc:
            logger.error("启动游戏 '%s' 失败: %s", name, exc, exc_info=True)
            self._cleanup_pipeline_state(name)
            self.launch_failed.emit(name, str(exc))

    def _request_failure_answer(
        self,
        game_name: str,
        error_message: str,
        respond: Callable[[bool], None],
    ) -> None:
        request_id = uuid.uuid4().hex
        self._failure_requests[request_id] = (game_name, respond)
        self.launch_requested_prompt.emit(request_id, error_message)

    def _request_conflict_answer(
        self,
        game_name: str,
        conflicts: list,
        respond: Callable[[str], None],
    ) -> None:
        request_id = uuid.uuid4().hex
        self._conflict_requests[request_id] = (game_name, respond)
        self.conflict_prompt.emit(request_id, game_name, conflicts)

    def answer_failure(self, request_id: str, proceed: bool) -> None:
        entry = self._failure_requests.pop(request_id, None)
        if entry is None:
            return
        _, respond = entry
        respond(bool(proceed))

    def answer_conflict(self, request_id: str, resolution: str) -> None:
        entry = self._conflict_requests.pop(request_id, None)
        if entry is None:
            return
        _, respond = entry
        respond(str(resolution))

    def answer_preflight_warning(self, request_id: str, proceed: bool) -> None:
        game_name = self._preflight_requests.pop(request_id, None)
        if not game_name or not proceed:
            return
        self._start_process(game_name)

    def _cleanup_pipeline_state(self, name: str) -> None:
        self._pipelines.pop(name, None)
        self._pending_savedata_names.discard(name)
        self._pending_tracking_games.pop(name, None)
        for req_id in [k for k, (gname, _) in self._failure_requests.items() if gname == name]:
            self._failure_requests.pop(req_id, None)
        for req_id in [k for k, gname in self._preflight_requests.items() if gname == name]:
            self._preflight_requests.pop(req_id, None)
        for req_id in [k for k, (gname, _) in self._conflict_requests.items() if gname == name]:
            self._conflict_requests.pop(req_id, None)

    def _on_pipeline_finished(self, name: str, pipeline: PreLaunchSyncPipeline, proceed: bool) -> None:
        self._cleanup_pipeline_state(name)
        pipeline.deleteLater()
        if proceed:
            self._execute_launch(name)

    def _execute_launch(self, name: str) -> None:
        try:
            game = GameManager.get_game(name)
            if game is None:
                msg = QCoreApplication.translate("GameSessionService", "Game '{}' not found.").format(name)
                self.launch_failed.emit(name, msg)
                return

            prefix_info = PrefixManager.resolve_prefix_info(game.prefix)
            global_env = collect_global_env_vars(SettingsManager())
            issues = LaunchPreflight.check(game, prefix_info, global_env=global_env)
            errors = [i for i in issues if i.severity == "error"]
            if errors:
                self.launch_failed.emit(name, self._format_preflight_issues(errors))
                return

            warnings = [i for i in issues if i.severity == "warning"]
            if warnings:
                request_id = uuid.uuid4().hex
                self._preflight_requests[request_id] = name
                self.preflight_warning_prompt.emit(
                    request_id, name, self._format_preflight_issues(warnings)
                )
                return

            self._start_process(name)
        except Exception as exc:
            logger.error("执行游戏启动 '%s' 失败: %s", name, exc, exc_info=True)
            self.launch_failed.emit(name, str(exc))

    @staticmethod
    def _format_preflight_issues(issues: list[LaunchIssue]) -> str:
        parts: list[str] = []
        suggestion_tpl = QCoreApplication.translate("GameSessionService", "Suggestion: %1")
        for issue in issues:
            msg, suggestion = GameSessionService._translate_preflight_issue(issue)
            if suggestion:
                parts.append(f"• {msg}\n  {suggestion_tpl.replace('%1', suggestion)}")
            else:
                parts.append(f"• {msg}")
        return "\n\n".join(parts)

    @staticmethod
    def _translate_preflight_issue(issue: LaunchIssue) -> tuple[str, str]:
        p = issue.params
        if issue.code == "missing_executable":
            return (
                QCoreApplication.translate("GameSessionService", "Executable not found: %1").replace(
                    "%1", p.get("path", "")
                ),
                QCoreApplication.translate(
                    "GameSessionService", "Select a valid executable path in game settings."
                ),
            )
        if issue.code == "missing_prefix":
            return (
                QCoreApplication.translate(
                    "GameSessionService", "Prefix configuration not found: %1"
                ).replace("%1", p.get("prefix", "")),
                QCoreApplication.translate(
                    "GameSessionService", "Select a valid prefix in game settings."
                ),
            )
        if issue.code == "prefix_busy":
            return (
                QCoreApplication.translate(
                    "GameSessionService",
                    "Prefix '%1' is currently busy (%2).",
                )
                .replace("%1", p.get("prefix", ""))
                .replace("%2", p.get("reason", "")),
                QCoreApplication.translate(
                    "GameSessionService",
                    "Wait for the ongoing prefix operation to finish and try again.",
                ),
            )
        if issue.code == "missing_runner":
            return (
                QCoreApplication.translate("GameSessionService", "Runner path not found: %1").replace(
                    "%1", p.get("runner", "")
                ),
                QCoreApplication.translate(
                    "GameSessionService",
                    "Reinstall the runner or choose another one for this prefix.",
                ),
            )
        if issue.code == "missing_locale_non_ascii":
            key = p.get("key", "")
            value = p.get("value", "")
            return (
                QCoreApplication.translate(
                    "GameSessionService",
                    "Locale '%1' from %2 is not installed, and the game path contains non-ASCII characters. Wine may fall back to ASCII and fail to open the file.",
                )
                .replace("%1", value)
                .replace("%2", key),
                QCoreApplication.translate(
                    "GameSessionService",
                    "Generate '%1' using your distribution's tools (for example, locale-gen), or remove/change %2 in settings.",
                )
                .replace("%1", value)
                .replace("%2", key),
            )
        if issue.code == "missing_locale":
            key = p.get("key", "")
            value = p.get("value", "")
            return (
                QCoreApplication.translate(
                    "GameSessionService",
                    "Locale '%1' from %2 is not installed. The application may fall back to ASCII and display garbled text.",
                )
                .replace("%1", value)
                .replace("%2", key),
                QCoreApplication.translate(
                    "GameSessionService",
                    "Generate '%1' using your distribution's tools (for example, locale-gen), or remove/change %2 in settings.",
                )
                .replace("%1", value)
                .replace("%2", key),
            )
        return issue.message, issue.suggestion

    def _start_process(self, name: str) -> None:
        try:
            timetracker_settings = SettingsManager().get(config.USER_CONF_TIMETRACKER, {})
            self._process_manager.start_game(name, timetracker_settings)
        except Exception as exc:
            logger.error("执行游戏启动 '%s' 失败: %s", name, exc, exc_info=True)
            self.launch_failed.emit(name, str(exc))

    def _on_runtime_started(self, name: str) -> None:
        self._runtime_setups.add(name)
        self.runtime_setup.emit(name, True)

    def _on_runtime_finished(self, name: str) -> None:
        self._runtime_setups.discard(name)
        self.runtime_setup.emit(name, False)

    def _on_game_stopped(self, name: str) -> None:
        if name in self._runtime_setups:
            self._on_runtime_finished(name)

    def _on_savedata_sync_succeeded(self, name: str, result: dict) -> None:
        if name in self._pending_savedata_names:
            return
        logger.info("后台存档同步完成 '%s': %s", name, result)
        self.background_sync_result.emit("savedata", name, True, "")

    def _on_savedata_sync_failed(self, name: str, error_message: str) -> None:
        if name in self._pending_savedata_names:
            return
        self.background_sync_result.emit("savedata", name, False, error_message)

    def _is_pending_tracking(self, game_or_path) -> bool:
        target_name = getattr(game_or_path, "name", None)
        for gname, pending in self._pending_tracking_games.items():
            if game_or_path == pending or (target_name is not None and target_name == gname):
                return True
        return False

    def _on_tracking_sync_succeeded(self, game_or_path, result: dict) -> None:
        if self._is_pending_tracking(game_or_path):
            return
        target_name = getattr(game_or_path, "name", str(game_or_path))
        logger.info("后台时长同步完成 '%s': %s", target_name, result.get("status"))
        self.background_sync_result.emit("tracking", str(target_name), True, "")

    def _on_tracking_sync_failed(self, game_or_path, error_message: str) -> None:
        if self._is_pending_tracking(game_or_path):
            return
        target_name = getattr(game_or_path, "name", str(game_or_path))
        self.background_sync_result.emit("tracking", str(target_name), False, error_message)
