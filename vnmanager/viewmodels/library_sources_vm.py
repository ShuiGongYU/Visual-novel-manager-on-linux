from __future__ import annotations

import logging
import re
import uuid
from collections import deque
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import (
    QAbstractListModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    QUrl,
    Property,
    Signal,
    Slot,
)

from core.importing.models import GameSource, ImportCandidate, ScanResult, SourceType
from core.importing.repositories import ScanResultRepository, SourceRepository
from core.importing.scanners.base import normalize_path
from core.prefix_manager import PrefixManager
from services.importing.source_scan_service import SourceScanService

logger = logging.getLogger(__name__)


def _parse_pattern_text(text: str) -> list[str]:
    """将逗号、分号或空白分隔的规则文本拆分为去重有序列表。"""
    items: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"[,;\r\n]+|\s+", str(text or "")):
        cleaned = part.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            items.append(cleaned)
    return items


def _is_dir_mounted(path: str) -> bool:
    """实时探测导入源目录是否可访问（用于移动硬盘插拔状态展示）。"""
    if not path:
        return False
    try:
        return Path(path).is_dir()
    except OSError:
        return False


class LibrarySourceListModel(QAbstractListModel):
    """本地游戏导入源列表模型。"""

    SourceIdRole = Qt.ItemDataRole.UserRole + 1
    NameRole = Qt.ItemDataRole.UserRole + 2
    PathRole = Qt.ItemDataRole.UserRole + 3
    ScanSubfoldersRole = Qt.ItemDataRole.UserRole + 4
    MustContainRole = Qt.ItemDataRole.UserRole + 5
    ShouldContainRole = Qt.ItemDataRole.UserRole + 6
    DontScanPathsRole = Qt.ItemDataRole.UserRole + 7
    DefaultPrefixRole = Qt.ItemDataRole.UserRole + 8
    AutoScanOnStartRole = Qt.ItemDataRole.UserRole + 9
    SaveLocalMetaRole = Qt.ItemDataRole.UserRole + 10
    RemovableRole = Qt.ItemDataRole.UserRole + 11
    LastScannedRole = Qt.ItemDataRole.UserRole + 12
    MountedRole = Qt.ItemDataRole.UserRole + 13

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._items: list[GameSource] = []

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._items)

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.SourceIdRole: b"sourceId",
            self.NameRole: b"name",
            self.PathRole: b"path",
            self.ScanSubfoldersRole: b"scanSubfolders",
            self.MustContainRole: b"mustContain",
            self.ShouldContainRole: b"shouldContain",
            self.DontScanPathsRole: b"dontScanPaths",
            self.DefaultPrefixRole: b"defaultPrefix",
            self.AutoScanOnStartRole: b"autoScanOnStart",
            self.SaveLocalMetaRole: b"saveLocalMeta",
            self.RemovableRole: b"removable",
            self.LastScannedRole: b"lastScanned",
            self.MountedRole: b"mounted",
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
        src = self._items[row]
        if role == self.SourceIdRole:
            return src.id
        if role in (self.NameRole, Qt.ItemDataRole.DisplayRole):
            return src.name
        if role == self.PathRole:
            return src.path
        if role == self.ScanSubfoldersRole:
            return bool(src.scan_subfolders)
        if role == self.MustContainRole:
            return list(src.must_contain)
        if role == self.ShouldContainRole:
            return list(src.should_contain)
        if role == self.DontScanPathsRole:
            return list(src.dont_scan_paths)
        if role == self.DefaultPrefixRole:
            return src.default_prefix
        if role == self.AutoScanOnStartRole:
            return bool(src.auto_scan_on_start)
        if role == self.SaveLocalMetaRole:
            return bool(src.save_local_meta)
        if role == self.RemovableRole:
            return bool(src.removable)
        if role == self.LastScannedRole:
            return src.last_scanned
        if role == self.MountedRole:
            return _is_dir_mounted(src.path)
        return None

    def set_sources(self, sources: list[GameSource]) -> None:
        self.beginResetModel()
        self._items = list(sources)
        self.endResetModel()

    def source_at(self, row: int) -> Optional[GameSource]:
        if 0 <= row < len(self._items):
            return self._items[row]
        return None

    def source_by_id(self, source_id: str) -> Optional[GameSource]:
        for src in self._items:
            if src.id == source_id:
                return src
        return None


class LibrarySourcesViewModel(QObject):
    """游戏导入源管理视图模型：维护源增删改、挂载状态、忽略路径与扫描编排。"""

    sourcesChanged = Signal()
    scanningChanged = Signal()
    scanProgressChanged = Signal()
    availablePrefixesChanged = Signal()
    scanCompleted = Signal(str)
    previewReady = Signal(str, object)
    errorOccurred = Signal(str, str)

    def __init__(
        self,
        *,
        scan_service: Optional[SourceScanService] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._list_model = LibrarySourceListModel(self)
        self._scan_service = scan_service if scan_service is not None else SourceScanService(self)

        self._available_prefixes: list[dict[str, Any]] = []
        self._scanning = False
        self._scan_progress_text = ""
        self._scan_progress_current = 0
        self._scan_progress_total = 0

        self._active_source_id = ""
        self._active_auto_import = False
        self._active_is_startup = False
        self._last_scan_auto_import = False
        self._last_scan_is_startup = False
        self._collected_candidates: list[ImportCandidate] = []
        self._pending_scan_queue: deque[tuple[str, bool, bool]] = deque()

        self._scan_service.runningChanged.connect(self._on_scan_running_changed)
        self._scan_service.progressChanged.connect(self._on_scan_progress)
        self._scan_service.candidateFound.connect(self._on_candidate_found)
        self._scan_service.scanCompleted.connect(self._on_scan_completed)
        self._scan_service.scanFailed.connect(self._on_scan_failed)

        self.refresh()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("LibrarySourcesViewModel", text)

    def get_sources(self) -> LibrarySourceListModel:
        return self._list_model

    sources = Property(QObject, get_sources, constant=True)

    def get_count(self) -> int:
        return self._list_model.rowCount()

    count = Property(int, get_count, notify=sourcesChanged)

    def get_scanning(self) -> bool:
        return self._scanning

    scanning = Property(bool, get_scanning, notify=scanningChanged)

    def get_scan_progress_text(self) -> str:
        return self._scan_progress_text

    scanProgressText = Property(str, get_scan_progress_text, notify=scanProgressChanged)

    def get_scan_progress_current(self) -> int:
        return self._scan_progress_current

    scanProgressCurrent = Property(int, get_scan_progress_current, notify=scanProgressChanged)

    def get_scan_progress_total(self) -> int:
        return self._scan_progress_total

    scanProgressTotal = Property(int, get_scan_progress_total, notify=scanProgressChanged)

    def get_available_prefixes(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._available_prefixes]

    availablePrefixes = Property("QVariantList", get_available_prefixes, notify=availablePrefixesChanged)

    def _set_scanning(self, value: bool) -> None:
        val = bool(value)
        if val == self._scanning:
            return
        self._scanning = val
        self.scanningChanged.emit()

    def _set_progress(self, text: str, current: int, total: int) -> None:
        if (
            text == self._scan_progress_text
            and current == self._scan_progress_current
            and total == self._scan_progress_total
        ):
            return
        self._scan_progress_text = text
        self._scan_progress_current = int(current)
        self._scan_progress_total = int(total)
        self.scanProgressChanged.emit()

    @Slot()
    def refresh(self) -> None:
        """重新加载本地导入源与可用 Prefix 列表。"""
        self._list_model.set_sources(SourceRepository.list_sources())
        self.sourcesChanged.emit()

        all_prefixes = PrefixManager.get_all_prefixes()
        self._available_prefixes = [
            {
                "name": name,
                "type": str(info.get("type", "wine") or "wine"),
                "virtual": bool(info.get("virtual", False)),
            }
            for name, info in all_prefixes.items()
        ]
        self.availablePrefixesChanged.emit()

    @staticmethod
    def _to_local_path(path_or_url: str) -> str:
        raw = str(path_or_url or "").strip()
        if not raw:
            return ""
        url = QUrl(raw)
        if url.isLocalFile():
            return url.toLocalFile()
        return raw

    @staticmethod
    def _generate_source_id(existing_ids: set[str]) -> str:
        while True:
            candidate = f"src-{uuid.uuid4().hex[:10]}"
            if candidate not in existing_ids:
                return candidate

    @Slot(str, result=bool)
    @Slot(str, str, str, bool, bool, bool, bool, result=bool)
    def addSource(
        self,
        path_or_url: str,
        name: str = "",
        default_prefix: str = "",
        scan_subfolders: bool = True,
        auto_scan_on_start: bool = False,
        save_local_meta: bool = True,
        removable: bool = False,
    ) -> bool:
        """校验目录有效且未重复后持久化新的游戏导入源。"""
        local = self._to_local_path(path_or_url)
        if not local or not _is_dir_mounted(local):
            self.errorOccurred.emit(
                self._tr("Add Source"),
                self._tr("Selected folder does not exist."),
            )
            return False

        norm_path = normalize_path(local)
        existing = SourceRepository.list_sources()
        for src in existing:
            if normalize_path(src.path) == norm_path:
                self.errorOccurred.emit(
                    self._tr("Add Source"),
                    self._tr("This folder has already been added as a source."),
                )
                return False

        existing_ids = {src.id for src in existing}
        source_id = self._generate_source_id(existing_ids)
        clean_name = str(name or "").strip() or Path(norm_path).name or norm_path

        source = GameSource(
            id=source_id,
            name=clean_name,
            path=norm_path,
            source_type=SourceType.LOCAL_FOLDER,
            scan_subfolders=bool(scan_subfolders),
            default_prefix=str(default_prefix or "").strip(),
            auto_scan_on_start=bool(auto_scan_on_start),
            save_local_meta=bool(save_local_meta),
            removable=bool(removable),
        )
        SourceRepository.upsert_source(source)
        self.refresh()
        return True

    @Slot(str, str, str, bool, bool, bool, bool, str, str, result=bool)
    def updateSource(
        self,
        source_id: str,
        name: str,
        default_prefix: str,
        scan_subfolders: bool,
        auto_scan_on_start: bool,
        save_local_meta: bool,
        removable: bool,
        should_contain_text: str,
        must_contain_text: str,
    ) -> bool:
        """更新指定导入源的配置项与目录匹配规则。"""
        source = SourceRepository.get_source(source_id)
        if source is None:
            self.errorOccurred.emit(
                self._tr("Update Source"),
                self._tr("Game source not found."),
            )
            return False

        clean_name = str(name or "").strip() or source.name or Path(source.path).name
        source.name = clean_name
        source.default_prefix = str(default_prefix or "").strip()
        source.scan_subfolders = bool(scan_subfolders)
        source.auto_scan_on_start = bool(auto_scan_on_start)
        source.save_local_meta = bool(save_local_meta)
        source.removable = bool(removable)
        source.should_contain = _parse_pattern_text(should_contain_text)
        source.must_contain = _parse_pattern_text(must_contain_text)

        SourceRepository.upsert_source(source)
        self.refresh()
        return True

    @Slot(str, result=bool)
    def removeSource(self, source_id: str) -> bool:
        """删除指定导入源及其缓存的扫描结果。"""
        if not SourceRepository.delete_source(source_id):
            return False
        ScanResultRepository.delete_result(source_id)
        self.refresh()
        return True

    @Slot(str, result="QVariantList")
    def dontScanPathsFor(self, source_id: str) -> list[str]:
        """返回指定导入源当前的忽略扫描路径列表。"""
        source = self._list_model.source_by_id(source_id)
        return list(source.dont_scan_paths) if source is not None else []

    @Slot(str, str, result=bool)
    def removeDontScanPath(self, source_id: str, path: str) -> bool:
        """从导入源的忽略扫描列表中移除指定路径。"""
        source = SourceRepository.get_source(source_id)
        if source is None:
            return False
        target_norm = normalize_path(path)
        updated = [
            p
            for p in source.dont_scan_paths
            if p != path and (not target_norm or normalize_path(p) != target_norm)
        ]
        if len(updated) == len(source.dont_scan_paths):
            return False
        source.dont_scan_paths = updated
        SourceRepository.upsert_source(source)
        self.refresh()
        return True

    @property
    def last_scan_auto_import(self) -> bool:
        return self._last_scan_auto_import

    @property
    def last_scan_is_startup(self) -> bool:
        return self._last_scan_is_startup

    @Slot(str, str, result=bool)
    def addDontScanPath(self, source_id: str, path: str) -> bool:
        """向导入源添加忽略扫描路径。"""
        local = self._to_local_path(path)
        ok = SourceRepository.add_dont_scan_path(source_id, local)
        if ok:
            self.refresh()
        return ok

    def _start_scan_for_source(
        self,
        source: GameSource,
        auto_import: bool,
        *,
        is_startup: bool = False,
    ) -> None:
        self._active_source_id = source.id
        self._active_auto_import = bool(auto_import)
        self._active_is_startup = bool(is_startup)
        self._collected_candidates = []
        self._set_progress("", 0, 0)
        self._scan_service.scan_source(source, auto_import=self._active_auto_import)

    def _pump_next_scan(self) -> None:
        while self._pending_scan_queue:
            next_id, next_auto, next_startup = self._pending_scan_queue.popleft()
            next_source = SourceRepository.get_source(next_id)
            if next_source is None or not _is_dir_mounted(next_source.path):
                continue
            self._start_scan_for_source(next_source, next_auto, is_startup=next_startup)
            return

    @Slot(str)
    @Slot(str, bool)
    def scanSource(self, source_id: str, auto_import: bool = False) -> None:
        """扫描指定导入源；若目录未挂载则发射错误信号。"""
        source = SourceRepository.get_source(source_id)
        if source is None:
            self.errorOccurred.emit(
                self._tr("Scan Source"),
                self._tr("Game source not found."),
            )
            return

        if not _is_dir_mounted(source.path):
            self.errorOccurred.emit(
                self._tr("Scan Source"),
                self._tr("Source directory is not mounted or does not exist: {path}").format(
                    path=source.path
                ),
            )
            return

        self._pending_scan_queue.clear()
        self._start_scan_for_source(source, bool(auto_import), is_startup=False)

    @Slot()
    def scanStartupSources(self) -> None:
        """增量自动导入所有启用启动扫描且当前已挂载的源。"""
        eligible = [
            src
            for src in SourceRepository.list_sources()
            if src.auto_scan_on_start and _is_dir_mounted(src.path)
        ]
        if not eligible:
            return

        if self._scanning or self._scan_service.running:
            queued_ids = {item[0] for item in self._pending_scan_queue}
            for src in eligible:
                if src.id != self._active_source_id and src.id not in queued_ids:
                    self._pending_scan_queue.append((src.id, True, True))
                    queued_ids.add(src.id)
            return

        first = eligible[0]
        for src in eligible[1:]:
            self._pending_scan_queue.append((src.id, True, True))
        self._start_scan_for_source(first, True, is_startup=True)

    @Slot()
    def cancelScan(self) -> None:
        """取消当前扫描并清空待扫描队列。"""
        self._pending_scan_queue.clear()
        self._scan_service.cancel()

    def _on_scan_running_changed(self, running: bool) -> None:
        self._set_scanning(running)

    def _on_scan_progress(self, path: str, done: int, total: int) -> None:
        self._set_progress(path, done, total)

    def _on_candidate_found(self, candidate: ImportCandidate) -> None:
        self._collected_candidates.append(candidate)

    def _on_scan_completed(self, result: ScanResult) -> None:
        source_id = result.source_id
        was_auto_import = self._active_auto_import
        was_startup = self._active_is_startup
        self._last_scan_auto_import = was_auto_import
        self._last_scan_is_startup = was_startup
        candidates = list(self._collected_candidates)

        self.refresh()
        self.scanCompleted.emit(source_id)
        if not was_auto_import:
            self.previewReady.emit(source_id, candidates)

        self._pump_next_scan()

    def _on_scan_failed(self, error_message: str) -> None:
        self._set_progress("", 0, 0)
        self.errorOccurred.emit(self._tr("Scan Source"), error_message)
        self._pump_next_scan()
