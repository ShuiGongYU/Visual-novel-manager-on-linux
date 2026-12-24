from datetime import datetime, timedelta
import json
import time

from PySide6.QtCore import QMetaObject, QObject
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.timetracker.log_manager import LogManager
from services.game_process_manager import GameProcessManager


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _seed_stats_csv():
    lm = LogManager()
    now = datetime.now().replace(microsecond=0)
    start1 = now - timedelta(hours=3)
    end1 = now - timedelta(hours=1)
    # 与第一条固定相隔一天，否则凌晨 2 点多运行时两条会落在同一天
    start2 = start1 - timedelta(days=1)
    end2 = end1 - timedelta(days=1)
    rows = [
        "Timestamp_Start;Timestamp_End;Duration;ActiveTime;App;Title;Status;Tags",
        f"{start2.strftime('%Y-%m-%d %H:%M:%S')};{end2.strftime('%Y-%m-%d %H:%M:%S')};2:00:00;1:30:00;sp.exe_1;Summer Pockets;Tracked;",
        f"{start1.strftime('%Y-%m-%d %H:%M:%S')};{end1.strftime('%Y-%m-%d %H:%M:%S')};2:00:00;2:00:00;sp.exe_1;Summer Pockets;Tracked;main",
    ]
    lm.get_app_file("sp.exe_1").write_text("\n".join(rows) + "\n", encoding="utf-8")
    config.LAST_PLAYED_METADATA.write_text(
        json.dumps({"sp.exe_1": {"time": now.isoformat(), "last_title": "Summer Pockets"}}),
        encoding="utf-8",
    )


def test_statistics_page_three_views_charts_entry_sheet_and_running_lock(
    qapp, qml_engine, qml_create, shell_fakes
):
    nav = shell_fakes["nav"]
    stats = shell_fakes["stats"]
    entries = shell_fakes["tracking_entries"]
    pm = GameProcessManager.get_instance()
    pm.active_runners.clear()

    warnings = []
    conn = qml_engine.warnings.connect(lambda lst: warnings.extend(lst))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        # 切到 statistics 页：工具栏不显示搜索框，无数据时展示空提示
        nav.activate("statistics")
        assert _wait_until(lambda: main_win.findChild(QObject, "statsSegmented") is not None)
        search_field = main_win.findChild(QObject, "searchField")
        assert _wait_until(lambda: search_field.property("visible") is False)
        ind_empty = main_win.findChild(QObject, "individualEmptyText")
        assert _wait_until(lambda: ind_empty.property("visible") is True)

        # 写入 CSV 样本后刷新：图表有数据可见，切换三个视图均无 QML 警告
        _seed_stats_csv()
        stats.refresh()
        ind_graph = main_win.findChild(QObject, "individualGraph")
        assert _wait_until(lambda: ind_graph.property("visible") is True)

        seg = main_win.findChild(QObject, "statsSegmented")
        seg.activated.emit(1)
        global_graph = main_win.findChild(QObject, "globalGraph")
        assert _wait_until(lambda: global_graph.property("visible") is True)

        seg.activated.emit(2)
        assert _wait_until(lambda: len(entries.days) == 2)

        # TrackingEntrySheet 新增与编辑冒烟
        add_btn = main_win.findChild(QObject, "addEntryButton")
        QMetaObject.invokeMethod(add_btn, "click")
        sheet = main_win.findChild(QObject, "trackingEntrySheet")
        assert _wait_until(lambda: sheet.property("opened") is True)
        assert entries.form.mode == "add"

        save_btn = main_win.findChild(QObject, "saveTrackingEntryButton")
        QMetaObject.invokeMethod(save_btn, "click")
        assert _wait_until(lambda: sheet.property("opened") is False)
        assert len(LogManager().get_sessions("sp.exe_1")) == 3

        entries.openEdit(0)
        assert _wait_until(lambda: sheet.property("opened") is True)
        assert entries.form.mode == "edit"
        entries.form.set_tags("verified")
        QMetaObject.invokeMethod(save_btn, "click")
        assert _wait_until(lambda: sheet.property("opened") is False)
        assert LogManager().get_sessions("sp.exe_1")[0]["Tags"] == "verified"

        # 游戏运行中按钮禁用
        pm.active_runners["RunningVN"] = object()
        pm.game_started.emit("RunningVN")
        try:
            assert _wait_until(lambda: add_btn.property("btnEnabled") is False)
            del_entry_btn = main_win.findChild(QObject, "deleteEntryButton")
            del_log_btn = main_win.findChild(QObject, "deleteLogFileButton")
            assert del_entry_btn.property("btnEnabled") is False
            assert del_log_btn.property("btnEnabled") is False
        finally:
            pm.active_runners.clear()
            pm.game_stopped.emit("RunningVN")

        # 切回 library 再检查搜索框恢复且无警告
        nav.activate("library")
        assert _wait_until(lambda: search_field.property("visible") is True)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)
