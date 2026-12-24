import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QObject, Signal

from core import config
from core.game_manager import GameManager
from core.importing.local_meta import LocalMetaStore
from core.importing.models import EnvironmentMode, EnvironmentPlan, GameSource, ImportCandidate, ScanItemStatus, SourceType
from core.importing.repositories import SourceRepository
from core.metadata.models import MetadataRecord
from core.settings_manager import SettingsManager
from core.vndb_manager import VndbSearchError, VndbTitleSearchResult
from services.game_metadata_service import GameMetadataService
from services.importing.batch_import_service import BatchImportService
from services.importing.import_pipeline import GameImportPipeline, ImportOptions
from services.importing.source_scan_service import SourceScanService
from services.metadata.auto_match_service import AutoMatchService, AutoMatchTarget, build_search_queries
from services.task_queue import TaskQueue
from viewmodels.library_vm import LibraryViewModel


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


class _FakeMetadataService(QObject):
    metadata_updated = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, str, str]] = []

    def fetch_vndb(self, name: str, vndb_id: str, current_cover_path: str = "") -> None:
        self.calls.append((name, vndb_id, current_cover_path))
        card = GameManager.get_game(name)
        if card is not None:
            card.developers = ["Key"]
            GameManager.update_game(name, card.to_dict())
        self.metadata_updated.emit(name)


def test_auto_match_service_rate_limit_retry_and_writeback(qapp, tmp_path):
    game_dir = tmp_path / "CLANNAD"
    game_dir.mkdir(parents=True, exist_ok=True)
    exe = game_dir / "clannad.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "CLANNAD", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game(str(exe), "RetryFailGame", config.NATIVE_PREFIX_NAME, "")

    fake_clock = [0.0]
    sleeps: list[float] = []
    request_times: list[float] = []
    attempts = {"CLANNAD": 0, "RetryFailGame": 0}

    def _monotonic() -> float:
        return fake_clock[0]

    def _sleep(sec: float) -> None:
        sleeps.append(sec)
        fake_clock[0] += sec

    def _search(name: str) -> VndbTitleSearchResult:
        request_times.append(fake_clock[0])
        attempts[name] = attempts.get(name, 0) + 1
        if name == "CLANNAD":
            if attempts[name] == 1:
                return VndbTitleSearchResult(results=[], error=VndbSearchError.RATE_LIMITED, message="429")
            return VndbTitleSearchResult(
                results=[{"id": "v4", "title": "CLANNAD", "alttitle": "クラナド", "titles": []}],
                error=VndbSearchError.NONE,
            )
        return VndbTitleSearchResult(results=[], error=VndbSearchError.NETWORK, message="timeout")

    fake_meta = _FakeMetadataService()
    svc = AutoMatchService(
        search_fn=_search,
        read_options_fn=lambda: (True, False, ""),
        metadata_service=fake_meta,
        sleep_fn=_sleep,
        monotonic_fn=_monotonic,
        min_interval=1.0,
        max_retries=2,
        backoff_base=1.0,
    )

    progress_events = []
    matched_events = []
    skipped_events = []
    finished_events = []

    svc.progress.connect(lambda d, t: progress_events.append((d, t)))
    svc.matched.connect(lambda n, vid: matched_events.append((n, vid)))
    svc.skipped.connect(skipped_events.append)
    svc.finished.connect(lambda: finished_events.append(True))

    svc.enqueue(
        [
            AutoMatchTarget(name="CLANNAD", root_dir=str(game_dir), save_local_meta=True),
            AutoMatchTarget(name="RetryFailGame", root_dir="", save_local_meta=False),
        ]
    )
    assert _wait_until(lambda: len(finished_events) == 1)

    # 429 重试 1 次后命中，RetryFailGame 重试 2 次共 3 次仍失败跳过
    assert attempts["CLANNAD"] == 2
    assert attempts["RetryFailGame"] == 3
    assert matched_events == [("CLANNAD", "v4")]
    assert skipped_events == ["RetryFailGame"]
    assert progress_events == [(1, 2), (2, 2)]

    # 所有请求之间间隔 >= 1.0 秒（含重试等待）
    for prev_t, next_t in zip(request_times, request_times[1:]):
        assert next_t - prev_t >= 1.0 - 1e-6

    # 写回 GameCard.vndb、触发 fetch_vndb 且回写 .vnmanager/meta.json
    updated_card = GameManager.get_game("CLANNAD")
    assert updated_card is not None
    assert updated_card.vndb == "v4"
    assert fake_meta.calls == [("CLANNAD", "v4", "")]

    loaded_meta = LocalMetaStore.load(game_dir)
    assert loaded_meta is not None
    assert loaded_meta.get("vndb") == "v4"
    assert loaded_meta.get("developers") == ["Key"]

    # 失败的游戏保持 vndb 为空
    fail_card = GameManager.get_game("RetryFailGame")
    assert fail_card is not None
    assert fail_card.vndb == ""


def test_auto_match_service_cancel_leaves_no_partial_write(qapp, tmp_path):
    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "Game1", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game(str(exe), "Game2", config.NATIVE_PREFIX_NAME, "")

    svc_holder: list[AutoMatchService] = []

    def _search(name: str) -> VndbTitleSearchResult:
        # 第一次请求期间触发取消
        svc_holder[0].cancel()
        return VndbTitleSearchResult(
            results=[{"id": "v99", "title": name, "alttitle": "", "titles": []}],
            error=VndbSearchError.NONE,
        )

    fake_meta = _FakeMetadataService()
    svc = AutoMatchService(
        search_fn=_search,
        read_options_fn=lambda: (True, False, ""),
        metadata_service=fake_meta,
        min_interval=0.0,
    )
    svc_holder.append(svc)

    finished_events = []
    matched_events = []
    svc.matched.connect(lambda n, vid: matched_events.append((n, vid)))
    svc.finished.connect(lambda: finished_events.append(True))

    svc.enqueue_names(["Game1", "Game2"])
    assert _wait_until(lambda: len(finished_events) == 1)

    assert matched_events == []
    assert fake_meta.calls == []
    assert GameManager.get_game("Game1").vndb == ""
    assert GameManager.get_game("Game2").vndb == ""


def test_import_triggers_auto_match_and_library_rematch(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(AutoMatchService, "_instance", None)
    queued_calls: list[list[tuple[str, bool]]] = []
    pulled: list[list[str]] = []

    class _SpyAutoMatchService(QObject):
        progress = Signal(int, int)
        matched = Signal(str, str)
        skipped = Signal(str)
        finished = Signal()

        def enqueue_cards(self, items, *, save_local_meta=True, overwrite_vndb=False, overwrite_bangumi=None, pull_records=False):
            queued_calls.append([(c.name, save_local_meta) for c, _ in items])
            return len(queued_calls[-1])

        def request_record_pull(self, names):
            pulled.append(list(names))

        def enqueue_names(self, names, *, save_local_meta=True, overwrite_vndb=False, overwrite_bangumi=None):
            queued_calls.append([(n, overwrite_vndb) for n in names])
            return len(queued_calls[-1])

    spy = _SpyAutoMatchService()
    monkeypatch.setattr(AutoMatchService, "get_instance", classmethod(lambda cls: spy))

    # 1. register_game_atomic：无 vndb 且 auto_fetch_metadata=True
    dir1 = tmp_path / "lib" / "AtomicVN"
    dir1.mkdir(parents=True, exist_ok=True)
    exe1 = dir1 / "game.exe"
    exe1.write_bytes(b"exe")
    cand1 = ImportCandidate(
        source_id="manual",
        source_type=SourceType.LOCAL_FOLDER,
        clean_name="AtomicVN",
        root_dir=str(dir1),
        executable_path=str(exe1),
        environment=EnvironmentPlan(
            mode=EnvironmentMode.VIRTUAL,
            prefix_name=config.NATIVE_PREFIX_NAME,
            prefix_exists=True,
        ),
    )
    GameImportPipeline.register_game_atomic(cand1, ImportOptions(auto_fetch_metadata=True))
    assert queued_calls[-1] == [("AtomicVN", True)]

    # 2. enqueue_import：入库完成后在主线程回调入队
    dir2 = tmp_path / "lib" / "QueuedVN"
    dir2.mkdir(parents=True, exist_ok=True)
    exe2 = dir2 / "game.exe"
    exe2.write_bytes(b"exe")
    cand2 = ImportCandidate(
        source_id="manual",
        source_type=SourceType.LOCAL_FOLDER,
        clean_name="QueuedVN",
        root_dir=str(dir2),
        executable_path=str(exe2),
        environment=EnvironmentPlan(
            mode=EnvironmentMode.VIRTUAL,
            prefix_name=config.NATIVE_PREFIX_NAME,
            prefix_exists=True,
        ),
    )
    queue = TaskQueue()
    finished_q = []
    queue.finished_all.connect(lambda: finished_q.append(True))
    err = GameImportPipeline.enqueue_import(queue, cand2, ImportOptions(auto_fetch_metadata=True))
    assert err == ""
    queue.start_queue()
    assert _wait_until(lambda: len(finished_q) == 1)
    assert queued_calls[-1] == [("QueuedVN", True)]
    assert pulled == [["AtomicVN"], ["QueuedVN"]]

    # 3. SourceScanService 自动入库：扫描完成后统一收集入队一次
    scan_root = tmp_path / "scan_lib"
    for gname in ("ScanVN1", "ScanVN2"):
        gdir = scan_root / gname
        gdir.mkdir(parents=True, exist_ok=True)
        (gdir / "game.exe").write_bytes(b"exe")
    source = GameSource(
        id="src-auto",
        name="Auto",
        path=str(scan_root),
        source_type=SourceType.LOCAL_FOLDER,
        default_prefix=config.NATIVE_PREFIX_NAME,
    )
    SourceRepository.upsert_source(source)
    scan_svc = SourceScanService()
    scan_done = []
    scan_svc.scanCompleted.connect(scan_done.append)
    queued_calls.clear()
    scan_svc.scan_source(
        source,
        auto_import=True,
        default_options=ImportOptions(auto_fetch_metadata=True),
    )
    assert _wait_until(lambda: len(scan_done) == 1)
    assert len(queued_calls) == 1
    assert {name for name, _ in queued_calls[0]} == {"ScanVN1", "ScanVN2"}
    assert set(pulled[-1]) == {"ScanVN1", "ScanVN2"}

    # 4. LibraryViewModel.rematch 入口与失败提示信号
    vm = LibraryViewModel(ui_settings_file=str(tmp_path / "ui.ini"))
    toasts = []
    failed = []
    vm.toastRequested.connect(lambda msg, kind: toasts.append((msg, kind)))
    vm.rematchFailed.connect(lambda name, msg: failed.append((name, msg)))

    vm.rematch("AtomicVN")
    assert queued_calls[-1] == [("AtomicVN", True)]
    spy.skipped.emit("AtomicVN")
    assert len(toasts) == 1
    assert toasts[0][1] == "warning"
    assert failed == [("AtomicVN", toasts[0][0])]


def test_dual_source_auto_match_rate_limit_and_bangumi_toggle(qapp, tmp_path):
    exe = tmp_path / "clannad.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "CLANNAD", config.NATIVE_PREFIX_NAME, "")
    # 已有手动 bangumi ID，不应被普通补匹配覆盖
    GameManager.add_game(str(exe), "PartialGame", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("PartialGame", {"bangumi": "999"})

    fake_clock = [0.0]
    request_times: list[float] = []
    bgm_calls: list[tuple[str, str]] = []
    options_state = [True, True, "secret-token"]

    class _DualFakeMeta(QObject):
        metadata_updated = Signal(str)

        def __init__(self) -> None:
            super().__init__()
            self.fetch_calls: list[tuple[str, dict[str, str], str]] = []

        def fetch_metadata(self, name: str, source_ids=None, current_cover_path: str = "") -> None:
            self.fetch_calls.append((name, dict(source_ids or {}), current_cover_path))
            self.metadata_updated.emit(name)

    def _monotonic() -> float:
        return fake_clock[0]

    def _sleep(sec: float) -> None:
        fake_clock[0] += sec

    def _vndb_search(name: str) -> VndbTitleSearchResult:
        request_times.append(fake_clock[0])
        return VndbTitleSearchResult(
            results=[{"id": "v4", "title": name, "alttitle": "", "titles": []}],
            error=VndbSearchError.NONE,
        )

    def _bgm_search(name: str, token: str) -> VndbTitleSearchResult:
        request_times.append(fake_clock[0])
        bgm_calls.append((name, token))
        return VndbTitleSearchResult(
            results=[{"id": "13", "name": name, "name_cn": ""}],
            error=VndbSearchError.NONE,
        )

    fake_meta = _DualFakeMeta()
    svc = AutoMatchService(
        vndb_search_fn=_vndb_search,
        bangumi_search_fn=_bgm_search,
        read_options_fn=lambda: tuple(options_state),
        metadata_service=fake_meta,
        sleep_fn=_sleep,
        monotonic_fn=_monotonic,
        min_interval=1.0,
    )

    done = []
    svc.finished.connect(lambda: done.append(True))
    svc.enqueue_names(["CLANNAD", "PartialGame"])
    assert _wait_until(lambda: len(done) == 1)

    # 双源各请求之间间隔 >= 1.0 秒
    assert len(request_times) == 3  # CLANNAD(vndb+bgm) + PartialGame(vndb only)
    for prev_t, next_t in zip(request_times, request_times[1:]):
        assert next_t - prev_t >= 1.0 - 1e-6

    c1 = GameManager.get_game("CLANNAD")
    assert c1.vndb == "v4"
    assert c1.bangumi == "13"
    assert bgm_calls == [("CLANNAD", "secret-token")]

    # PartialGame 只补缺失的 vndb，不覆盖已有 bangumi="999"
    c2 = GameManager.get_game("PartialGame")
    assert c2.vndb == "v4"
    assert c2.bangumi == "999"
    assert fake_meta.fetch_calls[-1][1] == {"vndb": "v4", "bangumi": "999"}

    # 关闭 bangumi_enabled 后跳过 Bangumi 查询
    GameManager.add_game(str(exe), "NoBgmGame", config.NATIVE_PREFIX_NAME, "")
    options_state[1] = False
    bgm_calls.clear()
    done.clear()
    svc.enqueue_names(["NoBgmGame"])
    assert _wait_until(lambda: len(done) == 1)
    assert bgm_calls == []
    assert GameManager.get_game("NoBgmGame").vndb == "v4"
    assert GameManager.get_game("NoBgmGame").bangumi == ""


def test_duplicate_import_path_exists_queues_missing_metadata(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(AutoMatchService, "_instance", None)
    queued: list[list[str]] = []
    pulled: list[list[str]] = []

    class _SpyAutoMatch(QObject):
        progress = Signal(int, int)
        matched = Signal(str, str)
        skipped = Signal(str)
        finished = Signal()

        def enqueue_cards(self, items, *, save_local_meta=True, overwrite_vndb=False, overwrite_bangumi=None, pull_records=False):
            queued.append([c.name for c, _ in items])
            return len(queued[-1])

        def request_record_pull(self, names):
            pulled.append(list(names))

    monkeypatch.setattr(AutoMatchService, "get_instance", classmethod(lambda cls: _SpyAutoMatch()))
    SettingsManager().set(
        config.USER_CONF_METADATA,
        {
            config.USER_CONF_METADATA_VNDB_ENABLED: True,
            config.USER_CONF_METADATA_BANGUMI_ENABLED: True,
        },
    )

    lib = tmp_path / "dup_lib"
    g1 = lib / "MissingIds"
    g2 = lib / "CompleteIds"
    g1.mkdir(parents=True)
    g2.mkdir(parents=True)
    exe1 = g1 / "game.exe"
    exe2 = g2 / "game.exe"
    exe1.write_bytes(b"exe")
    exe2.write_bytes(b"exe")
    cover = tmp_path / "cover.jpg"
    cover.write_bytes(b"img")

    GameManager.add_game(str(exe1), "MissingIds", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("MissingIds", {"bangumi": "13"})  # 仅缺 vndb
    GameManager.add_game(str(exe2), "CompleteIds", config.NATIVE_PREFIX_NAME, "v4")
    GameManager.update_game("CompleteIds", {"bangumi": "14", "cover_path": str(cover)})

    # 1. BatchImportService 遇到 PATH_EXISTS
    cand1 = ImportCandidate(
        source_id="adhoc",
        source_type=SourceType.LOCAL_FOLDER,
        clean_name="MissingIds",
        root_dir=str(g1),
        executable_path=str(exe1),
    )
    cand2 = ImportCandidate(
        source_id="adhoc",
        source_type=SourceType.LOCAL_FOLDER,
        clean_name="CompleteIds",
        root_dir=str(g2),
        executable_path=str(exe2),
    )
    batch_svc = BatchImportService()
    batch_results = []
    batch_svc.importCompleted.connect(lambda res, _cancelled: batch_results.append(res))
    assert batch_svc.start_import(
        [(cand1, True), (cand2, True)],
        prefix_name=config.NATIVE_PREFIX_NAME,
        options=ImportOptions(auto_fetch_metadata=True),
    )
    assert _wait_until(lambda: len(batch_results) == 1)
    assert queued[-1] == ["MissingIds"]
    by_name = {item.game_name: item for item in batch_results[0].items}
    assert by_name["MissingIds"].status == ScanItemStatus.ALREADY_EXISTS
    assert "metadata completion" in by_name["MissingIds"].message
    assert by_name["CompleteIds"].status == ScanItemStatus.ALREADY_EXISTS
    assert "metadata completion" not in by_name["CompleteIds"].message
    # 重新导入时 ID 已齐全的游戏也要拉取
    assert pulled == [["MissingIds", "CompleteIds"]]

    # 2. SourceScanService 遇到 PATH_EXISTS
    queued.clear()
    src = GameSource(
        id="src-dup",
        name="Dup",
        path=str(lib),
        source_type=SourceType.LOCAL_FOLDER,
        default_prefix=config.NATIVE_PREFIX_NAME,
    )
    SourceRepository.upsert_source(src)
    scan_svc = SourceScanService()
    scan_results = []
    scan_svc.scanCompleted.connect(scan_results.append)
    scan_svc.scan_source(src, auto_import=True, default_options=ImportOptions(auto_fetch_metadata=True))
    assert _wait_until(lambda: len(scan_results) == 1)
    assert queued[-1] == ["MissingIds"]
    # 扫描命中的旧游戏不直接拉取
    assert pulled[-1] == []


def test_record_pull_requested_only_for_new_ids_or_explicit_names(qapp, tmp_path):
    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "Matched", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game(str(exe), "Unmatched", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("Unmatched", {"bangumi": "13"})
    GameManager.add_game(str(exe), "Imported", config.NATIVE_PREFIX_NAME, "v9")
    GameManager.add_game(str(exe), "NoId", config.NATIVE_PREFIX_NAME, "")

    def _search(name: str):
        if name != "Matched":
            return VndbTitleSearchResult(results=[], error=VndbSearchError.EMPTY)
        return VndbTitleSearchResult(
            results=[{"id": "v4", "title": name, "alttitle": "", "titles": []}],
            error=VndbSearchError.NONE,
        )

    svc = AutoMatchService(
        search_fn=_search,
        read_options_fn=lambda: (True, False, ""),
        metadata_service=_FakeMetadataService(),
        min_interval=0.0,
    )
    requested: list[list[str]] = []
    done = []
    svc.batchRecordsPullRequested.connect(requested.append)
    svc.finished.connect(lambda: done.append(True))

    cards = [(GameManager.get_game(n), "") for n in ("Matched", "Unmatched")]
    assert svc.enqueue_cards(cards, save_local_meta=False, pull_records=True) == 2
    svc.request_record_pull(["Imported", "NoId"])
    assert requested == []
    assert _wait_until(lambda: len(done) == 1)
    assert requested == [["Imported", "Matched"]]

    # 旧游戏再次扫描仍未匹配到新 ID 时不拉取
    assert svc.enqueue_cards([cards[1]], save_local_meta=False, pull_records=True) == 1
    assert _wait_until(lambda: len(done) == 2)
    assert len(requested) == 1

    # 空闲时立即触发
    svc.request_record_pull(["Imported"])
    assert requested[-1] == ["Imported"]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("秋之回忆：从今以后 FULL HD", ["秋之回忆：从今以后"]),
        ("LOVEPICAL POPPY CHT", ["LOVEPICAL POPPY"]),
        ("HENPRIVer1.0.2", ["HENPRI"]),
        ("任性highspec (土豆培根&弥生月汉化双版本）", ["任性highspec"]),
        ("《オーガストファンBOX》 简体中文汉化补丁 1.0.0.1001", ["オーガストファンBOX"]),
        ("CLANNAD", []),
        ("Steins;Gate 0", []),
        ("Game 2.0", []),
        ("FULL HD", []),
        ("[汉化]", []),
    ],
)
def test_build_search_queries(name, expected):
    assert build_search_queries(name) == [name, *expected]


def _run_single(name: str, search):
    GameManager.add_game("/tmp/none.exe", name, config.NATIVE_PREFIX_NAME, "")
    acquired: list[bool] = []

    class _Limiter:
        def acquire(self, _cancel_event=None) -> bool:
            acquired.append(True)
            return True

    svc = AutoMatchService(
        search_fn=search,
        read_options_fn=lambda: (True, False, ""),
        metadata_service=_FakeMetadataService(),
        sleep_fn=lambda _s: None,
        min_interval=0.0,
        max_retries=0,
        rate_limiter=_Limiter(),
    )
    finished: list[bool] = []
    svc.finished.connect(lambda: finished.append(True))
    svc.enqueue([AutoMatchTarget(name=name)])
    assert _wait_until(lambda: bool(finished))
    return GameManager.get_game(name), len(acquired)


def test_auto_match_retries_with_cleaned_title(qapp):
    queries: list[str] = []

    def _search(query: str) -> VndbTitleSearchResult:
        queries.append(query)
        if query == "Foo":
            return VndbTitleSearchResult(results=[{"id": "v9", "title": "Foo"}])
        return VndbTitleSearchResult(results=[], error=VndbSearchError.EMPTY)

    card, acquired = _run_single("Foo FULL HD", _search)
    assert queries == ["Foo FULL HD", "Foo"]
    assert card.vndb == "v9"
    assert acquired == 2


def test_auto_match_network_error_skips_cleaned_title(qapp):
    queries: list[str] = []

    def _search(query: str) -> VndbTitleSearchResult:
        queries.append(query)
        return VndbTitleSearchResult(results=[], error=VndbSearchError.NETWORK, message="timeout")

    card, _ = _run_single("Foo FULL HD", _search)
    assert queries == ["Foo FULL HD"]
    assert card.vndb == ""
