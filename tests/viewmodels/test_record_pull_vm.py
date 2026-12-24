from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from core.accounts import credentials
from core.accounts.collection_sync import PLATFORM_BANGUMI, PLATFORM_VNDB, RemoteCollectionState
from core.game_manager import GameManager
from core.settings_manager import SettingsManager
from services.accounts.accounts_service import AccountsService
from services.accounts.record_pull_service import RecordPullService
from services.game_metadata_service import GameMetadataService
from services.metadata.auto_match_service import AutoMatchService
from viewmodels.comment_publish_vm import CommentPublishModel
from viewmodels.game_detail_vm import GameDetailViewModel
from viewmodels.game_events import GameEvents
from viewmodels.library_vm import LibraryViewModel
from viewmodels.record_pull_vm import RecordPullModel


class _FakePullWorker(QObject):
    completed = Signal(int, dict)
    failed = Signal(int, str, str)
    finished = Signal()

    def __init__(self, service, request_id: int, platforms: list[str]):
        super().__init__()
        self.request_id = request_id
        self.platforms = list(platforms)
        self.started = False

    def start(self) -> None:
        self.started = True

    def finish(self, data: dict) -> None:
        self.completed.emit(self.request_id, data)
        self.finished.emit()


def _setup(tmp_path, monkeypatch, *, bgm_logged_in=True, vndb_logged_in=True):
    SettingsManager._instance = None
    SettingsManager._initialized = False
    settings = SettingsManager()
    settings.SETTINGS_FILE = tmp_path / ".userconf.json"
    settings._settings = {}
    if bgm_logged_in:
        credentials.save_bangumi_oauth_account(
            settings,
            access_token="bgm-tok",
            refresh_token="bgm-ref",
            expires_at=4_000_000_000,
            user_id="1",
            username="alice",
        )
    if vndb_logged_in:
        credentials.save_vndb_account(settings, token="vndb-tok", user_id="u1", username="alice")

    monkeypatch.setattr(GameManager, "GAME_FILE", tmp_path / ".games.json")
    GameManager.add_game("/tmp/a.exe", "GameA", "default", "v1")
    GameManager.update_game("GameA", {"bangumi": "101", "status": "not_started", "my_rating": 0})
    GameManager.add_game("/tmp/b.exe", "GameB", "default", "v2")
    GameManager.update_game("GameB", {"bangumi": "102", "status": "playing", "my_rating": 6})
    return settings


def test_record_pull_vm_unlogged_manual_and_no_upload_trigger(tmp_path, monkeypatch):
    settings = _setup(tmp_path, monkeypatch, bgm_logged_in=False, vndb_logged_in=True)
    accounts = AccountsService(settings=settings)
    service = RecordPullService(accounts)
    workers: list[_FakePullWorker] = []
    toasts = []
    upload_calls = []

    lib_vm = LibraryViewModel(events=GameEvents())
    detail_vm = GameDetailViewModel()
    lib_vm.gameStatusChanged.connect(lambda *a: upload_calls.append(("status", a)))
    detail_vm.myRatingChanged.connect(lambda *a: upload_calls.append(("rating", a)))

    vm = RecordPullModel(
        service=service,
        accounts_service=accounts,
        worker_factory=lambda s, r, p: workers.append(_FakePullWorker(s, r, p)) or workers[-1],
        game_manager=GameManager,
    )
    vm.toastRequested.connect(lambda m, k: toasts.append((m, k)))

    # 未登录 Bangumi 不起线程
    assert vm.pullPlatform(PLATFORM_BANGUMI) is False
    assert workers == []

    # 手动匹配只拉指定游戏
    assert vm.pullForManualMatch("GameA", PLATFORM_VNDB) is True
    assert workers[-1].platforms == [PLATFORM_VNDB]
    workers[-1].finish(
        {
            PLATFORM_VNDB: {
                "v1": RemoteCollectionState(platform=PLATFORM_VNDB, exists=True, status="completed", rating=9)
            }
        }
    )
    assert GameManager.get_game("GameA").status == "completed"
    assert GameManager.get_game("GameA").my_rating == 9
    assert upload_calls == []
    assert toasts[-1][1] == "success"


def test_record_pull_vm_overwrite_prompt_rename_and_local_change_skip(tmp_path, monkeypatch):
    settings = _setup(tmp_path, monkeypatch)
    accounts = AccountsService(settings=settings)
    service = RecordPullService(accounts)
    workers: list[_FakePullWorker] = []
    toasts = []
    vm = RecordPullModel(
        service=service,
        accounts_service=accounts,
        worker_factory=lambda s, r, p: workers.append(_FakePullWorker(s, r, p)) or workers[-1],
        game_manager=GameManager,
    )
    vm.toastRequested.connect(lambda m, k: toasts.append((m, k)))

    vm.pullPlatform(PLATFORM_BANGUMI)
    workers[-1].finish(
        {
            PLATFORM_BANGUMI: {
                "101": RemoteCollectionState(platform=PLATFORM_BANGUMI, exists=True, status="playing", rating=8),
                "102": RemoteCollectionState(platform=PLATFORM_BANGUMI, exists=True, status="completed", rating=9),
            }
        }
    )
    assert vm.promptVisible is True
    assert len(vm.promptItems) == 1
    assert vm.promptItems[0]["gameName"] == "GameB"

    # 弹窗期间 GameB 改名，跟随到新名
    GameManager.update_game("GameB", {"name": "GameBRenamed"})
    assert vm.promptItems[0]["gameName"] == "GameBRenamed"

    # 弹窗期间本地被改过，写回前核对快照跳过并计入提示
    GameManager.update_game("GameBRenamed", {"my_rating": 10})
    vm.applyOverwrite()
    assert vm.promptVisible is False
    assert GameManager.get_game("GameA").status == "playing"
    assert GameManager.get_game("GameBRenamed").my_rating == 10
    assert "skipped 1 changed locally" in toasts[-1][0]


def test_record_pull_vm_imported_merge_and_busy_skip(tmp_path, monkeypatch):
    settings = _setup(tmp_path, monkeypatch)
    accounts = AccountsService(settings=settings)
    service = RecordPullService(accounts)
    workers: list[_FakePullWorker] = []
    busy = {"GameB"}
    vm = RecordPullModel(
        service=service,
        accounts_service=accounts,
        worker_factory=lambda s, r, p: workers.append(_FakePullWorker(s, r, p)) or workers[-1],
        game_manager=GameManager,
        is_game_busy=lambda n: n in busy,
    )

    vm.pullForImported(["GameA"])
    # 执行中重复触发导入拉取，合并到待补拉集合
    vm.pullForImported(["GameB"])
    assert len(workers) == 1
    workers[0].finish(
        {
            PLATFORM_BANGUMI: {
                "101": RemoteCollectionState(platform=PLATFORM_BANGUMI, exists=True, status="playing", rating=8),
            },
            PLATFORM_VNDB: {},
        }
    )
    assert len(workers) == 2
    workers[1].finish({PLATFORM_BANGUMI: {"102": RemoteCollectionState(platform=PLATFORM_BANGUMI, exists=True, status="completed")}, PLATFORM_VNDB: {}})
    # GameB 正在上传队列中，被跳过
    assert GameManager.get_game("GameA").status == "playing"
    assert GameManager.get_game("GameB").status == "playing"


def test_record_pull_vm_manual_match_queued_while_busy(tmp_path, monkeypatch):
    settings = _setup(tmp_path, monkeypatch)
    accounts = AccountsService(settings=settings)
    workers: list[_FakePullWorker] = []
    vm = RecordPullModel(
        service=RecordPullService(accounts),
        accounts_service=accounts,
        worker_factory=lambda s, r, p: workers.append(_FakePullWorker(s, r, p)) or workers[-1],
        game_manager=GameManager,
    )
    vm.pullPlatform(PLATFORM_BANGUMI)
    assert vm.pullForManualMatch("GameA", PLATFORM_VNDB) is True
    vm.pullForImported(["GameB"])
    assert len(workers) == 1

    # 弹窗待确认时不启动后续拉取
    workers[0].finish(
        {PLATFORM_BANGUMI: {"102": RemoteCollectionState(platform=PLATFORM_BANGUMI, exists=True, rating=9)}}
    )
    assert vm.promptVisible is True
    assert vm.pullPlatform(PLATFORM_BANGUMI) is False
    assert len(workers) == 1

    vm.cancelPrompt()
    assert GameManager.get_game("GameB").my_rating == 6
    assert workers[1].platforms == [PLATFORM_VNDB]
    workers[1].finish({PLATFORM_VNDB: {}})
    assert workers[2].platforms == [PLATFORM_BANGUMI, PLATFORM_VNDB]


def test_complete_library_source_restricts_only_source(tmp_path, monkeypatch):
    monkeypatch.setattr(GameManager, "GAME_FILE", tmp_path / ".games.json")
    GameManager.add_game("/tmp/a.exe", "OnlyVndb", "default", "v4")
    GameManager.update_game("OnlyVndb", {"bangumi": "101", "ymgal": "999"})

    meta = GameMetadataService()
    captured = []
    monkeypatch.setattr(
        meta,
        "_spawn_worker",
        lambda req: captured.append(req),
    )
    meta.fetch_metadata("OnlyVndb", only_source="vndb")
    assert len(captured) == 1
    assert captured[0].enabled == ["vndb"]
    assert captured[0].merged_ids == {"vndb": "v4"}

    am = AutoMatchService(
        read_options_fn=lambda: (True, False, ""),
        metadata_service=meta,
    )
    assert am.complete_library_source("bangumi") == 0
