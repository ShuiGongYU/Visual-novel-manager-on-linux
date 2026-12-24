from __future__ import annotations

import logging
from typing import Any, Optional

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    Property,
    Signal,
)

from core.prefix_backup import list_backups
from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)


class PrefixBackupLoadWorker(ManagedThread):
    """后台扫描容器备份并统计大小，避免阻塞界面线程。"""

    backupsReady = Signal(str, list)

    def __init__(self, prefix_name: str, prefix_path: str, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._prefix_name = prefix_name
        self._prefix_path = prefix_path
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        self.requestInterruption()

    def run(self) -> None:
        try:
            items = list_backups(self._prefix_path, include_size=True)
        except Exception as exc:
            logger.error("读取容器 '%s' 备份列表失败: %s", self._prefix_name, exc)
            items = []
        if not self._cancelled and not self.isInterruptionRequested():
            self.backupsReady.emit(self._prefix_name, items)


class PrefixBackupListModel(QAbstractListModel):
    """单个容器的备份列表模型。"""

    BackupIdRole = Qt.ItemDataRole.UserRole + 1
    CreatedAtRole = Qt.ItemDataRole.UserRole + 2
    BackupTypeRole = Qt.ItemDataRole.UserRole + 3
    SizeBytesRole = Qt.ItemDataRole.UserRole + 4
    SizeTextRole = Qt.ItemDataRole.UserRole + 5

    countChanged = Signal()
    loadingChanged = Signal()

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._items: list[dict[str, Any]] = []
        self._loading = False
        self._active_name = ""
        self._request_id = 0
        self._active_worker: Optional[PrefixBackupLoadWorker] = None
        self._retired_workers: set[PrefixBackupLoadWorker] = set()

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._items)

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.BackupIdRole: b"backupId",
            self.CreatedAtRole: b"createdAt",
            self.BackupTypeRole: b"backupType",
            self.SizeBytesRole: b"sizeBytes",
            self.SizeTextRole: b"sizeText",
        }

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid() or index.row() < 0 or index.row() >= len(self._items):
            return None
        row = self._items[index.row()]
        mapping = {
            self.BackupIdRole: "id",
            self.CreatedAtRole: "created_at",
            self.BackupTypeRole: "type",
            self.SizeBytesRole: "size_bytes",
            self.SizeTextRole: "size_text",
            Qt.ItemDataRole.DisplayRole: "created_at",
        }
        key = mapping.get(role)
        return row.get(key) if key is not None else None

    def get_count(self) -> int:
        return len(self._items)

    count = Property(int, get_count, notify=countChanged)

    def get_loading(self) -> bool:
        return self._loading

    loading = Property(bool, get_loading, notify=loadingChanged)

    def _set_loading(self, value: bool) -> None:
        val = bool(value)
        if val != self._loading:
            self._loading = val
            self.loadingChanged.emit()

    def clear(self) -> None:
        self._cancel_active()
        self._active_name = ""
        if self._items:
            self.beginResetModel()
            self._items = []
            self.endResetModel()
            self.countChanged.emit()
        self._set_loading(False)

    def _cancel_active(self) -> None:
        if self._active_worker is not None:
            self._active_worker.cancel()
            self._active_worker = None

    def _retire(self, worker: PrefixBackupLoadWorker) -> None:
        self._retired_workers.discard(worker)
        if self._active_worker is worker:
            self._active_worker = None

    def load_for(self, prefix_name: str, prefix_path: str) -> None:
        """异步加载指定容器的备份列表与目录大小。"""
        self._cancel_active()
        self._request_id += 1
        req_id = self._request_id
        self._active_name = prefix_name

        if not prefix_name or not prefix_path:
            self.clear()
            return

        self._set_loading(True)
        worker = PrefixBackupLoadWorker(prefix_name, prefix_path)
        self._active_worker = worker
        self._retired_workers.add(worker)
        worker.backupsReady.connect(
            lambda name, items, rid=req_id, w=worker: self._on_ready(rid, w, name, items)
        )
        worker.finished.connect(lambda w=worker: self._retire(w))
        worker.start()

    def _on_ready(
        self,
        req_id: int,
        worker: PrefixBackupLoadWorker,
        prefix_name: str,
        items: list[dict[str, Any]],
    ) -> None:
        if (
            req_id != self._request_id
            or worker is not self._active_worker
            or prefix_name != self._active_name
        ):
            return
        prev_count = len(self._items)
        self.beginResetModel()
        self._items = list(items or [])
        self.endResetModel()
        if len(self._items) != prev_count:
            self.countChanged.emit()
        self._set_loading(False)
