from pathlib import Path

from PySide6.QtCore import QObject, Signal

from core import config
from core.game_manager import GameManager
from core.metadata.models import MetadataRecord
from core.steamgrid_manager import SteamGridDbManager
from services.game_metadata_service import GameMetadataService
from services.workers import steamgrid_workers


class _FakeWorker(QObject):
    finished = Signal(str, object)
    cover_ready = Signal(str, str, str)

    def __init__(self, *args, **kwargs):
        super().__init__()
        self.args = args
        self.kwargs = kwargs
        self.started = False
        self.cancelled = False

    def cancel(self):
        self.cancelled = True

    def start(self):
        self.started = True


def test_metadata_service_fetch_vndb_updates_json_and_replaces_inflight(
    qapp, tmp_path, monkeypatch
):
    monkeypatch.setattr(GameMetadataService, "_instance", None)
    workers = []

    def _make_worker(*args, **kwargs):
        w = _FakeWorker(*args, **kwargs)
        workers.append(w)
        return w

    monkeypatch.setattr("services.game_metadata_service.MetadataAggregateWorker", _make_worker)

    cover_old = tmp_path / "old.jpg"
    cover_new = tmp_path / "new.jpg"
    cover_old.write_bytes(b"old")
    cover_new.write_bytes(b"new")

    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")
    svc = GameMetadataService.get_instance()

    updated = []
    svc.metadata_updated.connect(updated.append)

    svc.fetch_vndb("CLANNAD", "v4", "")
    svc.fetch_vndb("CLANNAD", "v5", "")
    assert len(workers) == 2
    first, second = workers

    # 旧任务返回应被丢弃，不改 JSON 也不发信号
    first.finished.emit(
        "CLANNAD",
        {
            "record": MetadataRecord(source="vndb", id="v4", original_title="旧タイトル"),
            "cover_path": str(cover_old),
        },
    )
    assert updated == []
    assert GameManager.get_game("CLANNAD").ogtitle == ""

    # 新任务返回后写回 ogtitle、developers 与 cover_path 并通知
    second.finished.emit(
        "CLANNAD",
        {
            "record": MetadataRecord(
                source="vndb",
                id="v5",
                original_title="クラナド",
                developers=["Key", "Visual Arts"],
                source_ids={"vndb": "v5", "bangumi": "13"},
            ),
            "cover_path": str(cover_new),
        },
    )
    assert updated == ["CLANNAD"]
    card = GameManager.get_game("CLANNAD")
    assert card.ogtitle == "クラナド"
    assert card.developers == ["Key", "Visual Arts"]
    assert card.cover_path == str(cover_new)
    assert card.bangumi == "13"


def test_metadata_service_sgdb_api_key_and_cover_writeback(
    qapp, tmp_path, monkeypatch
):
    monkeypatch.setattr(GameMetadataService, "_instance", None)
    monkeypatch.setattr(SteamGridDbManager, "_get_api_key", staticmethod(lambda: ""))

    svc = GameMetadataService.get_instance()
    assert svc.fetch_sgdb_cover("ATRI", 42) is False

    workers = []

    def _make_sgdb_worker(*args, **kwargs):
        w = _FakeWorker(*args, **kwargs)
        workers.append(w)
        return w

    monkeypatch.setattr(SteamGridDbManager, "_get_api_key", staticmethod(lambda: "test-key"))
    monkeypatch.setattr("services.game_metadata_service.SteamGridDbCoverWorker", _make_sgdb_worker)

    GameManager.add_game("/games/b.exe", "ATRI", config.NATIVE_PREFIX_NAME, "sgdb42")
    updated = []
    svc.metadata_updated.connect(updated.append)

    assert svc.fetch_sgdb_cover("ATRI", 42) is True
    assert len(workers) == 1
    assert workers[0].started is True

    cover_file = tmp_path / "sgdb42_p.png"
    cover_file.write_bytes(b"png")
    workers[0].cover_ready.emit("ATRI", str(cover_file), "https://cdn.example/42.png")
    workers[0].finished.emit("ATRI", [])

    assert updated == ["ATRI"]
    card = GameManager.get_game("ATRI")
    assert card.cover_path == str(cover_file)
    assert card.cover_source_url == "https://cdn.example/42.png"


def test_sgdb_autocomplete_worker_downloads_thumb(tmp_path, monkeypatch):

    temp_covers = tmp_path / "temp_covers"
    monkeypatch.setattr(config, "TEMP_COVERS", temp_covers)
    monkeypatch.setattr(SteamGridDbManager, "_get_api_key", staticmethod(lambda: "key-123"))
    monkeypatch.setattr(
        SteamGridDbManager,
        "search_games",
        staticmethod(lambda term, api_key: [{"id": 77, "name": "Summer Pockets"}]),
    )

    class _FakeResp:
        def __init__(self, *, json_data=None, content=b""):
            self._json = json_data
            self.content = content

        def raise_for_status(self):
            return None

        def json(self):
            return self._json

    class _FakeSession:
        def get(self, url, headers=None, timeout=5):
            if "/grids/game/77" in url:
                return _FakeResp(
                    json_data={"success": True, "data": [{"thumb": "https://cdn.example/t.png"}]}
                )
            return _FakeResp(content=b"fake-png-bytes")

    monkeypatch.setattr(steamgrid_workers.requests, "Session", _FakeSession)

    worker = steamgrid_workers.SgdbAutocompleteWorker("Summer")
    emitted = []
    worker.results_ready.connect(lambda term, res: emitted.append((term, res)))
    worker.run()

    assert len(emitted) == 1
    term, results = emitted[0]
    assert term == "Summer"
    assert len(results) == 1
    saved_path = Path(results[0]["local_temp_path"])
    assert saved_path.exists()
    assert saved_path.parent == temp_covers


def test_vndb_developers_batch_worker_emits_batch_result(monkeypatch):
    from core.vndb_manager import VndbManager
    from services.workers.vndb_workers import VndbDevelopersBatchWorker

    monkeypatch.setattr(
        VndbManager,
        "fetch_developers_batch",
        staticmethod(lambda ids: {"v4": ["Key"]} if ids == ["v4"] else None),
    )
    worker = VndbDevelopersBatchWorker(["v4"])
    emitted = []
    worker.batch_finished.connect(emitted.append)
    worker.run()
    assert emitted == [{"v4": ["Key"]}]
