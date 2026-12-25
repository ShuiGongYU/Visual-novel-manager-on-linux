from collections import deque
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QUrl

from core import config
from core.game_log import GameLogRecorder, follow_run, list_game_runs
from core.settings_manager import SettingsManager
from services.game_process_manager import GameProcessManager
from viewmodels.app_settings_vm import AppSettingsModel
from viewmodels.game_log_filter import (
    LEVEL_ALL,
    LEVEL_ERROR,
    LEVEL_WARNING,
    LINE_LEVEL_ERROR,
    LINE_LEVEL_NORMAL,
    LINE_LEVEL_WARNING,
    MAX_DISPLAY_LINES,
    char_to_utf16,
    classify_line_level,
    compute_line_offsets_utf16,
    compute_trim_utf16_chars,
    filter_lines_capped,
    find_new_lines,
    find_text_matches,
    sanitize_log_line,
    utf16_len,
)
from viewmodels.game_logs_vm import GameLogs


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    from PySide6.QtTest import QTest

    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _text(logs: GameLogs) -> str:
    return "\n".join(logs._lines)


@pytest.fixture
def process_manager(qapp, monkeypatch) -> GameProcessManager:
    monkeypatch.setattr(GameProcessManager, "_instance", None)
    return GameProcessManager.get_instance()


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("0024:err:module:import_dll Library foo.dll not found", LINE_LEVEL_ERROR),
        ("0020:0024:err:module:import_dll Library foo.dll not found", LINE_LEVEL_ERROR),
        ("err:   D3D11: device lost", LINE_LEVEL_ERROR),
        ("0024:warn:d3d:wined3d_caps low fps", LINE_LEVEL_WARNING),
        ("0020:0024:warn:d3d:wined3d_caps low fps", LINE_LEVEL_WARNING),
        ("warn:   DXVK: ignoring flag", LINE_LEVEL_WARNING),
        ("0024:fixme:ntdll:NtQuerySystemInformation error code ignored", LINE_LEVEL_NORMAL),
        ("0020:0024:fixme:ntdll:NtQuerySystemInformation error code ignored", LINE_LEVEL_NORMAL),
        ("2026-12-25 16:15:33 - Traceback (most recent call last):", LINE_LEVEL_ERROR),
        ("2026-12-25 16:15:33,123 - ValueError: bad config", LINE_LEVEL_ERROR),
        ("2026-12-25 16:00:00 | ERROR | failed to start", LINE_LEVEL_ERROR),
        ("2026-12-25 16:00:00 [CRITICAL] boom", LINE_LEVEL_ERROR),
        ("2026-12-25 16:00:00 | WARNING | slow disk", LINE_LEVEL_WARNING),
        ("Traceback (most recent call last):", LINE_LEVEL_ERROR),
        ("ValueError: bad config", LINE_LEVEL_ERROR),
        ("Opening /home/user/error_logs/my_error_file.txt", LINE_LEVEL_NORMAL),
        ("C:\\games\\warning\\start.exe", LINE_LEVEL_NORMAL),
        ("fsync: up and running.", LINE_LEVEL_NORMAL),
    ],
)
def test_classify_line_level_with_real_prefixes(line, expected):
    assert classify_line_level(line) == expected


def test_filter_lines_capped_and_search_escape():
    raw = [f"normal {i}" for i in range(6000)]
    raw[10] = "0024:warn:sample [a+b]"
    raw[20] = "0024:err:boom [a+b]"

    kept_all, trunc_all = filter_lines_capped(raw, LEVEL_ALL, MAX_DISPLAY_LINES)
    assert len(kept_all) == MAX_DISPLAY_LINES
    assert trunc_all is True
    assert kept_all[-1] == "normal 5999"

    kept_warn, trunc_warn = filter_lines_capped(raw, LEVEL_WARNING, MAX_DISPLAY_LINES)
    assert trunc_warn is False
    assert kept_warn == ["0024:warn:sample [a+b]", "0024:err:boom [a+b]"]

    kept_err, trunc_err = filter_lines_capped(raw, LEVEL_ERROR, MAX_DISPLAY_LINES)
    assert trunc_err is False
    assert kept_err == ["0024:err:boom [a+b]"]

    matches = find_text_matches(kept_warn, "[A+B]")
    assert matches == [(0, 17, 5), (1, 14, 5)]


def test_utf16_offsets_and_special_line_breaks():
    # 😀 与生僻汉字 𠮷 在 UTF-16 中各占 2 个代码单元
    sample = "a😀𠮷hit"
    assert utf16_len(sample) == 8
    assert char_to_utf16(sample, 3) == 5
    assert find_text_matches([sample], "hit") == [(0, 5, 3)]
    assert compute_trim_utf16_chars([sample]) == 9
    assert compute_line_offsets_utf16([sample, "x"]) == [0, 9]

    assert sanitize_log_line("a\rb\u2028c\u2029d") == "a b c d"


def test_follow_run_across_rotation_no_duplicate_or_gap():
    rec = GameLogRecorder("RotGame", max_bytes=120, keep_sessions=5)
    try:
        for i in range(15):
            rec.write_line(f"payload-line-{i:02d}-padding-xxxxxxxxxxxx")
        runs = list_game_runs("RotGame")
        assert len(runs) == 1
        assert len(runs[0].session.segments) == 2

        lines, tail = follow_run(runs[0])
        payloads = [ln for ln in lines if ln.startswith("payload-line-")]
        assert len(payloads) == len(set(payloads))
        assert payloads[-1].startswith("payload-line-14-")

        rec.write_line("payload-line-15-after-attach")
        assert tail.read_new() == ["payload-line-15-after-attach"]
        tail.close()
    finally:
        rec.finish(0)


def test_game_logs_runs_status_and_export_guards(process_manager, tmp_path):

    rec1 = GameLogRecorder("ExportGame", max_bytes=120, keep_sessions=5)
    for i in range(10):
        rec1.write_line(f"old-run-{i}-xxxxxxxxxxxx")
    rec1.write_line("0024:err:old-error")
    rec1.finish(0)

    time.sleep(1.05)

    rec2 = GameLogRecorder("ExportGame", max_bytes=5 * 1024 * 1024, keep_sessions=5)
    rec2.write_line("new-run-ok")
    rec2.finish(2)

    logs = GameLogs(process_manager=process_manager)
    toasts = []
    logs.toastRequested.connect(lambda msg, kind: toasts.append((msg, kind)))

    # 未选中记录时导出应在创建文件前拒绝
    missing_target = tmp_path / "should-not-exist.log"
    logs.exportRun(missing_target.as_uri())
    assert not missing_target.exists()
    assert toasts and toasts[-1][1] == "error"

    logs.openGame("ExportGame")
    assert len(logs.runs) == 2
    assert "Exit code 2" in logs.runs[0]["label"]
    assert "Normal exit (0)" in logs.runs[1]["label"]
    assert _wait_until(lambda: logs.loading is False)
    assert logs.selectedRunId == logs.runs[0]["id"]
    assert logs.suggestedExportFileUrl().endswith(".log")

    # 切到历史记录并开启错误筛选
    logs.selectRun(logs.runs[1]["id"])
    assert _wait_until(lambda: logs.loading is False and "old-run-9" in _text(logs))

    # 禁止覆盖源文件本身
    src_seg = list_game_runs("ExportGame")[1].session.segments[-1]
    original_content = src_seg.read_text(encoding="utf-8")
    logs.exportRun(src_seg.as_uri())
    assert src_seg.read_text(encoding="utf-8") == original_content
    assert toasts[-1][1] == "error"

    logs.setLevelFilter(LEVEL_ERROR)
    assert _wait_until(lambda: logs.loading is False and _text(logs) == "0024:err:old-error")

    out_file = tmp_path / "exported.log"
    logs.exportRun(out_file.as_uri())
    exported = out_file.read_text(encoding="utf-8")
    assert "old-run-9" in exported
    assert "0024:err:old-error" in exported
    logs.closeGame()


def test_game_logs_memory_entry_listed_alongside_history(process_manager):

    rec = GameLogRecorder("MemPlusHist", keep_sessions=5)
    rec.write_line("history line")
    rec.finish(0)

    SettingsManager().set(config.USER_CONF_LOG_TO_FILE, False)
    process_manager.active_runners["MemPlusHist"] = SimpleNamespace(get_full_log=lambda: "live mem line")

    logs = GameLogs(process_manager=process_manager)
    logs.openGame("MemPlusHist")
    assert len(logs.runs) == 2
    assert logs.isMemoryFallback is True
    assert _text(logs) == "live mem line"

    # 切到历史记录时 isMemoryFallback 必须为 False
    logs.selectRun(logs.runs[1]["id"])
    assert logs.isMemoryFallback is False
    assert _wait_until(lambda: logs.loading is False and "history line" in _text(logs))
    logs.closeGame()


def test_game_logs_auto_switch_from_latest_history_and_keep_older(process_manager):

    old_rec = GameLogRecorder("SwitchGame", keep_sessions=5)
    old_rec.write_line("older run")
    old_rec.finish(0)

    time.sleep(1.05)

    latest_rec = GameLogRecorder("SwitchGame", keep_sessions=5)
    latest_rec.write_line("latest run")
    latest_rec.finish(0)

    logs = GameLogs(process_manager=process_manager)
    logs.openGame("SwitchGame")
    assert _wait_until(lambda: logs.loading is False)
    # 停在第一项（最新历史记录）时启动游戏，应自动切换到新运行
    assert logs.selectedRunId == logs.runs[0]["id"]

    live_rec1 = GameLogRecorder("SwitchGame", keep_sessions=5)
    try:
        live_rec1.write_line("live run 1")
        process_manager.game_started.emit("SwitchGame")
        assert logs.selectedRunId == live_rec1.path.stem
    finally:
        live_rec1.finish(0)

    # 主动切到更早的历史记录后启动游戏，不应抢走
    older_id = logs.runs[-1]["id"]
    logs.selectRun(older_id)
    assert _wait_until(lambda: logs.loading is False)
    live_rec2 = GameLogRecorder("SwitchGame", keep_sessions=5)
    try:
        live_rec2.write_line("live run 2")
        process_manager.game_started.emit("SwitchGame")
        assert logs.selectedRunId == older_id
    finally:
        live_rec2.finish(0)
    logs.closeGame()


def test_game_logs_external_process_lock_release_stops_polling(process_manager):

    rec = GameLogRecorder("ExternalGame", keep_sessions=5)
    rec.write_line("external line 1")

    logs = GameLogs(process_manager=process_manager)
    logs.openGame("ExternalGame")
    assert logs._timer.isActive() is True
    assert "Running" in logs.runs[0]["label"]

    # 外部进程退出释放文件锁且不发 game_stopped 信号
    rec.write_line("external line 2")
    rec.finish(0)
    logs._poll_active()
    assert logs._timer.isActive() is False
    assert "external line 2" in _text(logs)
    assert "Normal exit (0)" in logs.runs[0]["label"]
    logs.closeGame()


def test_game_logs_stale_worker_result_discarded(process_manager):
    logs = GameLogs(process_manager=process_manager)

    resets = []
    logs.documentReset.connect(resets.append)

    logs._load_seq = 5
    logs._set_loading(True)
    logs._on_history_loaded(4, ["stale line"], False)
    assert logs.loading is True
    assert resets == []
    assert _text(logs) == ""

    logs._on_history_loaded(5, ["fresh line"], False)
    assert logs.loading is False
    assert _text(logs) == "fresh line"


def test_game_logs_search_cycle_and_single_batch_overflow(process_manager):

    rec = GameLogRecorder("BatchGame", keep_sessions=5)
    try:
        rec.write_line("alpha first")
        rec.write_line("alpha second")
        logs = GameLogs(process_manager=process_manager)
        logs.openGame("BatchGame")
        jumps = []
        logs.matchJumpRequested.connect(jumps.append)

        logs.setSearchText("alpha")
        assert logs.matchStatusText == "1/2"
        logs.nextMatch()
        assert logs.matchStatusText == "2/2"
        logs.nextMatch()
        assert logs.matchStatusText == "1/2"
        logs.prevMatch()
        assert logs.matchStatusText == "2/2"
        assert len(jumps) == 4

        # 单批写入 12000 行应改走重置，不能错位
        resets = []
        logs.documentReset.connect(resets.append)
        for i in range(12000):
            rec.write_line(f"burst-{i}")
        logs._poll_active()
        assert len(logs._lines) == MAX_DISPLAY_LINES
        assert logs._lines[-1] == "burst-11999"
        assert len(resets) == 1
        assert logs.truncated is True
        logs.closeGame()
    finally:
        rec.finish(0)


@pytest.mark.parametrize(
    ("known", "latest", "expected"),
    [
        ([], ["a"], ["a"]),
        (["a", "b"], ["a", "b"], []),
        (["a", "b"], ["a", "b", "c"], ["c"]),
        # 缓冲满额后最旧的行被丢弃
        (["a", "b", "c"], ["b", "c", "d"], ["d"]),
        # 已显示的行数多于缓冲容量
        (["a", "b", "c", "d"], ["c", "d", "e"], ["e"]),
        (["a", "b"], ["x", "y"], None),
        (["a"], [], None),
    ],
)
def test_find_new_lines(known, latest, expected):
    assert find_new_lines(known, latest) == expected


def test_game_logs_full_memory_buffer_appends_without_reset(process_manager):
    buffer = deque((f"line {i}" for i in range(2000)), maxlen=2000)
    process_manager.active_runners["MemFull"] = SimpleNamespace(
        get_full_log=lambda: "\n".join(buffer)
    )
    logs = GameLogs(process_manager=process_manager)
    logs.openGame("MemFull")
    resets = []
    logs.documentReset.connect(resets.append)

    buffer.extend(["line 2000", "line 2001"])
    logs._poll_active()

    assert resets == []
    assert logs._lines[0] == "line 0"
    assert logs._lines[-2:] == ["line 2000", "line 2001"]
    logs.closeGame()


def test_game_logs_memory_text_is_redacted(process_manager, tmp_path):
    buffer = ["GET /api?access_token=first-secret"]
    process_manager.active_runners["MemSecret"] = SimpleNamespace(
        get_full_log=lambda: "\n".join(buffer)
    )
    logs = GameLogs(process_manager=process_manager)
    logs.openGame("MemSecret")
    buffer.append("GET /api?access_token=second-secret")
    logs._poll_active()
    target = tmp_path / "memory.log"
    logs.exportRun(target.as_uri())

    for text in (_text(logs), target.read_text(encoding="utf-8")):
        assert text.count("access_token=") == 2
        assert "secret" not in text
    logs.closeGame()


def test_game_logs_memory_entry_kept_after_stop(process_manager):
    rec = GameLogRecorder("MemStop", keep_sessions=5)
    rec.write_line("history line")
    rec.finish(0)
    process_manager.active_runners["MemStop"] = SimpleNamespace(get_full_log=lambda: "live line")

    logs = GameLogs(process_manager=process_manager)
    logs.openGame("MemStop")
    assert logs.isMemoryFallback is True

    process_manager.runners_logs["MemStop"] = "live line\nlast line"
    del process_manager.active_runners["MemStop"]
    process_manager.game_stopped.emit("MemStop")

    assert logs.isMemoryFallback is True
    assert logs.selectedRunId == logs.runs[0]["id"]
    assert _text(logs) == "live line\nlast line"
    logs.closeGame()


def test_game_logs_reselects_when_selected_run_is_pruned(process_manager):
    for index in range(2):
        rec = GameLogRecorder("PruneGame", keep_sessions=5)
        rec.write_line(f"run {index}")
        rec.finish(0)
    logs = GameLogs(process_manager=process_manager)
    logs.openGame("PruneGame")
    logs.selectRun(logs.runs[1]["id"])

    live = GameLogRecorder("PruneGame", keep_sessions=2)
    try:
        live.write_line("live run")
        process_manager.game_started.emit("PruneGame")
        assert logs.selectedRunId == live.path.stem
        assert "live run" in _text(logs)
    finally:
        logs.closeGame()
        live.finish(0)


def test_game_logs_loading_cleared_when_switching_to_running(process_manager):
    old = GameLogRecorder("LoadGame", keep_sessions=5)
    old.finish(0)
    live = GameLogRecorder("LoadGame", keep_sessions=5)
    try:
        logs = GameLogs(process_manager=process_manager)
        logs.openGame("LoadGame")
        logs.selectRun(logs.runs[1]["id"])
        assert logs.loading is True
        logs.selectRun(logs.runs[0]["id"])
        assert logs.loading is False
        logs.closeGame()
    finally:
        live.finish(0)


def test_game_logs_export_reports_unreadable_source_and_target(
    process_manager, tmp_path, monkeypatch
):
    rec = GameLogRecorder("ExportFail", keep_sessions=5)
    rec.write_line("payload")
    rec.finish(0)
    logs = GameLogs(process_manager=process_manager)
    toasts = []
    logs.toastRequested.connect(lambda msg, kind: toasts.append(kind))
    logs.openGame("ExportFail")

    existing = tmp_path / "existing.log"
    existing.write_text("keep", encoding="utf-8")

    def _raise(*_args):
        raise OSError("disk error")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", _raise)
        logs.exportRun(existing.as_uri())
    assert toasts == ["error"]
    assert existing.read_text(encoding="utf-8") == "keep"

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", _raise)
        logs.exportRun((tmp_path / "full-disk.log").as_uri())
    assert toasts == ["error", "error"]
    logs.closeGame()


def test_app_settings_logs_directory_and_open_creates_dir(qapp, monkeypatch):
    vm = AppSettingsModel()
    assert Path(vm.logsDirectory) == config.APP_LOGS_DIR.parent

    opened = []
    monkeypatch.setattr("viewmodels.app_settings_vm.DesktopService.browse_files", opened.append)
    vm.openLogsFolder()
    assert config.APP_LOGS_DIR.parent.is_dir()
    assert opened == [str(config.APP_LOGS_DIR.parent)]
