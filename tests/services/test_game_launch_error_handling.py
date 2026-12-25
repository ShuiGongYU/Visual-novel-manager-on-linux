import time
from types import SimpleNamespace

from services.game_process_manager import GameProcessManager
from services.game_session_service import GameSessionService


class _FakeRunner:
    def __init__(self, log_text: str, returncode):
        self._log_text = log_text
        self.logs = [log_text]
        self.process = SimpleNamespace(returncode=returncode)
        self.prefix_info = {"path": "/tmp/fake-prefix"}
        self.game = SimpleNamespace(exit_script="")
        self.stop_called = False

    def is_running(self) -> bool:
        return False

    def stop(self, _prefix_count: int = 1) -> None:
        self.stop_called = True

    def finish_game_log(self) -> None:
        pass

    def get_full_log(self) -> str:
        return self._log_text


def test_process_manager_quick_crash_skips_metadata_and_emits_once(monkeypatch):
    mgr = GameProcessManager()
    name = "TestCrashGame"
    mgr.active_runners[name] = _FakeRunner('wine: failed to open "bad.exe"', returncode=1)
    mgr.runner_start_times[name] = time.monotonic() - 0.5

    metadata_updated = []
    monkeypatch.setattr("services.game_process_manager.GameManager.get_game", lambda _n: metadata_updated.append(_n))

    stopped = []
    crashed = []
    mgr.game_stopped.connect(stopped.append)
    mgr.game_launch_crashed.connect(lambda n, msg, rc: crashed.append((n, msg, rc)))

    mgr._check_active_runners()

    assert stopped == [name]
    assert len(crashed) == 1
    assert crashed[0][0] == name
    assert "failed to open" in crashed[0][1]
    assert crashed[0][2] == 1
    assert mgr.runners_logs[name] == 'wine: failed to open "bad.exe"'
    assert metadata_updated == []


def test_process_manager_user_stop_within_threshold_does_not_report_crash(monkeypatch):
    mgr = GameProcessManager()
    name = "TestUserStopGame"
    runner = _FakeRunner("terminated by user", returncode=-15)
    mgr.active_runners[name] = runner
    mgr.runner_start_times[name] = time.monotonic() - 0.5

    monkeypatch.setattr("services.game_process_manager.GameManager.get_game", lambda _n: None)

    stopped = []
    crashed = []
    mgr.game_stopped.connect(stopped.append)
    mgr.game_launch_crashed.connect(lambda n, msg, rc: crashed.append((n, msg, rc)))

    mgr.stop_game(name)
    assert runner.stop_called is True

    mgr._check_active_runners()

    assert stopped == [name]
    assert crashed == []


def test_process_manager_unknown_returncode_emits_minus_one(monkeypatch):
    mgr = GameProcessManager()
    name = "TestUnknownExitCode"
    mgr.active_runners[name] = _FakeRunner('wine: failed to open "bad.exe"', returncode=None)
    mgr.runner_start_times[name] = time.monotonic() - 0.5

    monkeypatch.setattr("services.game_process_manager.GameManager.get_game", lambda _n: None)

    crashed = []
    mgr.game_launch_crashed.connect(lambda n, msg, rc: crashed.append((n, msg, rc)))

    mgr._check_active_runners()

    assert len(crashed) == 1
    assert crashed[0][2] == -1


def test_process_manager_normal_exit_updates_metadata_and_emits_once(monkeypatch):
    mgr = GameProcessManager()
    name = "TestNormalGame"
    mgr.active_runners[name] = _FakeRunner("clean exit", returncode=0)
    mgr.runner_start_times[name] = time.monotonic() - 30.0

    fake_game = SimpleNamespace(
        last_played="",
        status="not_started",
        gdrive=False,
        to_dict=lambda: {"status": "playing"},
    )
    updated_calls = []
    monkeypatch.setattr("services.game_process_manager.GameManager.get_game", lambda _n: fake_game)
    monkeypatch.setattr("services.game_process_manager.GameManager.update_game", lambda n, d: updated_calls.append((n, d)))
    monkeypatch.setattr("services.game_process_manager.SavedataManager.try_auto_detect_savedata", lambda _n, _g: None)

    stopped = []
    crashed = []
    mgr.game_stopped.connect(stopped.append)
    mgr.game_launch_crashed.connect(lambda n, msg, rc: crashed.append((n, msg, rc)))

    mgr._check_active_runners()

    assert stopped == [name]
    assert crashed == []
    assert fake_game.status == "playing"
    assert fake_game.last_played != ""
    assert len(updated_calls) == 1


def test_session_service_preflight_warning_requires_confirmation_and_blocks_reentry(monkeypatch, tmp_path):
    game_dir = tmp_path / "Fate／hollow ataraxia"
    game_dir.mkdir()
    exe = game_dir / "FateFD.exe"
    exe.write_bytes(b"MZ")
    runner = tmp_path / "wine-runner"
    (runner / "bin").mkdir(parents=True)
    (runner / "bin" / "wine").touch()

    fake_game = SimpleNamespace(
        name="Fate",
        path=str(exe),
        prefix="wine",
        envvar={"LANG": "ja_JP.UTF-8"},
        gdrive=False,
    )
    monkeypatch.setattr("services.game_session_service.GameManager.get_game", lambda _n: fake_game)
    monkeypatch.setattr(
        "services.game_session_service.PrefixManager.resolve_prefix_info",
        lambda _p: {"type": "wine", "runner": str(runner)},
    )
    monkeypatch.setattr(
        "core.launchers.launch_preflight.get_system_locales",
        lambda: {"c", "cutf8", "enusutf8"},
    )

    started = []
    svc = GameSessionService()
    monkeypatch.setattr(svc._process_manager, "start_game", lambda n, _s: started.append(n))

    prompts = []
    svc.preflight_warning_prompt.connect(lambda rid, n, msg: prompts.append((rid, n, msg)))

    svc.launch("Fate")
    assert started == []
    assert len(prompts) == 1

    # 等待预检确认期间重复触发 launch 应被拦截，避免重复弹窗和泄漏 request_id
    svc.launch("Fate")
    assert len(prompts) == 1
    assert len(svc._preflight_requests) == 1

    # 取消不启动并清理 request_id
    svc.answer_preflight_warning(prompts[0][0], False)
    assert started == []
    assert len(svc._preflight_requests) == 0

    # 再次确认继续启动
    svc.launch("Fate")
    assert len(prompts) == 2
    svc.answer_preflight_warning(prompts[1][0], True)
    assert started == ["Fate"]
    assert len(svc._preflight_requests) == 0
