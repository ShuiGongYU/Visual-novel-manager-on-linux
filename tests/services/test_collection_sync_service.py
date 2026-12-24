from __future__ import annotations

from core.accounts import credentials
from core.accounts.collection_sync import DIRECTION_DOWNLOAD, DIRECTION_UPLOAD, PLATFORM_VNDB
from core.accounts.vndb_client import VndbListEntry
from core.game_manager import GameManager
from core.settings_manager import SettingsManager
from services.accounts.accounts_service import AccountsService
from services.accounts.collection_sync_service import CollectionSyncService


def _setup(tmp_path, monkeypatch):
    SettingsManager._instance = None
    SettingsManager._initialized = False
    settings = SettingsManager()
    settings.SETTINGS_FILE = tmp_path / ".userconf.json"
    settings._settings = {}
    credentials.save_vndb_account(settings, token="vndb-tok", user_id="u1", username="alice")

    monkeypatch.setattr(GameManager, "GAME_FILE", tmp_path / ".games.json")
    GameManager.add_game("/tmp/game.exe", "Demo", "default", "v123")
    GameManager.update_game("Demo", {"status": "playing", "my_rating": 8, "comment": "local"})
    return settings


def test_confirm_aborts_when_remote_changed(tmp_path, monkeypatch):
    settings = _setup(tmp_path, monkeypatch)
    entries = [
        VndbListEntry(exists=True, vote=70, label_ids=(1,), notes="v1"),
        VndbListEntry(exists=True, vote=90, label_ids=(2,), notes="v2"),
    ]
    patched = []

    class _FakeVndb:
        def __init__(self, _token):
            pass

        def get_ulist_entry(self, _vn_id, user_id=""):
            return entries.pop(0)

        def patch_ulist_entry(self, vn_id, **kwargs):
            patched.append((vn_id, kwargs))

    accounts = AccountsService(settings=settings, vndb_client_factory=_FakeVndb)
    sync_service = CollectionSyncService(accounts, game_manager=GameManager, vndb_client_factory=_FakeVndb)

    preview = sync_service.preview("Demo", PLATFORM_VNDB, DIRECTION_UPLOAD)
    result = sync_service.confirm(preview)

    assert result.applied is False
    assert result.remote_changed is True
    assert result.new_preview is not None
    assert patched == []


def test_download_rereads_card_before_saving(tmp_path, monkeypatch):
    settings = _setup(tmp_path, monkeypatch)
    entry = VndbListEntry(exists=True, vote=90, label_ids=(2,), notes="remote-note")

    class _FakeVndb:
        def __init__(self, _token):
            pass

        def get_ulist_entry(self, _vn_id, user_id=""):
            return entry

    accounts = AccountsService(settings=settings, vndb_client_factory=_FakeVndb)
    sync_service = CollectionSyncService(accounts, game_manager=GameManager, vndb_client_factory=_FakeVndb)

    preview = sync_service.preview("Demo", PLATFORM_VNDB, DIRECTION_DOWNLOAD)
    # 模拟预览后用户在本地改了其他字段（tags）
    GameManager.update_game("Demo", {"tags": ["KeepMe"]})

    fetched = sync_service.confirm(preview)
    assert GameManager.get_game("Demo").status == "playing"
    result = sync_service.apply_local_updates(preview, fetched)
    assert result.applied is True

    # 工作线程返回后、写回前本地又被修改
    stale = sync_service.apply_local_updates(preview, fetched)
    assert stale.applied is False
    assert stale.local_changed is True

    card = GameManager.get_game("Demo")
    assert card is not None
    assert card.status == "completed"
    assert card.my_rating == 9
    assert card.comment == "remote-note"
    assert card.tags == ["KeepMe"]


def test_confirm_aborts_when_local_fields_or_id_changed(tmp_path, monkeypatch):
    settings = _setup(tmp_path, monkeypatch)
    entry = VndbListEntry(exists=True, vote=70, label_ids=(1,), notes="v1")
    patched = []

    class _FakeVndb:
        def __init__(self, _token):
            pass

        def get_ulist_entry(self, _vn_id, user_id=""):
            return entry

        def patch_ulist_entry(self, vn_id, **kwargs):
            patched.append((vn_id, kwargs))

    accounts = AccountsService(settings=settings, vndb_client_factory=_FakeVndb)
    sync_service = CollectionSyncService(accounts, game_manager=GameManager, vndb_client_factory=_FakeVndb)

    preview = sync_service.preview("Demo", PLATFORM_VNDB, DIRECTION_UPLOAD)
    GameManager.update_game("Demo", {"comment": "changed-after-preview"})
    res_local = sync_service.confirm(preview)
    assert res_local.applied is False
    assert res_local.local_changed is True
    assert patched == []

    preview2 = sync_service.preview("Demo", PLATFORM_VNDB, DIRECTION_UPLOAD)
    GameManager.update_game("Demo", {"vndb": "v999"})
    res_id = sync_service.confirm(preview2)
    assert res_id.applied is False
    assert res_id.local_changed is True
    assert patched == []
