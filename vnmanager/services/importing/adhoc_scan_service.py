from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QCoreApplication, QObject, Signal, Slot

from core.importing.models import GameSource, ImportCandidate
from core.importing.scanners.base import build_reuse_environment_plan, normalize_path
from core.importing.scanners.bundle_scanner import ConfigBundleScanner
from core.importing.scanners.folder_scanner import LocalFolderScanner
from core.importing.scanners.single_scanner import SinglePathScanner
from core.prefix_manager import PrefixManager
from services.importing.import_pipeline import ConflictIndex, GameImportPipeline
from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)

_BATCH_FLUSH_INTERVAL_SEC = 0.1
_BATCH_FLUSH_MAX_SIZE = 32
_PROGRESS_INTERVAL_SEC = 0.08


class _AdHocScanWorker(ManagedThread):
    """在后台线程执行临时目录/拖入路径扫描、批量合并与冲突预计算。"""

    progress_changed = Signal(str, int, int)
    candidates_batch = Signal(list)
    completed = Signal(dict)
    cancelled = Signal(dict)
    failed = Signal(str)

    def __init__(
        self,
        paths: list[str],
        *,
        default_prefix: str = "",
        source_id: str = "adhoc",
        single_dir_mode: bool = False,
    ) -> None:
        super().__init__()
        self.paths = [str(p) for p in paths if str(p).strip()]
        self.default_prefix = str(default_prefix or "").strip()
        self.source_id = source_id
        self.single_dir_mode = single_dir_mode
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()
        self.requestInterruption()

    def _is_cancelled(self) -> bool:
        return self._cancel_event.is_set() or self.isInterruptionRequested()

    def _resolve_prefix(
        self,
        candidate: ImportCandidate,
        prefix_cache: dict[str, bool],
    ) -> str:
        def _is_valid_prefix(name: str) -> bool:
            if not name:
                return False
            if name not in prefix_cache:
                prefix_cache[name] = PrefixManager.resolve_prefix_info(name) is not None
            return prefix_cache[name]

        if candidate.local_meta_loaded:
            meta_prefix = str(candidate.game_data.get("prefix", "") or "").strip()
            if _is_valid_prefix(meta_prefix):
                return meta_prefix
        if candidate.environment and candidate.environment.prefix_name:
            env_prefix = candidate.environment.prefix_name.strip()
            if _is_valid_prefix(env_prefix):
                return env_prefix
        if _is_valid_prefix(self.default_prefix):
            return self.default_prefix
        return ""

    def run(self) -> None:
        start_time = time.monotonic()
        try:
            conflict_index: ConflictIndex = GameImportPipeline.build_conflict_index()
            prefix_cache: dict[str, bool] = {}
            seen_keys: set[str] = set()
            batch_buf: list[tuple[ImportCandidate, str, str, str]] = []
            last_batch_flush = start_time
            last_progress_emit = 0.0
            total_found = 0
            total_visited = 0
            last_dir = ""
            first_candidate_root = ""

            def _flush_batch(force: bool = False) -> None:
                nonlocal last_batch_flush
                if not batch_buf:
                    return
                now = time.monotonic()
                if force or len(batch_buf) >= _BATCH_FLUSH_MAX_SIZE or (now - last_batch_flush) >= _BATCH_FLUSH_INTERVAL_SEC:
                    self.candidates_batch.emit(list(batch_buf))
                    batch_buf.clear()
                    last_batch_flush = now

            def _emit_progress(current_dir: str, visited: int, _found: int, force: bool = False) -> None:
                nonlocal last_progress_emit, last_dir, total_visited
                last_dir = current_dir
                # 多路径拖入时累加历史目录数
                current_total_visited = total_visited + visited
                now = time.monotonic()
                if force or (now - last_progress_emit) >= _PROGRESS_INTERVAL_SEC:
                    self.progress_changed.emit(current_dir, current_total_visited, total_found)
                    last_progress_emit = now

            def _enqueue_candidate(candidate: ImportCandidate) -> None:
                nonlocal total_found, first_candidate_root
                key = normalize_path(candidate.executable_path or candidate.root_dir)
                if not key or key in seen_keys:
                    return
                seen_keys.add(key)

                chosen_prefix = self._resolve_prefix(candidate, prefix_cache)
                if chosen_prefix:
                    candidate.game_data["prefix"] = chosen_prefix
                    candidate.environment = build_reuse_environment_plan(chosen_prefix)

                conflict_kind, conflict_game = GameImportPipeline.check_conflict(
                    candidate,
                    index=conflict_index,
                )
                total_found += 1
                if not first_candidate_root:
                    first_candidate_root = candidate.root_dir or key
                batch_buf.append((candidate, chosen_prefix, str(conflict_kind), conflict_game))
                _flush_batch(force=False)

            for raw_path in self.paths:
                if self._is_cancelled():
                    break

                target = Path(raw_path)
                if not target.exists():
                    continue

                if target.is_file():
                    if target.suffix.lower() == ".json":
                        cand, _ = ConfigBundleScanner.scan(target)
                    else:
                        cand, _ = SinglePathScanner.scan(target)
                    if cand is not None:
                        _enqueue_candidate(cand)
                    continue

                if target.is_dir():
                    norm_target = normalize_path(target)
                    source = GameSource(
                        id=self.source_id,
                        name=target.name or norm_target,
                        path=norm_target,
                        scan_subfolders=True,
                        default_prefix=self.default_prefix,
                    )
                    dir_visited_counter = [0]

                    def _on_dir_progress(cur_dir: str, visited: int, found: int) -> None:
                        dir_visited_counter[0] = visited
                        _emit_progress(cur_dir, visited, found, force=False)

                    found_list, _ = LocalFolderScanner.scan_with_issues(
                        source,
                        cancel_check=self._is_cancelled,
                        progress_callback=_on_dir_progress,
                        candidate_callback=_enqueue_candidate,
                    )
                    total_visited += max(dir_visited_counter[0], 1 if not self._is_cancelled() else dir_visited_counter[0])
                    if not found_list and not self._is_cancelled() and not self.single_dir_mode:
                        cand, _ = SinglePathScanner.scan(target)
                        if cand is not None:
                            _enqueue_candidate(cand)

            _flush_batch(force=True)
            elapsed_ms = int((time.monotonic() - start_time) * 1000)
            self.progress_changed.emit(last_dir, total_visited, total_found)

            summary: dict[str, Any] = {
                "total_found": total_found,
                "visited_dirs": total_visited,
                "elapsed_ms": elapsed_ms,
                "single_dir_fallback": first_candidate_root if total_found == 1 else (self.paths[0] if len(self.paths) == 1 else ""),
                "single_dir_mode": self.single_dir_mode,
            }
            if self._is_cancelled():
                self.cancelled.emit(summary)
            else:
                self.completed.emit(summary)
        except Exception as exc:
            logger.error("临时目录后台扫描失败: %s", exc, exc_info=True)
            self.failed.emit(str(exc))


class AdHocScanService(QObject):
    """临时扫描与拖入路径后台扫描服务，避免目录遍历阻塞 GUI 线程。"""

    progressChanged = Signal(str, int, int)
    candidatesBatch = Signal(list)
    scanCompleted = Signal(dict)
    scanCancelled = Signal(dict)
    scanFailed = Signal(str)
    runningChanged = Signal(bool)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._running = False
        self._worker: Optional[_AdHocScanWorker] = None
        self._retired_workers: set[_AdHocScanWorker] = set()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("AdHocScanService", text)

    @property
    def running(self) -> bool:
        return self._running

    def _set_running(self, value: bool) -> None:
        val = bool(value)
        if val == self._running:
            return
        self._running = val
        self.runningChanged.emit(val)

    def _retire_worker(self, worker: Optional[_AdHocScanWorker]) -> None:
        if worker is None:
            return
        worker.cancel()
        self._retired_workers.add(worker)

    def _release_worker(self, worker: _AdHocScanWorker) -> None:
        self._retired_workers.discard(worker)

    def _start_worker(self, worker: _AdHocScanWorker) -> None:
        if self._worker is not None:
            self._retire_worker(self._worker)
            self._worker = None

        self._worker = worker
        worker.progress_changed.connect(
            lambda path, visited, found, w=worker: self._on_worker_progress(w, path, visited, found)
        )
        worker.candidates_batch.connect(
            lambda batch, w=worker: self._on_worker_batch(w, batch)
        )
        worker.completed.connect(
            lambda summary, w=worker: self._on_worker_completed(w, summary)
        )
        worker.cancelled.connect(
            lambda summary, w=worker: self._on_worker_cancelled(w, summary)
        )
        worker.failed.connect(
            lambda err, w=worker: self._on_worker_failed(w, err)
        )
        worker.finished.connect(lambda w=worker: self._release_worker(w))

        self._set_running(True)
        worker.start()

    def scan_folder(self, folder_path: str, *, default_prefix: str = "") -> None:
        """在后台线程扫描一次性选中的本地目录。"""
        clean_path = str(folder_path or "").strip()
        if not clean_path:
            self.scanFailed.emit(self._tr("Selected folder does not exist."))
            return
        worker = _AdHocScanWorker(
            [clean_path],
            default_prefix=default_prefix,
            source_id="adhoc",
            single_dir_mode=False,
        )
        self._start_worker(worker)

    def scan_dropped_paths(
        self,
        paths: list[str],
        *,
        default_prefix: str = "",
        single_dir_mode: bool = False,
    ) -> None:
        """在后台线程扫描拖入的文件/目录列表。"""
        clean_paths = [str(p).strip() for p in (paths or []) if str(p).strip()]
        if not clean_paths:
            self.scanFailed.emit(self._tr("No importable games were found in the dropped items."))
            return
        worker = _AdHocScanWorker(
            clean_paths,
            default_prefix=default_prefix,
            source_id="adhoc-drop",
            single_dir_mode=single_dir_mode,
        )
        self._start_worker(worker)

    @Slot()
    def cancel(self) -> None:
        """取消正在进行的临时扫描。"""
        if self._worker is not None:
            self._worker.cancel()

    def _on_worker_progress(
        self,
        worker: _AdHocScanWorker,
        path: str,
        visited: int,
        found: int,
    ) -> None:
        if worker is not self._worker:
            return
        self.progressChanged.emit(path, visited, found)

    def _on_worker_batch(self, worker: _AdHocScanWorker, batch: list) -> None:
        if worker is not self._worker:
            return
        self.candidatesBatch.emit(batch)

    def _on_worker_completed(self, worker: _AdHocScanWorker, summary: dict[str, Any]) -> None:
        self._release_worker(worker)
        if worker is not self._worker:
            return
        self._worker = None
        self._set_running(False)
        self.scanCompleted.emit(summary)

    def _on_worker_cancelled(self, worker: _AdHocScanWorker, summary: dict[str, Any]) -> None:
        self._release_worker(worker)
        if worker is not self._worker:
            return
        self._worker = None
        self._set_running(False)
        self.scanCancelled.emit(summary)

    def _on_worker_failed(self, worker: _AdHocScanWorker, error_message: str) -> None:
        self._release_worker(worker)
        if worker is not self._worker:
            return
        self._worker = None
        self._set_running(False)
        self.scanFailed.emit(error_message)
