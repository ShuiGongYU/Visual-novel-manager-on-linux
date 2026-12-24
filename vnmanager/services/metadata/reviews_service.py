from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QObject, Signal
import requests

from core import config
from core.metadata.bangumi_reviews import (
    REVIEWS_PAGE_SIZE,
    ReviewsPage,
    fetch_bangumi_comments,
    is_allowed_review_avatar_url,
)
from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)

_MAX_REVIEW_AVATAR_BYTES = 5 * 1024 * 1024
_ALLOWED_EXTS = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


class ReviewsFetchWorker(ManagedThread):
    """后台线程请求 Bangumi 评论页，避免阻塞主线程。"""

    completed = Signal(str, int, int, object)

    def __init__(
        self,
        subject_id: str,
        offset: int,
        request_gen: int,
        *,
        limit: int = REVIEWS_PAGE_SIZE,
        token_provider: Callable[[], str] = str,
        fetch_fn: Callable[..., ReviewsPage] = fetch_bangumi_comments,
    ) -> None:
        super().__init__()
        self.subject_id = subject_id
        self.offset = offset
        self.request_gen = request_gen
        self.limit = limit
        self._token_provider = token_provider
        self._fetch_fn = fetch_fn

    def run(self) -> None:
        if self.isInterruptionRequested():
            return
        # 取凭证可能触发联网续期，须留在后台线程
        token = str(self._token_provider() or "").strip()
        page = self._fetch_fn(
            self.subject_id,
            offset=self.offset,
            limit=self.limit,
            token=token,
        )
        if self.isInterruptionRequested():
            return
        self.completed.emit(self.subject_id, self.offset, self.request_gen, page)


def download_review_avatar(
    url: str,
    cache_dir: Path,
    *,
    timeout: float = 10.0,
) -> str:
    """校验域名白名单、MIME 与体积上限后缓存评论头像。"""
    clean_url = str(url or "").strip()
    if not is_allowed_review_avatar_url(clean_url):
        return ""
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(clean_url.encode("utf-8")).hexdigest()[:12]
    for existing in cache_dir.glob(f"{digest}.*"):
        if existing.is_file():
            return str(existing)

    response = None
    try:
        response = requests.get(
            clean_url,
            headers={"User-Agent": config.BANGUMI_USER_AGENT},
            timeout=timeout,
            stream=True,
        )
        response.raise_for_status()
        raw_ct = (response.headers or {}).get("Content-Type") or ""
        ct = str(raw_ct).split(";", 1)[0].strip().lower()
        ext = _ALLOWED_EXTS.get(ct)
        if not ext:
            return ""
        buf = bytearray()
        for chunk in response.iter_content(chunk_size=32768):
            if not chunk:
                continue
            buf.extend(chunk)
            if len(buf) > _MAX_REVIEW_AVATAR_BYTES:
                return ""
        if not buf:
            return ""
        target = cache_dir / f"{digest}{ext}"
        target.write_bytes(bytes(buf))
        return str(target)
    except Exception as exc:
        logger.debug("[Reviews] 下载评论头像失败: %s", type(exc).__name__)
        return ""
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass


class ReviewAvatarWorker(ManagedThread):
    """后台缓存单张评论头像。"""

    completed = Signal(str, str)

    def __init__(
        self,
        url: str,
        cache_dir: Path,
        *,
        download_fn: Callable[..., str] = download_review_avatar,
    ) -> None:
        super().__init__()
        self.url = url
        self.cache_dir = cache_dir
        self._download_fn = download_fn

    def run(self) -> None:
        if self.isInterruptionRequested():
            return
        local_path = self._download_fn(self.url, self.cache_dir)
        if self.isInterruptionRequested():
            return
        self.completed.emit(self.url, local_path or "")


class ReviewAvatarCache(QObject):
    """限制并发的评论头像本地缓存服务。"""

    avatar_ready = Signal(str, str)

    def __init__(
        self,
        *,
        cache_dir: Optional[Path] = None,
        max_concurrent: int = 4,
        download_fn: Callable[..., str] = download_review_avatar,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._cache_dir = Path(cache_dir) if cache_dir is not None else None
        self._max_concurrent = max(1, int(max_concurrent))
        self._download_fn = download_fn
        self._pending: list[str] = []
        self._queued: set[str] = set()
        self._inflight: dict[str, ReviewAvatarWorker] = {}

    @property
    def cache_dir(self) -> Path:
        return self._cache_dir if self._cache_dir is not None else (config.REVIEWS_CACHE_DIR / "avatars")

    def cached_path(self, url: str) -> str:
        clean_url = str(url or "").strip()
        if not is_allowed_review_avatar_url(clean_url):
            return ""
        target_dir = self.cache_dir
        if not target_dir.is_dir():
            return ""
        digest = hashlib.sha1(clean_url.encode("utf-8")).hexdigest()[:12]
        for candidate in target_dir.glob(f"{digest}.*"):
            if candidate.is_file():
                return str(candidate)
        return ""

    def request(self, url: str) -> str:
        clean_url = str(url or "").strip()
        if not is_allowed_review_avatar_url(clean_url):
            return ""
        hit = self.cached_path(clean_url)
        if hit:
            return hit
        if clean_url in self._inflight or clean_url in self._queued:
            return ""
        self._pending.append(clean_url)
        self._queued.add(clean_url)
        self._pump()
        return ""

    def cancel_all(self) -> None:
        self._pending.clear()
        self._queued.clear()
        for worker in list(self._inflight.values()):
            worker.requestInterruption()

    def _pump(self) -> None:
        while len(self._inflight) < self._max_concurrent and self._pending:
            url = self._pending.pop(0)
            self._queued.discard(url)
            worker = ReviewAvatarWorker(url, self.cache_dir, download_fn=self._download_fn)
            self._inflight[url] = worker
            worker.completed.connect(lambda u, path, w=worker: self._on_done(w, u, path))
            worker.start()

    def _on_done(self, worker: ReviewAvatarWorker, url: str, local_path: str) -> None:
        if self._inflight.get(url) is worker:
            self._inflight.pop(url, None)
        if local_path:
            self.avatar_ready.emit(url, local_path)
        self._pump()
