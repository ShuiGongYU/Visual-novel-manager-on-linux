from __future__ import annotations

import threading
import time
from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication

from core.metadata.bangumi_reviews import (
    ReviewsCacheStore,
    ReviewsPage,
    fetch_bangumi_comments,
    is_allowed_review_avatar_url,
)
from core.model.game_card import GameCard
from services.metadata.reviews_service import ReviewAvatarCache
from viewmodels.game_reviews_vm import GameReviewsViewModel


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


class _FakeResp:
    def __init__(self, data, status_code: int = 200):
        self._data = data
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._data


def test_fetch_bangumi_comments_cases(monkeypatch):
    def _fake_ok(url, params=None, headers=None, timeout=10.0):
        return _FakeResp(
            {
                "total": 25,
                "data": [
                    {
                        "id": 101,
                        "user": {
                            "nickname": "Tester",
                            "avatar": {"small": "https://lain.bgm.tv/pic/user/s/000/1.jpg"},
                        },
                        "rate": 8,
                        "comment": "不错",
                        "updatedAt": 1700000000,
                    },
                    {
                        "id": 102,
                        "user": {
                            "nickname": "BadAvatar",
                            "avatar": {"small": "https://evil.example/x.jpg"},
                        },
                        "rate": None,
                        "comment": "一般",
                        "updatedAt": 1700000001,
                    },
                    "corrupt-entry",
                ],
            }
        )

    monkeypatch.setattr("core.metadata.bangumi_reviews.requests.get", _fake_ok)
    page = fetch_bangumi_comments("297264", offset=0, limit=10)
    assert page.status == "ok"
    assert page.total == 25
    assert len(page.items) == 2
    assert page.items[0]["nickname"] == "Tester"
    assert page.items[0]["avatarUrl"] == "https://lain.bgm.tv/pic/user/s/000/1.jpg"
    assert page.items[1]["avatarUrl"] == ""
    assert page.items[1]["rate"] == 0

    # 404 且未登录 -> login_required；已登录 -> error
    monkeypatch.setattr(
        "core.metadata.bangumi_reviews.requests.get",
        lambda *a, **kw: _FakeResp({}, status_code=404),
    )
    assert fetch_bangumi_comments("297264", token="").status == "login_required"
    assert fetch_bangumi_comments("297264", token="tok").status == "error"

    # 坏数据 / 非法 ID -> error
    monkeypatch.setattr(
        "core.metadata.bangumi_reviews.requests.get",
        lambda *a, **kw: _FakeResp(["not-a-dict"]),
    )
    assert fetch_bangumi_comments("297264").status == "error"
    assert fetch_bangumi_comments("../bad").status == "error"

    assert is_allowed_review_avatar_url("https://lain.bgm.tv/a.jpg") is True
    assert is_allowed_review_avatar_url("https://evil.example/a.jpg") is False
    assert is_allowed_review_avatar_url("file:///etc/passwd") is False


def test_reviews_cache_store_ttl_and_corruption(tmp_path):
    now = [1000.0]
    store = ReviewsCacheStore(base_dir=tmp_path / "cache", ttl_seconds=24 * 3600, clock_fn=lambda: now[0])
    page = ReviewsPage(
        items=[{"id": "1", "nickname": "A", "avatarUrl": "", "rate": 9, "text": "好", "updatedAtEpoch": 1700000000}],
        total=1,
        status="ok",
    )
    store.save("297264", page)
    assert store.load("297264") is not None

    # 超过 24 小时视为过期
    now[0] += 24 * 3600 + 1
    assert store.load("297264") is None

    # 损坏文件返回 None
    (store.base_dir / "999.json").write_text("{bad", encoding="utf-8")
    assert store.load("999") is None
    assert store.load("../evil") is None


def test_game_reviews_vm_open_pagination_cache_and_stale_discard(qapp, tmp_path):
    games = {
        "ATRI": GameCard(name="ATRI", path="/a.exe", prefix="p", vndb="v27448", bangumi="297264"),
        "NoBgm": GameCard(name="NoBgm", path="/b.exe", prefix="p", vndb="v123", bangumi=""),
        "Other": GameCard(name="Other", path="/c.exe", prefix="p", vndb="v456", bangumi="111"),
    }
    cache = ReviewsCacheStore(base_dir=tmp_path / "reviews")
    avatars = ReviewAvatarCache(cache_dir=tmp_path / "avatars", download_fn=lambda u, d: "")

    calls: list[tuple[str, int]] = []

    def _fake_fetch(sid, *, offset=0, limit=10, token=""):
        calls.append((sid, offset))
        if sid == "297264":
            if offset == 0:
                return ReviewsPage(
                    items=[{"id": "1", "nickname": "U1", "avatarUrl": "", "rate": 8, "text": "p1", "updatedAtEpoch": 1700000000}],
                    total=2,
                    status="ok",
                )
            return ReviewsPage(
                items=[{"id": "2", "nickname": "U2", "avatarUrl": "", "rate": 9, "text": "p2", "updatedAtEpoch": 1700000001}],
                total=2,
                status="ok",
            )
        time.sleep(0.08)
        return ReviewsPage(
            items=[{"id": "9", "nickname": "Late", "avatarUrl": "", "rate": 5, "text": "late", "updatedAtEpoch": 1700000002}],
            total=1,
            status="ok",
        )

    vm = GameReviewsViewModel(
        cache_store=cache,
        avatar_cache=avatars,
        fetch_fn=_fake_fetch,
        token_provider=lambda: "",
        game_getter=lambda name: games.get(name),
    )

    # 未匹配 Bangumi -> unmatched 且保留 VNDB 链接
    vm.open("NoBgm")
    assert vm.status == "unmatched"
    assert vm.vndbUrl == "https://vndb.org/v123"
    assert vm.bangumiUrl == ""

    # 正常加载首页与幂等 open
    vm.open("ATRI")
    assert _wait_until(lambda: vm.status == "ready")
    assert len(vm.items) == 1
    assert vm.hasMore is True
    vm.open("ATRI")
    assert len(calls) == 1

    # 分页加载更多
    vm.loadMore()
    assert _wait_until(lambda: len(vm.items) == 2 and not vm.loadingMore)
    assert vm.hasMore is False

    # 并发切换游戏：先开 Other（慢），立刻切回 ATRI（命中缓存）
    vm.open("Other")
    vm.open("ATRI")
    assert vm.status == "ready"
    assert len(vm.items) == 2
    time.sleep(0.12)
    QCoreApplication.processEvents()
    assert all(item["nickname"] != "Late" for item in vm.items)

    vm.close()
    assert vm.status == "idle"


def test_reviews_token_is_read_off_main_thread_and_empty_page_ends_paging(qapp, tmp_path):
    main_thread = threading.get_ident()
    token_threads = []

    def _token():
        token_threads.append(threading.get_ident())
        return "tok"

    def _fetch(_sid, *, offset=0, limit=10, token=""):
        assert token == "tok"
        if offset:
            return ReviewsPage(status="empty")
        return ReviewsPage(items=[{"id": "1", "text": "a"}], total=5, status="ok")

    vm = GameReviewsViewModel(
        cache_store=ReviewsCacheStore(tmp_path),
        fetch_fn=_fetch,
        token_provider=_token,
        game_getter=lambda _n: SimpleNamespace(bangumi="1", vndb=""),
    )
    vm.open("Demo")
    assert _wait_until(lambda: vm.status == "ready")
    assert vm.hasMore is True
    vm.loadMore()
    assert _wait_until(lambda: not vm.loadingMore)
    assert vm.hasMore is False
    assert token_threads and main_thread not in token_threads
