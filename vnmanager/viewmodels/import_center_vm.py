from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import (
    QAbstractListModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QTimer,
    Qt,
    QUrl,
    Property,
    Signal,
    Slot,
)

from core import config
from core.importing.models import (
    EnvironmentMode,
    ImportCandidate,
    ScanResult,
)
from core.importing.repositories import SourceRepository
from core.importing.scanners.base import build_reuse_environment_plan, normalize_path
from core.importing.scanners.bundle_scanner import ConfigBundleScanner
from core.importing.scanners.single_scanner import SinglePathScanner
from core.prefix_manager import PrefixManager
from core.settings_manager import SettingsManager
from services.importing.adhoc_scan_service import AdHocScanService
from services.importing.batch_import_service import BatchImportService
from services.importing.import_pipeline import (
    GameImportPipeline,
    ImportConflictKind,
    ImportOptions,
)
from viewmodels.language_manager import LanguageManager

logger = logging.getLogger(__name__)

_RESULT_HIDE_DELAY_MS = 5000


@dataclass
class _BatchItem:
    """批量导入候选列表内部条目。"""

    candidate: ImportCandidate
    selected: bool
    conflict_kind: str
    conflict_game: str


class ImportCandidateListModel(QAbstractListModel):
    """导入候选项列表模型。"""

    IndexRole = Qt.ItemDataRole.UserRole + 1
    SelectedRole = Qt.ItemDataRole.UserRole + 2
    CleanNameRole = Qt.ItemDataRole.UserRole + 3
    RootDirRole = Qt.ItemDataRole.UserRole + 4
    ExecutablePathRole = Qt.ItemDataRole.UserRole + 5
    VndbIdRole = Qt.ItemDataRole.UserRole + 6
    ConflictKindRole = Qt.ItemDataRole.UserRole + 7
    ConflictGameRole = Qt.ItemDataRole.UserRole + 8
    InLibraryRole = Qt.ItemDataRole.UserRole + 9

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._items: list[_BatchItem] = []

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._items)

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.IndexRole: b"index",
            self.SelectedRole: b"selected",
            self.CleanNameRole: b"cleanName",
            self.RootDirRole: b"rootDir",
            self.ExecutablePathRole: b"executablePath",
            self.VndbIdRole: b"vndbId",
            self.ConflictKindRole: b"conflictKind",
            self.ConflictGameRole: b"conflictGame",
            self.InLibraryRole: b"inLibrary",
        }

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._items):
            return None
        item = self._items[row]
        cand = item.candidate
        if role == self.IndexRole:
            return row
        if role == self.SelectedRole:
            return item.selected
        if role in (self.CleanNameRole, Qt.ItemDataRole.DisplayRole):
            return cand.clean_name
        if role == self.RootDirRole:
            return cand.root_dir
        if role == self.ExecutablePathRole:
            return cand.executable_path
        if role == self.VndbIdRole:
            return cand.vndb_id
        if role == self.ConflictKindRole:
            return item.conflict_kind
        if role == self.ConflictGameRole:
            return item.conflict_game
        if role == self.InLibraryRole:
            return item.conflict_kind != str(ImportConflictKind.NONE)
        return None

    @staticmethod
    def _make_item(
        candidate: ImportCandidate, conflict_kind: str, conflict_game: str
    ) -> _BatchItem:
        return _BatchItem(
            candidate=candidate,
            selected=str(conflict_kind) == str(ImportConflictKind.NONE),
            conflict_kind=str(conflict_kind),
            conflict_game=conflict_game,
        )

    @staticmethod
    def evaluate_candidates(
        candidates: list[ImportCandidate],
    ) -> list[tuple[ImportCandidate, str, str]]:
        """用同一份冲突索引批量计算候选项的库内冲突状态。"""
        conflict_index = GameImportPipeline.build_conflict_index()
        entries: list[tuple[ImportCandidate, str, str]] = []
        for cand in candidates:
            kind, game = GameImportPipeline.check_conflict(cand, index=conflict_index)
            entries.append((cand, str(kind), game))
        return entries

    def set_candidates(self, candidates: list[ImportCandidate]) -> None:
        new_items = [
            self._make_item(*entry) for entry in self.evaluate_candidates(candidates)
        ]
        self.beginResetModel()
        self._items = new_items
        self.endResetModel()

    def clear(self) -> None:
        if not self._items:
            return
        self.beginResetModel()
        self._items.clear()
        self.endResetModel()

    def append_candidates(
        self,
        entries: list[tuple[ImportCandidate, str, str]],
    ) -> int:
        """增量追加已算好冲突状态的候选条目，不重置或重排已有行。"""
        if not entries:
            return 0
        existing_keys = {
            normalize_path(item.candidate.executable_path or item.candidate.root_dir)
            for item in self._items
        }
        to_insert: list[_BatchItem] = []
        for candidate, conflict_kind, conflict_game in entries:
            key = normalize_path(candidate.executable_path or candidate.root_dir)
            if key and key in existing_keys:
                continue
            if key:
                existing_keys.add(key)
            to_insert.append(self._make_item(candidate, conflict_kind, conflict_game))
        if not to_insert:
            return 0
        start = len(self._items)
        self.beginInsertRows(QModelIndex(), start, start + len(to_insert) - 1)
        self._items.extend(to_insert)
        self.endInsertRows()
        return len(to_insert)

    def sort_after_scan(self) -> None:
        """扫描结束后统一按名称排序，保留扫描期间用户的勾选状态。"""
        if len(self._items) <= 1:
            return
        self.beginResetModel()
        self._items.sort(
            key=lambda item: (
                (item.candidate.clean_name or "").lower(),
                normalize_path(item.candidate.executable_path or item.candidate.root_dir),
            )
        )
        self.endResetModel()

    def items(self) -> list[_BatchItem]:
        return list(self._items)

    def selectable_count(self) -> int:
        return sum(
            1 for item in self._items if item.conflict_kind == str(ImportConflictKind.NONE)
        )

    def selected_count(self) -> int:
        return sum(
            1
            for item in self._items
            if item.selected and item.conflict_kind == str(ImportConflictKind.NONE)
        )

    def set_selected(self, row: int, selected: bool) -> bool:
        if row < 0 or row >= len(self._items):
            return False
        item = self._items[row]
        if item.conflict_kind != str(ImportConflictKind.NONE):
            return False
        val = bool(selected)
        if item.selected == val:
            return False
        item.selected = val
        idx = self.index(row, 0)
        self.dataChanged.emit(idx, idx, [self.SelectedRole])
        return True

    def select_all(self, selected: bool) -> None:
        val = bool(selected)
        for row, item in enumerate(self._items):
            target = val if item.conflict_kind == str(ImportConflictKind.NONE) else False
            if item.selected != target:
                item.selected = target
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx, [self.SelectedRole])

    def refresh_all_statuses(self) -> None:
        conflict_index = GameImportPipeline.build_conflict_index()
        for row, item in enumerate(self._items):
            conflict_kind, conflict_game = GameImportPipeline.check_conflict(
                item.candidate,
                index=conflict_index,
            )
            item.conflict_kind = str(conflict_kind)
            item.conflict_game = conflict_game
            if item.conflict_kind != str(ImportConflictKind.NONE) and item.selected:
                item.selected = False
            idx = self.index(row, 0)
            self.dataChanged.emit(
                idx,
                idx,
                [
                    self.SelectedRole,
                    self.ConflictKindRole,
                    self.ConflictGameRole,
                    self.InLibraryRole,
                ],
            )


class ImportCenterViewModel(QObject):
    """精简版游戏导入视图模型：扫描/手动添加 + 勾选 + 容器选择 + 后台批量导入。"""

    openedChanged = Signal()
    errorTextChanged = Signal()
    prefixesChanged = Signal()
    batchChanged = Signal()
    importProgressChanged = Signal()
    scanStateChanged = Signal()
    scanProgressChanged = Signal()
    errorOccurred = Signal(str, str)
    importFinished = Signal(str)
    folderPickerRequested = Signal()
    libraryPickerRequested = Signal()
    sourcesChanged = Signal()
    toastRequested = Signal(str, str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._opened = False
        self._error_text = ""
        self._scanning = False
        self._scan_current_dir = ""
        self._scan_visited_dirs = 0
        self._scan_found_count = 0
        self._scan_elapsed_seconds = 0
        self._scan_started_at = 0.0
        self._scan_empty_error_on_zero = False

        self._scan_timer = QTimer(self)
        self._scan_timer.setInterval(500)
        self._scan_timer.timeout.connect(self._on_scan_timer_tick)

        self._adhoc_scan_service = AdHocScanService(self)
        self._adhoc_scan_service.progressChanged.connect(self._on_adhoc_progress)
        self._adhoc_scan_service.candidatesBatch.connect(self._on_adhoc_batch)
        self._adhoc_scan_service.scanCompleted.connect(self._on_adhoc_completed)
        self._adhoc_scan_service.scanCancelled.connect(self._on_adhoc_cancelled)
        self._adhoc_scan_service.scanFailed.connect(self._on_adhoc_failed)

        self._available_prefixes: list[dict[str, Any]] = []

        self._batch_model = ImportCandidateListModel(self)
        self._batch_default_prefix = str(
            SettingsManager().get(config.USER_CONF_LAST_IMPORT_PREFIX, "") or ""
        ).strip()
        self._batch_folder_path = ""
        self._batch_source_id = ""

        self._batch_service = BatchImportService(self)
        self._batch_service.progressChanged.connect(self._on_import_progress)
        self._batch_service.itemIssue.connect(self._on_import_item_issue)
        self._batch_service.importCompleted.connect(self._on_import_completed)
        self._batch_service.importFailed.connect(self._on_import_failed)

        self._import_current = 0
        self._import_total = 0
        self._import_current_game = ""
        self._import_result_visible = False
        self._import_was_cancelled = False
        self._import_succeeded_count = 0
        self._import_skipped_count = 0
        self._import_details: list[dict[str, str]] = []
        self._import_details_expanded = False
        self._last_result_source_id = ""

        self._result_hide_timer = QTimer(self)
        self._result_hide_timer.setSingleShot(True)
        self._result_hide_timer.setInterval(_RESULT_HIDE_DELAY_MS)
        self._result_hide_timer.timeout.connect(self.dismissImportResult)

        LanguageManager.get_instance().languageChanged.connect(self._on_language_changed)
        self._reload_prefixes()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("ImportCenterViewModel", text)

    def _on_language_changed(self) -> None:
        self._batch_model.refresh_all_statuses()
        self.batchChanged.emit()
        self.importProgressChanged.emit()

    # ── 弹窗状态与列表属性 ───────────────────────────────────────

    def get_opened(self) -> bool:
        return self._opened

    def _set_opened(self, value: bool) -> None:
        val = bool(value)
        if val == self._opened:
            return
        self._opened = val
        self.openedChanged.emit()

    opened = Property(bool, get_opened, notify=openedChanged)

    def get_error_text(self) -> str:
        return self._error_text

    def _set_error_text(self, text: str) -> None:
        clean = str(text or "")
        if clean == self._error_text:
            return
        self._error_text = clean
        self.errorTextChanged.emit()

    errorText = Property(str, get_error_text, notify=errorTextChanged)

    def get_scanning(self) -> bool:
        return self._scanning

    def _set_scanning(self, value: bool) -> None:
        val = bool(value)
        if val == self._scanning:
            return
        self._scanning = val
        if val:
            self._scan_started_at = time.monotonic()
            self._scan_elapsed_seconds = 0
            self._scan_timer.start()
        else:
            self._scan_timer.stop()
        self.scanStateChanged.emit()

    scanning = Property(bool, get_scanning, notify=scanStateChanged)

    def get_scan_current_dir(self) -> str:
        return self._scan_current_dir

    scanCurrentDir = Property(str, get_scan_current_dir, notify=scanProgressChanged)

    def get_scan_visited_dirs(self) -> int:
        return self._scan_visited_dirs

    scanVisitedDirs = Property(int, get_scan_visited_dirs, notify=scanProgressChanged)

    def get_scan_found_count(self) -> int:
        return self._scan_found_count

    scanFoundCount = Property(int, get_scan_found_count, notify=scanProgressChanged)

    def get_scan_elapsed_seconds(self) -> int:
        return self._scan_elapsed_seconds

    scanElapsedSeconds = Property(int, get_scan_elapsed_seconds, notify=scanProgressChanged)

    def get_available_prefixes(self) -> list[dict[str, Any]]:
        return list(self._available_prefixes)

    availablePrefixes = Property("QVariantList", get_available_prefixes, notify=prefixesChanged)

    def get_batch_candidates(self) -> ImportCandidateListModel:
        return self._batch_model

    batchCandidates = Property(QObject, get_batch_candidates, constant=True)

    def get_batch_count(self) -> int:
        return self._batch_model.rowCount()

    batchCount = Property(int, get_batch_count, notify=batchChanged)

    def get_batch_selectable_count(self) -> int:
        return self._batch_model.selectable_count()

    batchSelectableCount = Property(int, get_batch_selectable_count, notify=batchChanged)

    def get_batch_selected_count(self) -> int:
        return self._batch_model.selected_count()

    batchSelectedCount = Property(int, get_batch_selected_count, notify=batchChanged)

    def get_batch_default_prefix(self) -> str:
        return self._batch_default_prefix

    def set_batch_default_prefix(self, value: str) -> None:
        val = str(value or "").strip()
        if val == self._batch_default_prefix:
            return
        self._batch_default_prefix = val
        if val:
            SettingsManager().set(config.USER_CONF_LAST_IMPORT_PREFIX, val)
        self.batchChanged.emit()

    batchDefaultPrefix = Property(
        str, get_batch_default_prefix, set_batch_default_prefix, notify=batchChanged
    )

    def get_batch_folder_path(self) -> str:
        return self._batch_folder_path

    batchFolderPath = Property(str, get_batch_folder_path, notify=batchChanged)

    # ── 侧栏后台导入进度属性 ─────────────────────────────────────

    def get_importing(self) -> bool:
        return self._batch_service.running

    importing = Property(bool, get_importing, notify=importProgressChanged)

    def get_import_current(self) -> int:
        return self._import_current

    importCurrent = Property(int, get_import_current, notify=importProgressChanged)

    def get_import_total(self) -> int:
        return self._import_total

    importTotal = Property(int, get_import_total, notify=importProgressChanged)

    def get_import_current_game(self) -> str:
        return self._import_current_game

    importCurrentGame = Property(str, get_import_current_game, notify=importProgressChanged)

    def get_import_result_visible(self) -> bool:
        return self._import_result_visible

    importResultVisible = Property(bool, get_import_result_visible, notify=importProgressChanged)

    def get_import_summary_text(self) -> str:
        if self._import_was_cancelled:
            return self._tr("Import cancelled: %1 imported, %2 skipped").replace(
                "%1", str(self._import_succeeded_count)
            ).replace("%2", str(self._import_skipped_count))
        return self._tr("Imported %1, %2 skipped").replace(
            "%1", str(self._import_succeeded_count)
        ).replace("%2", str(self._import_skipped_count))

    importSummaryText = Property(str, get_import_summary_text, notify=importProgressChanged)

    def get_import_succeeded_count(self) -> int:
        return self._import_succeeded_count

    importSucceededCount = Property(int, get_import_succeeded_count, notify=importProgressChanged)

    def get_import_skipped_count(self) -> int:
        return self._import_skipped_count

    importSkippedCount = Property(int, get_import_skipped_count, notify=importProgressChanged)

    def get_import_issue_count(self) -> int:
        return len(self._import_details)

    importIssueCount = Property(int, get_import_issue_count, notify=importProgressChanged)

    def get_import_details(self) -> list[dict[str, str]]:
        return list(self._import_details)

    importDetails = Property("QVariantList", get_import_details, notify=importProgressChanged)

    def get_import_details_expanded(self) -> bool:
        return self._import_details_expanded

    def set_import_details_expanded(self, expanded: bool) -> None:
        val = bool(expanded)
        if val == self._import_details_expanded:
            return
        self._import_details_expanded = val
        if val:
            self._result_hide_timer.stop()
        elif not self._batch_service.running and self._import_result_visible:
            self._result_hide_timer.start()
        self.importProgressChanged.emit()

    importDetailsExpanded = Property(
        bool,
        get_import_details_expanded,
        set_import_details_expanded,
        notify=importProgressChanged,
    )

    def get_last_result_source_id(self) -> str:
        return self._last_result_source_id

    lastResultSourceId = Property(str, get_last_result_source_id, notify=importProgressChanged)

    # ── 内部刷新与辅助 ───────────────────────────────────────────

    @staticmethod
    def _to_local_path(path_or_url: str) -> str:
        raw = str(path_or_url or "").strip()
        if not raw:
            return ""
        url = QUrl(raw)
        if url.isLocalFile():
            return url.toLocalFile()
        return raw

    def _reload_prefixes(self) -> None:
        all_prefixes = PrefixManager.get_all_prefixes()
        self._available_prefixes = [
            {
                "name": name,
                "type": str(info.get("type", "wine") or "wine"),
                "virtual": bool(info.get("virtual", False)),
            }
            for name, info in all_prefixes.items()
        ]
        valid_names = {item["name"] for item in self._available_prefixes}
        if self._batch_default_prefix and self._batch_default_prefix not in valid_names:
            self._batch_default_prefix = ""
        self.prefixesChanged.emit()

    def _populate_candidates(
        self,
        candidates: list[ImportCandidate],
        *,
        folder_path: str = "",
        source_id: str = "",
        append: bool = False,
    ) -> None:
        self._reload_prefixes()
        self._set_error_text("")
        if not append:
            self._batch_folder_path = folder_path
            self._batch_source_id = source_id
            self._batch_model.set_candidates(candidates)
        else:
            self._batch_model.append_candidates(
                ImportCandidateListModel.evaluate_candidates(candidates)
            )
        self.batchChanged.emit()
        self._set_opened(True)

    # ── 后台导入信号处理 ─────────────────────────────────────────

    def _on_import_progress(self, current: int, total: int, game_name: str) -> None:
        self._import_current = current
        self._import_total = total
        self._import_current_game = game_name
        self.importProgressChanged.emit()

    def _on_import_item_issue(self, game_name: str, status: str, message: str) -> None:
        self._import_details.append(
            {
                "name": game_name,
                "status": status,
                "message": message,
            }
        )
        self.importProgressChanged.emit()

    def _on_import_completed(self, result: ScanResult, was_cancelled: bool) -> None:
        self._import_was_cancelled = bool(was_cancelled)
        self._import_succeeded_count = result.success_count
        self._import_skipped_count = (
            result.skipped_count + result.conflict_count + result.failed_count
        )
        self._last_result_source_id = result.source_id
        self._import_result_visible = True
        self._import_current_game = ""
        self._batch_model.refresh_all_statuses()
        self.batchChanged.emit()
        self.importProgressChanged.emit()

        if not self._import_details_expanded:
            self._result_hide_timer.start()

        self.importFinished.emit("")

    def _on_import_failed(self, err: str) -> None:
        self._import_result_visible = False
        self._import_current_game = ""
        self.importProgressChanged.emit()
        self.errorOccurred.emit(self._tr("Batch Import"), err)

    # ── 对外 Slot ────────────────────────────────────────────────

    @Slot()
    @Slot(str)
    def openCenter(self, _tab: str = "") -> None:
        """打开导入弹窗并刷新容器列表。"""
        self._reload_prefixes()
        self._set_error_text("")
        self._batch_model.refresh_all_statuses()
        self.batchChanged.emit()
        self._set_opened(True)

    @Slot()
    def openFolderImport(self) -> None:
        """打开导入弹窗并请求弹出文件夹选择器。"""
        self.openCenter()
        self.folderPickerRequested.emit()

    @Slot()
    def openAddLibrary(self) -> None:
        """请求弹出目录选择器以添加游戏库并扫描。"""
        self.libraryPickerRequested.emit()

    @Slot(str, result=bool)
    def addLibraryAndScan(self, folder_url: str) -> bool:
        """将选中目录登记为常驻游戏库（去重复用），随后打开导入弹窗并扫描。"""
        local = self._to_local_path(folder_url)
        if not local or not Path(local).is_dir():
            self.errorOccurred.emit(
                self._tr("Add Game Library"),
                self._tr("Selected folder does not exist."),
            )
            return False

        norm_folder = normalize_path(local)
        try:
            source, created = SourceRepository.ensure_local_folder(norm_folder)
        except (OSError, ValueError) as exc:
            logger.error("登记游戏库目录失败: %s", exc)
            self.errorOccurred.emit(
                self._tr("Add Game Library"),
                str(exc),
            )
            return False

        if created:
            self.sourcesChanged.emit()
            self.toastRequested.emit(
                self._tr("Added game library \"%1\"").replace("%1", source.name),
                "success",
            )
        else:
            self.toastRequested.emit(
                self._tr("Game library \"%1\" already exists, scanning folder…").replace(
                    "%1", source.name
                ),
                "info",
            )

        return self.scanAdHocFolder(source.path)

    @Slot()
    def close(self) -> None:
        """关闭导入弹窗，若正在后台扫描则取消扫描。"""
        if self._scanning:
            self.cancelAdHocScan()
        self._set_error_text("")
        self._set_opened(False)

    @Slot()
    def cancelAdHocScan(self) -> None:
        """取消正在进行的临时目录后台扫描。"""
        self._adhoc_scan_service.cancel()

    @Slot(str, result=bool)
    def scanAdHocFolder(self, folder_url: str) -> bool:
        """在后台线程扫描选中的文件夹并增量填充候选列表。"""
        local = self._to_local_path(folder_url)
        if not local or not Path(local).is_dir():
            self.errorOccurred.emit(
                self._tr("Scan Folder"),
                self._tr("Selected folder does not exist."),
            )
            return False

        norm_folder = normalize_path(local)
        self._prepare_async_scan(norm_folder)
        self._adhoc_scan_service.scan_folder(
            norm_folder,
            default_prefix=self._batch_default_prefix,
        )
        return True

    @Slot(str, result=bool)
    def addSingleExecutable(self, file_url: str) -> bool:
        """手动添加单个可执行文件到候选列表。"""
        local = self._to_local_path(file_url)
        candidate, err = SinglePathScanner.scan(local)
        if candidate is None:
            self.errorOccurred.emit(
                self._tr("Import Game"),
                err or self._tr("Failed to scan selected executable."),
            )
            return False
        self._populate_candidates([candidate], append=True)
        return True

    @Slot(str, result=bool)
    def addBundleFile(self, file_url: str) -> bool:
        """手动添加 .json 配置文件到候选列表。"""
        local = self._to_local_path(file_url)
        candidate, err = ConfigBundleScanner.scan(local)
        if candidate is None:
            self.errorOccurred.emit(
                self._tr("Import Game"),
                err or self._tr("Failed to read import file."),
            )
            return False
        self._populate_candidates([candidate], append=True)
        return True

    def _prepare_async_scan(self, folder_path: str, *, empty_error_on_zero: bool = False) -> None:
        self._reload_prefixes()
        self._set_error_text("")
        self._batch_folder_path = folder_path
        self._batch_source_id = ""
        self._batch_model.clear()
        self._scan_current_dir = folder_path
        self._scan_visited_dirs = 0
        self._scan_found_count = 0
        self._scan_elapsed_seconds = 0
        self._scan_empty_error_on_zero = empty_error_on_zero
        self.batchChanged.emit()
        self.scanProgressChanged.emit()
        self._set_scanning(True)
        self._set_opened(True)

    def _on_scan_timer_tick(self) -> None:
        if not self._scanning:
            return
        elapsed = max(0, int(time.monotonic() - self._scan_started_at))
        if elapsed != self._scan_elapsed_seconds:
            self._scan_elapsed_seconds = elapsed
            self.scanProgressChanged.emit()

    def _on_adhoc_progress(self, current_dir: str, visited_dirs: int, found_count: int) -> None:
        self._scan_current_dir = current_dir
        self._scan_visited_dirs = visited_dirs
        self._scan_found_count = max(self._scan_found_count, found_count)
        self._scan_elapsed_seconds = max(0, int(time.monotonic() - self._scan_started_at))
        self.scanProgressChanged.emit()

    def _on_adhoc_batch(self, batch: list) -> None:
        if not batch:
            return
        entries = [(cand, kind, game) for cand, _prefix, kind, game in batch]
        inserted = self._batch_model.append_candidates(entries)
        if inserted > 0:
            self._scan_found_count = self._batch_model.rowCount()
            self.batchChanged.emit()
            self.scanProgressChanged.emit()

    def _on_adhoc_completed(self, summary: dict[str, Any]) -> None:
        self._scan_visited_dirs = int(summary.get("visited_dirs", self._scan_visited_dirs))
        self._scan_found_count = self._batch_model.rowCount()
        self._scan_elapsed_seconds = max(0, int(summary.get("elapsed_ms", 0) // 1000))
        self._set_scanning(False)
        self.scanProgressChanged.emit()

        if self._scan_empty_error_on_zero and self._scan_found_count == 0:
            self.errorOccurred.emit(
                self._tr("Import Game"),
                self._tr("No importable games were found in the dropped items."),
            )
            return

        self._batch_model.sort_after_scan()
        self.batchChanged.emit()

    def _on_adhoc_cancelled(self, summary: dict[str, Any]) -> None:
        self._scan_visited_dirs = int(summary.get("visited_dirs", self._scan_visited_dirs))
        self._scan_found_count = self._batch_model.rowCount()
        self._scan_elapsed_seconds = max(0, int(summary.get("elapsed_ms", 0) // 1000))
        self._set_scanning(False)
        self.scanProgressChanged.emit()
        self.batchChanged.emit()

    def _on_adhoc_failed(self, error_message: str) -> None:
        self._set_scanning(False)
        self.errorOccurred.emit(self._tr("Scan Folder"), error_message)

    @Slot("QVariantList", result=bool)
    def handleDroppedUrls(self, urls: list[str]) -> bool:
        """处理拖入的 .json、可执行文件或文件夹，扫描走后台线程不阻塞 GUI。"""
        paths = [self._to_local_path(item) for item in (urls or [])]
        paths = [p for p in paths if p]
        if not paths:
            return False

        single_dir = len(paths) == 1 and Path(paths[0]).is_dir()
        self._prepare_async_scan(
            normalize_path(paths[0]) if single_dir else "",
            empty_error_on_zero=True,
        )
        self._adhoc_scan_service.scan_dropped_paths(
            paths,
            default_prefix=self._batch_default_prefix,
        )
        return True

    @Slot(str, object)
    def loadPreviewFromSource(self, source_id: str, candidates: list[ImportCandidate]) -> None:
        """接收 LibrarySourcesViewModel 产出的预览候选列表。"""
        source = SourceRepository.get_source(source_id)
        folder_path = source.path if source is not None else ""
        if source is not None and source.default_prefix:
            self.set_batch_default_prefix(source.default_prefix)
        self._populate_candidates(
            list(candidates or []),
            folder_path=folder_path,
            source_id=source_id,
        )

    @Slot(int, bool)
    def setBatchItemSelected(self, index: int, selected: bool) -> None:
        if self._batch_model.set_selected(index, selected):
            self.batchChanged.emit()

    @Slot(bool)
    def selectAllBatch(self, selected: bool) -> None:
        self._batch_model.select_all(selected)
        self.batchChanged.emit()

    @Slot()
    def startBatchImport(self) -> None:
        """校验选中的游戏与容器后关闭弹窗，在后台逐个入库。"""
        if self._batch_service.running:
            self._set_error_text(self._tr("A batch import is already running."))
            return
        if self._scanning:
            return

        all_rows = self._batch_model.items()
        selected_rows = [
            row
            for row in all_rows
            if row.selected and row.conflict_kind == str(ImportConflictKind.NONE)
        ]
        if not selected_rows:
            msg = self._tr("Please select at least one game to import.")
            self._set_error_text(msg)
            self.errorOccurred.emit(self._tr("Batch Import"), msg)
            return

        prefix_name = self._batch_default_prefix.strip()
        env = build_reuse_environment_plan(prefix_name) if prefix_name else None
        if (
            env is None
            or env.mode not in (EnvironmentMode.REUSE_EXISTING, EnvironmentMode.VIRTUAL)
            or not env.prefix_exists
        ):
            msg = self._tr("Please select a container.")
            self._set_error_text(msg)
            self.errorOccurred.emit(self._tr("Batch Import"), msg)
            return

        self._set_error_text("")
        self._result_hide_timer.stop()

        self._import_current = 0
        self._import_total = len(selected_rows)
        self._import_current_game = ""
        self._import_result_visible = False
        self._import_was_cancelled = False
        self._import_succeeded_count = 0
        self._import_skipped_count = 0
        self._import_details = []
        self._import_details_expanded = False
        self._last_result_source_id = ""

        # 点导入后立即关闭弹窗
        self.close()

        source_obj = (
            SourceRepository.get_source(self._batch_source_id)
            if self._batch_source_id
            else None
        )
        source_name = (
            source_obj.name
            if source_obj is not None
            else (
                Path(self._batch_folder_path).name
                if self._batch_folder_path
                else "Batch Import"
            )
        )
        entries = [
            (
                row.candidate,
                row.selected and row.conflict_kind == str(ImportConflictKind.NONE),
            )
            for row in all_rows
        ]
        options = ImportOptions(
            allow_risky_fields=False,
            auto_fetch_metadata=True,
            save_local_meta=True,
            force_without_vndb=True,
        )

        self._batch_service.start_import(
            entries,
            prefix_name=prefix_name,
            source_id=self._batch_source_id,
            source_name=source_name,
            options=options,
        )
        self.importProgressChanged.emit()

    @Slot()
    def cancelBatchImport(self) -> None:
        """取消正在进行的后台批量导入。"""
        self._batch_service.cancel()

    @Slot()
    def toggleImportDetailsExpanded(self) -> None:
        """展开或收起侧栏导入详情。"""
        self.set_import_details_expanded(not self._import_details_expanded)

    @Slot()
    def dismissImportResult(self) -> None:
        """隐藏侧栏导入完成提示。"""
        self._result_hide_timer.stop()
        if not self._import_result_visible and not self._import_details_expanded:
            return
        self._import_result_visible = False
        self._import_details_expanded = False
        self.importProgressChanged.emit()
