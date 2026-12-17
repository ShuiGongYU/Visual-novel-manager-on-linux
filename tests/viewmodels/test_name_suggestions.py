import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtTest import QTest

from core.steamgrid_manager import SteamGridDbManager
from viewmodels.name_suggestions import NameSuggestionProvider


def _wait_until(predicate, timeout_ms: int = 1500) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


class _FakeVndbSearchWorker(QObject):
    results_ready = Signal(str, list, bool)
    finished = Signal()

    def __init__(self, search_term: str):
        super().__init__()
        self.search_term = search_term
        self.cancelled = False
        self.started = False

    def cancel(self):
        self.cancelled = True

    def start(self):
        self.started = True


class _FakeSgdbWorker(QObject):
    results_ready = Signal(str, list)
    finished = Signal()

    def __init__(self, search_term: str):
        super().__init__()
        self.search_term = search_term
        self.cancelled = False
        self.started = False

    def cancel(self):
        self.cancelled = True

    def start(self):
        self.started = True


def test_vndb_min_length_debounce_cache_filter_and_stale_discard(
    qapp, tmp_path, monkeypatch
):
    workers: list[_FakeVndbSearchWorker] = []

    def _make_worker(term):
        w = _FakeVndbSearchWorker(term)
        workers.append(w)
        return w

    monkeypatch.setattr("viewmodels.name_suggestions.VndbSearchWorker", _make_worker)

    provider = NameSuggestionProvider(source="vndb")
    provider._timer.setInterval(40)

    # 非日文不足 3 字不触发
    provider.textEdited("ab")
    QTest.qWait(80)
    assert workers == []
    assert provider.results == []

    # 含日文 1 字即触发，且 500ms 语义防抖后仅发一次
    provider.textEdited("ク")
    assert len(workers) == 0
    assert _wait_until(lambda: len(workers) == 1)
    assert workers[0].search_term == "ク"
    assert provider.loading is True

    # 过期结果（term 与当前文本不一致）应更新缓存但不显示结果
    thumb = tmp_path / "v1.jpg"
    thumb.write_bytes(b"img")
    provider.textEdited("クラナド")
    workers[0].results_ready.emit(
        "ク",
        [{"id": "v1", "title": "クラナド", "local_temp_path": str(thumb)}],
        True,
    )
    assert provider.results == []

    # 第二次请求完成后，若 has_more=False 且为前缀扩展，直接本地过滤不新起 worker
    assert _wait_until(lambda: len(workers) == 2)
    workers[1].results_ready.emit(
        "クラナド",
        [
            {"id": "v1", "title": "クラナド", "local_temp_path": str(thumb)},
            {"id": "v2", "title": "クラナド Tomoyo", "local_temp_path": ""},
        ],
        False,
    )
    assert len(provider.results) == 2
    assert provider.results[0]["thumbUrl"].startswith("file://")
    assert provider.loading is False

    provider.textEdited("クラナド tom")
    assert len(workers) == 2
    assert [r["id"] for r in provider.results] == ["v2"]

    # 若 has_more=True，则不能只做本地过滤，必须重查
    provider.textEdited("Summer")
    assert _wait_until(lambda: len(workers) == 3)
    workers[2].results_ready.emit(
        "Summer",
        [{"id": "v10", "title": "Summer Pockets", "local_temp_path": ""}],
        True,
    )
    provider.textEdited("Summer P")
    assert _wait_until(lambda: len(workers) == 4)


def test_sgdb_min_length_missing_key_cache_filter_and_none_source(qapp, monkeypatch):
    workers: list[_FakeSgdbWorker] = []

    def _make_worker(term):
        w = _FakeSgdbWorker(term)
        workers.append(w)
        return w

    monkeypatch.setattr("viewmodels.name_suggestions.SgdbAutocompleteWorker", _make_worker)
    monkeypatch.setattr(SteamGridDbManager, "_get_api_key", staticmethod(lambda: ""))

    provider = NameSuggestionProvider(source="sgdb")
    provider._timer.setInterval(40)

    missing_calls = []
    provider.apiKeyMissing.connect(lambda: missing_calls.append(True))

    # SGDB 固定最少 3 字（即使包含日文）
    provider.textEdited("クラ")
    QTest.qWait(80)
    assert missing_calls == []
    assert workers == []

    # 无 API key 触发 apiKeyMissing 且不启动 worker
    provider.textEdited("Clannad")
    assert _wait_until(lambda: len(missing_calls) == 1)
    assert workers == []

    # 有 API key 后搜索并缓存过滤
    monkeypatch.setattr(SteamGridDbManager, "_get_api_key", staticmethod(lambda: "sgdb-key"))
    provider.textEdited("Summer")
    assert _wait_until(lambda: len(workers) == 1)
    workers[0].results_ready.emit(
        "Summer",
        [
            {"id": 100, "name": "Summer Pockets", "local_temp_path": ""},
            {"id": 101, "name": "Summer Time", "local_temp_path": ""},
        ],
    )
    assert len(provider.results) == 2

    provider.textEdited("Summer Poc")
    assert len(workers) == 1
    assert [r["id"] for r in provider.results] == ["100"]

    # source 为 none 时清空并不发起搜索
    provider.set_source("none")
    assert provider.results == []
    provider.textEdited("Clannad")
    QTest.qWait(80)
    assert len(workers) == 1
