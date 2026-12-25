from datetime import date, datetime, timedelta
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

from core.timetracker.log_manager import LogManager
from core.timetracker.play_stats import SHORT_SESSION_SECONDS
from services.game_process_manager import GameProcessManager
from services.tracking_entries_service import TrackingEntriesService
from viewmodels.game_list_model import format_duration
from viewmodels.language_manager import LanguageManager

_PAGE_SIZE = 30


def format_day_label(target: date, today: date) -> str:
    """按当前界面语言格式化日期：今天、昨天用相对说法，非今年的日期带年份。"""
    if target == today:
        return QCoreApplication.translate("TrackingEntriesViewModel", "Today")
    if target == today - timedelta(days=1):
        return QCoreApplication.translate("TrackingEntriesViewModel", "Yesterday")
    if target.year == today.year:
        pattern = QCoreApplication.translate("TrackingEntriesViewModel", "MMM d")
    else:
        pattern = QCoreApplication.translate("TrackingEntriesViewModel", "MMM d, yyyy")
    return LanguageManager.get_instance().locale().toString(target, pattern)


def _parse_dt(raw: str) -> Optional[datetime]:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def _split_tags(raw: str) -> list[str]:
    text = (raw or "").strip()
    if not text:
        return []
    return [part.strip() for part in text.split(",") if part.strip()]


class SessionListModel(QAbstractListModel):
    """单游戏游玩记录列表模型，按开始时间倒序，支持折叠零碎记录与分页。"""

    RowIndexRole = Qt.ItemDataRole.UserRole + 1
    DayTextRole = Qt.ItemDataRole.UserRole + 2
    FirstOfDayRole = Qt.ItemDataRole.UserRole + 3
    TimeTextRole = Qt.ItemDataRole.UserRole + 4
    DurationTextRole = Qt.ItemDataRole.UserRole + 5
    TagsRole = Qt.ItemDataRole.UserRole + 6
    IsShortRole = Qt.ItemDataRole.UserRole + 7

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._rows: list[dict[str, Any]] = []

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._rows)

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.RowIndexRole: b"rowIndex",
            self.DayTextRole: b"dayText",
            self.FirstOfDayRole: b"firstOfDay",
            self.TimeTextRole: b"timeText",
            self.DurationTextRole: b"durationText",
            self.TagsRole: b"tags",
            self.IsShortRole: b"isShort",
        }

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._rows):
            return None
        item = self._rows[row]
        if role == self.RowIndexRole:
            return item["rowIndex"]
        if role == self.DayTextRole:
            return item["dayText"]
        if role == self.FirstOfDayRole:
            return item["firstOfDay"]
        if role == self.TimeTextRole:
            return item["timeText"]
        if role in (self.DurationTextRole, Qt.ItemDataRole.DisplayRole):
            return item["durationText"]
        if role == self.TagsRole:
            return list(item["tags"])
        if role == self.IsShortRole:
            return item["isShort"]
        return None

    def set_rows(self, rows: list[dict[str, Any]]) -> None:
        if rows == self._rows:
            return
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()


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

    def open_add(self, default_title: str) -> None:
        now = datetime.now()
        self._mode = "add"
        self.modeChanged.emit()
        self._row_index = -1
        self._original_row = {}
        self._start = (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
        self._end = now.strftime("%Y-%m-%d %H:%M:%S")
        self._duration = "1:00:00"
        self._active_time = "1:00:00"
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
    """单游戏时长记录与 CSV 日志管理视图模型，支持零碎记录折叠、分页与编辑。"""

    currentAppChanged = Signal()
    sessionsChanged = Signal()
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
        self._sessions_model = SessionListModel(self)

        self._current_app = ""
        self._raw_rows: list[tuple[int, dict[str, str]]] = []
        self._row_lookup: dict[int, dict[str, str]] = {}
        self._selected_row_index = -1
        self._show_short = False
        self._folded_short_count = 0
        self._visible_limit = _PAGE_SIZE
        self._hidden_session_count = 0
        self._total_row_count = 0

        self._process_mgr.game_started.connect(self._on_process_state_changed)
        self._process_mgr.game_stopped.connect(self._on_process_state_changed)
        LanguageManager.get_instance().languageChanged.connect(self._on_language_changed)

    def _on_language_changed(self) -> None:
        self.editableChanged.emit()
        self._rebuild_view_rows()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("TrackingEntriesViewModel", text)

    def get_sessions(self) -> SessionListModel:
        return self._sessions_model

    sessions = Property(QObject, get_sessions, constant=True)

    def get_current_app(self) -> str:
        return self._current_app

    currentApp = Property(str, get_current_app, notify=currentAppChanged)

    def get_can_delete_log(self) -> bool:
        return bool(
            self._current_app
            and self._log_manager.get_app_file(self._current_app).is_file()
        )

    canDeleteLog = Property(bool, get_can_delete_log, notify=sessionsChanged)

    def get_selected_row(self) -> dict[str, Any]:
        return {"rowIndex": self._selected_row_index}

    selectedRow = Property("QVariantMap", get_selected_row, notify=selectionChanged)

    def get_folded_short_count(self) -> int:
        return self._folded_short_count

    foldedShortCount = Property(int, get_folded_short_count, notify=sessionsChanged)

    def get_show_short(self) -> bool:
        return self._show_short

    def set_show_short(self, value: bool) -> None:
        next_val = bool(value)
        if next_val == self._show_short:
            return
        self._show_short = next_val
        self._rebuild_view_rows()

    showShort = Property(bool, get_show_short, set_show_short, notify=sessionsChanged)

    def get_hidden_session_count(self) -> int:
        return self._hidden_session_count

    hiddenSessionCount = Property(int, get_hidden_session_count, notify=sessionsChanged)

    def get_total_row_count(self) -> int:
        return self._total_row_count

    totalRowCount = Property(int, get_total_row_count, notify=sessionsChanged)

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
        if self._selected_row_index != -1:
            self._selected_row_index = -1
            self.selectionChanged.emit()

    @Slot()
    def showMore(self) -> None:
        self._visible_limit += _PAGE_SIZE
        self._rebuild_view_rows()

    @Slot()
    def refreshEntries(self) -> None:
        """重新读取当前应用的 CSV 记录，保留已展开的分页与折叠状态。"""
        self._load_current_app()

    @Slot(str)
    def selectApp(self, app: str) -> None:
        target = str(app or "")
        self._show_short = False
        self._visible_limit = _PAGE_SIZE
        if target != self._current_app:
            self._current_app = target
            self.currentAppChanged.emit()
        self._load_current_app()

    @Slot(str, result=str)
    def addApp(self, name: str) -> str:
        """校验并选中可录入记录的新应用名，返回空串表示校验失败。"""
        try:
            cleaned = TrackingEntriesService.validate_app_name(name)
        except ValueError as exc:
            self.errorOccurred.emit(self._tr("Invalid Game"), str(exc))
            return ""
        self.selectApp(cleaned)
        return cleaned

    def _load_current_app(self) -> None:
        self._clear_selection()
        self._raw_rows = []
        self._row_lookup = {}

        if not self._current_app:
            self._rebuild_view_rows()
            return

        try:
            sessions = self._log_manager.get_sessions(self._current_app)
        except RuntimeError as exc:
            self._rebuild_view_rows()
            self.errorOccurred.emit(self._tr("Tracking Error"), str(exc))
            return

        indexed = list(enumerate(sessions))
        indexed.sort(key=lambda entry: (entry[1].get("Timestamp_Start") or ""), reverse=True)
        self._raw_rows = indexed
        self._row_lookup = {idx: dict(row) for idx, row in indexed}
        self._rebuild_view_rows()

    def _rebuild_view_rows(self) -> None:
        today = date.today()
        self._total_row_count = len(self._raw_rows)

        items: list[tuple[bool, dict[str, Any]]] = []
        normal_count = 0
        short_count = 0
        for row_index, row in self._raw_rows:
            raw_start = (row.get("Timestamp_Start") or "").strip()
            raw_end = (row.get("Timestamp_End") or "").strip()
            start_dt = _parse_dt(raw_start)
            end_dt = _parse_dt(raw_end)
            active_sec = self._log_manager._duration_to_seconds(row.get("ActiveTime"))
            is_short = active_sec < SHORT_SESSION_SECONDS
            if is_short:
                short_count += 1
            else:
                normal_count += 1

            if start_dt is not None:
                day_key = start_dt.date().isoformat()
                day_text = format_day_label(start_dt.date(), today)
                if end_dt is not None:
                    time_text = f"{start_dt.strftime('%H:%M')} – {end_dt.strftime('%H:%M')}"
                elif raw_end:
                    time_text = f"{start_dt.strftime('%H:%M')} – {raw_end}"
                else:
                    time_text = start_dt.strftime("%H:%M")
            else:
                day_key = raw_start.split(" ")[0] if raw_start else ""
                day_text = day_key or self._tr("Unknown date")
                if raw_start and raw_end:
                    time_text = f"{raw_start} – {raw_end}"
                else:
                    time_text = raw_start or raw_end

            items.append(
                (
                    is_short,
                    {
                        "rowIndex": row_index,
                        "_dayKey": day_key,
                        "dayText": day_text,
                        "timeText": time_text,
                        "durationText": format_duration(active_sec),
                        "tags": _split_tags(row.get("Tags") or ""),
                        "isShort": is_short,
                    },
                )
            )

        # 若一条正常记录都没有，则直接展示零碎记录不折叠
        can_fold = normal_count > 0 and short_count > 0
        if can_fold and not self._show_short:
            filtered = [payload for is_short, payload in items if not is_short]
            self._folded_short_count = short_count
        else:
            filtered = [payload for _, payload in items]
            self._folded_short_count = short_count if can_fold else 0

        visible_slice = filtered[: self._visible_limit]
        self._hidden_session_count = max(0, len(filtered) - len(visible_slice))

        prev_day_key: Optional[str] = None
        output_rows: list[dict[str, Any]] = []
        for payload in visible_slice:
            day_key = payload["_dayKey"]
            row_copy = {k: v for k, v in payload.items() if k != "_dayKey"}
            row_copy["firstOfDay"] = day_key != prev_day_key
            prev_day_key = day_key
            output_rows.append(row_copy)

        self._sessions_model.set_rows(output_rows)
        self.sessionsChanged.emit()

    @Slot(int)
    def select(self, row_index: int) -> None:
        idx = int(row_index)
        next_idx = idx if idx in self._row_lookup else -1
        if next_idx != self._selected_row_index:
            self._selected_row_index = next_idx
            self.selectionChanged.emit()

    def _default_title_for_current_app(self) -> str:
        for _idx, row in self._raw_rows:
            title = (row.get("Title") or "").strip()
            if title:
                return title
        return self._current_app

    @Slot()
    def openAdd(self) -> None:
        if not self.get_editable() or not self._current_app:
            return
        self._form.open_add(self._default_title_for_current_app())

    @Slot(int)
    def openEdit(self, row_index: int) -> None:
        if not self.get_editable():
            return
        row_data = self._row_lookup.get(int(row_index))
        if row_data is None:
            return
        self.select(int(row_index))
        self._form.open_edit(int(row_index), row_data)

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
            self._load_current_app()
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
        self._load_current_app()
        self.changed.emit()

    @Slot()
    def deleteSelected(self) -> None:
        if not self.get_editable():
            return
        row_index = self._selected_row_index
        expected_row = self._row_lookup.get(row_index)
        if expected_row is None or not self._current_app:
            return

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

        self._load_current_app()
        self.changed.emit()

    @Slot()
    def deleteLog(self) -> None:
        if not self.get_editable() or not self._current_app:
            return
        log_file = self._log_manager.get_app_file(self._current_app)
        if not log_file.is_file():
            self._load_current_app()
            return
        try:
            self._log_manager.delete_log_file(self._current_app)
        except (RuntimeError, ValueError) as exc:
            self.errorOccurred.emit(self._tr("Tracking Error"), str(exc))
            return

        # 页面随后淡出，已显示的列表留到下次打开时再换，避免闪空
        self._current_app = ""
        self._raw_rows = []
        self._row_lookup = {}
        self._clear_selection()
        self.currentAppChanged.emit()
        self.sessionsChanged.emit()
        self.changed.emit()
