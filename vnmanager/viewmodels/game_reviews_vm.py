from __future__ import annotations

import logging
from typing import Any, Callable, Optional

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from core.game_manager import GameManager
from core.metadata.bangumi_reviews import (
    REVIEWS_PAGE_SIZE,
    ReviewsCacheStore,
    ReviewsPage,
    fetch_bangumi_comments,
    format_review_timestamp,
)
from core.metadata.id_parser import parse_bangumi_id, parse_vndb_id
from services.accounts.accounts_service import AccountsService
from services.metadata.reviews_service import ReviewAvatarCache, ReviewsFetchWorker

logger = logging.getLogger(__name__)


def _file_url(path: str) -> str:
    clean = str(path or "").strip()
    return QUrl.fromLocalFile(clean).toString() if clean else ""


class GameReviewsViewModel(QObject):
    """Bangumi 网友评论视图模型：24h 缓存、分页加载与并发切游戏防串扰。"""

    stateChanged = Signal()

    def __init__(
        self,
        *,
        cache_store: Optional[ReviewsCacheStore] = None,
        avatar_cache: Optional[ReviewAvatarCache] = None,
        fetch_fn: Callable[..., ReviewsPage] = fetch_bangumi_comments,
        token_provider: Optional[Callable[[], str]] = None,
        game_getter: Callable[[str], Any] = GameManager.get_game,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._cache = cache_store or ReviewsCacheStore()
        self._avatars = avatar_cache or ReviewAvatarCache(parent=self)
        self._fetch_fn = fetch_fn
        self._token_provider = token_provider or (lambda: AccountsService().metadata_bangumi_token())
        self._game_getter = game_getter

        self._game_name = ""
        self._bangumi_id = ""
        self._vndb_id = ""
        self._status = "idle"
        self._raw_items: list[dict[str, Any]] = []
        self._total = 0
        self._loading_more = False
        self._request_gen = 0
        self._worker: Optional[ReviewsFetchWorker] = None
        self._retired_workers: set[ReviewsFetchWorker] = set()
        self._avatar_paths: dict[str, str] = {}

        self._avatars.avatar_ready.connect(self._on_avatar_ready)

    def _get_items(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for entry in self._raw_items:
            avatar_url = str(entry.get("avatarUrl") or "")
            local = self._avatar_paths.get(avatar_url) or (
                self._avatars.cached_path(avatar_url) if avatar_url else ""
            )
            out.append(
                {
                    "id": str(entry.get("id") or ""),
                    "nickname": str(entry.get("nickname") or ""),
                    "avatar": _file_url(local) if local else "",
                    "rate": int(entry.get("rate") or 0),
                    "text": str(entry.get("text") or ""),
                    "updatedAt": format_review_timestamp(entry.get("updatedAtEpoch", 0)),
                }
            )
        return out

    def _get_has_more(self) -> bool:
        return bool(self._status == "ready" and len(self._raw_items) < self._total)

    def _get_vndb_url(self) -> str:
        return f"https://vndb.org/{self._vndb_id}" if self._vndb_id else ""

    def _get_bangumi_url(self) -> str:
        return f"https://bgm.tv/subject/{self._bangumi_id}" if self._bangumi_id else ""

    status = Property(str, lambda self: self._status, notify=stateChanged)
    items = Property("QVariantList", _get_items, notify=stateChanged)
    total = Property(int, lambda self: self._total, notify=stateChanged)
    hasMore = Property(bool, _get_has_more, notify=stateChanged)
    loadingMore = Property(bool, lambda self: self._loading_more, notify=stateChanged)
    vndbUrl = Property(str, _get_vndb_url, notify=stateChanged)
    bangumiUrl = Property(str, _get_bangumi_url, notify=stateChanged)

    def _cancel_worker(self) -> None:
        if self._worker is not None:
            self._worker.requestInterruption()
            self._retired_workers.add(self._worker)
            self._worker = None

    def _request_avatars_for(self, entries: list[dict[str, Any]]) -> None:
        for entry in entries:
            url = str(entry.get("avatarUrl") or "")
            if not url:
                continue
            hit = self._avatars.request(url)
            if hit:
                self._avatar_paths[url] = hit

    def _on_avatar_ready(self, url: str, local_path: str) -> None:
        if not local_path:
            return
        self._avatar_paths[url] = local_path
        if any(str(e.get("avatarUrl") or "") == url for e in self._raw_items):
            self.stateChanged.emit()

    @Slot(str)
    def open(self, game_name: str) -> None:
        clean = str(game_name or "").strip()
        if not clean:
            self.close()
            return

        card = self._game_getter(clean)
        bgm_id = parse_bangumi_id(card.bangumi) if card is not None else ""
        vndb_id = parse_vndb_id(card.vndb) if card is not None else ""

        # 同一游戏且状态有效时保持幂等
        if (
            clean == self._game_name
            and bgm_id == self._bangumi_id
            and vndb_id == self._vndb_id
            and self._status in ("loading", "ready", "empty", "unmatched", "login_required")
        ):
            return

        self._cancel_worker()
        self._request_gen += 1
        self._game_name = clean
        self._bangumi_id = bgm_id
        self._vndb_id = vndb_id
        self._raw_items = []
        self._total = 0
        self._loading_more = False

        if not bgm_id:
            self._status = "unmatched"
            self.stateChanged.emit()
            return

        cached = self._cache.load(bgm_id)
        if cached is not None:
            self._raw_items = list(cached.items)
            self._total = int(cached.total)
            self._status = "ready" if self._raw_items else "empty"
            self._request_avatars_for(self._raw_items)
            self.stateChanged.emit()
            return

        self._start_fetch(offset=0)

    @Slot()
    def close(self) -> None:
        self._cancel_worker()
        self._request_gen += 1
        self._game_name = ""
        self._bangumi_id = ""
        self._vndb_id = ""
        self._raw_items = []
        self._total = 0
        self._loading_more = False
        self._status = "idle"
        self.stateChanged.emit()

    @Slot()
    def loadMore(self) -> None:
        if not self._bangumi_id or self._loading_more or not self._get_has_more():
            return
        self._loading_more = True
        self.stateChanged.emit()
        self._start_fetch(offset=len(self._raw_items))

    @Slot()
    def retry(self) -> None:
        if not self._game_name:
            return
        if not self._bangumi_id:
            self.open(self._game_name)
            return
        self._raw_items = []
        self._total = 0
        self._loading_more = False
        self._start_fetch(offset=0)

    def _start_fetch(self, *, offset: int) -> None:
        self._cancel_worker()
        self._request_gen += 1
        gen = self._request_gen
        if offset == 0:
            self._status = "loading"
            self.stateChanged.emit()

        worker = ReviewsFetchWorker(
            self._bangumi_id,
            offset,
            gen,
            limit=REVIEWS_PAGE_SIZE,
            token_provider=self._token_provider,
            fetch_fn=self._fetch_fn,
        )
        self._worker = worker
        worker.completed.connect(
            lambda sid, off, g, page, w=worker: self._on_fetch_completed(w, sid, off, g, page)
        )
        worker.finished.connect(lambda w=worker: self._retired_workers.discard(w))
        worker.start()

    def _on_fetch_completed(
        self,
        worker: ReviewsFetchWorker,
        subject_id: str,
        offset: int,
        gen: int,
        page: Any,
    ) -> None:
        self._retired_workers.discard(worker)
        # 切换游戏或关闭后迟到的结果必须丢弃
        if gen != self._request_gen or subject_id != self._bangumi_id:
            return
        if self._worker is worker:
            self._worker = None
        self._loading_more = False

        if not isinstance(page, ReviewsPage):
            if offset == 0:
                self._status = "error"
            self.stateChanged.emit()
            return

        if page.status == "login_required":
            if offset == 0:
                self._status = "login_required"
            self.stateChanged.emit()
            return

        if page.status == "error":
            if offset == 0:
                self._status = "error"
            self.stateChanged.emit()
            return

        previous_count = len(self._raw_items)
        if offset == 0:
            self._raw_items = list(page.items)
        else:
            existing_ids = {str(e.get("id") or "") for e in self._raw_items}
            for item in page.items:
                if str(item.get("id") or "") not in existing_ids:
                    self._raw_items.append(item)
                    existing_ids.add(str(item.get("id") or ""))

        self._total = max(len(self._raw_items), int(page.total or 0))
        # 翻页没有新内容时视为到底，避免一直显示“加载更多”
        if offset and len(self._raw_items) == previous_count:
            self._total = previous_count
        self._status = "ready" if self._raw_items else "empty"
        try:
            self._cache.save(
                self._bangumi_id,
                ReviewsPage(items=self._raw_items, total=self._total, status="ok" if self._raw_items else "empty"),
            )
        except OSError as exc:
            logger.warning("写入评论缓存失败: %s", exc)
        self._request_avatars_for(page.items)
        self.stateChanged.emit()
