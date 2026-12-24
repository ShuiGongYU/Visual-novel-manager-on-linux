from __future__ import annotations

import hashlib
import logging
from collections import deque
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QObject, Signal

from core import config
from services.importing.asset_downloader import AssetDownloader
from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)

_DEFAULT_MAX_CONCURRENT = 4


class _AssetDownloadWorker(ManagedThread):
    """按需下载单张详情缓存图片（截图/角色头像）。"""

    completed = Signal(str, str)

    def __init__(
        self,
        url: str,
        category: str,
        cache_dir: Path,
        download_fn: Callable[..., str],
        timeout: int,
    ) -> None:
        super().__init__()
        self.url = url
        self.category = category
        self.cache_dir = cache_dir
        self._download_fn = download_fn
        self._timeout = timeout

    def run(self) -> None:
        if self.isInterruptionRequested():
            self.completed.emit(self.url, "")
            return
        local_path = self._download_fn(
            self.url,
            "asset",
            self.category,
            covers_dir=self.cache_dir,
            timeout=self._timeout,
        )
        self.completed.emit(self.url, local_path or "")


class DetailAssetCacheService(QObject):
    """截图与角色头像按需异步缓存服务，限制并发并复用 AssetDownloader 校验。"""

    _instance: Optional["DetailAssetCacheService"] = None

    asset_ready = Signal(str, str)
    asset_failed = Signal(str)

    @classmethod
    def get_instance(cls) -> "DetailAssetCacheService":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(
        self,
        parent: Optional[QObject] = None,
        *,
        base_dir: Optional[Path] = None,
        max_concurrent: int = _DEFAULT_MAX_CONCURRENT,
        timeout: int = 15,
        download_fn: Optional[Callable[..., str]] = None,
    ) -> None:
        super().__init__(parent)
        self._base_dir = Path(base_dir) if base_dir is not None else None
        self._max_concurrent = max(1, int(max_concurrent))
        self._timeout = max(1, int(timeout))
        self._download_fn = download_fn or AssetDownloader.download_image

        self._pending: deque[tuple[str, str]] = deque()
        self._inflight: dict[str, _AssetDownloadWorker] = {}
        self._queued_urls: set[str] = set()

    @property
    def base_dir(self) -> Path:
        return self._base_dir if self._base_dir is not None else config.DETAIL_ASSETS_DIR

    def _category_dir(self, category: str) -> Path:
        safe = "screenshots" if category == "screenshots" else "characters" if category == "characters" else "misc"
        return self.base_dir / safe

    def cached_path(self, url: str, category: str = "screenshots") -> str:
        """若 URL 已在本地缓存则返回路径，否则返回空串。"""
        clean_url = str(url or "").strip()
        if not clean_url:
            return ""
        target_dir = self._category_dir(category)
        if not target_dir.is_dir():
            return ""
        url_hash = hashlib.sha1(clean_url.encode("utf-8")).hexdigest()[:10]
        for candidate in target_dir.glob(f"*_{url_hash}.*"):
            if candidate.is_file():
                return str(candidate)
        return ""

    def request_asset(self, url: str, category: str = "screenshots") -> str:
        """请求缓存指定图片；已命中立即返回路径，否则异步排队下载并返回空串。"""
        clean_url = str(url or "").strip()
        if not clean_url:
            return ""

        existing = self.cached_path(clean_url, category)
        if existing:
            return existing

        if clean_url in self._inflight or clean_url in self._queued_urls:
            return ""

        self._pending.append((clean_url, category))
        self._queued_urls.add(clean_url)
        self._pump()
        return ""

    def cancel_all(self) -> None:
        self._pending.clear()
        self._queued_urls.clear()
        for worker in list(self._inflight.values()):
            worker.requestInterruption()

    def _pump(self) -> None:
        while len(self._inflight) < self._max_concurrent and self._pending:
            url, category = self._pending.popleft()
            self._queued_urls.discard(url)
            cache_dir = self._category_dir(category)
            worker = _AssetDownloadWorker(
                url=url,
                category=category,
                cache_dir=cache_dir,
                download_fn=self._download_fn,
                timeout=self._timeout,
            )
            self._inflight[url] = worker
            worker.completed.connect(lambda u, path, w=worker: self._on_completed(w, u, path))
            worker.start()

    def _on_completed(self, worker: _AssetDownloadWorker, url: str, local_path: str) -> None:
        if self._inflight.get(url) is worker:
            self._inflight.pop(url, None)
        if local_path:
            self.asset_ready.emit(url, local_path)
        else:
            self.asset_failed.emit(url)
        self._pump()
