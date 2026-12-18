from datetime import datetime, timedelta
import logging
from typing import Any, Optional

from PySide6.QtCore import (
    QAbstractTableModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    Property,
    Signal,
    Slot,
)

from core.config import QT_TRANSLATE_NOOP
from core.timetracker.log_manager import LogManager
from services.game_process_manager import GameProcessManager
from services.tracking_entries_service import TrackingEntriesService
from viewmodels.language_manager import LanguageManager

logger = logging.getLogger(__name__)

_COLUMN_KEYS = TrackingEntriesService.COLUMNS
_HEADER_LABELS = (
    QT_TRANSLATE_NOOP("TrackingDayTableModel", "Start"),
    QT_TRANSLATE_NOOP("TrackingDayTableModel", "End"),
    QT_TRANSLATE_NOOP("TrackingDayTableModel", "Duration"),
    QT_TRANSLATE_NOOP("TrackingDayTableModel", "Active Time"),
    QT_TRANSLATE_NOOP("TrackingDayTableModel", "App"),
    QT_TRANSLATE_NOOP("TrackingDayTableModel", "Title"),
    QT_TRANSLATE_NOOP("TrackingDayTableModel", "Status"),
    QT_TRANSLATE_NOOP("TrackingDayTableModel", "Tags"),
)


class TrackingDayTableModel(QAbstractTableModel):
    """单日时长记录只读表格模型，供 LTable 展示 8 列数据并保留 CSV 行号。"""

    def __init__(
        self,
        entries: list[tuple[int, dict[str, str]]],
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._entries = entries
        LanguageManager.get_instance().languageChanged.connect(self._on_language_changed)

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("TrackingDayTableModel", text)

    def _on_language_changed(self) -> None:
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(_HEADER_LABELS) - 1)

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._entries)

    def columnCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(_COLUMN_KEYS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if (
            orientation == Qt.Orientation.Horizontal
            and role == Qt.ItemDataRole.DisplayRole
            and 0 <= section < len(_HEADER_LABELS)
        ):
            return self._tr(_HEADER_LABELS[section])
        return None

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        row = index.row()
        col = index.column()
        if 0 <= row < len(self._entries) and 0 <= col < len(_COLUMN_KEYS):
            _, row_data = self._entries[row]
            return row_data.get(_COLUMN_KEYS[col]) or ""
        return None

    @Slot(int, result=int)
    def rowIndexAt(self, table_row: int) -> int:
        if 0 <= table_row < len(self._entries):
            return int(self._entries[table_row][0])
        return -1


class TrackingEntryFormModel(QObject):
    """单条时长记录新增 / 编辑弹窗表单子模型。"""

    modeChanged = Signal()
    visibleChanged = Signal()
    fieldsChanged = Signal()
    errorTextChanged = Signal()

    def __init__(self, host: "TrackingEntriesViewModel") -> None:
        super().__init__(host)
        self._host = host
        self._mode = "add"
        self._visible = False
        self._row_index = -1
        self._original_row: dict[str, str] = {}

        self._start = ""
        self._end = ""
        self._duration = ""
        self._active_time = ""
        self._app = ""
        self._title = ""
        self._status = ""
        self._tags = ""
        self._error_text = ""

    def get_mode(self) -> str:
        return self._mode

    mode = Property(str, get_mode, notify=modeChanged)

    def get_visible(self) -> bool:
        return self._visible

    visible = Property(bool, get_visible, notify=visibleChanged)

    def get_start(self) -> str:
        return self._start

    def set_start(self, val: str) -> None:
        next_val = str(val or "")
        if next_val != self._start:
            self._start = next_val
            self.fieldsChanged.emit()

    start = Property(str, get_start, set_start, notify=fieldsChanged)

    def get_end(self) -> str:
        return self._end

    def set_end(self, val: str) -> None:
        next_val = str(val or "")
        if next_val != self._end:
            self._end = next_val
            self.fieldsChanged.emit()

    end = Property(str, get_end, set_end, notify=fieldsChanged)

    def get_duration(self) -> str:
        return self._duration

    def set_duration(self, val: str) -> None:
        next_val = str(val or "")
        if next_val != self._duration:
            self._duration = next_val
            self.fieldsChanged.emit()

    duration = Property(str, get_duration, set_duration, notify=fieldsChanged)

    def get_active_time(self) -> str:
        return self._active_time

    def set_active_time(self, val: str) -> None:
        next_val = str(val or "")
        if next_val != self._active_time:
            self._active_time = next_val
            self.fieldsChanged.emit()

    activeTime = Property(str, get_active_time, set_active_time, notify=fieldsChanged)

    def get_app(self) -> str:
        return self._app

    app = Property(str, get_app, notify=fieldsChanged)

    def get_title(self) -> str:
        return self._title

    def set_title(self, val: str) -> None:
        next_val = str(val or "")
        if next_val != self._title:
            self._title = next_val
            self.fieldsChanged.emit()

    title = Property(str, get_title, set_title, notify=fieldsChanged)

    def get_status(self) -> str:
        return self._status

    def set_status(self, val: str) -> None:
        next_val = str(val or "")
        if next_val != self._status:
            self._status = next_val
            self.fieldsChanged.emit()

    status = Property(str, get_status, set_status, notify=fieldsChanged)

    def get_tags(self) -> str:
        return self._tags

    def set_tags(self, val: str) -> None:
        next_val = str(val or "")
        if next_val != self._tags:
            self._tags = next_val
            self.fieldsChanged.emit()

    tags = Property(str, get_tags, set_tags, notify=fieldsChanged)

    def get_error_text(self) -> str:
        return self._error_text

    errorText = Property(str, get_error_text, notify=errorTextChanged)

    def _set_visible(self, visible: bool) -> None:
        val = bool(visible)
        if val != self._visible:
            self._visible = val
            self.visibleChanged.emit()

    def _set_error(self, message: str) -> None:
        msg = str(message or "")
        if msg != self._error_text:
            self._error_text = msg
            self.errorTextChanged.emit()

    def open_add(self, app_name: str, default_title: str) -> None:
        now = datetime.now()
        self._mode = "add"
        self.modeChanged.emit()
        self._row_index = -1
        self._original_row = {}
        self._start = (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
        self._end = now.strftime("%Y-%m-%d %H:%M:%S")
        self._duration = "1:00:00"
        self._active_time = "1:00:00"
        self._app = app_name
        self._title = default_title
        self._status = "Manual"
        self._tags = ""
        self.fieldsChanged.emit()
        self._set_error("")
        self._set_visible(True)

    def open_edit(self, row_index: int, row_data: dict[str, str]) -> None:
        self._mode = "edit"
        self.modeChanged.emit()
        self._row_index = row_index
        self._original_row = dict(row_data)
        self._start = row_data.get("Timestamp_Start") or ""
        self._end = row_data.get("Timestamp_End") or ""
        self._duration = row_data.get("Duration") or ""
        self._active_time = row_data.get("ActiveTime") or ""
        self._app = row_data.get("App") or ""
        self._title = row_data.get("Title") or ""
        self._status = row_data.get("Status") or ""
        self._tags = row_data.get("Tags") or ""
        self.fieldsChanged.emit()
        self._set_error("")
        self._set_visible(True)

    @Slot()
    def submit(self) -> None:
        self._host._submit_form()

    @Slot()
    def cancel(self) -> None:
        self._set_error("")
        self._set_visible(False)


class TrackingEntriesViewModel(QObject):
    """时长记录与 CSV 日志管理视图模型，支持按天分组只读展示与单条编辑。"""

    appsChanged = Signal()
    currentAppChanged = Signal()
    daysChanged = Signal()
    selectionChanged = Signal()
    editableChanged = Signal()
    changed = Signal()
    errorOccurred = Signal(str, str)

    def __init__(
        self,
        log_manager: Optional[LogManager] = None,
        process_manager: Optional[GameProcessManager] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._log_manager = log_manager or LogManager()
        self._process_mgr = process_manager or GameProcessManager.get_instance()
        self._form = TrackingEntryFormModel(self)

        self._apps: list[dict[str, str]] = []
        self._current_app = ""
        self._last_app = ""
        self._days: list[dict[str, Any]] = []
        self._day_models: list[TrackingDayTableModel] = []
        self._row_lookup: dict[int, tuple[str, dict[str, str]]] = {}
        self._selected_row: dict[str, Any] = {"rowIndex": -1, "day": ""}

        self._process_mgr.game_started.connect(self._on_process_state_changed)
        self._process_mgr.game_stopped.connect(self._on_process_state_changed)
        LanguageManager.get_instance().languageChanged.connect(self._on_language_changed)

        self.refreshApps()

    def _on_language_changed(self) -> None:
        self.editableChanged.emit()
        self._refresh_entries()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("TrackingEntriesViewModel", text)

    def get_apps(self) -> list[dict[str, str]]:
        return [dict(item) for item in self._apps]

    apps = Property("QVariantList", get_apps, notify=appsChanged)

    def get_current_app(self) -> str:
        return self._current_app

    currentApp = Property(str, get_current_app, notify=currentAppChanged)

    def get_current_app_index(self) -> int:
        for i, item in enumerate(self._apps):
            if item["app"] == self._current_app:
                return i
        return -1

    currentAppIndex = Property(int, get_current_app_index, notify=currentAppChanged)

    def get_can_delete_log(self) -> bool:
        return bool(
            self._current_app
            and self._log_manager.get_app_file(self._current_app).is_file()
        )

    canDeleteLog = Property(bool, get_can_delete_log, notify=daysChanged)

    def get_delete_log_filename(self) -> str:
        if not self._current_app:
            return ""
        return self._log_manager.get_app_file(self._current_app).name

    deleteLogFileName = Property(str, get_delete_log_filename, notify=daysChanged)

    def get_days(self) -> list[dict[str, Any]]:
        return list(self._days)

    days = Property("QVariantList", get_days, notify=daysChanged)

    def get_selected_row(self) -> dict[str, Any]:
        return dict(self._selected_row)

    selectedRow = Property("QVariantMap", get_selected_row, notify=selectionChanged)

    def get_has_selection(self) -> bool:
        return int(self._selected_row.get("rowIndex", -1)) >= 0

    hasSelection = Property(bool, get_has_selection, notify=selectionChanged)

    def get_editable(self) -> bool:
        return not bool(self._process_mgr.active_runners)

    editable = Property(bool, get_editable, notify=editableChanged)

    def get_lock_reason(self) -> str:
        return (
            self._tr("Stop all running games to change tracking entries.")
            if not self.get_editable()
            else ""
        )

    lockReason = Property(str, get_lock_reason, notify=editableChanged)

    def get_form(self) -> TrackingEntryFormModel:
        return self._form

    form = Property(QObject, get_form, constant=True)

    def _on_process_state_changed(self, *_args: Any) -> None:
        self.editableChanged.emit()

    def _clear_selection(self) -> None:
        if int(self._selected_row.get("rowIndex", -1)) != -1 or self._selected_row.get("day", "") != "":
            self._selected_row = {"rowIndex": -1, "day": ""}
            self.selectionChanged.emit()

    @Slot()
    def refreshApps(self) -> None:
        """重新扫描已追踪应用（最近游玩优先，其余按名称，保留当前选中项）并载入记录。"""
        selected = self._current_app
        tracked = set(self._log_manager.get_all_tracked_apps())
        labels = self._log_manager.get_apps_sorted_by_latest()

        items: list[dict[str, str]] = []
        seen: set[str] = set()
        for label in labels:
            app = self._log_manager._extract_process(label)
            if app in tracked and app not in seen:
                items.append({"label": label, "app": app})
                seen.add(app)
        for app in sorted(tracked - seen, key=str.casefold):
            items.append({"label": app, "app": app})

        if selected and selected not in seen:
            items.append({"label": selected, "app": selected})

        next_app = ""
        if selected and any(item["app"] == selected for item in items):
            next_app = selected
        elif items:
            next_app = items[0]["app"]

        self._apps = items
        self.appsChanged.emit()
        if next_app != self._current_app:
            self._current_app = next_app
            self.currentAppChanged.emit()
        elif items:
            # 列表顺序变化可能改变 currentAppIndex
            self.currentAppChanged.emit()

        self._refresh_entries()

    @Slot(str)
    def selectApp(self, app: str) -> None:
        target = str(app or "")
        if target != self._current_app:
            self._current_app = target
            self.currentAppChanged.emit()
        self._refresh_entries()

    @Slot(str, result=str)
    def addApp(self, name: str) -> str:
        """校验并新增可录入记录的应用名，返回空串表示校验失败。"""
        try:
            cleaned = TrackingEntriesService.validate_app_name(name)
        except ValueError as exc:
            self.errorOccurred.emit(self._tr("Invalid Game"), str(exc))
            return ""

        if not any(item["app"] == cleaned for item in self._apps):
            self._apps.append({"label": cleaned, "app": cleaned})
            self.appsChanged.emit()
        self.selectApp(cleaned)
        return cleaned

    def _refresh_entries(self) -> None:
        self._clear_selection()
        for old_model in self._day_models:
            old_model.deleteLater()
        self._day_models = []
        self._row_lookup = {}

        if not self._current_app:
            self._days = []
            self.daysChanged.emit()
            return

        self._last_app = self._current_app
        try:
            sessions = self._log_manager.get_sessions(self._current_app)
        except RuntimeError as exc:
            self._days = []
            self.daysChanged.emit()
            self.errorOccurred.emit(self._tr("Tracking Error"), str(exc))
            return

        grouped = TrackingEntriesService.group_by_day(
            sessions, unknown_date_label=self._tr("Unknown date")
        )
        day_entries: list[dict[str, Any]] = []
        for day, entries in grouped:
            model = TrackingDayTableModel(entries, self)
            self._day_models.append(model)
            rows_payload = []
            for row_index, row in entries:
                self._row_lookup[row_index] = (day, dict(row))
                rows_payload.append({"rowIndex": row_index, "row": dict(row)})
            day_entries.append(
                {
                    "day": day,
                    "rowCount": len(entries),
                    "rows": rows_payload,
                    "tableModel": model,
                }
            )

        self._days = day_entries
        self.daysChanged.emit()

    @Slot(int)
    def select(self, row_index: int) -> None:
        idx = int(row_index)
        info = self._row_lookup.get(idx)
        next_sel = {"rowIndex": idx, "day": info[0]} if info is not None else {"rowIndex": -1, "day": ""}
        if next_sel != self._selected_row:
            self._selected_row = next_sel
            self.selectionChanged.emit()

    @Slot()
    def openAdd(self) -> None:
        if not self.get_editable() or not self._current_app:
            return
        label = next(
            (item["label"] for item in self._apps if item["app"] == self._current_app),
            self._current_app,
        )
        title = (
            label.rsplit(" - ", 1)[0]
            if " - " in label and label != self._current_app
            else self._current_app
        )
        self._form.open_add(self._current_app, title)

    @Slot(int)
    def openEdit(self, row_index: int) -> None:
        if not self.get_editable():
            return
        info = self._row_lookup.get(int(row_index))
        if info is None:
            return
        self.select(int(row_index))
        self._form.open_edit(int(row_index), info[1])

    def _submit_form(self) -> None:
        if not self.get_editable():
            return

        if self._form.mode == "add":
            if not self._current_app:
                return
            try:
                session_data = TrackingEntriesService.build_manual_session(
                    self._current_app,
                    self._form.start,
                    self._form.end,
                    self._form.activeTime,
                    self._form.title,
                    self._form.tags,
                    log_manager=self._log_manager,
                )
            except ValueError as exc:
                self._form._set_error(str(exc))
                return

            if not self.get_editable():
                return
            if self._log_manager.save_session(session_data) is None:
                self._form.cancel()
                self.errorOccurred.emit(
                    self._tr("Tracking Error"),
                    self._tr("Could not save the tracking entry."),
                )
                return
            self._form.cancel()
            self._refresh_entries()
            self.changed.emit()
            return

        row_index = self._form._row_index
        original = dict(self._form._original_row)
        updated = {
            "Timestamp_Start": self._form.start,
            "Timestamp_End": self._form.end,
            "Duration": self._form.duration,
            "ActiveTime": self._form.activeTime,
            "App": original.get("App", self._current_app),
            "Title": self._form.title,
            "Status": self._form.status,
            "Tags": self._form.tags,
        }
        try:
            TrackingEntriesService.validate_row(
                updated, self._current_app, self._log_manager
            )
        except ValueError as exc:
            self._form._set_error(str(exc))
            return

        if not self.get_editable():
            return
        try:
            self._log_manager.update_sessions(
                self._current_app, [(row_index, original, updated)]
            )
        except (RuntimeError, ValueError) as exc:
            self._form._set_error(str(exc))
            self.errorOccurred.emit(self._tr("Could Not Save Entries"), str(exc))
            return

        self._form.cancel()
        self._refresh_entries()
        self.changed.emit()

    @Slot()
    def deleteSelected(self) -> None:
        if not self.get_editable():
            return
        row_index = int(self._selected_row.get("rowIndex", -1))
        info = self._row_lookup.get(row_index)
        if info is None or not self._current_app:
            return
        _, expected_row = info

        try:
            live_rows = self._log_manager.get_sessions(self._current_app)
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Tracking Error"), str(exc))
            return

        if row_index < 0 or row_index >= len(live_rows) or live_rows[row_index] != expected_row:
            self.errorOccurred.emit(
                self._tr("Tracking Error"),
                self._tr("The selected entry changed. Refresh the list and try again."),
            )
            return

        if not self.get_editable():
            return
        try:
            self._log_manager.delete_session(self._current_app, row_index, expected_row)
        except (RuntimeError, ValueError) as exc:
            self.errorOccurred.emit(self._tr("Tracking Error"), str(exc))
            return

        self._refresh_entries()
        self.changed.emit()

    @Slot()
    def deleteLog(self) -> None:
        if not self.get_editable() or not self._current_app:
            return
        log_file = self._log_manager.get_app_file(self._current_app)
        if not log_file.is_file():
            self._refresh_entries()
            return
        try:
            self._log_manager.delete_log_file(self._current_app)
        except (RuntimeError, ValueError) as exc:
            self.errorOccurred.emit(self._tr("Tracking Error"), str(exc))
            return

        self._last_app = ""
        self._current_app = ""
        self.currentAppChanged.emit()
        self.refreshApps()
        self.changed.emit()
