from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, Signal
import requests

from core import config
from core.game_manager import GameManager
from core.metadata.auto_match import TitleSearchError, TitleSearchResult
from core.metadata.detail import DetailImage, DetailTag, GameDetail
from core.metadata.detail_store import DetailStore
from core.metadata.models import MetadataHit, MetadataRecord
from core.metadata.providers.vndb import VndbProvider
from core.metadata.providers.ymgal import YmgalProvider
from core.vndb_manager import VndbSearchError, VndbTitleSearchResult
from services.game_metadata_service import GameMetadataService
from services.metadata.auto_match_service import AutoMatchService
from services.metadata.workers import MetadataAggregateWorker, _search_provider_entries
from viewmodels.game_detail_vm import GameDetailViewModel
from viewmodels.image_manager_vm import ImageManagerModel


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


class _FakeMetaWorker(QObject):
    finished = Signal(str, object)

    def __init__(self, *args, **kwargs):
        super().__init__()
        self.args = args
        self.kwargs = kwargs

    def cancel(self):
        pass

    def start(self):
        pass


def test_apply_match_rejects_invalid_inputs_without_writing(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(GameMetadataService, "_instance", None)
    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "ATRI", config.NATIVE_PREFIX_NAME, "v27448")

    svc = GameMetadataService.get_instance()
    failed: list[tuple[str, str]] = []
    svc.metadata_failed.connect(lambda n, r: failed.append((n, r)))

    assert (
        svc.apply_match(
            "ATRI",
            source_ids={"vndb": "bad-id"},
            locks={"original_title": "ShouldNotSave"},
        )
        is False
    )
    assert failed[-1] == ("ATRI", "invalid_id:vndb")
    card = GameManager.get_game("ATRI")
    assert card.vndb == "v27448"
    assert card.meta_locks == {}

    assert (
        svc.apply_match(
            "ATRI",
            source_ids={"vndb": "v27448"},
            locks={"release_date": "2020-02-30"},
        )
        is False
    )
    assert failed[-1] == ("ATRI", "invalid_lock:release_date")
    assert GameManager.get_game("ATRI").meta_locks == {}


def test_apply_match_local_only_locks_and_unlock_restores(qapp, tmp_path, monkeypatch):
    details_dir = tmp_path / "details"
    monkeypatch.setattr(config, "DETAILS_DIR", details_dir)
    monkeypatch.setattr(GameMetadataService, "_instance", None)

    store = DetailStore()
    did = store.save(
        "",
        GameDetail(
            descriptions={"vndb": "EN desc"},
            source_values={
                "original_title": {"vndb": "アトリ"},
                "developers": {"vndb": ["Frontwing"]},
            },
        ),
    )

    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "ATRI", config.NATIVE_PREFIX_NAME, "v27448")
    GameManager.update_game("ATRI", {"detail_id": did, "ogtitle": "アトリ", "developers": ["Frontwing"]})

    svc = GameMetadataService.get_instance()
    updated: list[str] = []
    svc.metadata_updated.connect(updated.append)

    # fetch=False：仅应用锁，不联网
    assert (
        svc.apply_match(
            "ATRI",
            locks={"original_title": "手改标题", "developers": ["手改开发商"]},
            fetch=False,
        )
        is True
    )
    assert updated == ["ATRI"]
    card = GameManager.get_game("ATRI")
    assert card.ogtitle == "手改标题"
    assert card.developers == ["手改开发商"]

    # 解锁后立即恢复来源数据
    assert svc.apply_match("ATRI", locks={}, fetch=False) is True
    restored = GameManager.get_game("ATRI")
    assert restored.ogtitle == "アトリ"
    assert restored.developers == ["Frontwing"]


def test_locks_survive_metadata_fetch_sgdb_and_duplicate_rename(qapp, tmp_path, monkeypatch):
    details_dir = tmp_path / "details"
    monkeypatch.setattr(config, "DETAILS_DIR", details_dir)
    monkeypatch.setattr(GameMetadataService, "_instance", None)

    workers: list[_FakeMetaWorker] = []

    def _make_worker(*args, **kwargs):
        w = _FakeMetaWorker(*args, **kwargs)
        workers.append(w)
        return w

    monkeypatch.setattr("services.game_metadata_service.MetadataAggregateWorker", _make_worker)

    manual_cover = tmp_path / "manual_cover.png"
    manual_cover.write_bytes(b"cover")
    new_cover = tmp_path / "new_cover.png"
    new_cover.write_bytes(b"new")
    locked_banner = tmp_path / "locked_banner.png"
    locked_banner.write_bytes(b"bnr")

    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "ATRI", config.NATIVE_PREFIX_NAME, "v27448")
    GameManager.update_game(
        "ATRI",
        {
            "cover_path": str(manual_cover),
            "meta_locks": {
                "original_title": "LockedTitle",
                "developers": ["LockedDev"],
                "cover": str(manual_cover),
                "banner": str(locked_banner),
            },
            "meta_locked_sources": ["bangumi"],
            "meta_field_sources": {"description": "bangumi"},
        },
    )

    svc = GameMetadataService.get_instance()
    svc.fetch_metadata("ATRI", source_ids={"vndb": "v27448"})
    assert len(workers) == 1
    assert workers[0].kwargs["cover_locked"] is True
    assert workers[0].kwargs["banner_locked"] is True
    assert "bangumi" in workers[0].kwargs["locked_sources"]

    # 模拟抓取结果试图写入锁定字段与锁定源 ID
    detail = GameDetail(descriptions={"vndb": "new desc"})
    workers[0].finished.emit(
        "ATRI",
        {
            "record": MetadataRecord(
                source="vndb",
                id="v27448",
                original_title="OtherTitle",
                developers=["OtherDev"],
                cover_url="https://example/new.jpg",
                source_ids={"vndb": "v27448", "bangumi": "99999"},
                detail=detail,
            ),
            "cover_path": str(new_cover),
            "detail": detail,
        },
    )
    card = GameManager.get_game("ATRI")
    assert card.ogtitle != "OtherTitle"
    assert card.developers != ["OtherDev"]
    assert card.cover_path == str(manual_cover)
    assert card.bangumi == ""  # 锁定的空源不能被写入

    # SGDB 封面回调同样受封面锁保护
    dummy_worker = _FakeMetaWorker()
    svc._sgdb_workers["ATRI"] = dummy_worker
    svc._on_sgdb_cover_finished(dummy_worker, "ATRI", str(new_cover), "https://sgdb/new.png")
    assert GameManager.get_game("ATRI").cover_path == str(manual_cover)

    # 复制与改名保留全部三个新字段
    assert GameManager.duplicate_game("ATRI") is True
    dup = GameManager.get_game("ATRI (Copy)")
    assert dup is not None
    assert dup.meta_locked_sources == ["bangumi"]
    assert dup.meta_field_sources == {"description": "bangumi"}
    assert dup.meta_locks["original_title"] == "LockedTitle"

    GameManager.update_game("ATRI", {"name": "ATRI Renamed"})
    renamed = GameManager.get_game("ATRI Renamed")
    assert renamed.meta_locked_sources == ["bangumi"]
    assert renamed.meta_field_sources == {"description": "bangumi"}


def test_apply_match_preserves_unsubmitted_sgdb_vndb(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(GameMetadataService, "_instance", None)
    workers: list[_FakeMetaWorker] = []
    monkeypatch.setattr(
        "services.game_metadata_service.MetadataAggregateWorker",
        lambda *a, **kw: (workers.append(_FakeMetaWorker(*a, **kw)), workers[-1])[1],
    )

    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "SGDBGame", config.NATIVE_PREFIX_NAME, "sgdb42")

    svc = GameMetadataService.get_instance()
    assert svc.apply_match("SGDBGame", source_ids={"bangumi": "12345"}, fetch=True) is True
    assert GameManager.get_game("SGDBGame").vndb == "sgdb42"
    assert len(workers) == 1
    assert "vndb" not in workers[0].kwargs["enabled_sources"]


def test_auto_match_worker_excluded_id_and_error_vs_no_match(qapp, monkeypatch):
    class _StubProvider:
        def __init__(self, source: str, hits=None, error=None, rec=None):
            self.source = source
            self._hits = hits or []
            self._error = error
            self._rec = rec

        def search(self, name: str):
            if self._error:
                raise RuntimeError(self._error)
            return list(self._hits)

        def search_subject_titles(self, name: str):
            if self._error == "rate":
                return TitleSearchResult(results=[], error=TitleSearchError.RATE_LIMITED)
            if self._error:
                return TitleSearchResult(results=[], error=TitleSearchError.NETWORK)
            return TitleSearchResult(
                results=[{"id": h.id, "name": h.original_title, "name_cn": h.cn_title} for h in self._hits],
                error=TitleSearchError.NONE,
            )

        def fetch(self, item_id: str):
            return self._rec

    vndb_rec = MetadataRecord(source="vndb", id="v1", title="ATRI", original_title="ATRI")
    # Bangumi 只返回被排除的旧 ID "297264" -> 不得再匹配回来，记为 no_match
    bgm_prov = _StubProvider(
        "bangumi",
        hits=[MetadataHit(source="bangumi", id="297264", title="ATRI", original_title="ATRI")],
    )
    # Ymgal 搜索抛错 -> 记为 search_error
    ymgal_prov = _StubProvider("ymgal", error="network timeout")

    worker = MetadataAggregateWorker(
        "ATRI",
        source_ids={"vndb": "v1"},
        enabled_sources=["vndb", "bangumi", "ymgal"],
        providers={
            "vndb": _StubProvider("vndb", rec=vndb_rec),
            "bangumi": bgm_prov,
            "ymgal": ymgal_prov,
        },
        excluded_ids={"bangumi": "297264"},
        auto_match_missing=True,
        banner_download_fn=lambda *a, **kw: "",
    )
    results = []
    worker.finished.connect(lambda n, p: results.append((n, p)))
    worker.run()

    assert len(results) == 1
    payload = results[0][1]
    assert "bangumi" not in payload["record"].source_ids
    assert payload["unmatched_sources"] == [
        {"source": "bangumi", "reason": "no_match"},
        {"source": "ymgal", "reason": "search_error"},
    ]


def test_auto_match_service_skips_locked_sources(qapp, tmp_path):
    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "LockedSourceGame", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("LockedSourceGame", {"meta_locked_sources": ["vndb"]})

    searched: list[str] = []

    def _search(name: str):
        searched.append(name)
        return VndbTitleSearchResult(
            results=[{"id": "v9", "title": name, "alttitle": "", "titles": []}],
            error=VndbSearchError.NONE,
        )

    svc = AutoMatchService(
        search_fn=_search,
        read_options_fn=lambda: (True, False, ""),
        min_interval=0.0,
    )
    assert svc.enqueue_names(["LockedSourceGame"]) == 0
    assert svc.complete_library_source("vndb", save_local_meta=False) == 0
    assert searched == []


def test_image_manager_syncs_cover_lock_on_manual_save(qapp, tmp_path, monkeypatch):
    cover_src = tmp_path / "picked.jpg"
    cover_src.write_bytes(b"img")
    cover_saved = tmp_path / "saved.jpg"
    cover_saved.write_bytes(b"saved")

    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "CoverLockVN", config.NATIVE_PREFIX_NAME, "v1")
    GameManager.update_game("CoverLockVN", {"meta_locks": {"cover": str(cover_src)}})
    card = GameManager.get_game("CoverLockVN")

    vm = ImageManagerModel(card_getter=lambda: card)
    vm.open(card)
    key = "vndb:picked"
    vm._candidates[key] = {
        "key": key,
        "source": "vndb",
        "local_path": str(cover_src),
        "source_url": "https://example/picked.jpg",
        "game_id": "v1",
    }
    vm._roles[key] = 1
    vm._changed_roles.add(1)
    monkeypatch.setattr(ImageManagerModel, "_save_candidate", staticmethod(lambda img, role: str(cover_saved)))

    assert vm.save() is True
    updated = GameManager.get_game("CoverLockVN")
    assert updated.cover_path == str(cover_saved)
    assert updated.meta_locks["cover"] == str(cover_saved)


def test_game_detail_vm_reads_effective_locked_values(qapp, tmp_path, monkeypatch):
    details_dir = tmp_path / "details"
    monkeypatch.setattr(config, "DETAILS_DIR", details_dir)

    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "LockedDetailVN", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game(
        "LockedDetailVN",
        {
            "meta_locks": {
                "original_title": "手改原名",
                "description": "手改简介",
                "developers": ["手改社"],
                "release_date": "2024-05-01",
                "engine": "Custom",
                "length_minutes": 95,
                "tags": ["Sci-Fi"],
            }
        },
    )

    vm = GameDetailViewModel(detail_store=DetailStore())
    vm.load("LockedDetailVN")
    assert vm.hasDetail is True
    assert vm.property("originalTitle") == "手改原名"
    assert vm.property("developers") == ["手改社"]
    assert vm.property("descriptionText") == "手改简介"
    assert vm.property("releaseDate") == "2024-05-01"
    assert vm.property("engine") == "Custom"
    assert "1h 35m" in vm.property("estimatedLength")
    assert [t["name"] for t in vm.property("detailTags")] == ["Sci-Fi"]


class _CoverProvider:
    def __init__(self, source: str, item_id: str) -> None:
        self.source = source
        self._id = item_id

    def search(self, name: str):
        return []

    def fetch(self, item_id: str):
        return MetadataRecord(
            source=self.source, id=self._id, title="ATRI", cover_url=f"https://example.invalid/{self.source}.jpg"
        )


def _run_cover_worker(monkeypatch, tmp_path, *, download_ok: bool):
    old_cover = tmp_path / "v1-1_p.jpg"
    old_cover.write_bytes(b"old")
    requested: list[str] = []

    def _download(url, prefix_id, timeout=10.0):
        requested.append(url)
        return "/covers/new.jpg" if download_ok else ""

    monkeypatch.setattr("services.metadata.workers._download_cover_image", _download)
    monkeypatch.setattr(
        "services.metadata.workers.SystemUtils.get_cover_path", lambda cover_path="", vndb_id="": str(old_cover)
    )
    worker = MetadataAggregateWorker(
        "ATRI",
        source_ids={"vndb": "v1", "bangumi": "2"},
        enabled_sources=["vndb", "bangumi"],
        providers={"vndb": _CoverProvider("vndb", "v1"), "bangumi": _CoverProvider("bangumi", "2")},
        skip_similarity_filter=True,
        auto_match_missing=True,
        preferred_cover_source="bangumi",
        preferred_cover_only=True,
        replace_cover=True,
        banner_locked=True,
    )
    out: list[dict] = []
    worker.finished.connect(lambda _name, payload: out.append(payload))
    worker.run()
    return requested, out[0]["cover_path"]


def test_preferred_cover_ignores_cache_and_never_falls_back(qapp, monkeypatch, tmp_path):
    only_bangumi = ["https://example.invalid/bangumi.jpg"]
    assert _run_cover_worker(monkeypatch, tmp_path, download_ok=True) == (only_bangumi, "/covers/new.jpg")
    assert _run_cover_worker(monkeypatch, tmp_path, download_ok=False) == (only_bangumi, "")


def test_provider_network_failure_is_not_reported_as_no_match(qapp, monkeypatch):
    def _boom(*_args, **_kwargs):
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(YmgalProvider, "_request_json", _boom)
    monkeypatch.setattr(VndbProvider, "_post_json", _boom)
    for source, provider in (("ymgal", YmgalProvider()), ("vndb", VndbProvider())):
        assert provider.search("ATRI") == []
        assert _search_provider_entries(source, provider, "ATRI") == ([], "search_error")
