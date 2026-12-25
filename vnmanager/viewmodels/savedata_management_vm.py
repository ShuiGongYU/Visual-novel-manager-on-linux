import logging
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import (
    QAbstractTableModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QSettings,
    Qt,
    Property,
    Signal,
    Slot,
)

from core import config
from core.platform_profile import CURRENT_PLATFORM, Feature, PlatformProfile
from core.settings_manager import SettingsManager
from services.pregame_sync_pipeline import (
    PreLaunchSyncPipeline,
    SavedataSyncStep,
    TrackingSyncStep,
)
from services.savedata_management_service import SavedataManagementService
from viewmodels.language_manager import LanguageManager

logger = logging.getLogger(__name__)

_SORT_KEYS = ("name", "summary", "prefix", "gdrive")
_SETTINGS_GROUP = "SavedataManagementDialog"


class SavedataTableModel(QAbstractTableModel):
    """存档管理表格模型：每行一个游戏，按需带 prefix 列，额外角色供单元格控件读取。"""

    NameRole = Qt.ItemDataRole.UserRole + 1
    SummaryRole = Qt.ItemDataRole.UserRole + 2
    PrefixRole = Qt.ItemDataRole.UserRole + 3
    GdriveRole = Qt.ItemDataRole.UserRole + 4
    CanCopyRole = Qt.ItemDataRole.UserRole + 5
    SyncingRole = Qt.ItemDataRole.UserRole + 6
    DisplayNameRole = Qt.ItemDataRole.UserRole + 7

    def __init__(self, has_prefix: bool, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._has_prefix = has_prefix
        self._rows: list[dict[str, Any]] = []
        self._syncing = ""
        LanguageManager.get_instance().languageChanged.connect(self._on_language_changed)

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("SavedataTableModel", text)

    def _on_language_changed(self) -> None:
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, self.columnCount() - 1)

    def set_rows(self, rows: list[dict[str, Any]]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def set_syncing(self, name: str) -> None:
        self._syncing = name
        if self._rows:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._rows) - 1, self.columnCount() - 1),
                [self.SyncingRole],
            )

    def update_row(self, row_index: int, row: dict[str, Any]) -> None:
        self._rows[row_index] = row
        self.dataChanged.emit(
            self.index(row_index, 0), self.index(row_index, self.columnCount() - 1)
        )

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return 4 if self._has_prefix else 3

    def roleNames(self) -> dict[int, bytes]:
        roles = dict(super().roleNames())
        roles.update(
            {
                self.NameRole: b"name",
                self.SummaryRole: b"summary",
                self.PrefixRole: b"prefix",
                self.GdriveRole: b"gdrive",
                self.CanCopyRole: b"canCopy",
                self.SyncingRole: b"syncing",
                self.DisplayNameRole: b"displayName",
            }
        )
        return roles

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if orientation != Qt.Orientation.Horizontal or role != Qt.ItemDataRole.DisplayRole:
            return None
        labels = [self._tr("Game"), self._tr("Savedata Sources")]
        if self._has_prefix:
            labels.append(self._tr("Prefix"))
        labels.append(self._tr("Gdrive Sync"))
        return labels[section] if 0 <= section < len(labels) else None

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        row = self._rows[index.row()]
        if role == self.NameRole:
            return row["name"]
        if role == self.DisplayNameRole:
            return row.get("displayName") or row["name"]
        if role == self.SummaryRole:
            return row["summary"]
        if role == self.PrefixRole:
            return row["prefix"]
        if role == self.GdriveRole:
            return row["gdrive"]
        if role == self.CanCopyRole:
            return row["canCopy"]
        if role == self.SyncingRole:
            return row["name"] == self._syncing
        if role == Qt.ItemDataRole.DisplayRole:
            column = index.column()
            if column == 0:
                return row.get("displayName") or row["name"]
            if column == 1:
                return row["summary"]
            if self._has_prefix and column == 2:
                return row["prefix"]
            return ""
        return None


class SavedataManagementModel(QObject):
    """存档管理窗口视图模型：行数据筛选排序、存档配置、复制到 prefix 与 Google Drive 同步。"""

    rowsChanged = Signal()
    filterTextChanged = Signal()
    sortChanged = Signal()
    busyChanged = Signal()
    syncTextChanged = Signal()
    windowRequested = Signal()
    confirmOverwrite = Signal(str, str)
    conflictPrompt = Signal(str, str, list)
    errorOccurred = Signal(str, str)
    infoRequested = Signal(str, str)

    def __init__(
        self,
        *,
        platform: PlatformProfile = CURRENT_PLATFORM,
        before_mutation: Optional[Callable[[], None]] = None,
        games_changed: Optional[Callable[[], None]] = None,
        settings_file: Optional[Path | str] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._platform = platform
        self._before_mutation = before_mutation
        self._games_changed = games_changed
        path = Path(settings_file) if settings_file is not None else config.UI_SETTINGS
        self._ui_settings = QSettings(str(path), QSettings.Format.IniFormat)

        self._has_prefix = platform.supports(Feature.PREFIXES)
        self._all_rows: list[dict[str, Any]] = []
        self._rows: list[dict[str, Any]] = []
        self._filter_text = ""
        self._sort_key = ""
        self._sort_ascending = True
        self._busy = False
        self._sync_text = ""
        self._pipeline: Optional[PreLaunchSyncPipeline] = None
        self._conflict_requests: dict[str, Callable[[str], None]] = {}

        self._table = SavedataTableModel(self._has_prefix, self)
        LanguageManager.get_instance().languageChanged.connect(self.refresh)
        self.refresh()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("SavedataManagementModel", text)

    def get_table_model(self) -> QObject:
        return self._table

    tableModel = Property(QObject, get_table_model, constant=True)

    def get_rows(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self._rows]

    rows = Property("QVariantList", get_rows, notify=rowsChanged)

    def get_has_prefix_column(self) -> bool:
        return self._has_prefix

    hasPrefixColumn = Property(bool, get_has_prefix_column, constant=True)

    def get_filter_text(self) -> str:
        return self._filter_text

    def set_filter_text(self, value: str) -> None:
        text = str(value or "")
        if text == self._filter_text:
            return
        self._filter_text = text
        self.filterTextChanged.emit()
        self._apply_view()

    filterText = Property(str, get_filter_text, set_filter_text, notify=filterTextChanged)

    def get_sort_key(self) -> str:
        return self._sort_key

    sortKey = Property(str, get_sort_key, notify=sortChanged)

    def get_sort_ascending(self) -> bool:
        return self._sort_ascending

    sortAscending = Property(bool, get_sort_ascending, notify=sortChanged)

    def get_busy(self) -> bool:
        return self._busy

    busy = Property(bool, get_busy, notify=busyChanged)

    def get_sync_text(self) -> str:
        return self._sync_text

    syncText = Property(str, get_sync_text, notify=syncTextChanged)

    def _set_busy(self, busy: bool) -> None:
        if busy != self._busy:
            self._busy = busy
            self.busyChanged.emit()

    def _set_sync_text(self, text: str) -> None:
        if text != self._sync_text:
            self._sync_text = text
            self.syncTextChanged.emit()

    @Slot()
    def requestWindow(self) -> None:
        self.windowRequested.emit()

    @Slot()
    def refresh(self) -> None:
        try:
            self._all_rows = SavedataManagementService.load_rows()
        except Exception as exc:
            logger.error("加载存档管理行数据失败: %s", exc, exc_info=True)
            self._all_rows = []
            self.errorOccurred.emit(self._tr("Error"), str(exc))
        self._apply_view()

    def _apply_view(self) -> None:
        query = self._filter_text.strip().casefold()
        rows = [
            row
            for row in self._all_rows
            if not query
            or query in row["name"].casefold()
            or query in str(row.get("displayName") or row["name"]).casefold()
        ]
        if self._sort_key in _SORT_KEYS:
            row_key = "displayName" if self._sort_key == "name" else self._sort_key
            rows.sort(
                key=lambda row: str(row.get(row_key, row["name"])).lower(),
                reverse=not self._sort_ascending,
            )
        self._rows = rows
        self._table.set_rows(rows)
        self.rowsChanged.emit()

    def _column_key(self, column: int) -> str:
        keys = ["name", "summary"] + (["prefix"] if self._has_prefix else []) + ["gdrive"]
        return keys[column] if 0 <= column < len(keys) else ""

    @Slot(int, bool)
    def sortByColumn(self, column: int, ascending: bool) -> None:
        key = self._column_key(int(column))
        if not key:
            return
        self._sort_key = key
        self._sort_ascending = bool(ascending)
        self.sortChanged.emit()
        self._apply_view()

    def _replace_row(self, row: dict[str, Any]) -> None:
        for collection in (self._all_rows, self._rows):
            for index, existing in enumerate(collection):
                if existing["name"] == row["name"]:
                    collection[index] = row
                    if collection is self._rows:
                        self._table.update_row(index, row)
                    break
        self.rowsChanged.emit()

    def _before(self) -> None:
        if self._before_mutation is not None:
            self._before_mutation()

    def _after(self) -> None:
        if self._games_changed is not None:
            self._games_changed()

    @Slot(str, result="QVariantMap")
    def configFor(self, name: str) -> dict[str, Any]:
        try:
            return SavedataManagementService.config_for(str(name))
        except ValueError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))
            return {"version": 1, "mode": "folders", "folders": [], "file_groups": []}

    @Slot(str, result=str)
    def initialDirFor(self, name: str) -> str:
        try:
            game_path = str(SavedataManagementService.game_data(str(name)).get("path", "") or "")
        except ValueError:
            return ""
        return str(Path(game_path).parent) if game_path else ""

    @Slot(str, "QVariantMap")
    def applyConfig(self, name: str, savedata_config: dict[str, Any]) -> None:
        self._before()
        try:
            row = SavedataManagementService.apply_config(str(name), savedata_config)
        except Exception as exc:
            logger.error("应用存档配置失败 '%s': %s", name, exc, exc_info=True)
            self.errorOccurred.emit(self._tr("Error"), str(exc))
            return
        self._replace_row(row)
        self._after()

    @Slot(str, list, result="QVariantMap")
    def validateExclusions(self, folder_path: str, file_urls: list) -> dict[str, Any]:
        try:
            files = SavedataManagementService.relative_exclusions(folder_path, file_urls)
        except ValueError as exc:
            return {"ok": False, "files": [], "error": str(exc)}
        return {"ok": True, "files": files, "error": ""}

    @Slot(str)
    def autoDetect(self, name: str) -> None:
        name = str(name)
        self._before()
        try:
            row = SavedataManagementService.auto_detect(name)
        except Exception as exc:
            logger.error("自动检测存档失败 '%s': %s", name, exc, exc_info=True)
            self.errorOccurred.emit(self._tr("Error"), str(exc))
            return
        if row is None:
            self.errorOccurred.emit(
                self._tr("Savedata Not Found"),
                self._tr("Couldn't auto-detect the savedata folder for '{0}'. Fill it in manually.").format(name),
            )
            return
        self._replace_row(row)
        self._after()

    @Slot(result="QVariantList")
    def prefixNames(self) -> list[str]:
        try:
            return SavedataManagementService.prefix_names()
        except Exception as exc:
            logger.error("读取 prefix 列表失败: %s", exc)
            return []

    @Slot(str, str, bool)
    def copyToPrefix(self, name: str, prefix: str, overwrite: bool) -> None:
        name, prefix = str(name), str(prefix)
        try:
            SavedataManagementService.copy_to_prefix(name, prefix, bool(overwrite))
        except FileExistsError:
            self.confirmOverwrite.emit(name, prefix)
        except Exception as exc:
            logger.error("复制存档到 prefix 失败: %s", exc)
            self.errorOccurred.emit(self._tr("Error"), str(exc))

    @Slot(str, bool)
    def setGdrive(self, name: str, enabled: bool) -> None:
        self._before()
        try:
            SavedataManagementService.set_gdrive(str(name), bool(enabled))
            row = SavedataManagementService.build_row(
                str(name), SavedataManagementService.game_data(str(name))
            )
        except Exception as exc:
            logger.error("写入 Gdrive 开关失败 '%s': %s", name, exc, exc_info=True)
            self.errorOccurred.emit(self._tr("Error"), str(exc))
            self.refresh()
            return
        self._replace_row(row)
        self._after()

    @Slot(str)
    def syncNow(self, name: str) -> None:
        name = str(name)
        if self._pipeline is not None:
            return
        savedata_settings = SettingsManager().get(config.USER_CONF_SAVEDATA, {})
        if not isinstance(savedata_settings, dict) or not savedata_settings.get(
            config.USER_CONF_SAVEDATA_ENABLED, False
        ):
            self.errorOccurred.emit(
                self._tr("Gdrive Sync Failed"), self._tr("Savedata management is disabled in the settings.")
            )
            return

        self._before()
        try:
            game_data = SavedataManagementService.game_data(name)
            steps = [
                SavedataSyncStep(
                    name,
                    game_data,
                    self._tr("Syncing save data with Google Drive..."),
                    conflict_prompt=lambda conflicts, respond, gname=name: self._request_conflict(
                        gname, conflicts, respond
                    ),
                ),
                TrackingSyncStep(game_data["path"], self._tr("Syncing time tracking data...")),
            ]
            pipeline = PreLaunchSyncPipeline(steps, parent=self)
            pipeline.step_changed.connect(self._set_sync_text)
            pipeline.progress_closed.connect(lambda: self._set_sync_text(""))
            pipeline.set_failure_handler(self._on_pipeline_failure)
            pipeline.finished.connect(lambda _proceed, gname=name: self._on_sync_finished(gname))
            self._pipeline = pipeline
            self._table.set_syncing(name)
            self._set_busy(True)
            pipeline.start()
        except Exception as exc:
            logger.error("Gdrive sync failed for '%s': %s", name, exc, exc_info=True)
            self._finish_sync()
            self.errorOccurred.emit(self._tr("Gdrive Sync Failed"), str(exc))

    def _request_conflict(self, game_name: str, conflicts: list, respond: Callable[[str], None]) -> None:
        request_id = uuid.uuid4().hex
        self._conflict_requests[request_id] = respond
        self.conflictPrompt.emit(request_id, game_name, conflicts)

    @Slot(str, str)
    def answerConflict(self, request_id: str, resolution: str) -> None:
        respond = self._conflict_requests.pop(str(request_id), None)
        if respond is not None:
            respond(str(resolution))

    def _on_pipeline_failure(self, error_message: str, respond: Callable[[bool], None]) -> None:
        self.errorOccurred.emit(
            self._tr("Sync Failed"), self._tr("Cloud sync failed:\n\n{}").format(error_message)
        )
        respond(False)

    def _finish_sync(self) -> None:
        pipeline, self._pipeline = self._pipeline, None
        if pipeline is not None:
            pipeline.deleteLater()
        self._conflict_requests.clear()
        self._set_sync_text("")
        self._table.set_syncing("")
        self._set_busy(False)

    def _on_sync_finished(self, name: str) -> None:
        self._finish_sync()
        try:
            row = SavedataManagementService.build_row(name, SavedataManagementService.game_data(name))
        except ValueError:
            self.refresh()
        else:
            self._replace_row(row)
        self._after()

    @Slot(result="QVariantMap")
    def restoreGeometry(self) -> dict[str, int]:
        def _read(key: str) -> int:
            try:
                value = int(self._ui_settings.value(f"{_SETTINGS_GROUP}/{key}", 0))
            except (TypeError, ValueError):
                return 0
            return value if value > 0 else 0

        return {"width": _read("width"), "height": _read("height")}

    @Slot(int, int)
    def saveGeometry(self, width: int, height: int) -> None:
        if width > 0 and height > 0:
            self._ui_settings.setValue(f"{_SETTINGS_GROUP}/width", int(width))
            self._ui_settings.setValue(f"{_SETTINGS_GROUP}/height", int(height))
            self._ui_settings.sync()
