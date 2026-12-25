import concurrent.futures
import hashlib
import logging
import os
import threading
from pathlib import Path
from typing import Any, Optional, Sequence
from urllib.parse import urlparse

import requests
from PySide6.QtCore import Signal

from core import config
from core.metadata.auto_match import (
    AUTO_MATCH_THRESHOLD,
    TitleSearchError,
    pick_confident_match,
)
from core.metadata.base import MetadataProvider
from core.metadata.detail import DetailImage, GameDetail
from core.metadata.matching import max_title_similarity, normalize_title
from core.metadata.merger import SUPPORTED_SOURCES, MetadataMerger
from core.metadata.models import MetadataHit, MetadataRecord
from core.metadata.providers.bangumi import BangumiProvider
from core.metadata.providers.vndb import VndbProvider
from core.metadata.providers.ymgal import YmgalProvider
from core.metadata.rate_limiter import SlidingWindowRateLimiter
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils
from services.accounts.accounts_service import AccountsService
from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)

_STEAM_HERO_URL = "https://cdn.akamai.steamstatic.com/steam/apps/{steam_id}/library_hero.jpg"


def _banners_dir() -> Path:
    return config.DETAIL_ASSETS_DIR / "banners"


def _resolve_banner(
    detail: GameDetail,
    game_name: str,
    *,
    timeout: float = 10.0,
    download_fn=None,
) -> DetailImage:
    """按 Steam library_hero -> 首张非敏感 VNDB 截图顺序下载横幅。"""
    if download_fn is None:
        from services.importing.asset_downloader import AssetDownloader

        downloader = AssetDownloader.download_image
    else:
        downloader = download_fn
    candidates: list[str] = []
    if detail.steam_id:
        candidates.append(_STEAM_HERO_URL.format(steam_id=detail.steam_id))
    for sc in detail.screenshots:
        if not sc.sensitive and sc.url:
            candidates.append(sc.url)
            break

    banner_dir = _banners_dir()
    for url in candidates:
        local_path = downloader(
            url,
            game_name or "game",
            "banner",
            covers_dir=banner_dir,
            timeout=max(1, int(timeout)),
        )
        if local_path:
            return DetailImage(url=url, local_path=local_path, sensitive=False)
    return DetailImage()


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


def _build_search_terms(
    search_title: str,
    game_name: str,
    records: dict[str, MetadataRecord],
    max_terms: int = 3,
) -> list[str]:
    """收集去重后的最多 3 个自动匹配搜索词。"""
    candidates: list[str] = []
    if str(search_title or "").strip():
        candidates.append(str(search_title).strip())
    for rec in records.values():
        for val in (rec.original_title, rec.cn_title, rec.title):
            clean = str(val or "").strip()
            if clean:
                candidates.append(clean)
    if not candidates and str(game_name or "").strip():
        candidates.append(str(game_name).strip())

    seen: set[str] = set()
    terms: list[str] = []
    for item in candidates:
        key = normalize_title(item)
        if not key or key in seen:
            continue
        seen.add(key)
        terms.append(item)
        if len(terms) >= max_terms:
            break
    return terms


def _hit_to_match_entry(hit: MetadataHit) -> dict[str, Any]:
    return {
        "id": hit.id,
        "title": hit.title,
        "alttitle": hit.original_title,
        "name": hit.original_title or hit.title,
        "name_cn": hit.cn_title,
    }


def _search_provider_entries(
    source: str,
    provider: MetadataProvider,
    term: str,
) -> tuple[list[dict[str, Any]], str]:
    """搜索单个源并返回 (条目列表, 错误码：'' | 'search_error' | 'rate_limited')。"""
    try:
        if source == "bangumi" and hasattr(provider, "search_subject_titles"):
            res = provider.search_subject_titles(term)
            if res.error == TitleSearchError.RATE_LIMITED:
                return [], "rate_limited"
            if res.error == TitleSearchError.NETWORK:
                return [], "search_error"
            return list(res.results or []), ""
        # search 会吞掉网络异常，这里需要区分失败与无结果
        search = getattr(provider, "search_or_raise", provider.search)
        return [_hit_to_match_entry(h) for h in search(term)], ""
    except Exception as exc:
        logger.warning("[Metadata] 自动匹配搜索源 '%s' 词 '%s' 异常: %s", source, term, exc)
        status = getattr(getattr(exc, "response", None), "status_code", None)
        return [], "rate_limited" if status == 429 else "search_error"


class MetadataAggregateWorker(ManagedThread):
    """并行查询启用的元数据源，支持两阶段高置信度补匹配、取消与字段优先级合并。"""

    finished = Signal(str, object)

    def __init__(
        self,
        game_name: str,
        *,
        source_ids: Optional[dict[str, str]] = None,
        enabled_sources: Optional[Sequence[str]] = None,
        timeout_seconds: int = 10,
        current_cover_path: str = "",
        providers: Optional[dict[str, MetadataProvider]] = None,
        skip_similarity_filter: bool = False,
        existing_detail: Optional[GameDetail] = None,
        language: str = "",
        rate_limiter: Optional[SlidingWindowRateLimiter] = None,
        banner_download_fn=None,
        search_title: str = "",
        locked_sources: Optional[Sequence[str]] = None,
        excluded_ids: Optional[dict[str, str]] = None,
        cover_locked: bool = False,
        banner_locked: bool = False,
        auto_match_missing: bool = False,
        preferred_cover_source: str = "",
        preferred_cover_only: bool = False,
        replace_cover: bool = False,
        match_threshold: float = AUTO_MATCH_THRESHOLD,
    ) -> None:
        super().__init__()
        self.game_name = str(game_name or "")
        self.source_ids = {k: str(v or "").strip() for k, v in (source_ids or {}).items()}
        self.enabled_sources = list(enabled_sources) if enabled_sources is not None else list(SUPPORTED_SOURCES)
        self.timeout_seconds = max(1, int(timeout_seconds or 10))
        self.current_cover_path = str(current_cover_path or "")
        self._custom_providers = providers
        self.skip_similarity_filter = bool(skip_similarity_filter)
        self.existing_detail = existing_detail
        self.language = str(language or "")
        self._rate_limiter = rate_limiter
        self._banner_download_fn = banner_download_fn
        self.search_title = str(search_title or "").strip()
        self.locked_sources = {str(s or "").strip().lower() for s in (locked_sources or ()) if str(s or "").strip()}
        self.excluded_ids = {
            str(k or "").strip().lower(): str(v or "").strip()
            for k, v in (excluded_ids or {}).items()
            if str(v or "").strip()
        }
        self.cover_locked = bool(cover_locked)
        self.banner_locked = bool(banner_locked)
        self.auto_match_missing = bool(auto_match_missing)
        self.preferred_cover_source = str(preferred_cover_source or "").strip().lower()
        self.preferred_cover_only = bool(preferred_cover_only)
        self.replace_cover = bool(replace_cover)
        self.match_threshold = float(match_threshold)
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def _build_providers(self) -> dict[str, MetadataProvider]:
        if self._custom_providers is not None:
            return dict(self._custom_providers)
        bangumi_token = (
            AccountsService().metadata_bangumi_token() if "bangumi" in self.enabled_sources else ""
        )
        return {
            "vndb": VndbProvider(
                timeout=float(self.timeout_seconds),
                rate_limiter=self._rate_limiter,
            ),
            "bangumi": BangumiProvider(token=bangumi_token, timeout=float(self.timeout_seconds)),
            "ymgal": YmgalProvider(timeout=float(self.timeout_seconds)),
        }

    def _fetch_by_id(
        self,
        provider: MetadataProvider,
        item_id: str,
    ) -> Optional[MetadataRecord]:
        if isinstance(provider, VndbProvider):
            return provider.fetch(item_id, cancel_event=self._cancel_event)
        return provider.fetch(item_id)

    def _fetch_from_provider(self, source: str, provider: MetadataProvider) -> Optional[MetadataRecord]:
        if self._cancel_event.is_set():
            return None
        explicit_id = self.source_ids.get(source, "")
        if explicit_id:
            return self._fetch_by_id(provider, explicit_id)
        if not self.game_name.strip():
            return None
        hits = provider.search(self.game_name)
        if self._cancel_event.is_set() or not hits:
            return None
        best = _pick_best_hit(self.game_name, hits)
        if best is None or not best.id:
            return None
        return self._fetch_by_id(provider, best.id)

    def _run_parallel_fetch(
        self,
        targets: list[str],
        all_providers: dict[str, MetadataProvider],
        fetcher,
    ) -> dict[str, MetadataRecord]:
        if not targets or self._cancel_event.is_set():
            return {}
        records: dict[str, MetadataRecord] = {}
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=len(targets))
        try:
            future_to_src = {
                executor.submit(fetcher, src, all_providers[src]): src
                for src in targets
            }
            pending = set(future_to_src.keys())
            # timeout_seconds 仅作单次请求超时；限速等待与次要请求不触发整源丢弃
            while pending and not self._cancel_event.is_set():
                done, pending = concurrent.futures.wait(
                    pending,
                    timeout=0.1,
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
            if self._cancel_event.is_set() and pending:
                for fut in pending:
                    fut.cancel()
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        return records

    def _auto_match_and_fetch(
        self,
        source: str,
        provider: MetadataProvider,
        search_terms: list[str],
    ) -> tuple[Optional[MetadataRecord], str]:
        excluded = self.excluded_ids.get(source, "")
        last_error = ""
        for term in search_terms:
            if self._cancel_event.is_set():
                return None, ""
            entries, err = _search_provider_entries(source, provider, term)
            if err:
                last_error = err
                continue
            if excluded:
                entries = [e for e in entries if str(e.get("id") or "").strip() != excluded]
            if not entries:
                continue
            match = pick_confident_match(term, entries, threshold=self.match_threshold)
            if match.matched_id:
                rec = self._fetch_by_id(provider, match.matched_id)
                if rec is not None:
                    return rec, ""
                return None, "search_error"
        return None, last_error or "no_match"

    def run(self) -> None:
        all_providers = self._build_providers()
        if self._cancel_event.is_set():
            return

        unmatched_sources: list[dict[str, str]] = []
        if self.auto_match_missing:
            # 阶段一：并行抓取所有已有明确 ID 的来源
            explicit_sources = [
                src for src in self.enabled_sources
                if src in all_providers and self.source_ids.get(src)
            ]
            records = self._run_parallel_fetch(
                explicit_sources,
                all_providers,
                lambda src, prov: self._fetch_by_id(prov, self.source_ids[src]),
            )
            if self._cancel_event.is_set():
                return

            # 阶段二：仅对启用的、未锁定的、无 ID 的来源做高置信度自动匹配
            missing_sources = [
                src for src in self.enabled_sources
                if src in all_providers
                and not self.source_ids.get(src)
                and src not in self.locked_sources
            ]
            if missing_sources:
                terms = _build_search_terms(self.search_title, self.game_name, records, max_terms=3)
                if terms:
                    for src in missing_sources:
                        if self._cancel_event.is_set():
                            return
                        rec, reason = self._auto_match_and_fetch(src, all_providers[src], terms)
                        if rec is not None:
                            records[src] = rec
                        elif reason:
                            unmatched_sources.append({"source": src, "reason": reason})
                else:
                    for src in missing_sources:
                        unmatched_sources.append({"source": src, "reason": "no_match"})
            active = explicit_sources + [src for src in missing_sources if src in records]
        else:
            active = [
                src
                for src in self.enabled_sources
                if src in all_providers and (self.source_ids.get(src) or self.game_name.strip())
            ]
            if not active:
                self.finished.emit(self.game_name, None)
                return
            records = self._run_parallel_fetch(active, all_providers, self._fetch_from_provider)

        if self._cancel_event.is_set():
            return

        merged = MetadataMerger.merge(
            records,
            primary_order=active or list(SUPPORTED_SOURCES),
            skip_similarity_filter=self.skip_similarity_filter,
            existing_detail=self.existing_detail,
            language=self.language,
        )
        if merged is None:
            self.finished.emit(
                self.game_name,
                {"record": None, "cover_path": "", "detail": None, "unmatched_sources": unmatched_sources},
            )
            return

        if merged.detail is not None and not self.banner_locked and not self._cancel_event.is_set():
            banner = _resolve_banner(
                merged.detail,
                self.game_name,
                timeout=float(self.timeout_seconds),
                download_fn=self._banner_download_fn,
            )
            if banner.local_path:
                merged.detail.banner = banner

        cover_path = ""
        if not self.cover_locked:
            # 按 VNDB ID 命中的旧文件可能是用户自选图，要求替换时不能当作来源封面
            if not self.replace_cover:
                cover_path = SystemUtils.get_cover_path(
                    cover_path=self.current_cover_path,
                    vndb_id=merged.source_ids.get("vndb", ""),
                )
            if not cover_path and not self._cancel_event.is_set():
                candidates: list[str] = []
                if self.preferred_cover_source:
                    pref_rec = records.get(self.preferred_cover_source)
                    if pref_rec and pref_rec.cover_url:
                        candidates.append(pref_rec.cover_url)
                    elif merged.detail and isinstance(merged.detail.source_values, dict):
                        sv_cover = merged.detail.source_values.get("cover")
                        if isinstance(sv_cover, dict):
                            url = str(sv_cover.get(self.preferred_cover_source) or "").strip()
                            if url:
                                candidates.append(url)
                if not self.preferred_cover_only:
                    for url in (merged.cover_url, *merged.alternate_cover_urls):
                        if url and url not in candidates:
                            candidates.append(url)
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
            self.finished.emit(
                self.game_name,
                {
                    "record": merged,
                    "cover_path": cover_path,
                    "detail": merged.detail,
                    "unmatched_sources": unmatched_sources,
                },
            )


class MetadataSearchWorker(ManagedThread):
    """为名称自动补全提供 Bangumi / Ymgal 异步搜索与缩略图缓存。"""

    results_ready = Signal(str, list)

    def __init__(
        self,
        source: str,
        search_term: str,
        *,
        timeout_seconds: int = 10,
    ) -> None:
        super().__init__()
        self.source = str(source or "").strip().lower()
        self.search_term = str(search_term or "")
        self.timeout_seconds = max(1, int(timeout_seconds or 10))
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        if self._cancel_event.is_set():
            return

        if self.source == "bangumi":
            provider: MetadataProvider = BangumiProvider(
                token=AccountsService().metadata_bangumi_token(),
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
