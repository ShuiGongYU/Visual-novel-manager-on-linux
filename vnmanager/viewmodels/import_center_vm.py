from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime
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

from core.importing.bundle_parser import ConfigBundleParser
from core.importing.models import (
    EnvironmentMode,
    EnvironmentPlan,
    GameSource,
    ImportCandidate,
    ScanItemStatus,
    ScanResult,
    ScanResultItem,
    SourceType,
)
from core.importing.repositories import ScanResultRepository, SourceRepository
from core.importing.scanners.base import build_reuse_environment_plan, normalize_path
from core.importing.scanners.bundle_scanner import ConfigBundleScanner
from core.importing.scanners.single_scanner import SinglePathScanner
from core.prefix_manager import PrefixManager
from services.importing.adhoc_scan_service import AdHocScanService
from services.importing.import_pipeline import (
    GameImportPipeline,
    ImportConflictKind,
    ImportOptions,
)
from viewmodels.console_vm import ConsoleSession
from viewmodels.language_manager import LanguageManager
from viewmodels.name_suggestions import NameSuggestionProvider

logger = logging.getLogger(__name__)

_VALID_TABS = frozenset({"folder", "single", "bundle"})
BUNDLE_PREFIX_SENTINEL = "__bundle__"


@dataclass
class _BatchItem:
    """批量导入候选列表内部条目。"""

    candidate: ImportCandidate
    selected: bool
    prefix_name: str
    conflict_kind: str
    conflict_game: str
    status_text: str


class ImportCandidateListModel(QAbstractListModel):
    """批量目录扫描与多路径拖拽产出的候选项列表模型。"""

    IndexRole = Qt.ItemDataRole.UserRole + 1
    SelectedRole = Qt.ItemDataRole.UserRole + 2
    CleanNameRole = Qt.ItemDataRole.UserRole + 3
    RootDirRole = Qt.ItemDataRole.UserRole + 4
    ExecutablePathRole = Qt.ItemDataRole.UserRole + 5
    CandidateExecutablesRole = Qt.ItemDataRole.UserRole + 6
    VndbIdRole = Qt.ItemDataRole.UserRole + 7
    PrefixNameRole = Qt.ItemDataRole.UserRole + 8
    LocalMetaLoadedRole = Qt.ItemDataRole.UserRole + 9
    ConflictKindRole = Qt.ItemDataRole.UserRole + 10
    ConflictGameRole = Qt.ItemDataRole.UserRole + 11
    StatusTextRole = Qt.ItemDataRole.UserRole + 12

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._items: list[_BatchItem] = []

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("ImportCandidateListModel", text)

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
            self.CandidateExecutablesRole: b"candidateExecutables",
            self.VndbIdRole: b"vndbId",
            self.PrefixNameRole: b"prefixName",
            self.LocalMetaLoadedRole: b"localMetaLoaded",
            self.ConflictKindRole: b"conflictKind",
            self.ConflictGameRole: b"conflictGame",
            self.StatusTextRole: b"statusText",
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
        if role == self.CandidateExecutablesRole:
            return list(cand.candidate_executables)
        if role == self.VndbIdRole:
            return cand.vndb_id
        if role == self.PrefixNameRole:
            return item.prefix_name
        if role == self.LocalMetaLoadedRole:
            return bool(cand.local_meta_loaded)
        if role == self.ConflictKindRole:
            return item.conflict_kind
        if role == self.ConflictGameRole:
            return item.conflict_game
        if role == self.StatusTextRole:
            return item.status_text
        return None

    @staticmethod
    def _build_status_text(
        conflict_kind: str,
        conflict_game: str,
        prefix_name: str,
    ) -> str:
        if conflict_kind == ImportConflictKind.PATH_EXISTS:
            return ImportCandidateListModel._tr("Already in library ({name})").format(
                name=conflict_game
            )
        if conflict_kind == ImportConflictKind.VNDB_EXISTS:
            return ImportCandidateListModel._tr("VNDB conflict ({name})").format(
                name=conflict_game
            )
        if conflict_kind == ImportConflictKind.NAME_ONLY:
            return ImportCandidateListModel._tr("Name conflict ({name})").format(
                name=conflict_game
            )
        if not prefix_name or PrefixManager.resolve_prefix_info(prefix_name) is None:
            return ImportCandidateListModel._tr("Select a Prefix")
        return ImportCandidateListModel._tr("Ready")

    def _evaluate_item(self, item: _BatchItem) -> None:
        conflict_kind, conflict_game = GameImportPipeline.check_conflict(item.candidate)
        item.conflict_kind = str(conflict_kind)
        item.conflict_game = conflict_game
        item.status_text = self._build_status_text(
            item.conflict_kind, conflict_game, item.prefix_name
        )

    def set_candidates(self, entries: list[tuple[ImportCandidate, str]]) -> None:
        conflict_index = GameImportPipeline.build_conflict_index()
        new_items: list[_BatchItem] = []
        for candidate, prefix_name in entries:
            conflict_kind, conflict_game = GameImportPipeline.check_conflict(
                candidate,
                index=conflict_index,
            )
            clean_prefix = str(prefix_name or "").strip()
            status_text = self._build_status_text(
                str(conflict_kind), conflict_game, clean_prefix
            )
            new_items.append(
                _BatchItem(
                    candidate=candidate,
                    selected=(conflict_kind == ImportConflictKind.NONE),
                    prefix_name=clean_prefix,
                    conflict_kind=str(conflict_kind),
                    conflict_game=conflict_game,
                    status_text=status_text,
                )
            )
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
        entries: list[tuple[ImportCandidate, str, str, str]],
    ) -> int:
        """增量追加已算好冲突状态的候选条目，不重置或重排已有行。"""
        if not entries:
            return 0
        existing_keys = {
            normalize_path(item.candidate.executable_path or item.candidate.root_dir)
            for item in self._items
        }
        to_insert: list[_BatchItem] = []
        for candidate, prefix_name, conflict_kind, conflict_game in entries:
            key = normalize_path(candidate.executable_path or candidate.root_dir)
            if key and key in existing_keys:
                continue
            if key:
                existing_keys.add(key)
            clean_prefix = str(prefix_name or "").strip()
            status_text = self._build_status_text(
                str(conflict_kind), conflict_game, clean_prefix
            )
            to_insert.append(
                _BatchItem(
                    candidate=candidate,
                    selected=(conflict_kind == ImportConflictKind.NONE),
                    prefix_name=clean_prefix,
                    conflict_kind=str(conflict_kind),
                    conflict_game=conflict_game,
                    status_text=status_text,
                )
            )
        if not to_insert:
            return 0
        start = len(self._items)
        end = start + len(to_insert) - 1
        self.beginInsertRows(QModelIndex(), start, end)
        self._items.extend(to_insert)
        self.endInsertRows()
        return len(to_insert)

    def sort_after_scan(self) -> None:
        """扫描结束后统一按名称排序，保留扫描期间用户的编辑状态。"""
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

    def selected_count(self) -> int:
        return sum(1 for item in self._items if item.selected)

    def set_selected(self, row: int, selected: bool) -> bool:
        if row < 0 or row >= len(self._items):
            return False
        val = bool(selected)
        if self._items[row].selected == val:
            return False
        self._items[row].selected = val
        idx = self.index(row, 0)
        self.dataChanged.emit(idx, idx, [self.SelectedRole])
        return True

    def select_all(self, selected: bool) -> None:
        val = bool(selected)
        for row, item in enumerate(self._items):
            if item.selected != val:
                item.selected = val
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx, [self.SelectedRole])

    def set_prefix(self, row: int, prefix_name: str) -> bool:
        if row < 0 or row >= len(self._items):
            return False
        item = self._items[row]
        clean_prefix = str(prefix_name or "").strip()
        item.prefix_name = clean_prefix
        item.candidate.game_data["prefix"] = clean_prefix
        item.candidate.environment = (
            build_reuse_environment_plan(clean_prefix) if clean_prefix else None
        )
        self._evaluate_item(item)
        idx = self.index(row, 0)
        self.dataChanged.emit(idx, idx, [self.PrefixNameRole, self.StatusTextRole])
        return True

    def apply_default_prefix(self, prefix_name: str) -> None:
        for row in range(len(self._items)):
            self.set_prefix(row, prefix_name)

    def set_executable(self, row: int, exe_path: str) -> bool:
        if row < 0 or row >= len(self._items):
            return False
        item = self._items[row]
        clean_exe = str(exe_path or "").strip()
        item.candidate.executable_path = clean_exe
        item.candidate.game_data["path"] = clean_exe
        if clean_exe and clean_exe not in item.candidate.candidate_executables:
            item.candidate.candidate_executables.insert(0, clean_exe)
        self._evaluate_item(item)
        idx = self.index(row, 0)
        self.dataChanged.emit(
            idx,
            idx,
            [
                self.ExecutablePathRole,
                self.CandidateExecutablesRole,
                self.ConflictKindRole,
                self.ConflictGameRole,
                self.StatusTextRole,
            ],
        )
        return True

    def set_name(self, row: int, name: str) -> bool:
        if row < 0 or row >= len(self._items):
            return False
        item = self._items[row]
        clean_name = str(name or "").strip()
        item.candidate.clean_name = clean_name
        item.candidate.game_data["name"] = clean_name
        self._evaluate_item(item)
        idx = self.index(row, 0)
        self.dataChanged.emit(
            idx,
            idx,
            [
                self.CleanNameRole,
                self.ConflictKindRole,
                self.ConflictGameRole,
                self.StatusTextRole,
            ],
        )
        return True

    def refresh_all_statuses(self) -> None:
        conflict_index = GameImportPipeline.build_conflict_index()
        for row, item in enumerate(self._items):
            conflict_kind, conflict_game = GameImportPipeline.check_conflict(
                item.candidate,
                index=conflict_index,
            )
            item.conflict_kind = str(conflict_kind)
            item.conflict_game = conflict_game
            item.status_text = self._build_status_text(
                item.conflict_kind, conflict_game, item.prefix_name
            )
            idx = self.index(row, 0)
            self.dataChanged.emit(
                idx,
                idx,
                [self.ConflictKindRole, self.ConflictGameRole, self.StatusTextRole],
            )


class ImportCenterViewModel(QObject):
    """统一游戏导入中心视图模型，整合文件夹批量扫描、单路径回填与配置包/模板导入。"""

    openedChanged = Signal()
    activeTabChanged = Signal()
    errorTextChanged = Signal()
    busyChanged = Signal()
    formChanged = Signal()
    batchChanged = Signal()
    scanStateChanged = Signal()
    scanProgressChanged = Signal()
    errorOccurred = Signal(str, str)
    importFinished = Signal(str)

    def __init__(
        self,
        *,
        console: Optional[ConsoleSession] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._console = console
        self._opened = False
        self._active_tab = "folder"
        self._error_text = ""
        self._busy = False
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

        self._name = ""
        self._path = ""
        self._vndb = ""
        self._selected_prefix = ""
        self._available_prefixes: list[dict[str, Any]] = []
        self._builtin_templates: list[dict[str, Any]] = []
        self._selected_template_id = ""
        self._bundle_path = ""
        self._game_data: dict[str, Any] = {}
        self._prefix_data: dict[str, Any] = {}
        self._bundle_environment: Optional[EnvironmentPlan] = None
        self._single_root_dir = ""
        self._local_meta_loaded = False

        self._game_rows: list[dict[str, str]] = []
        self._prefix_rows: list[dict[str, str]] = []
        self._conflict_details: list[str] = []
        self._risk_warnings: list[str] = []
        self._allow_risky_fields = False
        self._auto_fetch_metadata = True
        self._save_local_meta = True

        self._name_suggestions = NameSuggestionProvider(source="vndb", parent=self)

        self._batch_model = ImportCandidateListModel(self)
        self._batch_default_prefix = ""
        self._batch_folder_path = ""
        self._batch_source_id = ""

        LanguageManager.get_instance().languageChanged.connect(self._on_language_changed)

    def set_console(self, console: Optional[ConsoleSession]) -> None:
        self._console = console

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("ImportCenterViewModel", text)

    def _on_language_changed(self) -> None:
        if self._opened:
            self._rebuild_readonly_rows()
            self.formChanged.emit()
        self._batch_model.refresh_all_statuses()
        self.batchChanged.emit()

    # ── 窗口与模式属性 ───────────────────────────────────────────

    def get_opened(self) -> bool:
        return self._opened

    def _set_opened(self, value: bool) -> None:
        val = bool(value)
        if val == self._opened:
            return
        self._opened = val
        self.openedChanged.emit()

    opened = Property(bool, get_opened, notify=openedChanged)

    def get_active_tab(self) -> str:
        return self._active_tab

    def set_active_tab(self, tab: str) -> None:
        normalized = tab if tab in _VALID_TABS else "folder"
        if normalized == self._active_tab:
            return
        self._active_tab = normalized
        self.activeTabChanged.emit()

    activeTab = Property(str, get_active_tab, set_active_tab, notify=activeTabChanged)

    def get_error_text(self) -> str:
        return self._error_text

    def _set_error_text(self, text: str) -> None:
        val = text or ""
        if val == self._error_text:
            return
        self._error_text = val
        self.errorTextChanged.emit()

    errorText = Property(str, get_error_text, notify=errorTextChanged)

    def get_busy(self) -> bool:
        return self._busy

    def _set_busy(self, value: bool) -> None:
        val = bool(value)
        if val == self._busy:
            return
        self._busy = val
        self.busyChanged.emit()

    busy = Property(bool, get_busy, notify=busyChanged)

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

    # ── 单游戏 / 配置包表单属性 ──────────────────────────────────

    def get_name(self) -> str:
        return self._name

    def set_name(self, value: str) -> None:
        val = value or ""
        if val == self._name:
            return
        self._name = val
        self.formChanged.emit()

    name = Property(str, get_name, set_name, notify=formChanged)

    def get_path(self) -> str:
        return self._path

    def set_path(self, value: str) -> None:
        val = value or ""
        if val == self._path:
            return
        self._path = val
        self.formChanged.emit()

    path = Property(str, get_path, set_path, notify=formChanged)

    def get_vndb(self) -> str:
        return self._vndb

    def set_vndb(self, value: str) -> None:
        val = value or ""
        if val == self._vndb:
            return
        self._vndb = val
        self.formChanged.emit()

    vndb = Property(str, get_vndb, set_vndb, notify=formChanged)

    def get_selected_prefix(self) -> str:
        return self._selected_prefix

    def set_selected_prefix(self, value: str) -> None:
        val = str(value or "").strip()
        if val == self._selected_prefix:
            return
        self._selected_prefix = val
        self._rebuild_readonly_rows()
        self.formChanged.emit()

    selectedPrefix = Property(
        str, get_selected_prefix, set_selected_prefix, notify=formChanged
    )

    def get_available_prefixes(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._available_prefixes]

    availablePrefixes = Property("QVariantList", get_available_prefixes, notify=formChanged)

    def get_builtin_templates(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._builtin_templates]

    builtinTemplates = Property("QVariantList", get_builtin_templates, notify=formChanged)

    def get_selected_template_id(self) -> str:
        return self._selected_template_id

    selectedTemplateId = Property(str, get_selected_template_id, notify=formChanged)

    def get_bundle_path(self) -> str:
        return self._bundle_path

    bundlePath = Property(str, get_bundle_path, notify=formChanged)

    def get_game_rows(self) -> list[dict[str, str]]:
        return [dict(row) for row in self._game_rows]

    gameRows = Property("QVariantList", get_game_rows, notify=formChanged)

    def get_prefix_rows(self) -> list[dict[str, str]]:
        return [dict(row) for row in self._prefix_rows]

    prefixRows = Property("QVariantList", get_prefix_rows, notify=formChanged)

    def get_conflict_details(self) -> list[str]:
        return list(self._conflict_details)

    conflictDetails = Property("QVariantList", get_conflict_details, notify=formChanged)

    def get_risk_warnings(self) -> list[str]:
        return list(self._risk_warnings)

    riskWarnings = Property("QVariantList", get_risk_warnings, notify=formChanged)

    def get_allow_risky_fields(self) -> bool:
        return self._allow_risky_fields

    def set_allow_risky_fields(self, value: bool) -> None:
        val = bool(value)
        if val == self._allow_risky_fields:
            return
        self._allow_risky_fields = val
        self.formChanged.emit()

    allowRiskyFields = Property(
        bool, get_allow_risky_fields, set_allow_risky_fields, notify=formChanged
    )

    def get_auto_fetch_metadata(self) -> bool:
        return self._auto_fetch_metadata

    def set_auto_fetch_metadata(self, value: bool) -> None:
        val = bool(value)
        if val == self._auto_fetch_metadata:
            return
        self._auto_fetch_metadata = val
        self.formChanged.emit()

    autoFetchMetadata = Property(
        bool, get_auto_fetch_metadata, set_auto_fetch_metadata, notify=formChanged
    )

    def get_save_local_meta(self) -> bool:
        return self._save_local_meta

    def set_save_local_meta(self, value: bool) -> None:
        val = bool(value)
        if val == self._save_local_meta:
            return
        self._save_local_meta = val
        self.formChanged.emit()

    saveLocalMeta = Property(
        bool, get_save_local_meta, set_save_local_meta, notify=formChanged
    )

    def get_name_suggestions(self) -> NameSuggestionProvider:
        return self._name_suggestions

    nameSuggestions = Property(QObject, get_name_suggestions, constant=True)

    def get_local_meta_loaded(self) -> bool:
        return self._local_meta_loaded

    localMetaLoaded = Property(bool, get_local_meta_loaded, notify=formChanged)

    def get_has_bundle_prefix(self) -> bool:
        return self._bundle_environment is not None

    hasBundlePrefix = Property(bool, get_has_bundle_prefix, notify=formChanged)

    def get_bundle_prefix_name(self) -> str:
        return self._bundle_environment.prefix_name if self._bundle_environment is not None else ""

    bundlePrefixName = Property(str, get_bundle_prefix_name, notify=formChanged)

    def get_runner_installed(self) -> bool:
        plan = self._effective_environment_plan()
        if plan is None:
            return False
        return plan.mode == EnvironmentMode.VIRTUAL or bool(plan.runner_installed)

    runnerInstalled = Property(bool, get_runner_installed, notify=formChanged)

    def get_runner_needs_download(self) -> bool:
        plan = self._effective_environment_plan()
        if plan is None:
            return False
        return plan.mode == EnvironmentMode.CREATE_FROM_BUNDLE and not plan.runner_installed

    runnerNeedsDownload = Property(bool, get_runner_needs_download, notify=formChanged)

    def get_effective_prefix_name(self) -> str:
        plan = self._effective_environment_plan()
        return plan.prefix_name if plan is not None else ""

    effectivePrefixName = Property(str, get_effective_prefix_name, notify=formChanged)

    def get_effective_runner_name(self) -> str:
        plan = self._effective_environment_plan()
        return plan.runner_name if plan is not None else ""

    effectiveRunnerName = Property(str, get_effective_runner_name, notify=formChanged)

    # ── 批量扫描预览属性 ─────────────────────────────────────────

    def get_batch_candidates(self) -> ImportCandidateListModel:
        return self._batch_model

    batchCandidates = Property(QObject, get_batch_candidates, constant=True)

    def get_batch_count(self) -> int:
        return self._batch_model.rowCount()

    batchCount = Property(int, get_batch_count, notify=batchChanged)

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
        self.batchChanged.emit()

    batchDefaultPrefix = Property(
        str, get_batch_default_prefix, set_batch_default_prefix, notify=batchChanged
    )

    def get_batch_folder_path(self) -> str:
        return self._batch_folder_path

    batchFolderPath = Property(str, get_batch_folder_path, notify=batchChanged)

    # ── 内部刷新与预检计算 ───────────────────────────────────────

    @staticmethod
    def _to_local_path(path_or_url: str) -> str:
        raw = str(path_or_url or "").strip()
        if not raw:
            return ""
        url = QUrl(raw)
        if url.isLocalFile():
            return url.toLocalFile()
        return raw

    def _reload_catalogs(self) -> None:
        all_prefixes = PrefixManager.get_all_prefixes()
        self._available_prefixes = [
            {
                "name": name,
                "type": str(info.get("type", "wine") or "wine"),
                "virtual": bool(info.get("virtual", False)),
            }
            for name, info in all_prefixes.items()
        ]
        self._builtin_templates = ConfigBundleParser.list_builtin_templates()

    def _effective_environment_plan(self) -> Optional[EnvironmentPlan]:
        if self._selected_prefix == BUNDLE_PREFIX_SENTINEL:
            return self._bundle_environment
        if not self._selected_prefix:
            return None
        plan = build_reuse_environment_plan(self._selected_prefix)
        if (
            plan is not None
            and self._bundle_environment is not None
            and self._bundle_environment.mode == EnvironmentMode.REUSE_EXISTING
            and self._bundle_environment.prefix_name == plan.prefix_name
        ):
            plan.prefix_conflict_details = list(
                self._bundle_environment.prefix_conflict_details
            )
        return plan

    def _rebuild_readonly_rows(self) -> None:
        g = self._game_data
        g_rows: list[dict[str, str]] = []
        update_date = str(g.get("update_date", "") or "")
        if update_date:
            g_rows.append({"label": self._tr("Last Updated Date"), "value": update_date})

        umu_id = str(g.get("umu-gameid", "umu-default") or "umu-default")
        umu_store = str(g.get("umu-store", "none") or "none")
        if umu_id != "umu-default":
            g_rows.append({"label": self._tr("UMU Game ID"), "value": umu_id})
        if umu_store != "none":
            g_rows.append({"label": self._tr("UMU Store"), "value": umu_store})

        envvars = g.get("envvar") or {}
        env_text = (
            "\n".join(f"{k}={v}" for k, v in envvars.items())
            if envvars
            else self._tr("None")
        )
        g_rows.append({"label": self._tr("Env Vars"), "value": env_text})

        gamescope = g.get("gamescope") or {}
        gs_val = (
            str(gamescope.get("parameters", ""))
            if gamescope.get("enabled") == "true"
            else self._tr("Disabled")
        )
        g_rows.append({"label": self._tr("Gamescope"), "value": gs_val})

        upscaler = g.get("rtUpscaler") or {}
        if upscaler.get("enabled") == "true":
            g_rows.append(
                {
                    "label": self._tr("Upscaler"),
                    "value": str(upscaler.get("parameters", "")),
                }
            )

        dlloverrides = g.get("dlloverride") or {}
        if dlloverrides:
            g_rows.append(
                {
                    "label": self._tr("DLL Overrides"),
                    "value": "  ".join(f"{k}={v}" for k, v in dlloverrides.items()),
                }
            )

        plan = self._effective_environment_plan()
        p_rows: list[dict[str, str]] = []
        conflicts: list[str] = []

        if plan is not None:
            if plan.mode == EnvironmentMode.VIRTUAL:
                action_text = self._tr("Virtual Prefix (No creation needed)")
            elif plan.mode == EnvironmentMode.REUSE_EXISTING:
                action_text = (
                    self._tr("Reuse existing Prefix")
                    if plan.prefix_exists
                    else self._tr("Prefix missing")
                )
            else:
                action_text = self._tr("Create new Prefix from bundle")

            if plan.mode == EnvironmentMode.VIRTUAL:
                runner_status = self._tr("Built-in")
            elif plan.runner_installed:
                runner_status = self._tr("Installed")
            elif plan.mode == EnvironmentMode.CREATE_FROM_BUNDLE:
                runner_status = self._tr("Will download & install")
            else:
                runner_status = self._tr("Not installed")

            p_rows.extend(
                [
                    {"label": self._tr("Prefix Name"), "value": plan.prefix_name},
                    {"label": self._tr("Prefix Action"), "value": action_text},
                    {"label": self._tr("Type"), "value": plan.runner_type},
                    {"label": self._tr("Runner"), "value": plan.runner_name},
                    {"label": self._tr("Runner Status"), "value": runner_status},
                ]
            )
            conflicts = list(plan.prefix_conflict_details)

            raw_pfx = (
                self._prefix_data
                if self._selected_prefix == BUNDLE_PREFIX_SENTINEL and self._prefix_data
                else plan.prefix_data
            )
            if isinstance(raw_pfx, dict) and plan.mode != EnvironmentMode.VIRTUAL:
                yes_no = lambda flag: self._tr("Yes") if flag else self._tr("No")
                codecs = str(raw_pfx.get("codecs", "") or "")
                winetricks = str(raw_pfx.get("winetricks", "") or "")
                if codecs:
                    p_rows.append({"label": self._tr("Codecs"), "value": codecs})
                if winetricks:
                    p_rows.append({"label": self._tr("Winetricks"), "value": winetricks})
                p_rows.extend(
                    [
                        {
                            "label": self._tr("Fonts"),
                            "value": yes_no(raw_pfx.get("fonts", False)),
                        },
                        {
                            "label": self._tr("DPI"),
                            "value": yes_no(raw_pfx.get("dpi", False)),
                        },
                        {
                            "label": self._tr("Wayland Driver"),
                            "value": yes_no(raw_pfx.get("wayland", False)),
                        },
                        {
                            "label": self._tr("32 bit prefix"),
                            "value": yes_no(raw_pfx.get("threetwop", False)),
                        },
                    ]
                )

        self._game_rows = g_rows
        self._prefix_rows = p_rows
        self._conflict_details = conflicts

    def _populate_bundle_candidate(
        self,
        candidate: ImportCandidate,
        *,
        bundle_path: str,
        template_id: str,
        prefix_data: dict[str, Any],
    ) -> None:
        self._name_suggestions.clear()
        self._set_error_text("")
        self._game_data = dict(candidate.game_data)
        self._prefix_data = dict(prefix_data)
        self._bundle_environment = candidate.environment
        self._bundle_path = bundle_path
        self._selected_template_id = template_id
        self._single_root_dir = candidate.root_dir
        self._local_meta_loaded = False

        self._name = candidate.clean_name
        self._path = candidate.executable_path
        self._vndb = candidate.vndb_id
        self._risk_warnings = list(candidate.risk_warnings)
        self._allow_risky_fields = False

        env = candidate.environment
        if env is None:
            self._selected_prefix = ""
        elif env.mode == EnvironmentMode.CREATE_FROM_BUNDLE:
            self._selected_prefix = BUNDLE_PREFIX_SENTINEL
        elif env.prefix_exists:
            self._selected_prefix = env.prefix_name
        else:
            self._selected_prefix = BUNDLE_PREFIX_SENTINEL

        self._rebuild_readonly_rows()
        self.set_active_tab("bundle")
        self.formChanged.emit()
        self._set_opened(True)

    # ── 对外 Slot ────────────────────────────────────────────────

    @Slot()
    @Slot(str)
    def openCenter(self, tab: str = "folder") -> None:
        """打开统一导入中心并切换到目标标签页。"""
        self._reload_catalogs()
        self._set_error_text("")
        self.set_active_tab(tab)
        self.formChanged.emit()
        self._set_opened(True)

    @Slot()
    def close(self) -> None:
        """关闭导入中心，若正在后台扫描则取消扫描并清理状态。"""
        if self._scanning:
            self.cancelAdHocScan()
        self._name_suggestions.clear()
        self._set_error_text("")
        self._set_opened(False)

    @Slot()
    def cancelAdHocScan(self) -> None:
        """取消正在进行的临时目录后台扫描。"""
        self._adhoc_scan_service.cancel()

    @Slot(str, result=bool)
    def openBundleFile(self, file_url: str) -> bool:
        """加载外部配置包 .json 并切到配置包标签页展示预检结果与风险告警。"""
        local = self._to_local_path(file_url)
        candidate, err = ConfigBundleScanner.scan(local)
        if candidate is None:
            self.errorOccurred.emit(
                self._tr("Import Game"),
                err or self._tr("Failed to read import file."),
            )
            return False

        bundle, _ = ConfigBundleParser.load(local)
        prefix_data = dict((bundle or {}).get("prefix") or {})
        self._reload_catalogs()
        self._populate_bundle_candidate(
            candidate,
            bundle_path=str(local),
            template_id="",
            prefix_data=prefix_data,
        )
        return True

    @Slot(str, result=bool)
    def selectBuiltinTemplate(self, template_id: str) -> bool:
        """加载内置 game_import_jsons 模板并填入表单。"""
        self._reload_catalogs()
        matched = next(
            (tpl for tpl in self._builtin_templates if tpl.get("id") == template_id),
            None,
        )
        if matched is None:
            self.errorOccurred.emit(
                self._tr("Import Template"),
                self._tr("Template '{id}' not found.").format(id=template_id),
            )
            return False

        tpl_path = str(matched.get("path", "") or "")
        candidate, err = ConfigBundleScanner.scan(tpl_path)
        if candidate is None:
            self.errorOccurred.emit(
                self._tr("Import Template"),
                err or self._tr("Failed to load template."),
            )
            return False

        bundle, _ = ConfigBundleParser.load(tpl_path)
        prefix_data = dict((bundle or {}).get("prefix") or {})
        self._populate_bundle_candidate(
            candidate,
            bundle_path=tpl_path,
            template_id=template_id,
            prefix_data=prefix_data,
        )
        return True

    @Slot(str, result=bool)
    def openSinglePath(self, path_or_url: str) -> bool:
        """加载单个可执行文件或单个游戏目录；存在 .vnmanager/meta.json 时自动回填全部字段。"""
        local = self._to_local_path(path_or_url)
        candidate, err = SinglePathScanner.scan(local)
        if candidate is None:
            self.errorOccurred.emit(
                self._tr("Import Game"),
                err or self._tr("Failed to scan selected path."),
            )
            return False

        self._reload_catalogs()
        self._name_suggestions.clear()
        self._set_error_text("")

        self._game_data = dict(candidate.game_data)
        prefix_info = candidate.game_data.get("prefix_info")
        self._prefix_data = dict(prefix_info) if isinstance(prefix_info, dict) else {}
        self._bundle_environment = None
        self._bundle_path = ""
        self._selected_template_id = ""
        self._single_root_dir = candidate.root_dir
        self._local_meta_loaded = bool(candidate.local_meta_loaded)

        self._name = candidate.clean_name
        self._path = candidate.executable_path
        self._vndb = candidate.vndb_id
        self._risk_warnings = ConfigBundleParser.extract_risk_warnings(candidate.game_data)
        self._allow_risky_fields = False

        meta_prefix = str(candidate.game_data.get("prefix", "") or "").strip()
        if meta_prefix and PrefixManager.resolve_prefix_info(meta_prefix) is not None:
            self._selected_prefix = meta_prefix
        elif self._prefix_data.get("name"):
            plan, _ = ConfigBundleParser.plan_environment(self._prefix_data)
            if plan is not None:
                self._bundle_environment = plan
                self._selected_prefix = (
                    plan.prefix_name if plan.prefix_exists else BUNDLE_PREFIX_SENTINEL
                )
            else:
                self._selected_prefix = ""
        else:
            self._selected_prefix = ""

        self._rebuild_readonly_rows()
        self.set_active_tab("single")
        self.formChanged.emit()
        self._set_opened(True)
        return True

    def _resolve_batch_prefix(self, candidate: ImportCandidate, fallback: str) -> str:
        if candidate.local_meta_loaded:
            meta_prefix = str(candidate.game_data.get("prefix", "") or "").strip()
            if meta_prefix and PrefixManager.resolve_prefix_info(meta_prefix) is not None:
                return meta_prefix
        if candidate.environment and candidate.environment.prefix_name:
            if PrefixManager.resolve_prefix_info(candidate.environment.prefix_name) is not None:
                return candidate.environment.prefix_name
        return str(fallback or "").strip()

    def _populate_batch_candidates(
        self,
        candidates: list[ImportCandidate],
        *,
        folder_path: str = "",
        source_id: str = "",
        default_prefix: Optional[str] = None,
    ) -> None:
        self._reload_catalogs()
        self._set_error_text("")
        if default_prefix is not None:
            self._batch_default_prefix = str(default_prefix or "").strip()
        self._batch_folder_path = folder_path
        self._batch_source_id = source_id

        entries: list[tuple[ImportCandidate, str]] = []
        for cand in candidates:
            chosen_prefix = self._resolve_batch_prefix(cand, self._batch_default_prefix)
            if chosen_prefix:
                cand.game_data["prefix"] = chosen_prefix
                cand.environment = build_reuse_environment_plan(chosen_prefix)
            entries.append((cand, chosen_prefix))

        self._batch_model.set_candidates(entries)
        self.set_active_tab("folder")
        self.formChanged.emit()
        self.batchChanged.emit()
        self._set_opened(True)

    def _prepare_async_scan(self, folder_path: str, *, empty_error_on_zero: bool = False) -> None:
        self._reload_catalogs()
        self._set_error_text("")
        self._batch_folder_path = folder_path
        self._batch_source_id = ""
        self._batch_model.clear()
        self._scan_current_dir = folder_path
        self._scan_visited_dirs = 0
        self._scan_found_count = 0
        self._scan_elapsed_seconds = 0
        self._scan_empty_error_on_zero = empty_error_on_zero
        self.set_active_tab("folder")
        self.formChanged.emit()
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
        inserted = self._batch_model.append_candidates(batch)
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

        single_dir_mode = bool(summary.get("single_dir_mode", False))
        single_fallback = str(summary.get("single_dir_fallback", "") or "")
        if single_dir_mode and self._scan_found_count <= 1 and single_fallback:
            self.openSinglePath(single_fallback)
            return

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
        """根据拖入文件/目录数量与内容分流，目录扫描走后台 Worker 不阻塞 GUI。"""
        paths = [self._to_local_path(item) for item in (urls or [])]
        paths = [p for p in paths if p]
        if not paths:
            return False

        if len(paths) == 1:
            target = Path(paths[0])
            if not target.exists():
                self.errorOccurred.emit(
                    self._tr("Import Game"),
                    self._tr("Path does not exist: {path}").format(path=paths[0]),
                )
                return False

            if target.is_file():
                if target.suffix.lower() == ".json":
                    return self.openBundleFile(str(target))
                return self.openSinglePath(str(target))

            if target.is_dir():
                norm_dir = normalize_path(target)
                self._prepare_async_scan(norm_dir, empty_error_on_zero=False)
                self._adhoc_scan_service.scan_dropped_paths(
                    [norm_dir],
                    default_prefix=self._batch_default_prefix,
                    single_dir_mode=True,
                )
                return True

            return False

        self._prepare_async_scan("", empty_error_on_zero=True)
        self._adhoc_scan_service.scan_dropped_paths(
            paths,
            default_prefix=self._batch_default_prefix,
            single_dir_mode=False,
        )
        return True

    @Slot(str, result=bool)
    def scanAdHocFolder(self, folder_url: str) -> bool:
        """在后台线程扫描一次性选中的目录并增量填充批量候选项。"""
        local = self._to_local_path(folder_url)
        if not local or not Path(local).is_dir():
            self.errorOccurred.emit(
                self._tr("Scan Folder"),
                self._tr("Selected folder does not exist."),
            )
            return False

        norm_folder = normalize_path(local)
        self._prepare_async_scan(norm_folder, empty_error_on_zero=False)
        self._adhoc_scan_service.scan_folder(
            norm_folder,
            default_prefix=self._batch_default_prefix,
        )
        return True

    @Slot(str, object)
    def loadPreviewFromSource(self, source_id: str, candidates: list[ImportCandidate]) -> None:
        """接收 LibrarySourcesViewModel 产出的预览候选列表并切入批量导入页。"""
        source = SourceRepository.get_source(source_id)
        folder_path = source.path if source is not None else ""
        default_prefix = (
            source.default_prefix
            if source is not None and source.default_prefix
            else self._batch_default_prefix
        )
        self._populate_batch_candidates(
            list(candidates or []),
            folder_path=folder_path,
            source_id=source_id,
            default_prefix=default_prefix,
        )

    @Slot(int, bool)
    def setBatchItemSelected(self, index: int, selected: bool) -> None:
        if self._batch_model.set_selected(index, selected):
            self.batchChanged.emit()

    @Slot(bool)
    def selectAllBatch(self, selected: bool) -> None:
        self._batch_model.select_all(selected)
        self.batchChanged.emit()

    @Slot(int, str)
    def setBatchItemPrefix(self, index: int, prefix_name: str) -> None:
        if self._batch_model.set_prefix(index, prefix_name):
            self.batchChanged.emit()

    @Slot(int, str)
    def setBatchItemExecutable(self, index: int, exe_path: str) -> None:
        if self._batch_model.set_executable(index, exe_path):
            self.batchChanged.emit()

    @Slot(int, str)
    def setBatchItemName(self, index: int, name: str) -> None:
        if self._batch_model.set_name(index, name):
            self.batchChanged.emit()

    @Slot(str)
    def applyBatchDefaultPrefix(self, prefix_name: str) -> None:
        self._batch_default_prefix = str(prefix_name or "").strip()
        self._batch_model.apply_default_prefix(self._batch_default_prefix)
        self.batchChanged.emit()

    @Slot(str)
    def setPathFromUrl(self, file_url: str) -> None:
        local = self._to_local_path(file_url)
        if local:
            self.set_path(local)

    @Slot(int)
    def applySuggestion(self, index: int) -> None:
        results = self._name_suggestions.get_results()
        if index < 0 or index >= len(results):
            return
        vn_data = results[index].get("data") or {}
        title = str(vn_data.get("title") or results[index].get("title") or "")
        vndb_id = str(vn_data.get("id") or results[index].get("id") or "")
        self.set_name(title)
        if vndb_id:
            self.set_vndb(vndb_id)
        self._name_suggestions.clear()

    @Slot()
    def startSingleOrBundleImport(self) -> None:
        """校验单游戏/配置包表单并在 ConsoleSession 中异步执行环境准备与入库。"""
        clean_name = self._name.strip()
        exe_path = self._path.strip()
        vndb_id = self._vndb.strip()

        environment = self._effective_environment_plan()
        if environment is None:
            self._set_error_text(self._tr("Please select a Prefix."))
            return

        if (
            environment.mode in (EnvironmentMode.REUSE_EXISTING, EnvironmentMode.VIRTUAL)
            and not environment.prefix_exists
        ):
            self._set_error_text(
                self._tr("Selected Prefix '{name}' does not exist.").format(
                    name=environment.prefix_name
                )
            )
            return

        root_dir = self._single_root_dir
        if not root_dir and exe_path:
            root_dir = str(Path(exe_path).parent)

        game_data = dict(self._game_data)
        game_data["name"] = clean_name
        game_data["path"] = exe_path
        game_data["vndb"] = vndb_id
        game_data["prefix"] = environment.prefix_name

        source_type = (
            SourceType.CONFIG_BUNDLE
            if self._active_tab == "bundle"
            else SourceType.SINGLE_PATH
        )
        candidate = ImportCandidate(
            source_id=source_type,
            source_type=source_type,
            root_dir=root_dir,
            executable_path=exe_path,
            candidate_executables=[exe_path] if exe_path else [],
            raw_name=clean_name,
            clean_name=clean_name,
            vndb_id=vndb_id,
            local_meta_loaded=self._local_meta_loaded,
            game_data=game_data,
            environment=environment,
            risk_warnings=list(self._risk_warnings),
        )
        options = ImportOptions(
            allow_risky_fields=self._allow_risky_fields,
            auto_fetch_metadata=self._auto_fetch_metadata,
            save_local_meta=self._save_local_meta,
            force_without_vndb=True,
        )

        validation_err = GameImportPipeline.validate_candidate(
            candidate,
            allow_risky_fields=options.allow_risky_fields,
            force_without_vndb=options.force_without_vndb,
        )
        if validation_err:
            self._set_error_text(validation_err)
            return

        if self._console is None:
            self.errorOccurred.emit(
                self._tr("Import Game"),
                self._tr("Console session is not available."),
            )
            return

        self._set_error_text("")
        queue = self._console.begin(
            self._tr("Importing: {name}").format(name=clean_name)
        )
        task_err = GameImportPipeline.enqueue_import(queue, candidate, options)
        if task_err:
            self._console.cancelAndHide()
            self._set_error_text(task_err)
            self.errorOccurred.emit(self._tr("Import Game"), task_err)
            return

        self._set_busy(True)

        def _on_console_finished(succeeded: bool) -> None:
            if self._console is not None:
                try:
                    self._console.finished.disconnect(_on_console_finished)
                except (RuntimeError, TypeError):
                    pass
            self._set_busy(False)
            if succeeded:
                self.close()
                self.importFinished.emit(clean_name)
            else:
                self._set_error_text(
                    self._tr("Import failed. Check console output for details.")
                )

        self._console.finished.connect(_on_console_finished)
        self._console.start()

    @Slot()
    def startBatchImport(self) -> None:
        """依次将选中的批量候选项原子入库并写入 ScanResultRepository。"""
        all_rows = self._batch_model.items()
        selected_rows = [row for row in all_rows if row.selected]
        if not selected_rows:
            msg = self._tr("Please select at least one game to import.")
            self._set_error_text(msg)
            self.errorOccurred.emit(self._tr("Batch Import"), msg)
            return

        self._set_error_text("")
        self._set_busy(True)

        options = ImportOptions(
            allow_risky_fields=self._allow_risky_fields,
            auto_fetch_metadata=self._auto_fetch_metadata,
            save_local_meta=self._save_local_meta,
            force_without_vndb=True,
        )

        result_items: list[ScanResultItem] = []
        success_count = 0
        failure_count = 0

        for row in all_rows:
            cand = row.candidate
            item_path = cand.executable_path or cand.root_dir
            if not row.selected:
                result_items.append(
                    ScanResultItem(
                        path=item_path,
                        status=ScanItemStatus.SKIPPED,
                        game_name=cand.clean_name,
                        message=self._tr("Skipped by user."),
                    )
                )
                continue

            env = build_reuse_environment_plan(row.prefix_name) if row.prefix_name else None
            if (
                env is None
                or env.mode not in (EnvironmentMode.REUSE_EXISTING, EnvironmentMode.VIRTUAL)
                or not env.prefix_exists
            ):
                failure_count += 1
                result_items.append(
                    ScanResultItem(
                        path=item_path,
                        status=ScanItemStatus.FAILED,
                        game_name=cand.clean_name,
                        message=self._tr(
                            "Batch import requires a valid existing or virtual Prefix."
                        ),
                    )
                )
                continue

            cand.environment = env
            cand.game_data["prefix"] = env.prefix_name

            conflict_kind, existing_name = GameImportPipeline.check_conflict(cand)
            if conflict_kind == ImportConflictKind.PATH_EXISTS:
                failure_count += 1
                result_items.append(
                    ScanResultItem(
                        path=item_path,
                        status=ScanItemStatus.ALREADY_EXISTS,
                        game_name=cand.clean_name,
                        related_game_name=existing_name,
                        message=self._tr("Executable path already exists in library."),
                    )
                )
                continue

            if conflict_kind in (
                ImportConflictKind.NAME_ONLY,
                ImportConflictKind.VNDB_EXISTS,
            ):
                failure_count += 1
                result_items.append(
                    ScanResultItem(
                        path=item_path,
                        status=ScanItemStatus.REQUIRES_CONFIRMATION,
                        game_name=cand.clean_name,
                        related_game_name=existing_name,
                        message=self._tr(
                            "Conflict ({kind}) with existing game '{name}'."
                        ).format(kind=conflict_kind, name=existing_name),
                    )
                )
                continue

            validation_err = GameImportPipeline.validate_candidate(
                cand,
                allow_risky_fields=options.allow_risky_fields,
                force_without_vndb=options.force_without_vndb,
            )
            if validation_err:
                failure_count += 1
                result_items.append(
                    ScanResultItem(
                        path=item_path,
                        status=ScanItemStatus.FAILED,
                        game_name=cand.clean_name,
                        message=validation_err,
                    )
                )
                continue

            try:
                card = GameImportPipeline.register_game_atomic(cand, options)
                success_count += 1
                result_items.append(
                    ScanResultItem(
                        path=item_path,
                        status=ScanItemStatus.SUCCESS,
                        game_name=card.name,
                        message=self._tr("Imported successfully."),
                    )
                )
            except Exception as exc:
                failure_count += 1
                result_items.append(
                    ScanResultItem(
                        path=item_path,
                        status=ScanItemStatus.FAILED,
                        game_name=cand.clean_name,
                        message=str(exc),
                    )
                )

        scan_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        source_obj = (
            SourceRepository.get_source(self._batch_source_id)
            if self._batch_source_id
            else None
        )
        result_source_id = source_obj.id if source_obj is not None else "adhoc_batch"
        result_source_name = (
            source_obj.name
            if source_obj is not None
            else (Path(self._batch_folder_path).name if self._batch_folder_path else "Batch Import")
        )
        ScanResultRepository.save_result(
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

        self._batch_model.refresh_all_statuses()
        self.batchChanged.emit()
        self._set_busy(False)

        if failure_count > 0 and success_count == 0:
            msg = self._tr("No selected games could be imported. Check scan report.")
            self._set_error_text(msg)
            self.errorOccurred.emit(self._tr("Batch Import"), msg)
            return

        if failure_count == 0:
            self.close()
        else:
            self._set_error_text(
                self._tr("Imported {ok} games; {fail} item(s) need attention.").format(
                    ok=success_count, fail=failure_count
                )
            )
        self.importFinished.emit("")
