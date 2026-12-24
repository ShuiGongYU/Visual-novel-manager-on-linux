from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from core.accounts import credentials
from core.accounts.collection_sync import DIRECTION_UPLOAD, PLATFORM_VNDB, SyncFieldDiff, SyncPreview
from core.settings_manager import SettingsManager
from services.accounts.accounts_service import AccountsService
from services.accounts.collection_sync_service import SyncConfirmResult
from viewmodels.accounts_vm import AccountsModel
from viewmodels.collection_sync_vm import CollectionSyncModel


class _FakeVndbWorker(QObject):
    login_succeeded = Signal(dict)
    login_failed = Signal(str, str)
    finished = Signal()

    def __init__(self, service, token):
        super().__init__()
        self.token = token
        self.started = False

    def start(self):
        self.started = True

    def isRunning(self):
        return False


class _FakeProfileWorker(QObject):
    profile_updated = Signal()
    finished = Signal()

    def __init__(self, service):
        super().__init__()
        self.started = False
        self.interrupted = False

    def start(self):
        self.started = True

    def requestInterruption(self):
        self.interrupted = True

    def isRunning(self):
        return False


class _FakeBangumiWorker(QObject):
    authorize_url_ready = Signal(str)
    login_succeeded = Signal(dict)
    login_failed = Signal(str, str)
    finished = Signal()

    def __init__(self, service):
        super().__init__()
        self.started = False

    def start(self):
        self.started = True

    def isRunning(self):
        return False


class _FakePreviewWorker(QObject):
    preview_ready = Signal(int, object)
    failed = Signal(int, str, str)
    finished = Signal()

    def __init__(self, service, request_id, game_name, platform, direction):
        super().__init__()
        self.request_id = request_id
        self.game_name = game_name

    def start(self):
        pass

    def isRunning(self):
        return False


class _FakeConfirmWorker(QObject):
    completed = Signal(int, object)
    failed = Signal(int, str, str)
    finished = Signal()

    def __init__(self, service, request_id, preview):
        super().__init__()
        self.request_id = request_id

    def start(self):
        pass

    def isRunning(self):
        return False


def test_accounts_vm_login_and_logout(tmp_path):
    SettingsManager._instance = None
    SettingsManager._initialized = False
    settings = SettingsManager()
    settings.SETTINGS_FILE = tmp_path / ".userconf.json"
    settings._settings = {}

    opened_urls = []
    workers = []

    def _make_vndb_worker(service, token):
        w = _FakeVndbWorker(service, token)
        workers.append(w)
        return w

    service = AccountsService(settings=settings, avatar_dir=tmp_path)
    vm = AccountsModel(
        service=service,
        vndb_worker_factory=_make_vndb_worker,
        url_opener=opened_urls.append,
    )

    vm.login("vndb")
    assert opened_urls == ["https://vndb.org/u/tokens"]

    vm.submitVndbToken("tok-123")
    assert vm.vndbBusy is True
    credentials.save_vndb_account(settings, token="tok-123", user_id="u1", username="alice")
    workers[0].login_succeeded.emit({"user_id": "u1", "username": "alice"})
    assert vm.vndbBusy is False
    assert vm.vndbLoggedIn is True
    assert vm.vndbUsername == "alice"

    vm.logout("vndb")
    assert vm.vndbLoggedIn is False


def test_accounts_vm_bangumi_profile_worker_lifecycle(tmp_path, monkeypatch):
    SettingsManager._instance = None
    SettingsManager._initialized = False
    settings = SettingsManager()
    settings.SETTINGS_FILE = tmp_path / ".userconf.json"
    settings._settings = {}

    bangumi_workers = []
    profile_workers = []

    def _make_bangumi(service):
        w = _FakeBangumiWorker(service)
        bangumi_workers.append(w)
        return w

    def _make_profile(service):
        w = _FakeProfileWorker(service)
        profile_workers.append(w)
        return w

    service = AccountsService(settings=settings, avatar_dir=tmp_path)
    monkeypatch.setattr(service, "bangumi_oauth_available", lambda: True)
    vm = AccountsModel(
        service=service,
        bangumi_worker_factory=_make_bangumi,
        profile_worker_factory=_make_profile,
    )
    assert profile_workers == []

    # 登录后立即启动补资料，且不占用 bangumiBusy
    vm.login("bangumi")
    bangumi_workers[0].login_succeeded.emit(
        {"access_token": "acc", "refresh_token": "ref", "expires_at": 9999999999, "user_id": "7"}
    )
    assert vm.bangumiBusy is False
    assert vm.bangumiOAuthLoggedIn is True
    assert len(profile_workers) == 1
    assert profile_workers[0].started is True

    # profile_updated 刷新显示名
    credentials.save_bangumi_profile(
        settings, expected_access_token="acc", user_id="7", username="alice", nickname="Alice"
    )
    profile_workers[0].profile_updated.emit()
    assert vm.bangumiNickname == "Alice"

    # 登出中断补资料线程
    vm.logout("bangumi")
    assert profile_workers[0].interrupted is True

    # 资料齐全时不启动
    credentials.save_bangumi_oauth_account(
        settings,
        access_token="acc",
        refresh_token="ref",
        expires_at=9999999999,
        user_id="7",
        username="alice",
        avatar_path="/tmp/a.png",
    )
    vm.ensure_bangumi_profile()
    assert len(profile_workers) == 1

    # 资料缺失时启动
    credentials.save_bangumi_profile(settings, expected_access_token="acc", user_id="7", avatar_path="")
    vm.ensure_bangumi_profile()
    assert len(profile_workers) == 2


def test_collection_sync_vm_ignores_stale_preview():
    preview_workers = []

    def _make_preview(service, req_id, game_name, platform, direction):
        w = _FakePreviewWorker(service, req_id, game_name, platform, direction)
        preview_workers.append(w)
        return w

    vm = CollectionSyncModel(
        service=object(),
        preview_worker_factory=_make_preview,
        confirm_worker_factory=_FakeConfirmWorker,
    )

    vm.preview("GameA", PLATFORM_VNDB, DIRECTION_UPLOAD)
    vm.preview("GameB", PLATFORM_VNDB, DIRECTION_UPLOAD)

    stale = SyncPreview(
        platform=PLATFORM_VNDB,
        direction=DIRECTION_UPLOAD,
        game_name="GameA",
        remote_id="v1",
        remote_exists=True,
        diffs=(SyncFieldDiff("rating", 7, 5, True),),
        remote_snapshot=(),
    )
    fresh = SyncPreview(
        platform=PLATFORM_VNDB,
        direction=DIRECTION_UPLOAD,
        game_name="GameB",
        remote_id="v2",
        remote_exists=True,
        diffs=(SyncFieldDiff("rating", 9, 6, True),),
        remote_snapshot=(),
    )
    preview_workers[0].preview_ready.emit(preview_workers[0].request_id, stale)
    assert vm.state == "previewing"
    assert vm.gameName == "GameB"

    preview_workers[1].preview_ready.emit(preview_workers[1].request_id, fresh)
    assert vm.state == "ready"
    assert vm.gameName == "GameB"
    assert vm.hasChanges is True
    assert vm.hasSelectedChanges is False

    # 仅 selectable=True 的字段可被勾选切换
    vm.preview("GameB", PLATFORM_VNDB, DIRECTION_UPLOAD)
    selectable_preview = SyncPreview(
        platform=PLATFORM_VNDB,
        direction=DIRECTION_UPLOAD,
        game_name="GameB",
        remote_id="v2",
        remote_exists=True,
        diffs=(SyncFieldDiff("rating", 9, 6, True, selectable=True, selected=True),),
        remote_snapshot=(),
    )
    preview_workers[2].preview_ready.emit(preview_workers[2].request_id, selectable_preview)
    assert vm.hasSelectedChanges is True
    vm.setFieldSelected("rating", False)
    assert vm.hasSelectedChanges is False
