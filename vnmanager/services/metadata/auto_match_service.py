from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional

from PySide6.QtCore import QObject, Signal, Slot

from core import config
from core.game_manager import GameManager
from core.importing.name_extractor import NameExtractor
from core.metadata.auto_match import (
    MatchResult,
    TitleSearchError,
    TitleSearchResult,
    pick_confident_match,
)
from core.metadata.detail_store import DetailStore
from core.metadata.matching import normalize_title
from core.metadata.providers.bangumi import BangumiProvider
from core.metadata.rate_limiter import SlidingWindowRateLimiter, get_vndb_rate_limiter
from core.model.game_card import GameCard
from core.settings_manager import SettingsManager
from core.vndb_manager import VndbManager
from services.accounts.accounts_service import AccountsService
from services.game_metadata_service import GameMetadataService
from services.managed_thread import ManagedThread
from services.metadata.local_meta_sync import connect_local_meta_sync
from services.settings_service import SettingsService

logger = logging.getLogger(__name__)

_DEFAULT_MIN_INTERVAL = 1.0
_DEFAULT_MAX_RETRIES = 2
_DEFAULT_BACKOFF_BASE = 1.0

# 标题末尾的汉化、版本与画质标注；两段式数字可能属于标题（如 2.0），不处理
_RELEASE_SUFFIX_RE = re.compile(
    r"""(?:
        [(（\[【][^()（）\[\]【】]*[汉漢]化[^()（）\[\]【】]*[)）\]】]
        | \s(?:AI)?(?:[简簡繁][体體])?(?:中文)?(?:[汉漢]化)(?:版|[补補]丁)?
        | \s(?:CHS|CHT)
        | \s(?:FULL\s?HD|FHD)
        | \sDL版(?:[&＆]特典)?
        | ver\.?\s?\d+(?:\.\d+)+
        | \sv?\d+(?:\.\d+){2,}
    )\s*$""",
    re.IGNORECASE | re.VERBOSE,
)


def build_search_queries(name: str) -> list[str]:
    """返回依次尝试的搜索词：原名，以及去除发布标注后的名称（若不同）。"""
    raw = str(name or "").strip()
    cleaned = raw
    while (stripped := _RELEASE_SUFFIX_RE.sub("", cleaned).strip()) and stripped != cleaned:
        cleaned = stripped
    cleaned = NameExtractor.extract(cleaned)
    if cleaned.startswith("《") and cleaned.endswith("》"):
        cleaned = cleaned[1:-1].strip()
    if not normalize_title(cleaned) or normalize_title(cleaned) == normalize_title(raw):
        return [raw]
    return [raw, cleaned]


@dataclass(frozen=True)
class AutoMatchTarget:
    """待自动匹配的游戏条目。"""

    name: str
    root_dir: str = ""
    save_local_meta: bool = True
    overwrite_vndb: bool = False
    overwrite_bangumi: bool = False
    fetch_only: bool = False
    source_filter: str = ""


class _AutoMatchWorker(ManagedThread):
    """在后台串行执行限速 VNDB/Bangumi 查询与高置信度匹配的工作线程。"""

    item_matched = Signal(str, str, str, str, bool, bool, bool, str)
    item_skipped = Signal(str, str)
    batch_finished = Signal()

    def __init__(
        self,
        *,
        vndb_search_fn: Callable[[str], TitleSearchResult],
        bangumi_search_fn: Callable[[str, str], TitleSearchResult],
        match_fn: Callable[[str, list[dict]], MatchResult],
        read_options_fn: Callable[[], tuple[bool, bool, str]],
        sleep_fn: Callable[[float], None],
        monotonic_fn: Callable[[], float],
        min_interval: float,
        max_retries: int,
        backoff_base: float,
        rate_limiter: Optional[SlidingWindowRateLimiter] = None,
    ) -> None:
        super().__init__()
        self._vndb_search_fn = vndb_search_fn
        self._bangumi_search_fn = bangumi_search_fn
        self._match_fn = match_fn
        self._read_options_fn = read_options_fn
        self._sleep_fn = sleep_fn
        self._monotonic_fn = monotonic_fn
        self._min_interval = max(0.0, float(min_interval))
        self._max_retries = max(0, int(max_retries))
        self._backoff_base = max(0.0, float(backoff_base))
        self._rate_limiter = rate_limiter

        self._lock = threading.Lock()
        self._queue: deque[AutoMatchTarget] = deque()
        self._queued_names: set[str] = set()
        self._last_request_at: Optional[float] = None
        self._cancel_event = threading.Event()

    def enqueue(self, targets: Iterable[AutoMatchTarget]) -> int:
        added = 0
        with self._lock:
            for item in targets:
                clean_name = str(item.name or "").strip()
                if not clean_name or clean_name in self._queued_names:
                    continue
                self._queue.append(
                    AutoMatchTarget(
                        name=clean_name,
                        root_dir=str(item.root_dir or ""),
                        save_local_meta=bool(item.save_local_meta),
                        overwrite_vndb=bool(item.overwrite_vndb),
                        overwrite_bangumi=bool(item.overwrite_bangumi),
                        fetch_only=bool(item.fetch_only),
                        source_filter=str(item.source_filter or "").strip().lower(),
                    )
                )
                self._queued_names.add(clean_name)
                added += 1
        return added

    def cancel(self) -> None:
        self._cancel_event.set()
        self.requestInterruption()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set() or self.isInterruptionRequested()

    def _interruptible_sleep(self, seconds: float) -> bool:
        """可中断睡眠；若期间被取消返回 False。"""
        remaining = max(0.0, float(seconds))
        if remaining <= 0.0:
            return not self.is_cancelled()
        step = 0.05
        while remaining > 0.0:
            if self.is_cancelled():
                return False
            chunk = min(step, remaining)
            self._sleep_fn(chunk)
            remaining -= chunk
        return not self.is_cancelled()

    def _wait_rate_limit(self) -> bool:
        if self._last_request_at is None or self._min_interval <= 0.0:
            return not self.is_cancelled()
        elapsed = self._monotonic_fn() - self._last_request_at
        wait_for = self._min_interval - elapsed
        if wait_for > 0.0:
            return self._interruptible_sleep(wait_for)
        return not self.is_cancelled()

    def _search_with_retry(
        self,
        search_call: Callable[[str], TitleSearchResult],
        name: str,
        source_label: str,
    ) -> TitleSearchResult:
        attempt = 0
        while True:
            if not self._wait_rate_limit():
                return TitleSearchResult(results=[], error=TitleSearchError.EMPTY, message="cancelled")

            self._last_request_at = self._monotonic_fn()
            res = search_call(name)
            if res.error not in (TitleSearchError.RATE_LIMITED, TitleSearchError.NETWORK):
                return res

            if attempt >= self._max_retries:
                logger.warning(
                    "%s 自动匹配 '%s' 连续失败 (%s: %s)，放弃并留空",
                    source_label,
                    name,
                    res.error,
                    res.message,
                )
                return res

            backoff = self._backoff_base * (2 ** attempt)
            attempt += 1
            logger.info(
                "%s 自动匹配 '%s' 遇到 %s，%.1fs 后第 %d 次重试",
                source_label,
                name,
                res.error,
                backoff,
                attempt,
            )
            if not self._interruptible_sleep(backoff):
                return TitleSearchResult(results=[], error=TitleSearchError.EMPTY, message="cancelled")

    def _match_single_source(
        self,
        search_call: Callable[[str], TitleSearchResult],
        name: str,
        source_label: str,
        rate_limiter: Optional[SlidingWindowRateLimiter] = None,
    ) -> tuple[str, str]:
        reason = str(TitleSearchError.EMPTY)
        for query in build_search_queries(name):
            if rate_limiter is not None and not rate_limiter.acquire(self._cancel_event):
                return "", "cancelled"
            matched_id, reason = self._match_query(search_call, query, source_label)
            if matched_id or reason in (
                "cancelled",
                TitleSearchError.NETWORK,
                TitleSearchError.RATE_LIMITED,
            ):
                return matched_id, reason
        return "", reason

    def _match_query(
        self,
        search_call: Callable[[str], TitleSearchResult],
        name: str,
        source_label: str,
    ) -> tuple[str, str]:
        search_res = self._search_with_retry(search_call, name, source_label)
        if self.is_cancelled():
            return "", "cancelled"
        if search_res.error != TitleSearchError.NONE:
            logger.info("%s 自动匹配跳过 '%s': %s", source_label, name, search_res.error)
            return "", str(search_res.error)
        match = self._match_fn(name, search_res.results)
        if match.vndb_id:
            logger.info(
                "%s 自动匹配命中 '%s' -> %s (score=%.3f)",
                source_label,
                name,
                match.vndb_id,
                match.score,
            )
            return match.vndb_id, "matched"
        logger.info(
            "%s 自动匹配未通过阈值 '%s': reason=%s, score=%.3f",
            source_label,
            name,
            match.reason,
            match.score,
        )
        return "", match.reason

    def run(self) -> None:
        try:
            while not self.is_cancelled():
                with self._lock:
                    if not self._queue:
                        break
                    target = self._queue.popleft()
                    self._queued_names.discard(target.name)

                if self.is_cancelled():
                    break

                card = GameManager.get_game(target.name)
                sf = target.source_filter
                if target.fetch_only:
                    if sf == "vndb":
                        vid = str(card.vndb or "").strip() if card is not None else ""
                        if vid and not vid.lower().startswith("sgdb"):
                            self.item_matched.emit(target.name, vid, "", target.root_dir, target.save_local_meta, False, False, sf)
                        else:
                            self.item_skipped.emit(target.name, "no_id")
                    elif sf == "bangumi":
                        bid = str(card.bangumi or "").strip() if card is not None else ""
                        if bid:
                            self.item_matched.emit(target.name, "", bid, target.root_dir, target.save_local_meta, False, False, sf)
                        else:
                            self.item_skipped.emit(target.name, "no_id")
                    elif card is not None and (card.vndb or card.bangumi or card.ymgal):
                        self.item_matched.emit(
                            target.name,
                            card.vndb,
                            card.bangumi,
                            target.root_dir,
                            target.save_local_meta,
                            False,
                            False,
                            "",
                        )
                    else:
                        self.item_skipped.emit(target.name, "no_id")
                    continue

                existing_vndb = str(card.vndb or "").strip() if card is not None else ""
                existing_bangumi = str(card.bangumi or "").strip() if card is not None else ""
                locked = set(card.meta_locked_sources) if card is not None else set()
                vndb_enabled, bangumi_enabled, bangumi_token = self._read_options_fn()

                allow_vndb = sf in ("", "vndb")
                allow_bangumi = sf in ("", "bangumi")
                need_vndb = allow_vndb and vndb_enabled and "vndb" not in locked and (target.overwrite_vndb or not existing_vndb)
                need_bangumi = (
                    allow_bangumi
                    and bangumi_enabled
                    and "bangumi" not in locked
                    and (target.overwrite_bangumi or not existing_bangumi)
                )

                matched_vndb = ""
                matched_bangumi = ""
                last_reason = "no_enabled_source"

                if need_vndb:
                    matched_vndb, last_reason = self._match_single_source(
                        self._vndb_search_fn,
                        target.name,
                        "VNDB",
                        self._rate_limiter,
                    )
                if self.is_cancelled():
                    break

                if need_bangumi:
                    matched_bangumi, bgm_reason = self._match_single_source(
                        lambda q: self._bangumi_search_fn(q, bangumi_token),
                        target.name,
                        "Bangumi",
                    )
                    if not matched_vndb:
                        last_reason = bgm_reason
                if self.is_cancelled():
                    break

                if matched_vndb or matched_bangumi:
                    self.item_matched.emit(
                        target.name,
                        matched_vndb,
                        matched_bangumi,
                        target.root_dir,
                        target.save_local_meta,
                        target.overwrite_vndb,
                        target.overwrite_bangumi,
                        sf,
                    )
                else:
                    self.item_skipped.emit(target.name, last_reason)
        finally:
            self.batch_finished.emit()


class AutoMatchService(QObject):
    """串行执行 VNDB / Bangumi 标题自动匹配并触发元数据拉取的单例服务。"""

    _instance: Optional["AutoMatchService"] = None

    progress = Signal(int, int)
    matched = Signal(str, str)
    skipped = Signal(str)
    finished = Signal()
    runningChanged = Signal(bool)
    batchRecordsPullRequested = Signal(list)

    @classmethod
    def get_instance(cls) -> "AutoMatchService":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(
        self,
        parent: Optional[QObject] = None,
        *,
        search_fn: Optional[Callable[[str], TitleSearchResult]] = None,
        vndb_search_fn: Optional[Callable[[str], TitleSearchResult]] = None,
        bangumi_search_fn: Optional[Callable[[str, str], TitleSearchResult]] = None,
        match_fn: Optional[Callable[[str, list[dict]], MatchResult]] = None,
        read_options_fn: Optional[Callable[[], tuple[bool, bool, str]]] = None,
        metadata_service: Optional[GameMetadataService] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
        monotonic_fn: Optional[Callable[[], float]] = None,
        min_interval: float = _DEFAULT_MIN_INTERVAL,
        max_retries: int = _DEFAULT_MAX_RETRIES,
        backoff_base: float = _DEFAULT_BACKOFF_BASE,
        rate_limiter: Optional[SlidingWindowRateLimiter] = None,
        detail_store: Optional[DetailStore] = None,
    ) -> None:
        super().__init__(parent)
        self._vndb_search_fn = vndb_search_fn or search_fn or VndbManager.search_vn_titles
        self._bangumi_search_fn = bangumi_search_fn or self._default_bangumi_search
        self._match_fn = match_fn or pick_confident_match
        self._read_options_fn = read_options_fn or self._read_source_options
        self._metadata_service = metadata_service
        self._sleep_fn = sleep_fn or time.sleep
        self._monotonic_fn = monotonic_fn or time.monotonic
        self._min_interval = min_interval
        self._max_retries = max_retries
        self._backoff_base = backoff_base
        self._rate_limiter = rate_limiter
        self._detail_store = detail_store or DetailStore()

        self._worker: Optional[_AutoMatchWorker] = None
        self._retired_workers: set[_AutoMatchWorker] = set()
        self._running = False
        self._cancelled = False
        self._worker_done = False
        self._connected_meta_service: Optional[Any] = None
        self._awaiting_fetch: dict[str, str] = {}
        self._pending_record_pull_names: set[str] = set()
        self._pull_on_match_names: set[str] = set()
        self._batch_total = 0
        self._batch_completed = 0

    @staticmethod
    def _default_bangumi_search(name: str, token: str) -> TitleSearchResult:
        return BangumiProvider(token=token, timeout=5.0).search_subject_titles(name)

    @staticmethod
    def _read_source_options() -> tuple[bool, bool, str]:
        settings = SettingsManager()
        vndb_enabled = bool(
            SettingsService.read(
                settings,
                f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_VNDB_ENABLED}",
            )
        )
        bangumi_enabled = bool(
            SettingsService.read(
                settings,
                f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BANGUMI_ENABLED}",
            )
        )
        bangumi_token = AccountsService().metadata_bangumi_token() if bangumi_enabled else ""
        return vndb_enabled, bangumi_enabled, bangumi_token

    @classmethod
    def plan_metadata_completion(cls, card: Optional[GameCard]) -> tuple[bool, bool]:
        """判断游戏卡片是否需要补匹配缺失源 ID，或仅需补拉封面。"""
        if card is None:
            return False, False
        vndb_enabled, bangumi_enabled, _ = cls._read_source_options()
        locked = set(card.meta_locked_sources)
        missing_id = (vndb_enabled and "vndb" not in locked and not bool(card.vndb)) or (
            bangumi_enabled and "bangumi" not in locked and not bool(card.bangumi)
        )
        if missing_id:
            return True, False
        has_any_id = (vndb_enabled and bool(card.vndb)) or (
            bangumi_enabled and bool(card.bangumi)
        )
        need_cover = has_any_id and not bool(card.cover_path) and "cover" not in card.meta_locks
        return False, need_cover

    @property
    def running(self) -> bool:
        return self._running

    def _set_running(self, value: bool) -> None:
        val = bool(value)
        if val == self._running:
            return
        self._running = val
        self.runningChanged.emit(val)

    def _get_metadata_service(self) -> GameMetadataService:
        return (
            self._metadata_service
            if self._metadata_service is not None
            else GameMetadataService.get_instance()
        )

    def complete_library_source(self, source: str, *, save_local_meta: bool = True) -> int:
        """按单一来源补全资料库中尚无详情的游戏：不合并其他来源、不查月幕、不拉取线上记录。"""
        src = str(source or "").strip().lower()
        if src not in ("vndb", "bangumi"):
            return 0
        vndb_enabled, bangumi_enabled, _ = self._read_options_fn()
        source_enabled = vndb_enabled if src == "vndb" else bangumi_enabled
        if not source_enabled:
            return 0

        games = GameManager.list_games()
        targets: list[AutoMatchTarget] = []
        for name, card in games.items():
            if card.detail_id and self._detail_store.exists(card.detail_id):
                continue
            root_dir = str(Path(card.path).parent) if card.path else ""
            raw_id = str(getattr(card, src, "") or "").strip()
            has_valid_id = bool(raw_id and not (src == "vndb" and raw_id.lower().startswith("sgdb")))
            if has_valid_id:
                targets.append(
                    AutoMatchTarget(
                        name=name,
                        root_dir=root_dir,
                        save_local_meta=save_local_meta,
                        fetch_only=True,
                        source_filter=src,
                    )
                )
            elif src not in card.meta_locked_sources:
                targets.append(
                    AutoMatchTarget(
                        name=name,
                        root_dir=root_dir,
                        save_local_meta=save_local_meta,
                        fetch_only=False,
                        source_filter=src,
                    )
                )
        return self.enqueue(targets)

    def enqueue_cards(
        self,
        items: Iterable[tuple[GameCard, str]],
        *,
        save_local_meta: bool = True,
        overwrite_vndb: bool = False,
        overwrite_bangumi: Optional[bool] = None,
        pull_records: bool = False,
    ) -> int:
        """收集缺启用源 ID 的游戏卡片并入队串行匹配；pull_records 仅对本次匹配到新 ID 的游戏生效。"""
        ow_bgm = overwrite_vndb if overwrite_bangumi is None else bool(overwrite_bangumi)
        vndb_enabled, bangumi_enabled, _ = self._read_options_fn()
        targets: list[AutoMatchTarget] = []
        for card, root_dir in items:
            if card is None or not card.name:
                continue
            locked = set(card.meta_locked_sources)
            need_vndb = vndb_enabled and "vndb" not in locked and (overwrite_vndb or not card.vndb)
            need_bgm = bangumi_enabled and "bangumi" not in locked and (ow_bgm or not card.bangumi)
            if not need_vndb and not need_bgm:
                continue
            targets.append(
                AutoMatchTarget(
                    name=card.name,
                    root_dir=str(root_dir or ""),
                    save_local_meta=save_local_meta,
                    overwrite_vndb=overwrite_vndb,
                    overwrite_bangumi=ow_bgm,
                )
            )
        if pull_records:
            self._pull_on_match_names.update(t.name for t in targets)
        return self.enqueue(targets)

    def request_record_pull(self, names: Iterable[str]) -> None:
        """登记需拉取线上记录的游戏；匹配进行中则等整批结束后统一触发。"""
        self._pending_record_pull_names.update(n for n in names if n)
        if not self._running:
            self._emit_pending_record_pull()

    def enqueue_names(
        self,
        names: Iterable[str],
        *,
        save_local_meta: bool = True,
        overwrite_vndb: bool = False,
        overwrite_bangumi: Optional[bool] = None,
    ) -> int:
        """按游戏名列表入队自动匹配。"""
        ow_bgm = overwrite_vndb if overwrite_bangumi is None else bool(overwrite_bangumi)
        vndb_enabled, bangumi_enabled, _ = self._read_options_fn()
        targets: list[AutoMatchTarget] = []
        for raw_name in names:
            clean = str(raw_name or "").strip()
            if not clean:
                continue
            card = GameManager.get_game(clean)
            if card is None:
                continue
            locked = set(card.meta_locked_sources)
            need_vndb = vndb_enabled and "vndb" not in locked and (overwrite_vndb or not card.vndb)
            need_bgm = bangumi_enabled and "bangumi" not in locked and (ow_bgm or not card.bangumi)
            if not need_vndb and not need_bgm:
                continue
            root_dir = str(Path(card.path).parent) if card.path else ""
            targets.append(
                AutoMatchTarget(
                    name=clean,
                    root_dir=root_dir,
                    save_local_meta=save_local_meta,
                    overwrite_vndb=overwrite_vndb,
                    overwrite_bangumi=ow_bgm,
                )
            )
        return self.enqueue(targets)

    def enqueue(self, targets: Iterable[AutoMatchTarget | str]) -> int:
        """将目标加入串行匹配队列；若当前空闲则启动后台线程。"""
        normalized: list[AutoMatchTarget] = []
        for item in targets:
            if isinstance(item, AutoMatchTarget):
                if str(item.name or "").strip():
                    normalized.append(item)
            elif isinstance(item, str) and item.strip():
                normalized.append(AutoMatchTarget(name=item.strip()))

        if not normalized:
            return 0

        self._cancelled = False
        if self._worker is not None and self._worker.isRunning() and not self._worker.is_cancelled():
            added = self._worker.enqueue(normalized)
            self._batch_total += added
            return added

        worker = _AutoMatchWorker(
            vndb_search_fn=self._vndb_search_fn,
            bangumi_search_fn=self._bangumi_search_fn,
            match_fn=self._match_fn,
            read_options_fn=self._read_options_fn,
            sleep_fn=self._sleep_fn,
            monotonic_fn=self._monotonic_fn,
            min_interval=self._min_interval,
            max_retries=self._max_retries,
            backoff_base=self._backoff_base,
            rate_limiter=self._rate_limiter if self._rate_limiter is not None else get_vndb_rate_limiter(),
        )
        added = worker.enqueue(normalized)
        if added <= 0:
            return 0

        self._worker = worker
        self._worker_done = False
        if self._awaiting_fetch:
            # 上一批仍有抓取未完成，合并计数
            self._batch_total += added
        else:
            self._batch_total = added
            self._batch_completed = 0
        self._bind_meta_signals()
        worker.item_matched.connect(
            lambda name, vid, bgm_id, root_dir, save_meta, ow_v, ow_b, sf, w=worker: self._on_worker_matched(
                w, name, vid, bgm_id, root_dir, save_meta, ow_v, ow_b, sf
            )
        )
        worker.item_skipped.connect(
            lambda name, _reason, w=worker: self._on_worker_skipped(w, name)
        )
        worker.batch_finished.connect(lambda w=worker: self._on_worker_finished(w))
        worker.finished.connect(lambda w=worker: self._retired_workers.discard(w))

        self._set_running(True)
        worker.start()
        return added

    def _bind_meta_signals(self) -> None:
        meta_service = self._get_metadata_service()
        if meta_service is self._connected_meta_service:
            return
        self._connected_meta_service = meta_service
        if hasattr(meta_service, "metadata_updated"):
            meta_service.metadata_updated.connect(self._on_fetch_succeeded)
        if hasattr(meta_service, "metadata_failed"):
            meta_service.metadata_failed.connect(self._on_fetch_failed)

    def _advance_batch_progress(self) -> None:
        self._batch_completed += 1
        self.progress.emit(self._batch_completed, self._batch_total)
        self._maybe_finish_batch()

    def _emit_pending_record_pull(self) -> None:
        self._pull_on_match_names.clear()
        names = []
        for name in sorted(self._pending_record_pull_names):
            card = GameManager.get_game(name)
            if card is not None and (card.vndb or card.bangumi):
                names.append(name)
        self._pending_record_pull_names.clear()
        if names:
            self.batchRecordsPullRequested.emit(names)

    def _maybe_finish_batch(self) -> None:
        if not self._worker_done or self._awaiting_fetch:
            return
        if not self._running:
            return
        self._set_running(False)
        self.finished.emit()
        if not self._cancelled:
            self._emit_pending_record_pull()
        else:
            self._pending_record_pull_names.clear()
            self._pull_on_match_names.clear()

    def _on_fetch_succeeded(self, name: str) -> None:
        item_id = self._awaiting_fetch.pop(name, None)
        if item_id is None:
            return
        self.matched.emit(name, item_id)
        self._advance_batch_progress()

    def _on_fetch_failed(self, name: str, _reason: str) -> None:
        if name not in self._awaiting_fetch:
            return
        self._awaiting_fetch.pop(name, None)
        self.skipped.emit(name)
        self._advance_batch_progress()

    @Slot()
    def cancel(self) -> None:
        """取消当前自动匹配与排队中的批量抓取任务，避免遗留半写数据。"""
        self._cancelled = True
        self._awaiting_fetch.clear()
        if self._worker is not None:
            self._worker.cancel()
        meta_service = self._get_metadata_service()
        if hasattr(meta_service, "cancel_all"):
            meta_service.cancel_all(batch_only=True)
        self._maybe_finish_batch()

    def _on_worker_matched(
        self,
        worker: _AutoMatchWorker,
        name: str,
        vndb_id: str,
        bangumi_id: str,
        root_dir: str,
        save_local_meta: bool,
        overwrite_vndb: bool,
        overwrite_bangumi: bool,
        source_filter: str = "",
    ) -> None:
        if worker is not self._worker or self._cancelled or worker.is_cancelled():
            return
        card = GameManager.get_game(name)
        if card is None:
            self.skipped.emit(name)
            self._advance_batch_progress()
            return

        locked = set(card.meta_locked_sources)
        wrote_vndb = ""
        wrote_bangumi = ""
        if source_filter in ("", "vndb") and vndb_id and "vndb" not in locked and (overwrite_vndb or not card.vndb):
            card.vndb = vndb_id
            wrote_vndb = vndb_id
        if source_filter in ("", "bangumi") and bangumi_id and "bangumi" not in locked and (overwrite_bangumi or not card.bangumi):
            card.bangumi = bangumi_id
            wrote_bangumi = bangumi_id

        if wrote_vndb or wrote_bangumi:
            GameManager.update_game(name, card.to_dict())
            if name in self._pull_on_match_names:
                self._pending_record_pull_names.add(name)
        elif source_filter == "vndb" and not card.vndb:
            self.skipped.emit(name)
            self._advance_batch_progress()
            return
        elif source_filter == "bangumi" and not card.bangumi:
            self.skipped.emit(name)
            self._advance_batch_progress()
            return
        elif not (card.vndb or card.bangumi or card.ymgal):
            self.skipped.emit(name)
            self._advance_batch_progress()
            return

        meta_service = self._get_metadata_service()
        self._bind_meta_signals()
        if save_local_meta and root_dir:
            connect_local_meta_sync(
                card.name,
                card.prefix,
                root_dir,
                service=meta_service,
            )

        if source_filter == "vndb":
            source_ids: dict[str, str] = {"vndb": card.vndb}
            resolved_id = wrote_vndb or card.vndb
        elif source_filter == "bangumi":
            source_ids = {"bangumi": card.bangumi}
            resolved_id = wrote_bangumi or card.bangumi
        else:
            source_ids = {}
            if card.vndb:
                source_ids["vndb"] = card.vndb
            if card.bangumi:
                source_ids["bangumi"] = card.bangumi
            if card.ymgal:
                source_ids["ymgal"] = card.ymgal
            resolved_id = wrote_vndb or wrote_bangumi or card.vndb or card.bangumi or card.ymgal

        if hasattr(meta_service, "enqueue_batch_fetch"):
            if card.name in self._awaiting_fetch:
                self._advance_batch_progress()
            self._awaiting_fetch[card.name] = resolved_id
            kwargs = {
                "source_ids": source_ids,
                "current_cover_path": card.cover_path,
            }
            if source_filter:
                kwargs["only_source"] = source_filter
            meta_service.enqueue_batch_fetch(card.name, **kwargs)
            return

        if hasattr(meta_service, "fetch_metadata"):
            kwargs = {
                "source_ids": source_ids,
                "current_cover_path": card.cover_path,
            }
            if source_filter:
                kwargs["only_source"] = source_filter
            meta_service.fetch_metadata(card.name, **kwargs)
        elif card.vndb:
            meta_service.fetch_vndb(card.name, card.vndb, card.cover_path)

        self.matched.emit(name, resolved_id)
        self._advance_batch_progress()

    def _on_worker_skipped(self, worker: _AutoMatchWorker, name: str) -> None:
        if worker is not self._worker or self._cancelled or worker.is_cancelled():
            return
        self.skipped.emit(name)
        self._advance_batch_progress()

    def _on_worker_finished(self, worker: _AutoMatchWorker) -> None:
        if worker is not self._worker:
            return
        self._retired_workers.add(worker)
        self._worker = None
        self._worker_done = True
        self._maybe_finish_batch()
