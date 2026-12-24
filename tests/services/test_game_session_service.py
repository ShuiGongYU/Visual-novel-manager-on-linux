import pytest
from PySide6.QtCore import QObject, Signal

from core import config
from core.game_manager import GameManager
from core.settings_manager import SettingsManager
from services.game_process_manager import GameProcessManager
from services.game_session_service import GameSessionService
from services.pregame_sync_pipeline import SavedataSyncStep, TrackingSyncStep
from services.savedata_sync_service import SavedataSyncService
from services.tracking_sync_service import TrackingSyncService
from services.umu_runtime_service import UmuRuntimeService


class _FakePipeline(QObject):
    step_changed = Signal(str)
    progress_closed = Signal()
    finished = Signal(bool)

    created = []

    def __init__(self, steps, parent=None):
        super().__init__(parent)
        self.steps = steps
        self.failure_handler = None
        self.started = False
        _FakePipeline.created.append(self)

    def set_failure_handler(self, handler):
        self.failure_handler = handler

    def start(self):
        self.started = True


def _reset_service_singletons(monkeypatch):
    monkeypatch.setattr(GameSessionService, "_instance", None)
    monkeypatch.setattr(GameProcessManager, "_instance", None)
    monkeypatch.setattr(UmuRuntimeService, "_instance", None)
    monkeypatch.setattr(SavedataSyncService, "_instance", None)
    monkeypatch.setattr(TrackingSyncService, "_instance", None)


@pytest.mark.parametrize(
    "savedata_on,game_gdrive,tracking_sync,expected_steps",
    [
        (False, False, False, []),
        (False, True, True, []),
        (True, False, True, []),
        (True, True, False, [SavedataSyncStep]),
        (True, True, True, [SavedataSyncStep, TrackingSyncStep]),
    ],
)
def test_launch_step_matrix_and_direct_start(
    qapp, monkeypatch, savedata_on, game_gdrive, tracking_sync, expected_steps
):
    _FakePipeline.created.clear()
    _reset_service_singletons(monkeypatch)
    monkeypatch.setattr("services.game_session_service.PreLaunchSyncPipeline", _FakePipeline)
    monkeypatch.setattr("services.game_session_service.LaunchPreflight.check", lambda _g, _p, **_kw: [])

    GameManager.add_game("/games/a.exe", "GameA", "p1", "v1")
    GameManager.update_game("GameA", {"gdrive": game_gdrive})

    sm = SettingsManager()
    sm.set(config.USER_CONF_SAVEDATA, {config.USER_CONF_SAVEDATA_ENABLED: savedata_on})
    sm.set(config.USER_CONF_TIMETRACKER, {config.USER_CONF_TIMETRACKER_GDRIVE_SYNC: tracking_sync})

    started_games = []
    pm = GameProcessManager.get_instance()
    monkeypatch.setattr(pm, "start_game", lambda name, tt: started_games.append((name, tt)) or True)

    svc = GameSessionService.get_instance()
    svc.launch("GameA")

    if not expected_steps:
        assert _FakePipeline.created == []
        assert len(started_games) == 1
        assert started_games[0][0] == "GameA"
    else:
        assert len(_FakePipeline.created) == 1
        pl = _FakePipeline.created[0]
        assert pl.started is True
        assert [type(s) for s in pl.steps] == expected_steps
        assert started_games == []


def test_duplicate_launch_ignored_when_pipeline_active_or_running(qapp, monkeypatch):
    _FakePipeline.created.clear()
    _reset_service_singletons(monkeypatch)
    monkeypatch.setattr("services.game_session_service.PreLaunchSyncPipeline", _FakePipeline)
    monkeypatch.setattr("services.game_session_service.LaunchPreflight.check", lambda _g, _p, **_kw: [])

    GameManager.add_game("/games/a.exe", "GameA", "p1", "v1")
    GameManager.update_game("GameA", {"gdrive": True})
    SettingsManager().set(config.USER_CONF_SAVEDATA, {config.USER_CONF_SAVEDATA_ENABLED: True})

    svc = GameSessionService.get_instance()
    svc.launch("GameA")
    svc.launch("GameA")
    assert len(_FakePipeline.created) == 1

    # 已在运行时同样忽略
    pm = GameProcessManager.get_instance()
    monkeypatch.setattr(pm, "is_game_running", lambda name: name == "GameB")
    GameManager.add_game("/games/b.exe", "GameB", "p1", "v2")
    started = []
    monkeypatch.setattr(pm, "start_game", lambda name, tt: started.append(name) or True)
    svc.launch("GameB")
    assert started == []


def test_async_failure_and_conflict_answers_and_background_sync_filtering(qapp, monkeypatch):
    _FakePipeline.created.clear()
    _reset_service_singletons(monkeypatch)
    monkeypatch.setattr("services.game_session_service.PreLaunchSyncPipeline", _FakePipeline)
    monkeypatch.setattr("services.game_session_service.LaunchPreflight.check", lambda _g, _p, **_kw: [])

    GameManager.add_game("/games/a.exe", "GameA", "p1", "v1")
    GameManager.update_game("GameA", {"gdrive": True})
    sm = SettingsManager()
    sm.set(config.USER_CONF_SAVEDATA, {config.USER_CONF_SAVEDATA_ENABLED: True})
    sm.set(config.USER_CONF_TIMETRACKER, {config.USER_CONF_TIMETRACKER_GDRIVE_SYNC: True})

    pm = GameProcessManager.get_instance()
    started = []
    monkeypatch.setattr(pm, "start_game", lambda name, tt: started.append(name) or True)

    svc = GameSessionService.get_instance()
    failure_prompts = []
    conflict_prompts = []
    bg_results = []
    progress_events = []
    runtime_events = []
    svc.launch_requested_prompt.connect(lambda rid, msg: failure_prompts.append((rid, msg)))
    svc.conflict_prompt.connect(lambda rid, gn, c: conflict_prompts.append((rid, gn, c)))
    svc.background_sync_result.connect(lambda k, n, ok, m: bg_results.append((k, n, ok, m)))
    svc.sync_progress.connect(lambda gn, txt: progress_events.append((gn, txt)))
    svc.runtime_setup.connect(lambda gn, running: runtime_events.append((gn, running)))

    svc.launch("GameA")
    pl = _FakePipeline.created[0]

    # 管线进行中的 GameA 后台信号应被屏蔽，其它游戏正常透传
    savedata_sync = SavedataSyncService.get_instance()
    tracking_sync = TrackingSyncService.get_instance()
    savedata_sync.gdrive_sync_succeeded.emit("GameA", {"status": "ok"})
    savedata_sync.gdrive_sync_failed.emit("OtherGame", "disk full")
    tracking_sync.gdrive_sync_succeeded.emit(GameManager.get_game("GameA"), {"status": "ok"})
    tracking_sync.gdrive_sync_failed.emit("OtherTracking", "net err")

    assert bg_results == [
        ("savedata", "OtherGame", False, "disk full"),
        ("tracking", "OtherTracking", False, "net err"),
    ]

    # 进度与运行时事件
    pl.step_changed.emit("Syncing save data...")
    pl.progress_closed.emit()
    assert progress_events == [("GameA", "Syncing save data..."), ("GameA", "")]

    umu = UmuRuntimeService.get_instance()
    umu.setup_started.emit("GameA")
    pm.game_stopped.emit("GameA")
    assert runtime_events == [("GameA", True), ("GameA", False)]

    # 冲突回调异步应答
    conflict_answers = []
    pl.steps[0].conflict_prompt([{"rel_path": "save.dat"}], conflict_answers.append)
    assert len(conflict_prompts) == 1
    req_id, gname, conflicts = conflict_prompts[0]
    assert gname == "GameA"
    svc.answer_conflict(req_id, "prefer_local")
    assert conflict_answers == ["prefer_local"]

    # 失败回调异步应答并触发启动
    failure_answers = []
    pl.failure_handler("sync boom", lambda ok: (failure_answers.append(ok), pl.finished.emit(ok)))
    assert failure_prompts and failure_prompts[0][1] == "sync boom"
    svc.answer_failure(failure_prompts[0][0], True)
    assert failure_answers == [True]
    assert started == ["GameA"]

    # 管线结束后再发 GameA 同步结果应恢复转发
    savedata_sync.gdrive_sync_succeeded.emit("GameA", {"status": "ok"})
    assert bg_results[-1] == ("savedata", "GameA", True, "")
