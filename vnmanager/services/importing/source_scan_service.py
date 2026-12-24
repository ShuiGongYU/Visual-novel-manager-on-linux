from __future__ import annotations

import logging
import threading
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QCoreApplication, QObject, Signal, Slot

from core.game_manager import GameManager

from core.importing.models import (
    EnvironmentMode,
    GameSource,
    ImportCandidate,
    ScanItemStatus,
    ScanResult,
    ScanResultItem,
)
from core.importing.repositories import ScanResultRepository, SourceRepository
from core.importing.scanners.base import build_reuse_environment_plan, normalize_path
from core.importing.scanners.folder_scanner import LocalFolderScanner
from services.importing.import_pipeline import GameImportPipeline, ImportConflictKind, ImportOptions
from services.managed_thread import ManagedThread
from services.metadata.auto_match_service import AutoMatchService

logger = logging.getLogger(__name__)


class _SourceScanWorker(ManagedThread):
    """在后台线程执行目录扫描、冲突分类与可选自动入库的工作线程。"""

    progress_changed = Signal(str, int, int)
    candidate_found = Signal(object)
    completed = Signal(object, list)
    cancelled = Signal()
    failed = Signal(str)

    def __init__(
        self,
        source: GameSource,
        auto_import: bool,
        options: ImportOptions,
        sub_source_paths: Optional[set[str]] = None,
    ) -> None:
        super().__init__()
        self.source = source
        self.auto_import = auto_import
        self.options = options
        self.sub_source_paths = sub_source_paths
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()
        self.requestInterruption()

    def _is_cancelled(self) -> bool:
        return self._cancel_event.is_set() or self.isInterruptionRequested()

    def run(self) -> None:
        try:
            sub_paths = self.sub_source_paths
            if sub_paths is None:
                root_norm = normalize_path(self.source.path)
                sub_paths = {
                    src.path
                    for src in SourceRepository.list_sources()
                    if src.id != self.source.id
                    and src.path
                    and normalize_path(src.path) != root_norm
                }

            if self._is_cancelled():
                self.cancelled.emit()
                return

            candidates, issues = LocalFolderScanner.scan_with_issues(
                self.source,
                sub_source_paths=sub_paths,
                cancel_check=self._is_cancelled,
            )
            if self._is_cancelled():
                self.cancelled.emit()
                return

            conflict_index = GameImportPipeline.build_conflict_index()
            items: list[ScanResultItem] = list(issues)
            imported_for_metadata: list[tuple[Any, str]] = []
            total = len(candidates)

            for idx, candidate in enumerate(candidates):
                if self._is_cancelled():
                    self.cancelled.emit()
                    return

                item_path = candidate.executable_path or candidate.root_dir
                self.progress_changed.emit(candidate.root_dir or item_path, idx, total)

                conflict_kind, existing_name = GameImportPipeline.check_conflict(
                    candidate,
                    index=conflict_index,
                )
                if conflict_kind == ImportConflictKind.PATH_EXISTS:
                    msg = SourceScanService._tr("Executable path already exists in library.")
                    if self.auto_import and self.options.auto_fetch_metadata and existing_name:
                        existing_card = GameManager.get_game(existing_name)
                        need_match, need_cover = AutoMatchService.plan_metadata_completion(existing_card)
                        if existing_card is not None and (need_match or need_cover):
                            meta_root = candidate.root_dir or (
                                str(Path(existing_card.path).parent) if existing_card.path else ""
                            )
                            imported_for_metadata.append((existing_card, meta_root))
                            msg = SourceScanService._tr(
                                "Executable path already exists in library (queued for metadata completion)."
                            )
                    items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.ALREADY_EXISTS,
                            game_name=candidate.clean_name,
                            related_game_name=existing_name,
                            message=msg,
                        )
                    )
                    self.progress_changed.emit(candidate.root_dir or item_path, idx + 1, total)
                    continue

                if conflict_kind in (ImportConflictKind.NAME_ONLY, ImportConflictKind.VNDB_EXISTS):
                    if not self.auto_import:
                        self.candidate_found.emit(candidate)
                    items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.REQUIRES_CONFIRMATION,
                            game_name=candidate.clean_name,
                            related_game_name=existing_name,
                            message=f"Conflict ({conflict_kind}) with existing game '{existing_name}'.",
                        )
                    )
                    self.progress_changed.emit(candidate.root_dir or item_path, idx + 1, total)
                    continue

                if not self.auto_import:
                    self.candidate_found.emit(candidate)
                    items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.SKIPPED,
                            game_name=candidate.clean_name,
                            message="Preview mode: awaiting user confirmation.",
                        )
                    )
                    self.progress_changed.emit(candidate.root_dir or item_path, idx + 1, total)
                    continue

                # 自动导入模式：要求必须绑定可用的已有或虚拟 Prefix
                env = candidate.environment
                if env is None and candidate.game_data.get("prefix"):
                    env = build_reuse_environment_plan(str(candidate.game_data["prefix"]))
                    candidate.environment = env

                if (
                    env is None
                    or env.mode not in (EnvironmentMode.REUSE_EXISTING, EnvironmentMode.VIRTUAL)
                    or not env.prefix_exists
                ):
                    items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.FAILED,
                            game_name=candidate.clean_name,
                            message="Auto-import requires an existing or virtual prefix.",
                        )
                    )
                    self.progress_changed.emit(candidate.root_dir or item_path, idx + 1, total)
                    continue

                validation_err = GameImportPipeline.validate_candidate(
                    candidate,
                    allow_risky_fields=self.options.allow_risky_fields,
                    force_without_vndb=self.options.force_without_vndb,
                )
                if validation_err:
                    items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.FAILED,
                            game_name=candidate.clean_name,
                            message=validation_err,
                        )
                    )
                    self.progress_changed.emit(candidate.root_dir or item_path, idx + 1, total)
                    continue

                try:
                    worker_opts = replace(self.options, auto_fetch_metadata=False)
                    card = GameImportPipeline.register_game_atomic(candidate, worker_opts)
                    self.candidate_found.emit(candidate)
                    if self.options.auto_fetch_metadata:
                        need_match, need_cover = AutoMatchService.plan_metadata_completion(card)
                        if need_match or need_cover:
                            imported_for_metadata.append((card, candidate.root_dir))
                    items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.SUCCESS,
                            game_name=card.name,
                            message="Imported automatically.",
                        )
                    )
                except Exception as exc:
                    items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.FAILED,
                            game_name=candidate.clean_name,
                            message=str(exc),
                        )
                    )

                self.progress_changed.emit(candidate.root_dir or item_path, idx + 1, total)

            scan_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            result = ScanResult(
                source_id=self.source.id,
                source_name=self.source.name,
                scan_time=scan_time,
                items=items,
            )
            self.completed.emit(result, imported_for_metadata)
        except Exception as exc:
            logger.error("扫描导入源 '%s' 失败: %s", self.source.id, exc, exc_info=True)
            self.failed.emit(str(exc))


class SourceScanService(QObject):
    """后台扫描本地游戏源并生成扫描报告/自动增量入库的服务。"""

    progressChanged = Signal(str, int, int)
    candidateFound = Signal(object)
    scanCompleted = Signal(object)
    scanFailed = Signal(str)
    runningChanged = Signal(bool)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._running = False
        self._worker: Optional[_SourceScanWorker] = None
        self._active_source: Optional[GameSource] = None
        self._active_options = ImportOptions()
        self._retired_workers: set[_SourceScanWorker] = set()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("SourceScanService", text)

    @property
    def running(self) -> bool:
        return self._running

    def _set_running(self, value: bool) -> None:
        val = bool(value)
        if val == self._running:
            return
        self._running = val
        self.runningChanged.emit(val)

    def _retire_worker(self, worker: Optional[_SourceScanWorker]) -> None:
        if worker is None:
            return
        worker.cancel()
        self._retired_workers.add(worker)

    def _release_worker(self, worker: _SourceScanWorker) -> None:
        self._retired_workers.discard(worker)

    def scan_source(
        self,
        source: GameSource,
        *,
        auto_import: bool = False,
        default_options: ImportOptions | None = None,
        sub_source_paths: set[str] | None = None,
    ) -> None:
        """在后台线程启动导入源扫描，支持预览与增量自动入库两种模式。"""
        if source is None:
            self.scanFailed.emit(SourceScanService._tr("Game source is required."))
            return

        if self._worker is not None:
            self._retire_worker(self._worker)
            self._worker = None

        opts = default_options or ImportOptions()
        self._active_source = source
        self._active_options = opts

        worker = _SourceScanWorker(
            source=source,
            auto_import=auto_import,
            options=opts,
            sub_source_paths=sub_source_paths,
        )
        self._worker = worker
        worker.progress_changed.connect(
            lambda path, done, total, w=worker: self._on_worker_progress(w, path, done, total)
        )
        worker.candidate_found.connect(
            lambda cand, w=worker: self._on_worker_candidate(w, cand)
        )
        worker.completed.connect(
            lambda res, meta_list, w=worker: self._on_worker_completed(w, res, meta_list)
        )
        worker.cancelled.connect(lambda w=worker: self._on_worker_cancelled(w))
        worker.failed.connect(lambda err, w=worker: self._on_worker_failed(w, err))
        worker.finished.connect(lambda w=worker: self._release_worker(w))

        self._set_running(True)
        worker.start()

    @Slot()
    def cancel(self) -> None:
        """取消正在进行的扫描任务。"""
        if self._worker is not None:
            self._worker.cancel()

    def _on_worker_progress(self, worker: _SourceScanWorker, path: str, done: int, total: int) -> None:
        if worker is not self._worker:
            return
        self.progressChanged.emit(path, done, total)

    def _on_worker_candidate(self, worker: _SourceScanWorker, candidate: ImportCandidate) -> None:
        if worker is not self._worker:
            return
        self.candidateFound.emit(candidate)

    def _on_worker_completed(
        self,
        worker: _SourceScanWorker,
        result: ScanResult,
        imported_for_metadata: list[tuple[Any, str]],
    ) -> None:
        self._release_worker(worker)
        if worker is not self._worker:
            return
        self._worker = None

        try:
            ScanResultRepository.save_result(result)
            if self._active_source is not None:
                self._active_source.last_scanned = result.scan_time
                SourceRepository.upsert_source(self._active_source)
        except Exception as exc:
            logger.error("保存扫描结果失败: %s", exc, exc_info=True)
            self._set_running(False)
            self.scanFailed.emit(str(exc))
            return

        auto_match_targets: list[tuple[Any, str]] = []
        for card, root_dir in imported_for_metadata:
            need_match, need_cover = AutoMatchService.plan_metadata_completion(card)
            if need_match:
                auto_match_targets.append((card, root_dir))
            elif need_cover:
                GameImportPipeline.trigger_auto_metadata(
                    card,
                    root_dir,
                    save_local_meta=self._active_options.save_local_meta,
                )

        if auto_match_targets:
            AutoMatchService.get_instance().enqueue_cards(
                auto_match_targets,
                save_local_meta=self._active_options.save_local_meta,
                pull_records=True,
            )
        if self._active_options.auto_fetch_metadata:
            # 已在库的游戏每次扫描都会命中，只对新入库的游戏直接拉取
            AutoMatchService.get_instance().request_record_pull(
                [i.game_name for i in result.items if i.status == ScanItemStatus.SUCCESS]
            )

        self._set_running(False)
        self.scanCompleted.emit(result)

    def _on_worker_cancelled(self, worker: _SourceScanWorker) -> None:
        self._release_worker(worker)
        if worker is not self._worker:
            return
        self._worker = None
        self._set_running(False)
        self.scanFailed.emit(SourceScanService._tr("Scan cancelled."))

    def _on_worker_failed(self, worker: _SourceScanWorker, error_message: str) -> None:
        self._release_worker(worker)
        if worker is not self._worker:
            return
        self._worker = None
        self._set_running(False)
        self.scanFailed.emit(error_message)
