from datetime import datetime, timedelta
import time

from PySide6.QtCore import Q_ARG, QMetaObject, QObject, QPoint, QPointF, Qt
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.game_manager import GameManager
from core.metadata.detail import DetailTag, GameDetail
from core.metadata.detail_store import DetailStore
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
    short_start = now - timedelta(minutes=10)
    short_end = short_start + timedelta(seconds=30)
    rows = [
        "Timestamp_Start;Timestamp_End;Duration;ActiveTime;App;Title;Status;Tags",
        f"{start2.strftime('%Y-%m-%d %H:%M:%S')};{end2.strftime('%Y-%m-%d %H:%M:%S')};2:00:00;1:30:00;sp.exe_1;Summer Pockets;Tracked;",
        f"{start1.strftime('%Y-%m-%d %H:%M:%S')};{end1.strftime('%Y-%m-%d %H:%M:%S')};2:00:00;2:00:00;sp.exe_1;Summer Pockets;Tracked;main",
        f"{short_start.strftime('%Y-%m-%d %H:%M:%S')};{short_end.strftime('%Y-%m-%d %H:%M:%S')};0:00:30;0:00:30;sp.exe_1;Summer Pockets;Tracked;",
    ]
    lm.get_app_file("sp.exe_1").write_text("\n".join(rows) + "\n", encoding="utf-8")


def test_statistics_page_overview_drilldown_entry_sheet_lock_and_delete(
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

        # 切到 statistics 页：工具栏不显示搜索框，无数据时展示空状态
        nav.activate("statistics")
        assert _wait_until(lambda: main_win.findChild(QObject, "statsRangeSegmented") is not None)
        search_field = main_win.findChild(QObject, "searchField")
        assert _wait_until(lambda: search_field.property("visible") is False)
        empty_state = main_win.findChild(QObject, "statsEmptyState")
        assert _wait_until(lambda: empty_state.property("visible") is True)

        # 写入样本后刷新：总览有数据，排行包含游戏
        _seed_stats_csv()
        stats.refresh()
        assert _wait_until(lambda: empty_state.property("visible") is False)
        assert stats.ranking.rowCount() == 1

        # 切换到全部时间范围
        seg = main_win.findChild(QObject, "statsRangeSegmented")
        seg.activated.emit(3)
        assert _wait_until(lambda: stats.rangeKey == "all")

        # 下钻进入单游戏页，顶栏显示返回按钮，默认折叠 1 条零碎记录
        stats.openGame("sp.exe_1")
        back_btn = main_win.findChild(QObject, "statsBackButton")
        assert _wait_until(lambda: back_btn.property("visible") is True)
        assert _wait_until(lambda: entries.sessions.rowCount() == 2)
        assert entries.foldedShortCount == 1

        # 展开零碎记录
        entries.showShort = True
        assert _wait_until(lambda: entries.sessions.rowCount() == 3)
        entries.showShort = False

        # TrackingEntrySheet 新增与编辑冒烟
        add_btn = main_win.findChild(QObject, "addEntryButton")
        QMetaObject.invokeMethod(add_btn, "click")
        sheet = main_win.findChild(QObject, "trackingEntrySheet")
        assert _wait_until(lambda: sheet.property("opened") is True)
        assert entries.form.mode == "add"

        save_btn = main_win.findChild(QObject, "saveTrackingEntryButton")
        QMetaObject.invokeMethod(save_btn, "click")
        assert _wait_until(lambda: sheet.property("opened") is False)
        assert len(LogManager().get_sessions("sp.exe_1")) == 4

        entries.openEdit(0)
        assert _wait_until(lambda: sheet.property("opened") is True)
        assert entries.form.mode == "edit"
        entries.form.set_tags("verified")
        QMetaObject.invokeMethod(save_btn, "click")
        assert _wait_until(lambda: sheet.property("opened") is False)
        assert LogManager().get_sessions("sp.exe_1")[0]["Tags"] == "verified"

        # 游戏运行中按钮禁用且显示 lockReason 提示文字
        pm.active_runners["RunningVN"] = object()
        pm.game_started.emit("RunningVN")
        try:
            assert _wait_until(lambda: add_btn.property("enabled") is False)
            lock_notice = main_win.findChild(QObject, "sessionsLockNotice")
            assert _wait_until(lambda: lock_notice.property("visible") is True)

            # 模拟运行期间由追踪器写入的记录，退出后页面自动刷新
            end = datetime.now().replace(microsecond=0) - timedelta(days=2)
            LogManager().save_session({
                "app": "sp.exe_1",
                "title": "Summer Pockets",
                "start": end - timedelta(hours=1),
                "end": end,
                "duration": 3600,
                "active_time": 3600,
                "status": "Tracked",
                "tags": "",
            })
            rows_before = entries.sessions.rowCount()
        finally:
            pm.active_runners.clear()
            pm.game_stopped.emit("RunningVN")
        assert _wait_until(lambda: entries.sessions.rowCount() == rows_before + 1)

        # 点击返回按钮回到总览
        QMetaObject.invokeMethod(back_btn, "click")
        assert _wait_until(lambda: stats.gameOpened is False)
        assert _wait_until(lambda: back_btn.property("visible") is False)

        # 切到 profile 模式：无日志也能进入画像视图
        mode_seg = main_win.findChild(QObject, "statsModeSegmented")
        assert mode_seg is not None
        mode_seg.activated.emit(1)
        assert _wait_until(lambda: stats.viewMode == "profile")
        assert _wait_until(lambda: main_win.findChild(QObject, "statsRangeSegmented").property("visible") is False)

        # 从画像进单游戏页，返回按钮文案为 Profile，返回后仍在 profile 模式
        stats.openGame("sp.exe_1")
        assert _wait_until(lambda: back_btn.property("visible") is True)
        assert back_btn.property("text") == "Profile"
        QMetaObject.invokeMethod(back_btn, "click")
        assert _wait_until(lambda: stats.gameOpened is False)
        assert stats.viewMode == "profile"
        mode_seg.activated.emit(0)
        assert _wait_until(lambda: stats.viewMode == "playtime")

        # 再次打开单游戏页并删除日志文件，应自动返回总览
        stats.openGame("sp.exe_1")
        assert _wait_until(lambda: stats.gameOpened is True)
        entries.deleteLog()
        assert _wait_until(lambda: stats.gameOpened is False)

        # 切回 library 再检查搜索框恢复且无警告
        nav.activate("library")
        assert _wait_until(lambda: search_field.property("visible") is True)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def _rows(main_win, name):
    """返回画像里指定名称的条形行；Repeater 的委托只在可视树里，findChildren 找不到。"""
    pending = [main_win.findChild(QObject, "statsProfileScroll")]
    found = []
    while pending:
        item = pending.pop()
        if "ProfileBarRow" in item.metaObject().className() and item.property("name") == name:
            found.append(item)
        pending.extend(item.childItems())
    return found


def test_profile_blurred_tag_jump_and_calendar_popup(qapp, qml_engine, qml_create, shell_fakes, tmp_path):
    nav = shell_fakes["nav"]
    stats = shell_fakes["stats"]
    library = shell_fakes["library_vm"]
    GameProcessManager.get_instance().active_runners.clear()

    detail_id = DetailStore().save("", GameDetail(tags=[
        DetailTag("Mystery", category="cont"),
        DetailTag("Sexual Content", category="ero", sensitive=True),
    ]))
    for name, status in (("Played", "completed"), ("Unplayed", "not_started")):
        exe = tmp_path / f"{name}.exe"
        exe.write_bytes(name.encode())
        GameManager.add_game(str(exe), name, config.NATIVE_PREFIX_NAME, "")
        GameManager.update_game(name, {"status": status, "developers": ["Key"], "detail_id": detail_id})
    library.refresh()
    library.set_search_text("no such game")
    library._apply_search()
    _seed_stats_csv()

    warnings = []
    conn = qml_engine.warnings.connect(lambda lst: warnings.extend(lst))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)
        nav.activate("statistics")
        assert _wait_until(lambda: main_win.findChild(QObject, "statsModeSegmented") is not None)
        stats.setViewMode("profile")
        assert _wait_until(lambda: bool(_rows(main_win, "Sexual Content")))

        # 模糊时不把名称暴露给读屏，第一次触发只显示名称
        row = _rows(main_win, "Sexual Content")[0]
        assert row.property("hidden") is True
        assert "Sexual" not in row.property("hiddenHint")
        # 悬停模糊标签时提示应贴在左侧标签列上方，而不是漂到整行中间的进度条上，且具备玻璃采样源
        hover_pt = row.mapToScene(QPointF(24, row.height() / 2))
        QTest.mouseMove(main_win, QPoint(int(hover_pt.x()), int(hover_pt.y())))
        tip = None

        def _find_tip():
            nonlocal tip
            for ch in row.findChildren(QObject):
                if "LToolTip" in ch.metaObject().className() and ch.property("visible") is True:
                    tip = ch
                    return True
            return False

        assert _wait_until(_find_tip)
        assert tip.property("sourceItem") is not None
        tip_parent = tip.property("parent")
        tip_scene_x = tip_parent.mapToScene(QPointF(tip.property("x"), 0)).x()
        row_scene_x = row.mapToScene(QPointF(0, 0)).x()
        assert abs(tip_scene_x - row_scene_x) < 60
        QTest.mouseMove(main_win, QPoint(0, 0))
        row.activated.emit()
        assert _wait_until(lambda: _rows(main_win, "Sexual Content")[0].property("hidden") is False)
        assert nav.currentPageId == "statistics"

        # 再次触发跳到资料库，只列出玩过的那一部，旧搜索词被清掉
        _rows(main_win, "Sexual Content")[0].activated.emit()
        assert _wait_until(lambda: nav.currentPageId == "library")
        assert (library.filterKind, library.filterValue) == ("names", "Sexual Content")
        assert library.searchText == ""
        assert library.filteredCount == 1

        # 会社走现有筛选，数量与列表一致
        nav.activate("statistics")
        assert _wait_until(lambda: bool(_rows(main_win, "Key")))
        assert _rows(main_win, "Key")[0].property("valueText").startswith("2")
        _rows(main_win, "Key")[0].activated.emit()
        assert _wait_until(lambda: library.filterKind == "developer")
        assert library.filteredCount == 2

        # 日历格子弹出当天明细，Esc 只关弹窗，点明细进单游戏页
        nav.activate("statistics")
        heatmap = main_win.findChild(QObject, "habitHeatmap")
        assert _wait_until(lambda: heatmap.property("visible") is True)
        cells = shell_fakes["habits"].heatmapCells
        played = max(i for i, cell in enumerate(cells) if cell["seconds"] > 0)
        popup = main_win.findChild(QObject, "habitDrillPopup")
        QMetaObject.invokeMethod(heatmap, "_activate", Q_ARG("QVariant", played))
        assert _wait_until(lambda: popup.property("opened") is True)
        assert shell_fakes["habits"].popupModel.rowCount() == 1
        QTest.keyClick(main_win, Qt.Key.Key_Escape)
        assert _wait_until(lambda: popup.property("visible") is False)
        assert stats.viewMode == "profile"
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)
        library.setFilter("all", "")


def test_profile_library_return_button_detail_persistence_esc_and_clear(
    qapp, qml_engine, qml_create, shell_fakes, tmp_path
):
    nav = shell_fakes["nav"]
    stats = shell_fakes["stats"]
    library = shell_fakes["library_vm"]
    editor = shell_fakes["game_editor"]
    GameProcessManager.get_instance().active_runners.clear()

    detail_id = DetailStore().save("", GameDetail(tags=[DetailTag("Mystery", category="cont")]))
    for name, status, devs in (
        ("Played", "completed", ["Key"]),
        ("PlayingOne", "playing", ["Nitro"]),
        ("Unplayed", "not_started", ["Key"]),
    ):
        exe = tmp_path / f"{name}.exe"
        exe.write_bytes(name.encode())
        GameManager.add_game(str(exe), name, config.NATIVE_PREFIX_NAME, "")
        GameManager.update_game(name, {"status": status, "developers": devs, "detail_id": detail_id})
    library.refresh()
    library.setFilter("status", "playing")
    library.set_search_text("Playing")
    library._apply_search()

    warnings = []
    conn = qml_engine.warnings.connect(lambda lst: warnings.extend(lst))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        back_btn = main_win.findChild(QObject, "libraryBackButton")
        assert back_btn is not None
        assert back_btn.property("visible") is False

        # 从画像按标签跳进资料库：显示返回画像按钮，且应用临时筛选
        nav.activate("statistics")
        assert _wait_until(lambda: main_win.findChild(QObject, "statsModeSegmented") is not None)
        stats.setViewMode("profile")
        assert _wait_until(lambda: bool(_rows(main_win, "Mystery")))
        _rows(main_win, "Mystery")[0].activated.emit()

        assert _wait_until(lambda: nav.currentPageId == "library")
        assert _wait_until(lambda: back_btn.property("visible") is True)
        assert back_btn.property("text") == "Back"
        assert (library.filterKind, library.filterValue, library.searchText) == ("names", "Mystery", "")

        # 进游戏详情再按 Esc 关详情：留在筛选后的资料库，返回画像按钮继续保留
        editor.load("Played")
        detail = main_win.findChild(QObject, "gameDetailPage")
        assert _wait_until(lambda: detail is not None and detail.property("opened") is True)
        assert _wait_until(lambda: back_btn.property("enabled") is False)

        QTest.keyClick(main_win, Qt.Key.Key_Escape)
        assert _wait_until(lambda: editor.mode == "")
        assert nav.currentPageId == "library"
        assert _wait_until(lambda: back_btn.property("visible") is True and back_btn.property("enabled") is True)

        # 打开筛选 Popover 后按 Esc 只关 Popover，不返回画像
        filter_btn = main_win.findChild(QObject, "filterButton")
        filter_popover = main_win.findChild(QObject, "filterPopover")
        QMetaObject.invokeMethod(filter_btn, "click")
        assert _wait_until(lambda: filter_popover.property("opened") is True)
        QTest.keyClick(main_win, Qt.Key.Key_Escape)
        assert _wait_until(lambda: filter_popover.property("visible") is False)
        assert nav.currentPageId == "library"
        assert back_btn.property("visible") is True

        # 再按 Esc 返回画像，并恢复跳转前的资料库筛选和搜索词
        QTest.keyClick(main_win, Qt.Key.Key_Escape)
        assert _wait_until(lambda: nav.currentPageId == "statistics")
        assert stats.viewMode == "profile"
        assert (library.filterKind, library.filterValue, library.searchText) == ("status", "playing", "Playing")
        assert library.returnSource == ""

        # 点击返回按钮同样回到画像并恢复筛选
        assert _wait_until(lambda: bool(_rows(main_win, "Key")))
        _rows(main_win, "Key")[0].activated.emit()
        assert _wait_until(lambda: nav.currentPageId == "library" and back_btn.property("visible") is True)
        assert (library.filterKind, library.filterValue) == ("developer", "Key")
        QMetaObject.invokeMethod(back_btn, "click")
        assert _wait_until(lambda: nav.currentPageId == "statistics")
        assert stats.viewMode == "profile"
        assert (library.filterKind, library.filterValue, library.searchText) == ("status", "playing", "Playing")

        # 手动切换筛选会清除返回入口
        _rows(main_win, "Key")[0].activated.emit()
        assert _wait_until(lambda: nav.currentPageId == "library" and back_btn.property("visible") is True)
        library.setFilter("all", "")
        assert _wait_until(lambda: back_btn.property("visible") is False)
        assert library.returnSource == ""

        # 通过 Dock 切去其他页面也会清除返回入口
        nav.activate("statistics")
        assert _wait_until(lambda: bool(_rows(main_win, "Key")))
        _rows(main_win, "Key")[0].activated.emit()
        assert _wait_until(lambda: nav.currentPageId == "library" and back_btn.property("visible") is True)
        nav.activate("collections")
        assert _wait_until(lambda: library.returnSource == "")
        nav.activate("library")
        assert _wait_until(lambda: back_btn.property("visible") is False)
        assert (library.filterKind, library.filterValue) == ("developer", "Key")
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)
        library.setFilter("all", "")
        library.clearSearch()
