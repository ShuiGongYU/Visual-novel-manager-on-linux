import concurrent.futures
import hashlib
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Optional, Sequence
from urllib.parse import urlparse

import requests
from PySide6.QtCore import Signal

from core import config
from core.metadata.base import MetadataProvider
from core.metadata.matching import max_title_similarity
from core.metadata.merger import SUPPORTED_SOURCES, MetadataMerger
from core.metadata.models import MetadataHit, MetadataRecord
from core.metadata.providers.bangumi import BangumiProvider
from core.metadata.providers.vndb import VndbProvider
from core.metadata.providers.ymgal import YmgalProvider
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils
from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)


def _covers_dir() -> Path:
    return Path(SettingsManager().get(config.USER_CONF_COVERS_PATH, config.COVERS_DIR))


def _download_cover_image(
    url: str,
    prefix_id: str,
    timeout: float = 10.0,
) -> str:
    """下载封面图片到 covers_dir，失败时记日志并返回空串。"""
    clean_url = str(url or "").strip()
    if not clean_url:
        return ""
    try:
        covers_dir = _covers_dir()
        covers_dir.mkdir(parents=True, exist_ok=True)

        parsed_path = urlparse(clean_url).path
        ext = os.path.splitext(parsed_path)[1] or ".jpg"
        stem = Path(parsed_path).stem or hashlib.sha1(clean_url.encode("utf-8")).hexdigest()[:12]
        safe_prefix = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in (prefix_id or "meta"))
        target = covers_dir / f"{safe_prefix}-{stem}_p{ext}"

        if target.exists():
            return str(target)

        response = requests.get(clean_url, timeout=timeout)
        response.raise_for_status()
        target.write_bytes(response.content)
        return str(target)
    except Exception as exc:
        logger.error("[Metadata] 下载封面 %s 失败: %s", clean_url, exc)
        return ""


def _pick_best_hit(query: str, hits: list[MetadataHit]) -> Optional[MetadataHit]:
    if not hits:
        return None
    best_hit = hits[0]
    best_score = -1.0
    for hit in hits:
        score = max_title_similarity([query], hit.candidate_titles())
        if score > best_score:
            best_score = score
            best_hit = hit
    return best_hit


class MetadataAggregateWorker(ManagedThread):
    """并行查询启用的元数据源，带总超时、取消、相似度过滤与字段优先级合并。"""

    finished = Signal(str, object)

    def __init__(
        self,
        game_name: str,
        *,
        source_ids: Optional[dict[str, str]] = None,
        enabled_sources: Optional[Sequence[str]] = None,
        field_priorities: Optional[dict[str, list[str]]] = None,
        timeout_seconds: int = 10,
        current_cover_path: str = "",
        bangumi_token: str = "",
        providers: Optional[dict[str, MetadataProvider]] = None,
    ) -> None:
        super().__init__()
        self.game_name = str(game_name or "")
        self.source_ids = {k: str(v or "").strip() for k, v in (source_ids or {}).items()}
        self.enabled_sources = list(enabled_sources) if enabled_sources is not None else list(SUPPORTED_SOURCES)
        self.field_priorities = field_priorities
        self.timeout_seconds = max(1, int(timeout_seconds or 10))
        self.current_cover_path = str(current_cover_path or "")
        self.bangumi_token = str(bangumi_token or "")
        self._custom_providers = providers
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def _build_providers(self) -> dict[str, MetadataProvider]:
        if self._custom_providers is not None:
            return dict(self._custom_providers)
        return {
            "vndb": VndbProvider(timeout=float(self.timeout_seconds)),
            "bangumi": BangumiProvider(token=self.bangumi_token, timeout=float(self.timeout_seconds)),
            "ymgal": YmgalProvider(timeout=float(self.timeout_seconds)),
        }

    def _fetch_from_provider(self, source: str, provider: MetadataProvider) -> Optional[MetadataRecord]:
        if self._cancel_event.is_set():
            return None
        explicit_id = self.source_ids.get(source, "")
        if explicit_id:
            return provider.fetch(explicit_id)
        if not self.game_name.strip():
            return None
        hits = provider.search(self.game_name)
        if self._cancel_event.is_set() or not hits:
            return None
        best = _pick_best_hit(self.game_name, hits)
        if best is None or not best.id:
            return None
        return provider.fetch(best.id)

    def run(self) -> None:
        all_providers = self._build_providers()
        active = [
            src
            for src in self.enabled_sources
            if src in all_providers and (self.source_ids.get(src) or self.game_name.strip())
        ]
        if not active or self._cancel_event.is_set():
            if not self._cancel_event.is_set():
                self.finished.emit(self.game_name, None)
            return

        records: dict[str, MetadataRecord] = {}
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=len(active))
        try:
            future_to_src = {
                executor.submit(self._fetch_from_provider, src, all_providers[src]): src
                for src in active
            }
            pending = set(future_to_src.keys())
            deadline = time.monotonic() + float(self.timeout_seconds)

            while pending and not self._cancel_event.is_set():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                done, pending = concurrent.futures.wait(
                    pending,
                    timeout=min(0.1, remaining),
                    return_when=concurrent.futures.FIRST_COMPLETED,
                )
                for fut in done:
                    src = future_to_src[fut]
                    try:
                        rec = fut.result()
                        if rec is not None:
                            records[src] = rec
                    except Exception as exc:
                        logger.error("[Metadata] 数据源 '%s' 执行异常: %s", src, exc)

            if pending:
                slow = [future_to_src[f] for f in pending]
                logger.warning("[Metadata] 超时 (%ss) 丢弃慢源: %s", self.timeout_seconds, slow)
                for fut in pending:
                    fut.cancel()
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

        if self._cancel_event.is_set():
            return

        merged = MetadataMerger.merge(
            records,
            field_priorities=self.field_priorities,
            primary_order=active,
        )
        if merged is None:
            self.finished.emit(self.game_name, None)
            return

        cover_path = SystemUtils.get_cover_path(
            cover_path=self.current_cover_path,
            vndb_id=merged.source_ids.get("vndb", ""),
        )
        if not cover_path and not self._cancel_event.is_set():
            candidates = [merged.cover_url, *merged.alternate_cover_urls]
            prefix_id = merged.id or merged.source
            for url in candidates:
                if not url or self._cancel_event.is_set():
                    continue
                downloaded = _download_cover_image(url, prefix_id, timeout=float(self.timeout_seconds))
                if downloaded:
                    cover_path = downloaded
                    merged.cover_url = url
                    break

        if not self._cancel_event.is_set():
            self.finished.emit(self.game_name, {"record": merged, "cover_path": cover_path})


class MetadataSearchWorker(ManagedThread):
    """为名称自动补全提供 Bangumi / Ymgal 异步搜索与缩略图缓存。"""

    results_ready = Signal(str, list)

    def __init__(
        self,
        source: str,
        search_term: str,
        *,
        bangumi_token: str = "",
        timeout_seconds: int = 10,
    ) -> None:
        super().__init__()
        self.source = str(source or "").strip().lower()
        self.search_term = str(search_term or "")
        self.bangumi_token = str(bangumi_token or "")
        self.timeout_seconds = max(1, int(timeout_seconds or 10))
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        if self._cancel_event.is_set():
            return

        if self.source == "bangumi":
            provider: MetadataProvider = BangumiProvider(
                token=self.bangumi_token,
                timeout=float(self.timeout_seconds),
            )
        elif self.source == "ymgal":
            provider = YmgalProvider(timeout=float(self.timeout_seconds))
        else:
            self.results_ready.emit(self.search_term, [])
            return

        hits = provider.search(self.search_term)
        if self._cancel_event.is_set():
            return

        temp_dir = config.TEMP_COVERS
        temp_dir.mkdir(parents=True, exist_ok=True)
        items: list[dict[str, Any]] = []
        for hit in hits:
            if self._cancel_event.is_set():
                return
            local_temp_path = ""
            if hit.cover_url:
                ext = os.path.splitext(urlparse(hit.cover_url).path)[1] or ".jpg"
                target = temp_dir / f"{self.source}_{hit.id}{ext}"
                if target.exists():
                    local_temp_path = str(target)
                else:
                    try:
                        resp = requests.get(hit.cover_url, timeout=float(self.timeout_seconds))
                        resp.raise_for_status()
                        target.write_bytes(resp.content)
                        local_temp_path = str(target)
                    except Exception as exc:
                        logger.debug("[MetadataSearch] 下载缩略图失败 %s: %s", hit.cover_url, exc)
            items.append(
                {
                    "id": hit.id,
                    "title": hit.title,
                    "original_title": hit.original_title,
                    "cn_title": hit.cn_title,
                    "local_temp_path": local_temp_path,
                    "source": self.source,
                }
            )

        if not self._cancel_event.is_set():
            self.results_ready.emit(self.search_term, items)
