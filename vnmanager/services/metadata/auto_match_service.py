from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional

from PySide6.QtCore import QObject, Signal, Slot

from core.game_manager import GameManager
from core.metadata.auto_match import MatchResult, pick_confident_match
from core.model.game_card import GameCard
from core.vndb_manager import VndbManager, VndbSearchError, VndbTitleSearchResult
from services.game_metadata_service import GameMetadataService
from services.managed_thread import ManagedThread
from services.metadata.local_meta_sync import connect_local_meta_sync

logger = logging.getLogger(__name__)

_DEFAULT_MIN_INTERVAL = 1.0
_DEFAULT_MAX_RETRIES = 2
_DEFAULT_BACKOFF_BASE = 1.0


@dataclass(frozen=True)
class AutoMatchTarget:
    """待自动匹配的游戏条目。"""

    name: str
    root_dir: str = ""
    save_local_meta: bool = True
    overwrite_vndb: bool = False


class _AutoMatchWorker(ManagedThread):
    """在后台串行执行限速 VNDB 查询与高置信度匹配的工作线程。"""

    item_matched = Signal(str, str, str, bool, bool)
    item_skipped = Signal(str, str)
    progress_updated = Signal(int, int)
    batch_finished = Signal()

    def __init__(
        self,
        *,
        search_fn: Callable[[str], VndbTitleSearchResult],
        match_fn: Callable[[str, list[dict]], MatchResult],
        sleep_fn: Callable[[float], None],
        monotonic_fn: Callable[[], float],
        min_interval: float,
        max_retries: int,
        backoff_base: float,
    ) -> None:
        super().__init__()
        self._search_fn = search_fn
        self._match_fn = match_fn
        self._sleep_fn = sleep_fn
        self._monotonic_fn = monotonic_fn
        self._min_interval = max(0.0, float(min_interval))
        self._max_retries = max(0, int(max_retries))
        self._backoff_base = max(0.0, float(backoff_base))

        self._lock = threading.Lock()
        self._queue: deque[AutoMatchTarget] = deque()
        self._queued_names: set[str] = set()
        self._total = 0
        self._done = 0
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
                    )
                )
                self._queued_names.add(clean_name)
                self._total += 1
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

    def _search_with_retry(self, name: str) -> VndbTitleSearchResult:
        attempt = 0
        while True:
            if not self._wait_rate_limit():
                return VndbTitleSearchResult(results=[], error=VndbSearchError.EMPTY, message="cancelled")

            self._last_request_at = self._monotonic_fn()
            res = self._search_fn(name)
            if res.error not in (VndbSearchError.RATE_LIMITED, VndbSearchError.NETWORK):
                return res

            if attempt >= self._max_retries:
                logger.warning(
                    "VNDB 自动匹配 '%s' 连续失败 (%s: %s)，放弃并留空",
                    name,
                    res.error,
                    res.message,
                )
                return res

            backoff = self._backoff_base * (2 ** attempt)
            attempt += 1
            logger.info(
                "VNDB 自动匹配 '%s' 遇到 %s，%.1fs 后第 %d 次重试",
                name,
                res.error,
                backoff,
                attempt,
            )
            if not self._interruptible_sleep(backoff):
                return VndbTitleSearchResult(results=[], error=VndbSearchError.EMPTY, message="cancelled")

    def run(self) -> None:
        try:
            while not self.is_cancelled():
                with self._lock:
                    if not self._queue:
                        break
                    target = self._queue.popleft()
                    self._queued_names.discard(target.name)
                    total = self._total

                if self.is_cancelled():
                    break

                search_res = self._search_with_retry(target.name)
                if self.is_cancelled():
                    break

                if search_res.error != VndbSearchError.NONE:
                    logger.info("VNDB 自动匹配跳过 '%s': %s", target.name, search_res.error)
                    self.item_skipped.emit(target.name, str(search_res.error))
                else:
                    match = self._match_fn(target.name, search_res.results)
                    if match.vndb_id:
                        logger.info(
                            "VNDB 自动匹配命中 '%s' -> %s (score=%.3f)",
                            target.name,
                            match.vndb_id,
                            match.score,
                        )
                        self.item_matched.emit(
                            target.name,
                            match.vndb_id,
                            target.root_dir,
                            target.save_local_meta,
                            target.overwrite_vndb,
                        )
                    else:
                        logger.info(
                            "VNDB 自动匹配未通过阈值 '%s': reason=%s, score=%.3f",
                            target.name,
                            match.reason,
                            match.score,
                        )
                        self.item_skipped.emit(target.name, match.reason)

                with self._lock:
                    self._done += 1
                    done = self._done
                    total = self._total
                self.progress_updated.emit(done, total)
        finally:
            self.batch_finished.emit()


class AutoMatchService(QObject):
    """串行执行 VNDB 标题自动匹配并在命中后触发元数据与封面拉取的单例服务。"""

    _instance: Optional["AutoMatchService"] = None

    progress = Signal(int, int)
    matched = Signal(str, str)
    skipped = Signal(str)
    finished = Signal()
    runningChanged = Signal(bool)

    @classmethod
    def get_instance(cls) -> "AutoMatchService":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(
        self,
        parent: Optional[QObject] = None,
        *,
        search_fn: Optional[Callable[[str], VndbTitleSearchResult]] = None,
        match_fn: Optional[Callable[[str, list[dict]], MatchResult]] = None,
        metadata_service: Optional[GameMetadataService] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
        monotonic_fn: Optional[Callable[[], float]] = None,
        min_interval: float = _DEFAULT_MIN_INTERVAL,
        max_retries: int = _DEFAULT_MAX_RETRIES,
        backoff_base: float = _DEFAULT_BACKOFF_BASE,
    ) -> None:
        super().__init__(parent)
        self._search_fn = search_fn or VndbManager.search_vn_titles
        self._match_fn = match_fn or pick_confident_match
        self._metadata_service = metadata_service
        self._sleep_fn = sleep_fn or time.sleep
        self._monotonic_fn = monotonic_fn or time.monotonic
        self._min_interval = min_interval
        self._max_retries = max_retries
        self._backoff_base = backoff_base

        self._worker: Optional[_AutoMatchWorker] = None
        self._retired_workers: set[_AutoMatchWorker] = set()
        self._running = False
        self._cancelled = False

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
        return self._metadata_service if self._metadata_service is not None else GameMetadataService.get_instance()

    def enqueue_cards(
        self,
        items: Iterable[tuple[GameCard, str]],
        *,
        save_local_meta: bool = True,
        overwrite_vndb: bool = False,
    ) -> int:
        """收集无 VNDB ID 的游戏卡片并入队串行匹配。"""
        targets: list[AutoMatchTarget] = []
        for card, root_dir in items:
            if card is None or not card.name:
                continue
            if card.vndb and not overwrite_vndb:
                continue
            targets.append(
                AutoMatchTarget(
                    name=card.name,
                    root_dir=str(root_dir or ""),
                    save_local_meta=save_local_meta,
                    overwrite_vndb=overwrite_vndb,
                )
            )
        return self.enqueue(targets)

    def enqueue_names(
        self,
        names: Iterable[str],
        *,
        save_local_meta: bool = True,
        overwrite_vndb: bool = False,
    ) -> int:
        """按游戏名列表入队自动匹配。"""
        targets: list[AutoMatchTarget] = []
        for raw_name in names:
            clean = str(raw_name or "").strip()
            if not clean:
                continue
            card = GameManager.get_game(clean)
            if card is None:
                continue
            if card.vndb and not overwrite_vndb:
                continue
            root_dir = str(Path(card.path).parent) if card.path else ""
            targets.append(
                AutoMatchTarget(
                    name=clean,
                    root_dir=root_dir,
                    save_local_meta=save_local_meta,
                    overwrite_vndb=overwrite_vndb,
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
            return self._worker.enqueue(normalized)

        worker = _AutoMatchWorker(
            search_fn=self._search_fn,
            match_fn=self._match_fn,
            sleep_fn=self._sleep_fn,
            monotonic_fn=self._monotonic_fn,
            min_interval=self._min_interval,
            max_retries=self._max_retries,
            backoff_base=self._backoff_base,
        )
        added = worker.enqueue(normalized)
        if added <= 0:
            return 0

        self._worker = worker
        worker.item_matched.connect(
            lambda name, vid, root_dir, save_meta, overwrite, w=worker: self._on_worker_matched(
                w, name, vid, root_dir, save_meta, overwrite
            )
        )
        worker.item_skipped.connect(
            lambda name, _reason, w=worker: self._on_worker_skipped(w, name)
        )
        worker.progress_updated.connect(
            lambda done, total, w=worker: self._on_worker_progress(w, done, total)
        )
        worker.batch_finished.connect(lambda w=worker: self._on_worker_finished(w))
        worker.finished.connect(lambda w=worker: self._retired_workers.discard(w))

        self._set_running(True)
        worker.start()
        return added

    @Slot()
    def cancel(self) -> None:
        """取消当前自动匹配任务，避免遗留半写数据。"""
        self._cancelled = True
        if self._worker is not None:
            self._worker.cancel()

    def _on_worker_matched(
        self,
        worker: _AutoMatchWorker,
        name: str,
        vndb_id: str,
        root_dir: str,
        save_local_meta: bool,
        overwrite_vndb: bool,
    ) -> None:
        if worker is not self._worker or self._cancelled or worker.is_cancelled():
            return
        card = GameManager.get_game(name)
        if card is None:
            self.skipped.emit(name)
            return
        if card.vndb and not overwrite_vndb:
            return

        card.vndb = vndb_id
        GameManager.update_game(name, card.to_dict())

        meta_service = self._get_metadata_service()
        if save_local_meta and root_dir:
            connect_local_meta_sync(
                card.name,
                card.prefix,
                root_dir,
                service=meta_service,
            )

        meta_service.fetch_vndb(card.name, vndb_id, card.cover_path)
        self.matched.emit(name, vndb_id)

    def _on_worker_skipped(self, worker: _AutoMatchWorker, name: str) -> None:
        if worker is not self._worker or self._cancelled or worker.is_cancelled():
            return
        self.skipped.emit(name)

    def _on_worker_progress(self, worker: _AutoMatchWorker, done: int, total: int) -> None:
        if worker is not self._worker or self._cancelled or worker.is_cancelled():
            return
        self.progress.emit(done, total)

    def _on_worker_finished(self, worker: _AutoMatchWorker) -> None:
        if worker is not self._worker:
            return
        self._retired_workers.add(worker)
        self._worker = None
        self._set_running(False)
        self.finished.emit()
