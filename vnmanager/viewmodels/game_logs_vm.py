from __future__ import annotations

from itertools import takewhile
import logging
from pathlib import Path
from typing import Iterable, Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, QStandardPaths, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickTextDocument
from shiboken6 import isValid

from core import config
from core.game_log import GameRun, LogTail, follow_run, game_log_dir, iter_run_lines, list_game_runs
from core.log_redaction import redact_text
from core.log_store import is_session_locked
from core.settings_manager import SettingsManager
from services.desktop_service import DesktopService
from services.game_process_manager import GameProcessManager
from services.managed_thread import ManagedThread
from viewmodels.game_log_filter import (
    LEVEL_ALL,
    MAX_DISPLAY_LINES,
    compute_line_offsets_utf16,
    compute_trim_utf16_chars,
    filter_lines,
    filter_lines_capped,
    find_new_lines,
    find_text_matches,
    normalize_level_filter,
)
from viewmodels.game_log_highlighter import GameLogHighlighter

logger = logging.getLogger(__name__)

_MEMORY_RUN_ID = "__memory__"
_TIME_LABEL_FMT = "%Y-%m-%d %H:%M:%S"
_POLL_INTERVAL_MS = 500


class _HistoryLoadWorker(ManagedThread):
    """后台读取历史游戏日志并按级别截断到最后 N 行。"""

    loaded = Signal(int, list, bool)

    def __init__(
        self,
        request_id: int,
        run: GameRun,
        filter_level: str,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._request_id = request_id
        self._run = run
        self._filter_level = filter_level

    def run(self) -> None:
        raw_lines = takewhile(
            lambda _line: not self.isInterruptionRequested(),
            iter_run_lines(self._run),
        )
        kept, truncated = filter_lines_capped(raw_lines, self._filter_level)
        if not self.isInterruptionRequested():
            self.loaded.emit(self._request_id, kept, truncated)


class GameLogs(QObject):
    """执行日志页视图模型：运行记录管理、增量尾随、级别筛选、搜索高亮与导出。"""

    gameNameChanged = Signal()
    runsChanged = Signal()
    selectedRunChanged = Signal()
    levelFilterChanged = Signal()
    searchTextChanged = Signal()
    searchStateChanged = Signal()
    loadingChanged = Signal()
    truncatedChanged = Signal()
    contentStateChanged = Signal()

    documentReset = Signal(str)
    linesAppended = Signal(str, int)
    matchJumpRequested = Signal(int)
    toastRequested = Signal(str, str)

    def __init__(
        self,
        *,
        process_manager: Optional[GameProcessManager] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._process_mgr = process_manager or GameProcessManager.get_instance()
        self._game_name = ""
        self._runs: list[GameRun] = []
        self._run_items: list[dict[str, str]] = []
        self._selected_run_id = ""
        self._level_filter = LEVEL_ALL
        self._search_text = ""

        self._lines: list[str] = []
        self._matches: list[tuple[int, int, int]] = []
        self._current_match_index = -1
        self._loading = False
        self._truncated = False
        # 保留原文用于比对增量，显示与导出时再脱敏
        self._memory_lines: list[str] = []
        self._memory_runner: object = None

        self._tail: Optional[LogTail] = None
        self._load_seq = 0
        self._active_worker: Optional[_HistoryLoadWorker] = None
        self._highlighter: Optional[GameLogHighlighter] = None
        self._highlight_colors: Optional[tuple[str, str, str, str, str]] = None

        self._timer = QTimer(self)
        self._timer.setInterval(_POLL_INTERVAL_MS)
        self._timer.timeout.connect(self._poll_active)

        self._process_mgr.game_started.connect(self._on_game_started)
        self._process_mgr.game_stopped.connect(self._on_game_stopped)

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("GameLogs", text)

    # ---- 对外属性 ----

    def get_game_name(self) -> str:
        return self._game_name

    gameName = Property(str, get_game_name, notify=gameNameChanged)

    def get_runs(self) -> list[dict[str, str]]:
        return list(self._run_items)

    runs = Property("QVariantList", get_runs, notify=runsChanged)

    def get_selected_run_id(self) -> str:
        return self._selected_run_id

    selectedRunId = Property(str, get_selected_run_id, notify=selectedRunChanged)

    def get_level_filter(self) -> str:
        return self._level_filter

    levelFilter = Property(str, get_level_filter, notify=levelFilterChanged)

    def get_search_text(self) -> str:
        return self._search_text

    searchText = Property(str, get_search_text, notify=searchTextChanged)

    def get_match_count(self) -> int:
        return len(self._matches)

    matchCount = Property(int, get_match_count, notify=searchStateChanged)

    def get_match_status_text(self) -> str:
        if not self._search_text:
            return ""
        total = len(self._matches)
        current = (self._current_match_index + 1) if total > 0 and self._current_match_index >= 0 else 0
        return f"{current}/{total}"

    matchStatusText = Property(str, get_match_status_text, notify=searchStateChanged)

    def get_loading(self) -> bool:
        return self._loading

    loading = Property(bool, get_loading, notify=loadingChanged)

    def get_truncated(self) -> bool:
        return self._truncated

    truncated = Property(bool, get_truncated, notify=truncatedChanged)

    def get_max_lines(self) -> int:
        return MAX_DISPLAY_LINES

    maxLines = Property(int, get_max_lines, constant=True)

    def get_has_logs(self) -> bool:
        return bool(self._lines)

    hasLogs = Property(bool, get_has_logs, notify=contentStateChanged)

    def get_is_memory_fallback(self) -> bool:
        return self._selected_run_id == _MEMORY_RUN_ID

    isMemoryFallback = Property(bool, get_is_memory_fallback, notify=selectedRunChanged)

    # ---- 对外 Slot ----

    @Slot(str)
    def openGame(self, name: str) -> None:
        raw = str(name or "")
        if not raw:
            self.closeGame()
            return

        self._stop_tail()
        self._cancel_worker()

        game_changed = raw != self._game_name
        self._game_name = raw
        if game_changed:
            self.gameNameChanged.emit()

        self._set_search_internal("", emit_jump=False)
        self._level_filter = LEVEL_ALL
        self.levelFilterChanged.emit()

        self._selected_run_id = ""
        self._refresh_runs(select_latest=True)

    @Slot()
    def closeGame(self) -> None:
        self._stop_tail()
        self._cancel_worker()

        had_game = bool(self._game_name)
        self._game_name = ""
        self._runs = []
        self._run_items = []
        self._selected_run_id = ""
        self._memory_lines = []
        self._memory_runner = None
        self._set_search_internal("", emit_jump=False)
        self._clear_content()

        if had_game:
            self.gameNameChanged.emit()
        self.runsChanged.emit()
        self.selectedRunChanged.emit()

    @Slot(str)
    def selectRun(self, run_id: str) -> None:
        clean = str(run_id or "")
        if not clean or clean == self._selected_run_id:
            return
        self._select_run_internal(clean)

    @Slot(str)
    def setLevelFilter(self, level: str) -> None:
        normalized = normalize_level_filter(level)
        if normalized == self._level_filter:
            return
        self._level_filter = normalized
        self.levelFilterChanged.emit()
        if self._selected_run_id:
            self._select_run_internal(self._selected_run_id)

    @Slot(str)
    def setSearchText(self, query: str) -> None:
        self._set_search_internal(str(query or ""), emit_jump=True)

    @Slot()
    def nextMatch(self) -> None:
        total = len(self._matches)
        if total == 0:
            return
        self._current_match_index = (self._current_match_index + 1) % total
        self._sync_highlighter_current()
        self.searchStateChanged.emit()
        self._emit_current_jump()

    @Slot()
    def prevMatch(self) -> None:
        total = len(self._matches)
        if total == 0:
            return
        self._current_match_index = (self._current_match_index - 1) % total
        self._sync_highlighter_current()
        self.searchStateChanged.emit()
        self._emit_current_jump()

    @Slot(QQuickTextDocument)
    def attachDocument(self, quick_doc: QQuickTextDocument) -> None:
        if quick_doc is None:
            return
        text_doc = quick_doc.textDocument()
        if text_doc is None:
            return
        existing = self._active_highlighter()
        if existing is not None and existing.document() is text_doc:
            return
        highlighter = GameLogHighlighter(text_doc)
        if self._highlight_colors is not None:
            highlighter.set_colors(*self._highlight_colors)
        highlighter.set_search(self._search_text)
        self._highlighter = highlighter
        self._sync_highlighter_current()

    @Slot()
    def detachDocument(self) -> None:
        self._highlighter = None

    @Slot(str, str, str, str, str)
    def setHighlightColors(
        self,
        error_fg: str,
        warning_fg: str,
        match_bg: str,
        current_match_bg: str,
        current_match_fg: str,
    ) -> None:
        colors = (
            str(error_fg),
            str(warning_fg),
            str(match_bg),
            str(current_match_bg),
            str(current_match_fg),
        )
        self._highlight_colors = colors
        hl = self._active_highlighter()
        if hl is not None:
            hl.set_colors(*colors)

    @Slot(str)
    def copyText(self, text: str) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(str(text or ""))
        self.toastRequested.emit(self._tr("Copied to clipboard"), "success")

    def _suggested_export_name(self) -> str:
        safe_game = (self._game_name or "game").replace("/", "_").replace("\\", "_")
        if self._selected_run_id == _MEMORY_RUN_ID:
            return f"{safe_game}-memory.log"
        run = self._find_run(self._selected_run_id)
        if run is not None:
            return f"{safe_game}-{run.session.stem}.log"
        return f"{safe_game}.log"

    @Slot(result=str)
    def suggestedExportFileUrl(self) -> str:
        base_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        if not base_dir:
            base_dir = str(Path.home())
        return QUrl.fromLocalFile(str(Path(base_dir) / self._suggested_export_name())).toString()

    @Slot(str)
    def exportRun(self, file_url: str) -> None:
        if not self._selected_run_id:
            self.toastRequested.emit(self._tr("No log run selected"), "error")
            return
        target_path = self._resolve_export_path(file_url)
        if target_path is None:
            self.toastRequested.emit(self._tr("Invalid export path"), "error")
            return

        segments: tuple[Path, ...] = ()
        if self._selected_run_id != _MEMORY_RUN_ID:
            # 导出前重新取最新分段，避免漏掉打开页面后轮转出的旧段
            latest_run = self._find_latest_run(self._selected_run_id)
            if latest_run is None or not latest_run.session.segments:
                self.toastRequested.emit(self._tr("No log run selected"), "error")
                return
            segments = latest_run.session.segments
            if any(self._is_same_file(target_path, segment) for segment in segments):
                self.toastRequested.emit(
                    self._tr("Cannot overwrite the active log file."),
                    "error",
                )
                return

        try:
            if segments:
                content = self._read_segments(segments)
            else:
                content = redact_text("\n".join(self._memory_lines)).encode("utf-8", errors="replace")
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_bytes(content)
        except OSError as exc:
            logger.warning("导出日志失败 '%s': %s", target_path, exc)
            self.toastRequested.emit(self._tr("Export failed: {}").format(exc), "error")
            return
        self.toastRequested.emit(self._tr("Log exported"), "success")

    @Slot()
    def openLogLocation(self) -> None:
        if self._selected_run_id == _MEMORY_RUN_ID:
            target = self._log_dir_path()
            file_path = ""
        else:
            file_path = self._current_file_path()
            target = file_path if file_path else self._log_dir_path()
        if not target:
            self.toastRequested.emit(self._tr("Log directory is unavailable"), "error")
            return
        path_obj = Path(target)
        try:
            if not file_path:
                path_obj.mkdir(parents=True, exist_ok=True)
            DesktopService.browse_files(str(path_obj))
        except (OSError, ValueError) as exc:
            logger.warning("打开日志位置失败 '%s': %s", target, exc)
            self.toastRequested.emit(
                self._tr("Failed to open log location: {}").format(exc),
                "error",
            )

    # ---- 内部逻辑 ----

    def _active_highlighter(self) -> Optional[GameLogHighlighter]:
        if self._highlighter is None:
            return None
        if not isValid(self._highlighter):
            self._highlighter = None
            return None
        return self._highlighter

    def _current_file_path(self) -> str:
        run = self._find_run(self._selected_run_id)
        if run is None or not run.session.segments:
            return ""
        return str(run.session.segments[-1])

    def _log_dir_path(self) -> str:
        return str(game_log_dir(self._game_name)) if self._game_name else ""

    @staticmethod
    def _is_same_file(target: Path, segment: Path) -> bool:
        try:
            return target.samefile(segment)
        except OSError:
            return False

    @staticmethod
    def _read_segments(segments: tuple[Path, ...]) -> bytes:
        """拼接各分段，跳过已被轮转清理的分段，全部读取失败时抛出异常。"""
        chunks: list[bytes] = []
        last_error: Optional[OSError] = None
        for segment in segments:
            try:
                chunks.append(segment.read_bytes())
            except OSError as exc:
                last_error = exc
        if not chunks and last_error is not None:
            raise last_error
        return b"".join(chunks)

    @staticmethod
    def _resolve_export_path(raw: str) -> Optional[Path]:
        text = str(raw or "").strip()
        if not text:
            return None
        if text.startswith("file://"):
            local = QUrl(text).toLocalFile()
            return Path(local) if local else None
        return Path(text)

    def _find_run(self, run_id: str) -> Optional[GameRun]:
        for run in self._runs:
            if run.session.stem == run_id:
                return run
        return None

    def _find_latest_run(self, run_id: str) -> Optional[GameRun]:
        if not self._game_name:
            return None
        for run in list_game_runs(self._game_name):
            if run.session.stem == run_id:
                return run
        return self._find_run(run_id)

    def _format_run_label(self, run: GameRun) -> str:
        ts = run.started_at.strftime(_TIME_LABEL_FMT)
        if run.running:
            status = self._tr("Running")
        elif run.exit_code == 0:
            status = self._tr("Normal exit (0)")
        elif run.exit_code is not None:
            status = self._tr("Exit code {}").format(run.exit_code)
        else:
            status = self._tr("Ended abnormally")
        return f"{ts} · {status}"

    def _should_show_memory_entry(self, runs: list[GameRun]) -> bool:
        if not self._game_name:
            return False
        game_running = self._game_name in self._process_mgr.active_runners
        has_mem_buffer = self._game_name in self._process_mgr.runners_logs
        has_running_file = any(r.running for r in runs)
        file_logging_off = not bool(SettingsManager().get(config.USER_CONF_LOG_TO_FILE, True))
        viewing_memory = self._selected_run_id == _MEMORY_RUN_ID
        return (
            (game_running and not has_running_file)
            or (has_mem_buffer and file_logging_off)
            # 正在查看的内存日志没有对应文件，运行结束后不能撤掉
            or (has_mem_buffer and viewing_memory and not has_running_file)
            or (not runs and (game_running or has_mem_buffer))
        )

    def _read_memory_log(self) -> tuple[object, list[str]]:
        data = self._process_mgr.active_runners.get(self._game_name)
        if data is None:
            data = self._process_mgr.runners_logs.get(self._game_name)
        if hasattr(data, "get_full_log"):
            return data, str(data.get_full_log()).splitlines()
        if isinstance(data, str):
            return None, data.splitlines()
        return None, []

    def _refresh_runs(self, *, select_latest: bool = False) -> None:
        """重新列出运行记录，选中项已不存在时改选最新一条。"""
        runs = list_game_runs(self._game_name)
        self._runs = runs
        items: list[dict[str, str]] = []
        if self._should_show_memory_entry(runs):
            items.append(
                {
                    "id": _MEMORY_RUN_ID,
                    "label": self._tr("This run (memory only)"),
                }
            )
        for run in runs:
            items.append({"id": run.session.stem, "label": self._format_run_label(run)})

        self._run_items = items
        self.runsChanged.emit()

        if select_latest or all(item["id"] != self._selected_run_id for item in items):
            self._select_run_internal(items[0]["id"] if items else "")

    def _select_run_internal(self, run_id: str) -> None:
        self._stop_tail()
        self._cancel_worker()

        self._selected_run_id = run_id
        self.selectedRunChanged.emit()

        if run_id == _MEMORY_RUN_ID:
            self._load_memory_initial()
            return

        run = self._find_run(run_id)
        if run is None:
            self._clear_content()
            return

        if run.running:
            raw_lines, self._tail = follow_run(run)
            self._apply_raw_reset(raw_lines)
            self._timer.start()
            return

        self._start_history_load(run)

    def _load_memory_initial(self) -> None:
        self._reset_memory(*self._read_memory_log())
        if self._game_name in self._process_mgr.active_runners or self._game_name in self._process_mgr.runners_logs:
            self._timer.start()

    def _reset_memory(self, runner: object, lines: list[str]) -> None:
        self._memory_runner = runner
        self._memory_lines = lines
        self._apply_raw_reset(self._redact_lines(lines))

    @staticmethod
    def _redact_lines(lines: list[str]) -> list[str]:
        return redact_text("\n".join(lines)).splitlines()

    def _start_history_load(self, run: GameRun) -> None:
        self._load_seq += 1
        req_id = self._load_seq
        self._set_loading(True)

        worker = _HistoryLoadWorker(req_id, run, self._level_filter)
        worker.loaded.connect(self._on_history_loaded)
        worker.finished.connect(lambda w=worker: self._on_worker_finished(w))
        self._active_worker = worker
        worker.start()

    def _cancel_worker(self) -> None:
        self._load_seq += 1
        if self._active_worker is not None:
            self._active_worker.requestInterruption()
            self._active_worker = None
        self._set_loading(False)

    def _on_worker_finished(self, worker: _HistoryLoadWorker) -> None:
        if self._active_worker is worker:
            self._active_worker = None
        worker.deleteLater()

    def _on_history_loaded(self, request_id: int, lines: list[str], truncated: bool) -> None:
        if request_id != self._load_seq:
            return
        self._set_loading(False)
        self._apply_reset(lines, truncated)

    def _stop_tail(self) -> None:
        if self._timer.isActive():
            self._timer.stop()
        if self._tail is not None:
            self._tail.close()
            self._tail = None

    def _poll_active(self) -> None:
        if not self._game_name:
            self._stop_tail()
            return
        if self._selected_run_id == _MEMORY_RUN_ID:
            self._poll_memory()
            return
        self._poll_or_finalize_file_run()

    def _poll_or_finalize_file_run(self) -> None:
        current = self._find_run(self._selected_run_id)
        still_locked = current is not None and is_session_locked(current.session)
        if self._tail is not None:
            new_lines = self._tail.read_new()
            if new_lines:
                self._append_raw_lines(new_lines)
        if not still_locked:
            self._stop_tail()
            self._refresh_runs()

    def _poll_memory(self) -> None:
        runner, lines = self._read_memory_log()
        if runner is not None and runner is not self._memory_runner:
            self._reset_memory(runner, lines)
            return

        added = find_new_lines(self._memory_lines, lines)
        if added is None:
            self._reset_memory(runner, lines)
        elif added:
            self._memory_lines = (self._memory_lines + added)[-MAX_DISPLAY_LINES:]
            self._append_raw_lines(self._redact_lines(added))

    def _on_game_started(self, name: str) -> None:
        if not self._game_name or name != self._game_name:
            return
        at_latest = not self._run_items or self._selected_run_id == self._run_items[0]["id"]
        self._refresh_runs(select_latest=at_latest)

    def _on_game_stopped(self, name: str) -> None:
        if not self._game_name or name != self._game_name:
            return
        if self._selected_run_id == _MEMORY_RUN_ID:
            self._poll_memory()
            self._refresh_runs()
            return
        self._poll_or_finalize_file_run()

    def _clear_content(self) -> None:
        self._apply_reset([], False)

    def _apply_reset(self, lines: list[str], truncated: bool) -> None:
        had_logs = bool(self._lines)
        self._lines = list(lines)
        self._set_truncated(truncated)
        self.documentReset.emit("\n".join(self._lines))
        self._recompute_matches(dropped_lines=0, preserve_index=False, emit_jump=False)
        if bool(self._lines) != had_logs:
            self.contentStateChanged.emit()

    def _apply_raw_reset(self, raw_lines: Iterable[str]) -> None:
        self._apply_reset(*filter_lines_capped(raw_lines, self._level_filter))

    def _append_raw_lines(self, raw_lines: list[str]) -> None:
        matched = list(filter_lines(raw_lines, self._level_filter))
        if not matched:
            return

        prev_len = len(self._lines)
        combined = self._lines + matched
        overflow = max(0, len(combined) - MAX_DISPLAY_LINES)

        # 单批新增足以挤掉全部旧行时改走整体重置，避免文本区与 _lines 错位
        if overflow > 0 and overflow >= prev_len:
            self._apply_reset(combined[-MAX_DISPLAY_LINES:], True)
            return

        trim_chars = compute_trim_utf16_chars(combined[:overflow])
        if overflow > 0:
            self._set_truncated(True)

        # 先让 QML 完成裁剪与追加，再重算搜索命中并同步高亮
        self._lines = combined[overflow:]
        self.linesAppended.emit("\n".join(matched), trim_chars)

        if self._search_text:
            self._recompute_matches(dropped_lines=overflow, preserve_index=True, emit_jump=False)
        if prev_len == 0:
            self.contentStateChanged.emit()

    def _set_loading(self, value: bool) -> None:
        if value != self._loading:
            self._loading = value
            self.loadingChanged.emit()

    def _set_truncated(self, value: bool) -> None:
        if value != self._truncated:
            self._truncated = value
            self.truncatedChanged.emit()

    def _set_search_internal(self, query: str, *, emit_jump: bool) -> None:
        if query == self._search_text:
            return
        self._search_text = query
        self.searchTextChanged.emit()
        hl = self._active_highlighter()
        if hl is not None:
            hl.set_search(query)
        self._recompute_matches(dropped_lines=0, preserve_index=False, emit_jump=emit_jump)

    def _recompute_matches(self, *, dropped_lines: int, preserve_index: bool, emit_jump: bool) -> None:
        old_index = self._current_match_index
        dropped_matches = sum(1 for row, _s, _l in self._matches if row < dropped_lines) if dropped_lines > 0 else 0

        if not self._search_text or not self._lines:
            self._matches = []
            self._current_match_index = -1
        else:
            self._matches = find_text_matches(self._lines, self._search_text)
            if not self._matches:
                self._current_match_index = -1
            elif preserve_index and old_index >= 0:
                shifted = old_index - dropped_matches
                if 0 <= shifted < len(self._matches):
                    self._current_match_index = shifted
                else:
                    self._current_match_index = 0
            else:
                self._current_match_index = 0

        self._sync_highlighter_current()
        self.searchStateChanged.emit()
        if emit_jump and self._current_match_index >= 0:
            self._emit_current_jump()

    def _sync_highlighter_current(self) -> None:
        hl = self._active_highlighter()
        if hl is None:
            return
        if 0 <= self._current_match_index < len(self._matches):
            row, start, length = self._matches[self._current_match_index]
            hl.set_current_match(row, start, length)
        else:
            hl.set_current_match(-1, -1, 0)

    def _emit_current_jump(self) -> None:
        if not (0 <= self._current_match_index < len(self._matches)):
            return
        row, start, _length = self._matches[self._current_match_index]
        offsets = compute_line_offsets_utf16(self._lines)
        if row >= len(offsets):
            return
        self.matchJumpRequested.emit(offsets[row] + start)
