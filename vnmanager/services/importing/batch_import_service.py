from __future__ import annotations

import logging
import threading
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QCoreApplication, QObject, Signal

from core.game_manager import GameManager
from core.importing.models import (
    EnvironmentMode,
    ImportCandidate,
    ScanItemStatus,
    ScanResult,
    ScanResultItem,
)
from core.importing.repositories import ScanResultRepository, SourceRepository
from core.importing.scanners.base import build_reuse_environment_plan
from services.importing.import_pipeline import (
    GameImportPipeline,
    ImportConflictKind,
    ImportOptions,
)
from services.managed_thread import ManagedThread
from services.metadata.auto_match_service import AutoMatchService

logger = logging.getLogger(__name__)


class _BatchImportWorker(ManagedThread):
    """在后台线程逐个执行批量候选项入库并生成扫描结果的工作线程。"""

    progress_changed = Signal(int, int, str)
    item_issue = Signal(str, str, str)
    completed = Signal(object, list, bool)
    failed = Signal(str)

    def __init__(
        self,
        entries: list[tuple[ImportCandidate, bool]],
        prefix_name: str,
        source_id: str,
        source_name: str,
        options: ImportOptions,
    ) -> None:
        super().__init__()
        self.entries = entries
        self.prefix_name = str(prefix_name or "").strip()
        self.source_id = str(source_id or "").strip()
        self.source_name = str(source_name or "").strip() or "Batch Import"
        self.options = options
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()
        self.requestInterruption()

    def _is_cancelled(self) -> bool:
        return self._cancel_event.is_set() or self.isInterruptionRequested()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("_BatchImportWorker", text)

    def run(self) -> None:
        try:
            env = build_reuse_environment_plan(self.prefix_name) if self.prefix_name else None
            valid_env = (
                env is not None
                and env.mode in (EnvironmentMode.REUSE_EXISTING, EnvironmentMode.VIRTUAL)
                and env.prefix_exists
            )

            selected_total = sum(1 for _, selected in self.entries if selected)
            processed = 0
            was_cancelled = False
            result_items: list[ScanResultItem] = []
            imported_for_metadata: list[tuple[Any, str]] = []

            for cand, selected in self.entries:
                item_path = cand.executable_path or cand.root_dir
                if not selected:
                    result_items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.SKIPPED,
                            game_name=cand.clean_name,
                            message=self._tr("Skipped by user."),
                        )
                    )
                    continue

                if self._is_cancelled():
                    was_cancelled = True
                    msg = self._tr("Cancelled by user.")
                    result_items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.SKIPPED,
                            game_name=cand.clean_name,
                            message=msg,
                        )
                    )
                    self.item_issue.emit(cand.clean_name, str(ScanItemStatus.SKIPPED), msg)
                    continue

                processed += 1
                self.progress_changed.emit(processed, selected_total, cand.clean_name)

                if not valid_env or env is None:
                    msg = self._tr("Batch import requires a valid existing or virtual Prefix.")
                    result_items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.FAILED,
                            game_name=cand.clean_name,
                            message=msg,
                        )
                    )
                    self.item_issue.emit(cand.clean_name, str(ScanItemStatus.FAILED), msg)
                    continue

                cand.environment = env
                cand.game_data["prefix"] = env.prefix_name

                conflict_kind, existing_name = GameImportPipeline.check_conflict(cand)
                if conflict_kind == ImportConflictKind.PATH_EXISTS:
                    msg = self._tr("Executable path already exists in library.")
                    if self.options.auto_fetch_metadata and existing_name:
                        existing_card = GameManager.get_game(existing_name)
                        need_match, need_cover = AutoMatchService.plan_metadata_completion(existing_card)
                        if existing_card is not None and (need_match or need_cover):
                            meta_root = cand.root_dir or (
                                str(Path(existing_card.path).parent) if existing_card.path else ""
                            )
                            imported_for_metadata.append((existing_card, meta_root))
                            msg = self._tr(
                                "Executable path already exists in library (queued for metadata completion)."
                            )
                    result_items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.ALREADY_EXISTS,
                            game_name=cand.clean_name,
                            related_game_name=existing_name,
                            message=msg,
                        )
                    )
                    self.item_issue.emit(
                        cand.clean_name, str(ScanItemStatus.ALREADY_EXISTS), msg
                    )
                    continue

                if conflict_kind in (
                    ImportConflictKind.NAME_ONLY,
                    ImportConflictKind.VNDB_EXISTS,
                ):
                    msg = self._tr("Conflict ({kind}) with existing game '{name}'.").format(
                        kind=conflict_kind, name=existing_name
                    )
                    result_items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.REQUIRES_CONFIRMATION,
                            game_name=cand.clean_name,
                            related_game_name=existing_name,
                            message=msg,
                        )
                    )
                    self.item_issue.emit(
                        cand.clean_name, str(ScanItemStatus.REQUIRES_CONFIRMATION), msg
                    )
                    continue

                validation_err = GameImportPipeline.validate_candidate(
                    cand,
                    allow_risky_fields=self.options.allow_risky_fields,
                    force_without_vndb=self.options.force_without_vndb,
                )
                if validation_err:
                    result_items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.FAILED,
                            game_name=cand.clean_name,
                            message=validation_err,
                        )
                    )
                    self.item_issue.emit(
                        cand.clean_name, str(ScanItemStatus.FAILED), validation_err
                    )
                    continue

                try:
                    # 后台线程内禁用直接联网触发，入库后回主线程统一触发元数据拉取
                    worker_opts = replace(self.options, auto_fetch_metadata=False)
                    card = GameImportPipeline.register_game_atomic(cand, worker_opts)
                    if self.options.auto_fetch_metadata:
                        need_match, need_cover = AutoMatchService.plan_metadata_completion(card)
                        if need_match or need_cover:
                            imported_for_metadata.append((card, cand.root_dir))
                    result_items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.SUCCESS,
                            game_name=card.name,
                            message=self._tr("Imported successfully."),
                        )
                    )
                except Exception as exc:
                    msg = str(exc)
                    result_items.append(
                        ScanResultItem(
                            path=item_path,
                            status=ScanItemStatus.FAILED,
                            game_name=cand.clean_name,
                            message=msg,
                        )
                    )
                    self.item_issue.emit(cand.clean_name, str(ScanItemStatus.FAILED), msg)

            scan_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            source_obj = (
                SourceRepository.get_source(self.source_id) if self.source_id else None
            )
            result_source_id = source_obj.id if source_obj is not None else "adhoc_batch"
            result_source_name = (
                source_obj.name if source_obj is not None else self.source_name
            )
            result = ScanResultRepository.save_result(
                ScanResult(
                    source_id=result_source_id,
                    source_name=result_source_name,
                    scan_time=scan_time,
                    items=result_items,
                )
            )
            if source_obj is not None:
                source_obj.last_scanned = scan_time
                SourceRepository.upsert_source(source_obj)

            self.completed.emit(result, imported_for_metadata, was_cancelled)
        except Exception as exc:
            logger.error("后台批量导入失败: %s", exc, exc_info=True)
            self.failed.emit(str(exc))


class BatchImportService(QObject):
    """可取消的后台批量导入服务，复用 GameImportPipeline 逐个入库。"""

    runningChanged = Signal(bool)
    progressChanged = Signal(int, int, str)
    itemIssue = Signal(str, str, str)
    importCompleted = Signal(object, bool)
    importFailed = Signal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._running = False
        self._worker: Optional[_BatchImportWorker] = None
        self._active_options = ImportOptions()
        self._retired_workers: set[_BatchImportWorker] = set()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("BatchImportService", text)

    @property
    def running(self) -> bool:
        return self._running

    def _set_running(self, value: bool) -> None:
        val = bool(value)
        if val == self._running:
            return
        self._running = val
        self.runningChanged.emit(val)

    def _retire_worker(self, worker: Optional[_BatchImportWorker]) -> None:
        if worker is None:
            return
        worker.cancel()
        self._retired_workers.add(worker)

    def _release_worker(self, worker: _BatchImportWorker) -> None:
        self._retired_workers.discard(worker)

    def start_import(
        self,
        entries: list[tuple[ImportCandidate, bool]],
        *,
        prefix_name: str,
        source_id: str = "",
        source_name: str = "Batch Import",
        options: Optional[ImportOptions] = None,
    ) -> bool:
        """启动后台批量导入任务，若已有任务在运行则返回 False。"""
        if self._running:
            return False

        self._active_options = options or ImportOptions(
            allow_risky_fields=False,
            auto_fetch_metadata=True,
            save_local_meta=True,
            force_without_vndb=True,
        )
        worker = _BatchImportWorker(
            entries=list(entries),
            prefix_name=prefix_name,
            source_id=source_id,
            source_name=source_name,
            options=self._active_options,
        )
        self._worker = worker
        worker.progress_changed.connect(
            lambda cur, tot, name: self.progressChanged.emit(cur, tot, name)
            if worker is self._worker
            else None
        )
        worker.item_issue.connect(
            lambda name, status, msg: self.itemIssue.emit(name, status, msg)
            if worker is self._worker
            else None
        )
        worker.completed.connect(
            lambda res, meta, cancelled, w=worker: self._on_worker_completed(
                w, res, meta, cancelled
            )
        )
        worker.failed.connect(
            lambda err, w=worker: self._on_worker_failed(w, err)
        )
        worker.finished.connect(lambda w=worker: self._release_worker(w))

        self._set_running(True)
        worker.start()
        return True

    def cancel(self) -> None:
        """请求取消当前后台批量导入任务。"""
        if self._worker is not None and self._running:
            self._worker.cancel()

    def _on_worker_completed(
        self,
        worker: _BatchImportWorker,
        result: ScanResult,
        imported_for_metadata: list[tuple[Any, str]],
        was_cancelled: bool,
    ) -> None:
        if worker is not self._worker:
            return
        self._worker = None
        self._set_running(False)

        if self._active_options.auto_fetch_metadata:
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
                )
            AutoMatchService.get_instance().request_record_pull(
                [i.game_name for i in result.items if i.status == ScanItemStatus.SUCCESS]
                + [i.related_game_name for i in result.items if i.status == ScanItemStatus.ALREADY_EXISTS]
            )

        self.importCompleted.emit(result, was_cancelled)

    def _on_worker_failed(self, worker: _BatchImportWorker, err: str) -> None:
        if worker is not self._worker:
            return
        self._worker = None
        self._set_running(False)
        self.importFailed.emit(err)
