from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from core.accounts import credentials
from core.accounts.errors import AccountErrorKind
from core.game_manager import GameManager
from core.settings_manager import SettingsManager
from services.accounts.accounts_service import AccountsService
from services.accounts.comment_publish_service import (
    ACTION_CLEAR,
    ACTION_PUBLISH,
    ACTION_STATE_SYNC,
    OUTCOME_NEEDS_OVERWRITE,
    OUTCOME_NEEDS_STATUS,
    OUTCOME_PUBLISHED,
    OUTCOME_STATE_SKIPPED_NO_STATUS,
    OUTCOME_STATE_SYNCED,
    OUTCOME_UNCHANGED,
    CommentPublishRequest,
    CommentPublishResult,
)
from core import config
from services.settings_service import SettingsService
from viewmodels.comment_publish_vm import CommentPublishModel
from viewmodels.game_detail_vm import GameDetailViewModel
from viewmodels.game_events import GameEvents
from viewmodels.library_vm import LibraryViewModel


class _FakeWorker(QObject):
    completed = Signal(int, object)
    failed = Signal(int, str, str)
    finished = Signal()

    def __init__(self, service, request: CommentPublishRequest):
        super().__init__()
        self.request = request
        self.started = False
        self.interrupted = False

    def start(self) -> None:
        self.started = True

    def requestInterruption(self) -> None:
        self.interrupted = True

    def complete(self, result: CommentPublishResult) -> None:
        self.completed.emit(self.request.request_id, result)
        self.finished.emit()

    def fail(self, kind: str) -> None:
        self.failed.emit(self.request.request_id, kind, self.request.action)
        self.finished.emit()


def _setup_games(tmp_path, monkeypatch):
    monkeypatch.setattr(GameManager, "GAME_FILE", tmp_path / ".games.json")
    GameManager.add_game("/tmp/a.exe", "GameA", "default", "")
    GameManager.update_game("GameA", {"bangumi": "101", "status": "not_started", "comment": "first"})
    GameManager.add_game("/tmp/b.exe", "GameB", "default", "")
    GameManager.update_game("GameB", {"bangumi": "102", "status": "playing", "comment": "b"})
    GameManager.add_game("/tmp/c.exe", "NoBgm", "default", "")


def test_serial_queue_and_coalescing_per_game(tmp_path, monkeypatch):
    _setup_games(tmp_path, monkeypatch)
    workers: list[_FakeWorker] = []

    def _factory(service, req):
        w = _FakeWorker(service, req)
        workers.append(w)
        return w

    vm = CommentPublishModel(service=object(), worker_factory=_factory, game_manager=GameManager)
    vm.publishComment("GameA", "v1", "")
    vm.publishComment("GameB", "b1", "")
    vm.publishComment("GameA", "v2", "v1")
    vm.publishComment("GameA", "v3", "v2")

    # 进行中的 GameA v1 不可被中断，队列中 GameA 被合并为 v3
    assert len(workers) == 1
    assert workers[0].request.comment == "v1"
    assert workers[0].interrupted is False
    assert vm.pendingCount == 2

    workers[0].complete(CommentPublishResult(workers[0].request, OUTCOME_PUBLISHED))
    assert len(workers) == 2
    assert workers[1].request.game_name == "GameB"
    assert workers[1].request.comment == "b1"

    workers[1].complete(CommentPublishResult(workers[1].request, OUTCOME_PUBLISHED))
    assert len(workers) == 3
    assert workers[2].request.game_name == "GameA"
    assert workers[2].request.comment == "v3"


def test_no_bangumi_id_shows_toast_without_starting_worker(tmp_path, monkeypatch):
    _setup_games(tmp_path, monkeypatch)
    toasts = []
    workers = []
    vm = CommentPublishModel(
        service=object(),
        worker_factory=lambda s, r: workers.append(_FakeWorker(s, r)) or workers[-1],
        game_manager=GameManager,
    )
    vm.toastRequested.connect(lambda msg, kind: toasts.append((msg, kind)))

    vm.publishComment("NoBgm", "hello", "")
    assert workers == []
    assert len(toasts) == 1
    assert toasts[0][1] == "warning"


def test_status_prompt_updates_local_status_and_follows_rename(tmp_path, monkeypatch):
    _setup_games(tmp_path, monkeypatch)
    workers: list[_FakeWorker] = []
    status_events = []
    vm = CommentPublishModel(
        service=object(),
        worker_factory=lambda s, r: workers.append(_FakeWorker(s, r)) or workers[-1],
        game_manager=GameManager,
    )
    vm.localStatusUpdated.connect(lambda name, status: status_events.append((name, status)))

    vm.publishComment("GameA", "first", "")
    workers[0].complete(CommentPublishResult(workers[0].request, OUTCOME_NEEDS_STATUS))
    assert vm.promptState == OUTCOME_NEEDS_STATUS
    assert vm.promptVisible is True

    # 等待弹窗期间发生游戏改名
    GameManager.update_game("GameA", {"name": "GameARenamed"})
    assert vm.promptGameName == "GameARenamed"

    vm.confirmStatus("completed")
    assert len(workers) == 2
    assert workers[1].request.game_name == "GameARenamed"
    assert workers[1].request.chosen_status == "completed"

    workers[1].complete(
        CommentPublishResult(workers[1].request, OUTCOME_PUBLISHED, applied_status="completed")
    )
    assert GameManager.get_game("GameARenamed").status == "completed"
    assert status_events == [("GameARenamed", "completed")]


def test_overwrite_reask_and_context_cancel(tmp_path, monkeypatch):
    _setup_games(tmp_path, monkeypatch)
    workers: list[_FakeWorker] = []
    toasts = []
    vm = CommentPublishModel(
        service=object(),
        worker_factory=lambda s, r: workers.append(_FakeWorker(s, r)) or workers[-1],
        game_manager=GameManager,
    )
    vm.toastRequested.connect(lambda msg, kind: toasts.append((msg, kind)))

    vm.publishComment("GameB", "new text", "")
    workers[0].complete(
        CommentPublishResult(workers[0].request, OUTCOME_NEEDS_OVERWRITE, remote_comment="old remote")
    )
    assert vm.promptState == OUTCOME_NEEDS_OVERWRITE
    assert vm.promptRemoteComment == "old remote"
    assert vm.promptReasked is False

    vm.confirmOverwrite()
    assert len(workers) == 2
    assert workers[1].request.overwrite_confirmed is True
    assert workers[1].request.expected_remote_comment == "old remote"

    workers[1].complete(
        CommentPublishResult(workers[1].request, OUTCOME_NEEDS_OVERWRITE, remote_comment="newer remote")
    )
    assert vm.promptState == OUTCOME_NEEDS_OVERWRITE
    assert vm.promptRemoteComment == "newer remote"
    assert vm.promptReasked is True

    # 切换游戏只取消待决弹窗，不中断正在进行的请求
    vm.cancelPrompt()
    assert vm.promptVisible is False

    # 失败时发错误 toast 且保留本地短评
    vm.clearComment("GameB", "b")
    workers[2].fail(AccountErrorKind.NETWORK.value)
    assert toasts[-1][1] == "error"
    assert GameManager.get_game("GameB").comment == "b"


def _make_vm(workers):
    return CommentPublishModel(
        service=object(),
        worker_factory=lambda s, r: workers.append(_FakeWorker(s, r)) or workers[-1],
        game_manager=GameManager,
    )


def test_superseded_edits_compare_with_last_uploaded_text(tmp_path, monkeypatch):
    _setup_games(tmp_path, monkeypatch)
    workers: list[_FakeWorker] = []
    vm = _make_vm(workers)

    vm.publishComment("GameB", "v1", "")
    vm.publishComment("GameB", "v2", "v1")
    vm.publishComment("GameB", "v3", "v2")
    workers[0].complete(CommentPublishResult(workers[0].request, OUTCOME_PUBLISHED))
    assert workers[1].request.comment == "v3"
    assert workers[1].request.previous_comment == "v1"

    # 编辑未上传就清空时，按线上实际存在的旧文本比对
    vm.publishComment("GameB", "v4", "v3")
    vm.clearComment("GameB", "v4")
    workers[1].complete(CommentPublishResult(workers[1].request, OUTCOME_PUBLISHED))
    assert workers[2].request.action == ACTION_CLEAR
    assert workers[2].request.previous_comment == "v3"


def test_applied_status_keeps_newer_local_status(tmp_path, monkeypatch):
    _setup_games(tmp_path, monkeypatch)
    workers: list[_FakeWorker] = []
    vm = _make_vm(workers)
    vm.publishComment("GameA", "first", "")
    GameManager.update_game("GameA", {"status": "on_hold"})
    workers[0].complete(CommentPublishResult(workers[0].request, OUTCOME_PUBLISHED, applied_status="completed"))
    assert GameManager.get_game("GameA").status == "on_hold"


def test_reused_name_after_rename_is_not_redirected(tmp_path, monkeypatch):
    _setup_games(tmp_path, monkeypatch)
    workers: list[_FakeWorker] = []
    vm = _make_vm(workers)
    GameManager.update_game("GameA", {"name": "GameOld"})
    GameManager.add_game("/tmp/new.exe", "GameA", "default", "")
    GameManager.update_game("GameA", {"bangumi": "103"})

    vm.publishComment("GameA", "new game", "")
    workers[0].complete(CommentPublishResult(workers[0].request, OUTCOME_PUBLISHED, applied_status="playing"))
    assert GameManager.get_game("GameA").status == "playing"
    assert GameManager.get_game("GameOld").status == "not_started"


def _make_state_vm(tmp_path, workers, *, logged_in: bool = True, auto_sync: bool = True):
    SettingsManager._instance = None
    SettingsManager._initialized = False
    settings = SettingsManager()
    settings.SETTINGS_FILE = tmp_path / ".userconf.json"
    settings._settings = {}
    if logged_in:
        credentials.save_bangumi_oauth_account(
            settings,
            access_token="tok",
            refresh_token="ref",
            expires_at=4_000_000_000,
            user_id="1",
            username="alice",
        )
    SettingsService.write(
        settings,
        f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BANGUMI_AUTO_SYNC_STATE}",
        auto_sync,
    )
    accounts = AccountsService(settings=settings)
    vm = CommentPublishModel(
        service=object(),
        worker_factory=lambda s, r: workers.append(_FakeWorker(s, r)) or workers[-1],
        game_manager=GameManager,
        settings=settings,
        accounts_service=accounts,
    )
    return vm, settings


def test_state_sync_switch_login_and_no_id_silent(tmp_path, monkeypatch):
    _setup_games(tmp_path, monkeypatch)
    workers: list[_FakeWorker] = []
    toasts = []

    vm_guest, _ = _make_state_vm(tmp_path, workers, logged_in=False, auto_sync=True)
    vm_guest.toastRequested.connect(lambda m, k: toasts.append((m, k)))
    vm_guest.syncStatus("GameB", "completed")
    vm_guest.syncRating("GameB", 9)
    assert workers == []
    assert toasts == []

    vm_off, _ = _make_state_vm(tmp_path, workers, logged_in=True, auto_sync=False)
    vm_off.toastRequested.connect(lambda m, k: toasts.append((m, k)))
    vm_off.syncStatus("GameB", "completed")
    vm_off.syncRating("GameB", 9)
    assert workers == []
    assert toasts == []
    # 开关关闭不影响短评上传
    vm_off.publishComment("GameB", "hi", "")
    assert len(workers) == 1
    assert workers[0].request.action == ACTION_PUBLISH

    vm_on, _ = _make_state_vm(tmp_path, workers, logged_in=True, auto_sync=True)
    vm_on.toastRequested.connect(lambda m, k: toasts.append((m, k)))
    vm_on.syncStatus("NoBgm", "completed")
    assert len(workers) == 1
    assert toasts == []


def test_state_sync_merge_drop_and_no_coalesce_with_comment(tmp_path, monkeypatch):
    _setup_games(tmp_path, monkeypatch)
    workers: list[_FakeWorker] = []
    toasts = []
    vm, _ = _make_state_vm(tmp_path, workers)
    vm.toastRequested.connect(lambda m, k: toasts.append((m, k)))

    # 占住执行槽，让后续请求进入队列
    vm.publishComment("GameA", "c1", "")
    vm.syncStatus("GameB", "playing")
    vm.syncRating("GameB", 8)
    vm.syncStatus("GameB", "completed")
    vm.publishComment("GameB", "cB", "")
    # 队列中 GameB 的 state_sync 与 publish 必须共存，不能互取代
    assert len(vm._queue) == 2
    assert vm._queue[0].action == ACTION_STATE_SYNC
    assert vm._queue[0].status_value == "completed"
    assert vm._queue[0].rating_value == 8
    assert vm._queue[1].action == ACTION_PUBLISH
    assert vm._queue[1].comment == "cB"

    # 评分清为 0 会撤掉队列里的评分字段，保留状态字段
    vm.syncRating("GameB", 0)
    assert vm._queue[0].status_value == "completed"
    assert vm._queue[0].rating_value is None

    # 状态改为 not_started 会撤掉状态字段，两个都空后移除整条 state_sync
    vm.syncStatus("GameB", "not_started")
    assert len(vm._queue) == 1
    assert vm._queue[0].action == ACTION_PUBLISH

    # 短评等待弹窗期间，状态评分请求照常处理且不关闭弹窗
    workers[0].complete(CommentPublishResult(workers[0].request, OUTCOME_NEEDS_STATUS))
    assert vm.promptVisible is True
    vm.syncStatus("GameB", "completed")
    assert vm.promptVisible is True
    # 前一个 publish 完成，接下来执行 GameB 的 publish，完成后执行 state_sync
    assert workers[-1].request.action == ACTION_PUBLISH
    workers[-1].complete(CommentPublishResult(workers[-1].request, OUTCOME_PUBLISHED))
    assert vm.promptVisible is True
    assert workers[-1].request.action == ACTION_STATE_SYNC
    workers[-1].complete(CommentPublishResult(workers[-1].request, OUTCOME_STATE_SYNCED))
    assert toasts[-1] == ("Synced to Bangumi.", "success")
    assert vm.promptVisible is True


def test_state_sync_toasts_unchanged_silent_and_skip_no_status(tmp_path, monkeypatch):
    _setup_games(tmp_path, monkeypatch)
    workers: list[_FakeWorker] = []
    toasts = []
    vm, _ = _make_state_vm(tmp_path, workers)
    vm.toastRequested.connect(lambda m, k: toasts.append((m, k)))

    vm.syncStatus("GameB", "completed")
    workers[-1].complete(CommentPublishResult(workers[-1].request, OUTCOME_UNCHANGED))
    assert toasts == []

    vm.syncRating("GameA", 8)
    workers[-1].complete(CommentPublishResult(workers[-1].request, OUTCOME_STATE_SKIPPED_NO_STATUS))
    assert toasts == [("Set a play status first to sync your rating.", "info")]

    vm.syncStatus("GameB", "on_hold")
    workers[-1].fail(AccountErrorKind.NETWORK.value)
    assert toasts[-1][1] == "error"
    assert "sync menu" in toasts[-1][0]


def test_only_ui_entry_points_emit_state_sync_signals(tmp_path, monkeypatch):
    _setup_games(tmp_path, monkeypatch)
    events = GameEvents()
    lib_vm = LibraryViewModel(events=events)
    detail_vm = GameDetailViewModel()

    status_events = []
    rating_events = []
    lib_vm.gameStatusChanged.connect(lambda g, s: status_events.append((g, s)))
    detail_vm.myRatingChanged.connect(lambda g, r: rating_events.append((g, r)))

    detail_vm.load("GameB")
    # 直接写 GameManager（模拟拉取、资料抓取等）不得触发自动同步信号
    GameManager.update_game("GameB", {"status": "on_hold", "my_rating": 7})
    detail_vm.refresh()
    assert status_events == []
    assert rating_events == []

    # 相同值不发信号
    lib_vm.setGameStatus("GameB", "on_hold")
    detail_vm.setMyRating(7)
    assert status_events == []
    assert rating_events == []

    # 真实变化才发信号
    lib_vm.setGameStatus("GameB", "completed")
    detail_vm.setMyRating(9)
    assert status_events == [("GameB", "completed")]
    assert rating_events == [("GameB", 9)]
