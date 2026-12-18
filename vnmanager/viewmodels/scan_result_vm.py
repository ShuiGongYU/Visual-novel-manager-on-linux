from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import (
    QAbstractListModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    Property,
    Signal,
    Slot,
)

from core.importing.executable_detector import EXECUTABLE_EXTENSIONS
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
from core.importing.scanners.single_scanner import SinglePathScanner
from services.importing.import_pipeline import (
    GameImportPipeline,
    ImportConflictKind,
    ImportOptions,
)

logger = logging.getLogger(__name__)

_VALID_FILTERS = frozenset(
    {
        "all",
        ScanItemStatus.SUCCESS,
        ScanItemStatus.REQUIRES_CONFIRMATION,
        ScanItemStatus.ALREADY_EXISTS,
        ScanItemStatus.FAILED,
        ScanItemStatus.SKIPPED,
    }
)


class ScanResultListModel(QAbstractListModel):
    """扫描结果明细列表模型，支持按处理状态过滤。"""

    PathRole = Qt.ItemDataRole.UserRole + 1
    StatusRole = Qt.ItemDataRole.UserRole + 2
    GameNameRole = Qt.ItemDataRole.UserRole + 3
    RelatedGameNameRole = Qt.ItemDataRole.UserRole + 4
    MessageRole = Qt.ItemDataRole.UserRole + 5

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._all_items: list[ScanResultItem] = []
        self._items: list[ScanResultItem] = []
        self._filter_status = "all"

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._items)

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.PathRole: b"path",
            self.StatusRole: b"status",
            self.GameNameRole: b"gameName",
            self.RelatedGameNameRole: b"relatedGameName",
            self.MessageRole: b"message",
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
        if role == self.PathRole:
            return item.path
        if role == self.StatusRole:
            return str(item.status)
        if role in (self.GameNameRole, Qt.ItemDataRole.DisplayRole):
            return item.game_name
        if role == self.RelatedGameNameRole:
            return item.related_game_name
        if role == self.MessageRole:
            return item.message
        return None

    def set_items(self, items: list[ScanResultItem]) -> None:
        self._all_items = list(items)
        self._apply_filter()

    def set_filter_status(self, status: str) -> None:
        normalized = status if status in _VALID_FILTERS else "all"
        if normalized == self._filter_status:
            return
        self._filter_status = normalized
        self._apply_filter()

    def _apply_filter(self) -> None:
        if self._filter_status == "all":
            filtered = list(self._all_items)
        else:
            filtered = [
                item for item in self._all_items if str(item.status) == self._filter_status
            ]
        self.beginResetModel()
        self._items = filtered
        self.endResetModel()

    def item_at(self, row: int) -> Optional[ScanResultItem]:
        if 0 <= row < len(self._items):
            return self._items[row]
        return None


class ScanResultViewModel(QObject):
    """扫描结果抽屉视图模型：支持状态筛选、误识别忽略、冲突重命名与失败重试。"""

    openedChanged = Signal()
    resultChanged = Signal()
    filterStatusChanged = Signal()
    itemResolved = Signal()
    errorOccurred = Signal(str, str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._list_model = ScanResultListModel(self)
        self._opened = False
        self._filter_status = "all"
        self._result: Optional[ScanResult] = None

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("ScanResultViewModel", text)

    def get_opened(self) -> bool:
        return self._opened

    def _set_opened(self, value: bool) -> None:
        val = bool(value)
        if val == self._opened:
            return
        self._opened = val
        self.openedChanged.emit()

    opened = Property(bool, get_opened, notify=openedChanged)

    def get_source_id(self) -> str:
        return self._result.source_id if self._result is not None else ""

    sourceId = Property(str, get_source_id, notify=resultChanged)

    def get_source_name(self) -> str:
        return self._result.source_name if self._result is not None else ""

    sourceName = Property(str, get_source_name, notify=resultChanged)

    def get_scan_time(self) -> str:
        return self._result.scan_time if self._result is not None else ""

    scanTime = Property(str, get_scan_time, notify=resultChanged)

    def get_filter_status(self) -> str:
        return self._filter_status

    def set_filter_status(self, status: str) -> None:
        normalized = status if status in _VALID_FILTERS else "all"
        if normalized == self._filter_status:
            return
        self._filter_status = normalized
        self._list_model.set_filter_status(normalized)
        self.filterStatusChanged.emit()

    filterStatus = Property(
        str, get_filter_status, set_filter_status, notify=filterStatusChanged
    )

    def get_items(self) -> ScanResultListModel:
        return self._list_model

    items = Property(QObject, get_items, constant=True)

    def get_total_count(self) -> int:
        return len(self._result.items) if self._result is not None else 0

    totalCount = Property(int, get_total_count, notify=resultChanged)

    def get_success_count(self) -> int:
        return self._result.success_count if self._result is not None else 0

    successCount = Property(int, get_success_count, notify=resultChanged)

    def get_conflict_count(self) -> int:
        return self._result.conflict_count if self._result is not None else 0

    conflictCount = Property(int, get_conflict_count, notify=resultChanged)

    def get_existing_count(self) -> int:
        return self._result.existing_count if self._result is not None else 0

    existingCount = Property(int, get_existing_count, notify=resultChanged)

    def get_failed_count(self) -> int:
        return self._result.failed_count if self._result is not None else 0

    failedCount = Property(int, get_failed_count, notify=resultChanged)

    def get_skipped_count(self) -> int:
        return self._result.skipped_count if self._result is not None else 0

    skippedCount = Property(int, get_skipped_count, notify=resultChanged)

    def _load_result(self, result: ScanResult) -> None:
        self._result = result
        self._list_model.set_items(result.items)
        self.resultChanged.emit()
        self._set_opened(True)

    @Slot(str, result=bool)
    def openForSource(self, source_id: str) -> bool:
        """加载指定导入源的最新扫描结果并打开面板。"""
        result = ScanResultRepository.get_result(source_id)
        if result is None:
            self.errorOccurred.emit(
                self._tr("Scan Report"),
                self._tr("No scan report found for this source."),
            )
            return False
        self._load_result(result)
        return True

    @Slot(result=bool)
    def openLatest(self) -> bool:
        """加载最近一次扫描结果并打开面板。"""
        results = ScanResultRepository.list_results()
        if not results:
            self.errorOccurred.emit(
                self._tr("Scan Report"),
                self._tr("No scan reports available."),
            )
            return False
        latest = max(enumerate(results), key=lambda pair: (pair[1].scan_time or "", pair[0]))[1]
        self._load_result(latest)
        return True

    @Slot()
    def close(self) -> None:
        """关闭扫描结果面板。"""
        self._set_opened(False)

    def _find_item(self, path: str) -> Optional[ScanResultItem]:
        if self._result is None or not path:
            return None
        target_norm = normalize_path(path)
        for item in self._result.items:
            if item.path == path or (target_norm and normalize_path(item.path) == target_norm):
                return item
        return None

    def _persist_and_refresh(self) -> None:
        if self._result is None:
            return
        ScanResultRepository.save_result(self._result)
        self._list_model.set_items(self._result.items)
        self.resultChanged.emit()
        self.itemResolved.emit()

    @staticmethod
    def _resolve_ignore_directory(raw_path: str, source: Optional[GameSource]) -> str:
        target = Path(raw_path)
        if target.is_dir():
            return str(target)

        is_file_like = target.is_file() or target.suffix.lower() in EXECUTABLE_EXTENSIONS
        if is_file_like:
            parent = target.parent
            if source is None or normalize_path(parent) != normalize_path(source.path):
                return str(parent)
        return str(target)

    @Slot(str, result=bool)
    def ignorePath(self, path: str) -> bool:
        """将误识别目录加入当前源的忽略列表，并把对应结果项标记为已跳过。"""
        if self._result is None:
            self.errorOccurred.emit(
                self._tr("Ignore Path"),
                self._tr("No scan report is currently open."),
            )
            return False

        item = self._find_item(path)
        if item is None:
            self.errorOccurred.emit(
                self._tr("Ignore Path"),
                self._tr("Scan result entry not found."),
            )
            return False

        source = SourceRepository.get_source(self._result.source_id)
        if source is None:
            self.errorOccurred.emit(
                self._tr("Ignore Path"),
                self._tr("Associated game source was not found."),
            )
            return False

        ignore_target = self._resolve_ignore_directory(item.path, source)
        if not SourceRepository.add_dont_scan_path(source.id, ignore_target):
            self.errorOccurred.emit(
                self._tr("Ignore Path"),
                self._tr("Failed to update do-not-scan paths."),
            )
            return False

        item.status = ScanItemStatus.SKIPPED
        item.message = self._tr("Ignored and added to do-not-scan paths.")
        self._persist_and_refresh()
        return True

    def _prepare_candidate(
        self,
        item: ScanResultItem,
        prefix_name: str,
        source: Optional[GameSource],
    ) -> tuple[Optional[ImportCandidate], str]:
        chosen_prefix = str(prefix_name or "").strip()
        if not chosen_prefix and source is not None:
            chosen_prefix = str(source.default_prefix or "").strip()

        candidate, scan_err = SinglePathScanner.scan(item.path, default_prefix=chosen_prefix)
        if candidate is None:
            return (None, scan_err)

        if candidate.environment is None and candidate.game_data.get("prefix"):
            candidate.environment = build_reuse_environment_plan(
                str(candidate.game_data["prefix"])
            )
        return (candidate, "")

    @Slot(str, str, result=bool)
    @Slot(str, str, str, result=bool)
    def resolveConflictWithNewName(
        self,
        path: str,
        new_name: str,
        prefix_name: str = "",
    ) -> bool:
        """为冲突项指定新名称后重新扫描路径并原子入库。"""
        if self._result is None:
            self.errorOccurred.emit(
                self._tr("Resolve Conflict"),
                self._tr("No scan report is currently open."),
            )
            return False

        item = self._find_item(path)
        if item is None:
            self.errorOccurred.emit(
                self._tr("Resolve Conflict"),
                self._tr("Scan result entry not found."),
            )
            return False

        clean_name = str(new_name or "").strip()
        if not clean_name:
            self.errorOccurred.emit(
                self._tr("Resolve Conflict"),
                self._tr("New game name is required."),
            )
            return False

        source = SourceRepository.get_source(self._result.source_id)
        candidate, scan_err = self._prepare_candidate(item, prefix_name, source)
        if candidate is None:
            self.errorOccurred.emit(self._tr("Resolve Conflict"), scan_err)
            return False

        candidate.clean_name = clean_name
        candidate.game_data["name"] = clean_name

        env = candidate.environment
        if (
            env is None
            or env.mode not in (EnvironmentMode.REUSE_EXISTING, EnvironmentMode.VIRTUAL)
            or not env.prefix_exists
        ):
            self.errorOccurred.emit(
                self._tr("Resolve Conflict"),
                self._tr("A valid existing or virtual Prefix is required."),
            )
            return False

        validation_err = GameImportPipeline.validate_candidate(candidate)
        if validation_err:
            self.errorOccurred.emit(self._tr("Resolve Conflict"), validation_err)
            return False

        save_local_meta = source.save_local_meta if source is not None else True
        try:
            card = GameImportPipeline.register_game_atomic(
                candidate,
                ImportOptions(save_local_meta=save_local_meta),
            )
        except Exception as exc:
            self.errorOccurred.emit(self._tr("Resolve Conflict"), str(exc))
            return False

        item.status = ScanItemStatus.SUCCESS
        item.game_name = card.name
        item.related_game_name = ""
        item.message = self._tr("Imported as '{name}'.").format(name=card.name)
        self._persist_and_refresh()
        return True

    @Slot(str, result=bool)
    @Slot(str, str, result=bool)
    def retryFailedItem(self, path: str, prefix_name: str = "") -> bool:
        """重试失败的扫描结果项，通过校验与冲突检查后完成入库。"""
        if self._result is None:
            self.errorOccurred.emit(
                self._tr("Retry Import"),
                self._tr("No scan report is currently open."),
            )
            return False

        item = self._find_item(path)
        if item is None:
            self.errorOccurred.emit(
                self._tr("Retry Import"),
                self._tr("Scan result entry not found."),
            )
            return False

        source = SourceRepository.get_source(self._result.source_id)
        candidate, scan_err = self._prepare_candidate(item, prefix_name, source)
        if candidate is None:
            item.status = ScanItemStatus.FAILED
            item.message = scan_err
            self._persist_and_refresh()
            self.errorOccurred.emit(self._tr("Retry Import"), scan_err)
            return False

        env = candidate.environment
        if (
            env is None
            or env.mode not in (EnvironmentMode.REUSE_EXISTING, EnvironmentMode.VIRTUAL)
            or not env.prefix_exists
        ):
            msg = self._tr("A valid existing or virtual Prefix is required.")
            item.status = ScanItemStatus.FAILED
            item.message = msg
            self._persist_and_refresh()
            self.errorOccurred.emit(self._tr("Retry Import"), msg)
            return False

        conflict_kind, existing_name = GameImportPipeline.check_conflict(candidate)
        if conflict_kind == ImportConflictKind.PATH_EXISTS:
            msg = self._tr("Executable path already exists in library.")
            item.status = ScanItemStatus.ALREADY_EXISTS
            item.related_game_name = existing_name
            item.message = msg
            self._persist_and_refresh()
            self.errorOccurred.emit(self._tr("Retry Import"), msg)
            return False

        if conflict_kind in (ImportConflictKind.NAME_ONLY, ImportConflictKind.VNDB_EXISTS):
            msg = self._tr("Conflict ({kind}) with existing game '{name}'.").format(
                kind=conflict_kind,
                name=existing_name,
            )
            item.status = ScanItemStatus.REQUIRES_CONFIRMATION
            item.related_game_name = existing_name
            item.message = msg
            self._persist_and_refresh()
            self.errorOccurred.emit(self._tr("Retry Import"), msg)
            return False

        validation_err = GameImportPipeline.validate_candidate(candidate)
        if validation_err:
            item.status = ScanItemStatus.FAILED
            item.message = validation_err
            self._persist_and_refresh()
            self.errorOccurred.emit(self._tr("Retry Import"), validation_err)
            return False

        save_local_meta = source.save_local_meta if source is not None else True
        try:
            card = GameImportPipeline.register_game_atomic(
                candidate,
                ImportOptions(save_local_meta=save_local_meta),
            )
        except Exception as exc:
            item.status = ScanItemStatus.FAILED
            item.message = str(exc)
            self._persist_and_refresh()
            self.errorOccurred.emit(self._tr("Retry Import"), str(exc))
            return False

        item.status = ScanItemStatus.SUCCESS
        item.game_name = card.name
        item.related_game_name = ""
        item.message = self._tr("Imported successfully.")
        self._persist_and_refresh()
        return True
