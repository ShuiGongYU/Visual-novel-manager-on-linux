from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, QStandardPaths, QUrl, Signal, Slot

from services.diagnostics_service import DiagnosticsWorker, list_diagnostics_contents


class DiagnosticsModel(QObject):
    """诊断包导出视图模型：管理确认对话框、内容清单与后台打包任务。"""

    busyChanged = Signal()
    dialogChanged = Signal()
    saveDialogRequested = Signal(str)
    toastRequested = Signal(str, str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._busy = False
        self._dialog_open = False
        self._game_name = ""
        self._items: list[dict[str, str]] = []
        self._worker: Optional[DiagnosticsWorker] = None

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("DiagnosticsModel", text)

    def _item_label(self, key: str) -> str:
        labels = {
            "system_info": self._tr("Version, system, GPU, and dependency info"),
            "app_logs": self._tr("Recent 3 application logs"),
            "crash_logs": self._tr("Crash stack traces (if any)"),
            "game_logs": self._tr("Recent 5 logs for this game"),
            "game_config": self._tr("Sanitized game configuration"),
            "prefix_config": self._tr("Sanitized prefix configuration"),
        }
        return labels.get(key, key)

    def get_busy(self) -> bool:
        return self._busy

    busy = Property(bool, get_busy, notify=busyChanged)

    def get_dialog_open(self) -> bool:
        return self._dialog_open

    dialogOpen = Property(bool, get_dialog_open, notify=dialogChanged)

    def get_game_name(self) -> str:
        return self._game_name

    gameName = Property(str, get_game_name, notify=dialogChanged)

    def get_items(self) -> list[dict[str, str]]:
        return list(self._items)

    items = Property("QVariantList", get_items, notify=dialogChanged)

    def _open(self, game_name: str) -> None:
        if self._busy:
            return
        self._game_name = game_name
        keys = list_diagnostics_contents(game_name or None)
        self._items = [{"id": key, "label": self._item_label(key)} for key in keys]
        self._dialog_open = True
        self.dialogChanged.emit()

    @Slot()
    def openForApp(self) -> None:
        self._open("")

    @Slot(str)
    def openForGame(self, game_name: str) -> None:
        self._open(str(game_name or ""))

    @Slot()
    def closeDialog(self) -> None:
        if self._dialog_open:
            self._dialog_open = False
            self.dialogChanged.emit()

    def _default_file_url(self) -> str:
        date_str = datetime.now().strftime("%Y%m%d")
        filename = f"vn-manager-diagnostics-{date_str}.zip"
        base_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        if not base_dir:
            base_dir = str(Path.home())
        return QUrl.fromLocalFile(str(Path(base_dir) / filename)).toString()

    @Slot()
    def confirmExport(self) -> None:
        if self._busy:
            return
        self.closeDialog()
        self.saveDialogRequested.emit(self._default_file_url())

    @Slot(str)
    def exportTo(self, file_url: str) -> None:
        if self._busy:
            return
        target = self._resolve_path(file_url)
        if target is None:
            self.toastRequested.emit(self._tr("Invalid export path"), "error")
            return

        self._set_busy(True)
        worker = DiagnosticsWorker(target, self._game_name or None)
        worker.succeeded.connect(self._on_succeeded)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(lambda w=worker: self._on_finished(w))
        self._worker = worker
        worker.start()

    @staticmethod
    def _resolve_path(raw: str) -> Optional[Path]:
        text = str(raw or "").strip()
        if not text:
            return None
        if text.startswith("file://"):
            local = QUrl(text).toLocalFile()
            return Path(local) if local else None
        return Path(text)

    def _set_busy(self, value: bool) -> None:
        if value != self._busy:
            self._busy = value
            self.busyChanged.emit()

    def _on_succeeded(self, _path: str) -> None:
        self._set_busy(False)
        self.toastRequested.emit(self._tr("Diagnostics package exported"), "success")

    def _on_failed(self, error: str) -> None:
        self._set_busy(False)
        self.toastRequested.emit(
            self._tr("Failed to export diagnostics package: {}").format(error),
            "error",
        )

    def _on_finished(self, worker: DiagnosticsWorker) -> None:
        if self._worker is worker:
            self._worker = None
        worker.deleteLater()
