from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, Signal

from core import config
from core.game_manager import GameManager
from core.importing.models import ImportCandidate, SourceType
from core.metadata.detail import DetailImage, GameDetail
from core.metadata.detail_store import DetailStore
from core.metadata.models import MetadataRecord
from core.vndb_manager import VndbSearchError, VndbTitleSearchResult
from services.game_metadata_service import GameMetadataService
from services.importing.import_pipeline import GameImportPipeline, ImportOptions
from services.metadata.auto_match_service import AutoMatchService, AutoMatchTarget
from services.metadata.detail_asset_cache import DetailAssetCacheService
from services.metadata.workers import _resolve_banner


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


def test_rematch_metadata_overwrite_and_keep_rules(qapp, tmp_path, monkeypatch):
    details_dir = tmp_path / "details"
    monkeypatch.setattr(config, "DETAILS_DIR", details_dir)
    monkeypatch.setattr(GameMetadataService, "_instance", None)

    workers: list[_FakeMetaWorker] = []

    def _make_worker(*args, **kwargs):
        w = _FakeMetaWorker(*args, **kwargs)
        workers.append(w)
        return w

    monkeypatch.setattr("services.game_metadata_service.MetadataAggregateWorker", _make_worker)

    existing_cover = tmp_path / "manual_cover.png"
    existing_cover.write_bytes(b"manual-cover")
    new_cover = tmp_path / "auto_cover.png"
    new_cover.write_bytes(b"auto-cover")
    manual_layout = tmp_path / "manual_layout.png"
    manual_layout.write_bytes(b"manual-layout")

    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "ATRI", config.NATIVE_PREFIX_NAME, "v1")
    GameManager.update_game(
        "ATRI",
        {
            "bangumi": "111",
            "tags": ["我的收藏"],
            "status": "playing",
            "my_rating": 9,
            "comment": "很棒",
            "private_comment": True,
            "cover_path": str(existing_cover),
            "layout_path": str(manual_layout),
        },
    )

    svc = GameMetadataService.get_instance()
    svc.rematch_metadata(
        "ATRI",
        {"vndb": "https://vndb.org/v27448", "bangumi": ""},
    )

    card_after_id = GameManager.get_game("ATRI")
    assert card_after_id is not None
    assert card_after_id.vndb == "v27448"
    assert card_after_id.bangumi == ""

    assert len(workers) == 1
    assert workers[0].kwargs["skip_similarity_filter"] is True
    assert workers[0].kwargs["source_ids"] == {"vndb": "v27448", "bangumi": ""}

    detail = GameDetail(descriptions={"vndb": "new desc"}, engine="Kirikiri")
    workers[0].finished.emit(
        "ATRI",
        {
            "record": MetadataRecord(
                source="vndb",
                id="v27448",
                original_title="アトリ",
                developers=["Frontwing"],
                tags=["AutoTag1", "AutoTag2"],
                cover_url="https://example.com/auto.jpg",
                source_ids={"vndb": "v27448"},
                detail=detail,
            ),
            "cover_path": str(new_cover),
            "detail": detail,
        },
    )

    final_card = GameManager.get_game("ATRI")
    assert final_card is not None
    # 保留用户字段与已有封面/横图
    assert final_card.tags == ["我的收藏"]
    assert final_card.status == "playing"
    assert final_card.my_rating == 9
    assert final_card.comment == "很棒"
    assert final_card.private_comment is True
    assert final_card.cover_path == str(existing_cover)
    assert final_card.layout_path == str(manual_layout)
    # 覆盖资料字段并写入 detail 文件
    assert final_card.ogtitle == "アトリ"
    assert final_card.developers == ["Frontwing"]
    assert DetailStore().load(final_card.detail_id).engine == "Kirikiri"


def test_resolve_banner_prefers_steam_then_safe_screenshot(tmp_path):
    tried: list[str] = []

    def _download_fail_steam(url, game_name, slot, covers_dir=None, timeout=15):
        tried.append(url)
        if "steamstatic" in url:
            return ""
        out = tmp_path / "safe.jpg"
        out.write_bytes(b"jpg")
        return str(out)

    detail = GameDetail(
        steam_id="1230140",
        screenshots=[
            DetailImage(url="https://example.com/nsfw.jpg", sensitive=True),
            DetailImage(url="https://example.com/safe.jpg", sensitive=False),
        ],
    )
    banner = _resolve_banner(detail, "ATRI", download_fn=_download_fail_steam)
    assert tried == [
        "https://cdn.akamai.steamstatic.com/steam/apps/1230140/library_hero.jpg",
        "https://example.com/safe.jpg",
    ]
    assert banner.url == "https://example.com/safe.jpg"
    assert Path(banner.local_path).is_file()


def test_detail_asset_cache_service_async_and_hit(qapp, tmp_path):
    calls: list[str] = []

    def _fake_download(url, game_name, slot, covers_dir=None, timeout=15):
        calls.append(url)
        if "fail" in url:
            return ""
        covers_dir.mkdir(parents=True, exist_ok=True)
        import hashlib

        h = hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
        target = covers_dir / f"asset_{slot}_{h}.jpg"
        target.write_bytes(b"img")
        return str(target)

    svc = DetailAssetCacheService(base_dir=tmp_path / "cache", max_concurrent=2, download_fn=_fake_download)
    ready: list[tuple[str, str]] = []
    failed: list[str] = []
    svc.asset_ready.connect(lambda u, p: ready.append((u, p)))
    svc.asset_failed.connect(failed.append)

    assert svc.request_asset("https://example.com/ok.jpg", "screenshots") == ""
    assert svc.request_asset("https://example.com/fail.jpg", "characters") == ""
    assert _wait_until(lambda: len(ready) == 1 and len(failed) == 1)

    assert ready[0][0] == "https://example.com/ok.jpg"
    assert Path(ready[0][1]).is_file()
    assert failed == ["https://example.com/fail.jpg"]

    # 再次请求命中本地缓存，不重复下载
    cached = svc.request_asset("https://example.com/ok.jpg", "screenshots")
    assert cached == ready[0][1]
    assert calls.count("https://example.com/ok.jpg") == 1


def test_import_pipeline_fetches_detail_even_with_existing_cover(qapp, tmp_path, monkeypatch):
    fetched: list[str] = []

    class _FakeMetaService:
        def __init__(self):
            class _Sig:
                def connect(self, _fn):
                    pass

            self.metadata_updated = _Sig()

        def fetch_vndb(self, name, vndb_id, current_cover_path=""):
            fetched.append(name)

    monkeypatch.setattr(
        "services.importing.import_pipeline.GameMetadataService.get_instance",
        staticmethod(lambda: _FakeMetaService()),
    )

    game_dir = tmp_path / "HasCoverVN"
    game_dir.mkdir(parents=True)
    exe = game_dir / "game.exe"
    exe.write_bytes(b"exe")
    cover = game_dir / "cover.png"
    cover.write_bytes(b"png")

    cand = ImportCandidate(
        source_id="src",
        source_type=SourceType.LOCAL_FOLDER,
        root_dir=str(game_dir),
        executable_path=str(exe),
        clean_name="HasCoverVN",
        vndb_id="v42",
        game_data={"name": "HasCoverVN", "path": str(exe), "vndb": "v42", "cover_path": str(cover)},
    )
    GameImportPipeline.register_game_atomic(cand, ImportOptions(auto_fetch_metadata=True, save_local_meta=False))
    assert fetched == ["HasCoverVN"]


def test_auto_match_complete_library_source(qapp, tmp_path, monkeypatch):
    details_dir = tmp_path / "details"
    monkeypatch.setattr(config, "DETAILS_DIR", details_dir)
    store = DetailStore()

    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")

    # 已有详情 -> 跳过
    done_id = store.save("", GameDetail(engine="Unity"))
    GameManager.add_game(str(exe), "DoneGame", config.NATIVE_PREFIX_NAME, "v1")
    GameManager.update_game("DoneGame", {"detail_id": done_id})

    # 已有 ID 无详情 -> 直接抓取，不调 search
    GameManager.add_game(str(exe), "HasIdNoDetail", config.NATIVE_PREFIX_NAME, "v2")

    # 无 ID 无详情 -> 先匹配再抓取
    GameManager.add_game(str(exe), "NoIdGame", config.NATIVE_PREFIX_NAME, "")

    searched: list[str] = []

    class _FakeMeta(QObject):
        metadata_updated = Signal(str)

        def __init__(self):
            super().__init__()
            self.fetched: list[str] = []

        def fetch_metadata(self, name, source_ids=None, current_cover_path="", *, only_source=""):
            assert only_source == "vndb"
            self.fetched.append(name)

    def _search(name: str):
        searched.append(name)
        return VndbTitleSearchResult(
            results=[{"id": "v3", "title": name, "alttitle": "", "titles": []}],
            error=VndbSearchError.NONE,
        )

    fake_meta = _FakeMeta()
    svc = AutoMatchService(
        search_fn=_search,
        read_options_fn=lambda: (True, False, ""),
        metadata_service=fake_meta,
        min_interval=0.0,
        detail_store=store,
    )
    done = []
    svc.finished.connect(lambda: done.append(True))

    queued = svc.complete_library_source("vndb", save_local_meta=False)
    assert queued == 2
    assert _wait_until(lambda: len(done) == 1)
    assert searched == ["NoIdGame"]
    assert set(fake_meta.fetched) == {"HasIdNoDetail", "NoIdGame"}


def test_rematch_rejects_invalid_id_and_clears_all_ids(qapp, tmp_path, monkeypatch):
    details_dir = tmp_path / "details"
    assets_dir = tmp_path / "detail_cache"
    banners_dir = assets_dir / "banners"
    banners_dir.mkdir(parents=True, exist_ok=True)
    banner_file = banners_dir / "old.jpg"
    banner_file.write_bytes(b"img")

    monkeypatch.setattr(config, "DETAILS_DIR", details_dir)
    monkeypatch.setattr(config, "DETAIL_ASSETS_DIR", assets_dir)
    monkeypatch.setattr(GameMetadataService, "_instance", None)

    store = DetailStore()
    did = store.save(
        "",
        GameDetail(
            descriptions={"vndb": "old vndb"},
            engine="OldEngine",
            steam_id="999",
            banner=DetailImage(url="https://example.com/old.jpg", local_path=str(banner_file)),
        ),
    )

    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "ATRI", config.NATIVE_PREFIX_NAME, "v27448")
    GameManager.update_game("ATRI", {"detail_id": did})

    svc = GameMetadataService.get_instance()
    failed_events: list[tuple[str, str]] = []
    svc.metadata_failed.connect(lambda n, r: failed_events.append((n, r)))

    # 无法解析的输入必须整体拒绝，不改已有 ID 也不删资料
    assert svc.rematch_metadata("ATRI", {"vndb": "not-a-valid-id"}) is False
    assert failed_events == [("ATRI", "invalid_id:vndb")]
    assert GameManager.get_game("ATRI").vndb == "v27448"
    assert store.exists(did)

    # 清空全部 ID 并锁定为不关联时删除详情文件与未被引用横幅，不发起搜索
    assert (
        svc.apply_match(
            "ATRI",
            source_ids={"vndb": "", "bangumi": "", "ymgal": ""},
            locked_sources=["vndb", "bangumi", "ymgal"],
        )
        is True
    )
    assert GameManager.get_game("ATRI").vndb == ""
    assert GameManager.get_game("ATRI").detail_id == ""
    assert not store.exists(did)
    assert not banner_file.is_file()


def test_metadata_service_bounded_batch_queue_and_status_signals(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(GameMetadataService, "_instance", None)
    workers: list[_FakeMetaWorker] = []

    def _make_worker(*args, **kwargs):
        w = _FakeMetaWorker(*args, **kwargs)
        workers.append(w)
        return w

    monkeypatch.setattr("services.game_metadata_service.MetadataAggregateWorker", _make_worker)

    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    for idx in range(4):
        GameManager.add_game(str(exe), f"G{idx}", config.NATIVE_PREFIX_NAME, f"v{idx + 1}")

    svc = GameMetadataService.get_instance()
    states: list[tuple[str, bool]] = []
    failed: list[tuple[str, str]] = []
    svc.fetch_state_changed.connect(lambda n, active: states.append((n, active)))
    svc.metadata_failed.connect(lambda n, reason: failed.append((n, reason)))

    # 批量入队 4 个游戏，并发上限 2
    for idx in range(4):
        svc.enqueue_batch_fetch(f"G{idx}", source_ids={"vndb": f"v{idx + 1}"})
    assert len(workers) == 2
    assert svc.is_fetching("G0") is True
    assert svc.is_fetching("G3") is True
    assert svc.has_pending_fetches() is True

    # 用户主动请求优先启动，不受批量上限阻塞
    svc.fetch_metadata("G3", source_ids={"vndb": "v4"}, high_priority=True)
    assert len(workers) == 3

    # 全部源失败发出 metadata_failed，并推进队列
    workers[0].finished.emit("G0", None)
    assert failed == [("G0", "all_sources_failed")]
    assert len(workers) == 4  # G2 补位启动

    svc.cancel_all()
    assert svc.has_pending_fetches() is False


def test_rematch_replace_cover_and_old_banner_cleanup(qapp, tmp_path, monkeypatch):
    assets_dir = tmp_path / "detail_cache"
    assets_dir.mkdir()
    shared_banner = assets_dir / "shared.jpg"
    shared_banner.write_bytes(b"img")
    monkeypatch.setattr(config, "DETAILS_DIR", tmp_path / "details")
    monkeypatch.setattr(config, "DETAIL_ASSETS_DIR", assets_dir)
    monkeypatch.setattr(GameMetadataService, "_instance", None)
    workers: list[_FakeMetaWorker] = []

    def _make_worker(*args, **kwargs):
        workers.append(_FakeMetaWorker(*args, **kwargs))
        return workers[-1]

    monkeypatch.setattr("services.game_metadata_service.MetadataAggregateWorker", _make_worker)

    store = DetailStore()
    old_cover = tmp_path / "old.png"
    old_cover.write_bytes(b"old")
    new_cover = tmp_path / "new.png"
    new_cover.write_bytes(b"new")
    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    for name in ("A", "B"):
        detail_id = store.save("", GameDetail(banner=DetailImage(local_path=str(shared_banner))))
        GameManager.add_game(str(exe), name, config.NATIVE_PREFIX_NAME, "v1")
        GameManager.update_game(name, {"detail_id": detail_id, "cover_path": str(old_cover)})

    svc = GameMetadataService.get_instance()
    assert svc.rematch_metadata("A", {"vndb": "v2"}, replace_cover=True) is True
    assert workers[0].kwargs["current_cover_path"] == ""
    assert shared_banner.is_file()

    record = MetadataRecord(source="vndb", id="v2", source_ids={"vndb": "v2"}, detail=GameDetail())
    workers[0].finished.emit("A", {"record": record, "cover_path": str(new_cover), "detail": record.detail})
    assert GameManager.get_game("A").cover_path == str(new_cover)

    assert svc.rematch_metadata("B", {"vndb": "v3"}) is True
    assert workers[1].kwargs["current_cover_path"] == str(old_cover)
    assert not shared_banner.exists()

    # 保存失败须上报并释放批量队列
    def _raise(*_args):
        raise OSError("disk full")

    failed: list[tuple[str, str]] = []
    svc.metadata_failed.connect(lambda n, r: failed.append((n, r)))
    monkeypatch.setattr(svc._detail_store, "save", _raise)
    workers[1].finished.emit("B", {"record": record, "cover_path": "", "detail": record.detail})
    assert failed == [("B", "save_failed")]
    assert svc.has_pending_fetches() is False


def test_auto_match_new_batch_keeps_pending_fetch_counts(qapp, tmp_path):
    class _BatchMeta(QObject):
        metadata_updated = Signal(str)
        metadata_failed = Signal(str, str)

        def __init__(self):
            super().__init__()
            self.queued: list[str] = []

        def enqueue_batch_fetch(self, name, source_ids=None, current_cover_path=""):
            self.queued.append(name)

    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    for name in ("A", "B"):
        GameManager.add_game(str(exe), name, config.NATIVE_PREFIX_NAME, "v1")

    meta = _BatchMeta()
    svc = AutoMatchService(metadata_service=meta, min_interval=0.0, detail_store=DetailStore(tmp_path / "d"))
    progress: list[tuple[int, int]] = []
    matched: list[str] = []
    done: list[bool] = []
    svc.progress.connect(lambda d, t: progress.append((d, t)))
    svc.matched.connect(lambda n, _i: matched.append(n))
    svc.finished.connect(lambda: done.append(True))

    svc.enqueue([AutoMatchTarget(name="A", fetch_only=True)])
    assert _wait_until(lambda: meta.queued == ["A"] and svc._worker is None)
    svc.enqueue([AutoMatchTarget(name="B", fetch_only=True)])
    assert _wait_until(lambda: meta.queued == ["A", "B"] and svc._worker is None)

    meta.metadata_updated.emit("A")
    assert done == []
    meta.metadata_updated.emit("B")
    assert progress == [(1, 2), (2, 2)]
    assert matched == ["A", "B"]
    assert done == [True]


def test_steamgrid_id_is_not_used_as_vndb_id(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DETAILS_DIR", tmp_path / "details")
    monkeypatch.setattr(GameMetadataService, "_instance", None)
    workers: list[_FakeMetaWorker] = []

    def _make_worker(*args, **kwargs):
        workers.append(_FakeMetaWorker(*args, **kwargs))
        return workers[-1]

    monkeypatch.setattr("services.game_metadata_service.MetadataAggregateWorker", _make_worker)
    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "A", config.NATIVE_PREFIX_NAME, "sgdb:123")

    svc = GameMetadataService.get_instance()
    svc.fetch_metadata("A")
    assert workers[0].kwargs["source_ids"]["vndb"] == ""
    assert svc.rematch_metadata("A", {"bangumi": "111"}) is True
    assert workers[1].kwargs["source_ids"] == {"bangumi": "111"}
    assert "vndb" not in workers[1].kwargs["enabled_sources"]
    assert "bangumi" in workers[1].kwargs["enabled_sources"]
    assert GameManager.get_game("A").vndb == "sgdb:123"
