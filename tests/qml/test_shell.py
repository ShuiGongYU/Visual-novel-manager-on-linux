import time

from PySide6.QtCore import QMetaObject, QObject, Qt
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.game_manager import GameManager


def _wait_until(predicate, timeout_ms: int = 1500) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def test_main_and_settings_window_smoke_no_warnings(qapp, qml_engine, qml_create, shell_fakes):
    nav = shell_fakes["nav"]
    settings_nav = shell_fakes["settings_nav"]

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert main_win.property("_normalWidth") == 1100
        assert main_win.property("_normalHeight") == 720

        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        title_text = main_win.findChild(QObject, "pageTitleText")
        assert title_text is not None
        assert title_text.property("text") == "All Games"

        # Ctrl+F 聚焦工具栏搜索框
        search_field = main_win.findChild(QObject, "searchField")
        assert search_field is not None
        QTest.keyClick(main_win, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        assert _wait_until(lambda: search_field.property("activeFocus") is True)

        # Dock 含 5 个导航项（library / collections / environment / statistics / settings）
        dock = main_win.findChild(QObject, "mainDock")
        assert dock is not None
        dock_ids = [item["id"] for item in nav.dockItems]
        assert dock_ids == ["library", "collections", "environment", "statistics", "settings"]

        nav.activate("statistics")
        assert _wait_until(lambda: title_text.property("text") == "Statistics")
        assert _wait_until(lambda: search_field.property("visible") is False)

        # Ctrl+, 切换到主窗口内设置页
        QTest.keyClick(main_win, Qt.Key.Key_Comma, Qt.KeyboardModifier.ControlModifier)
        assert _wait_until(lambda: nav.currentPageId == "settings")
        assert _wait_until(lambda: main_win.findChild(QObject, "settingsPage") is not None)
        settings_nav.activate("settings.about")
        assert _wait_until(lambda: main_win.findChild(QObject, "aboutSettingsPage") is not None)

        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_main_closing_intercepted_when_critical_threads_running(qapp, qml_create, shell_fakes):
    win_ctrl = shell_fakes["win_ctrl"]
    win_ctrl.reset(has_critical=True)

    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    main_win.requestActivate()
    assert QTest.qWaitForWindowActive(main_win)

    confirm_dlg = main_win.findChild(QObject, "syncConfirmDialog")
    wait_dlg = main_win.findChild(QObject, "syncWaitDialog")
    assert confirm_dlg is not None
    assert wait_dlg is not None

    # 首次关闭被拦截并弹出确认框
    main_win.close()
    assert _wait_until(lambda: confirm_dlg.property("opened") is True)
    assert main_win.property("visible") is True
    assert len(win_ctrl.saved_geometries) == 1

    # 点击 Cancel 后关闭确认框，窗口保持打开
    cancel_btn = main_win.findChild(QObject, "cancelQuitButton")
    assert cancel_btn is not None
    QMetaObject.invokeMethod(cancel_btn, "click")
    assert _wait_until(lambda: confirm_dlg.property("opened") is False)
    assert main_win.property("visible") is True
    assert win_ctrl.forceClose is False

    # 再次关闭后选择 Wait for sync，进入等待进度框
    main_win.close()
    assert _wait_until(lambda: confirm_dlg.property("opened") is True)
    wait_btn = main_win.findChild(QObject, "waitSyncButton")
    assert wait_btn is not None
    QMetaObject.invokeMethod(wait_btn, "click")
    assert _wait_until(lambda: wait_dlg.property("opened") is True)
    assert win_ctrl.wait_called == 1

    # 关键线程完成后置 forceClose 并完成关闭
    win_ctrl.finish_critical()
    assert _wait_until(lambda: main_win.property("visible") is False)
    assert win_ctrl.forceClose is True


def test_main_closing_force_quit_bypasses_wait(qapp, qml_create, shell_fakes):
    win_ctrl = shell_fakes["win_ctrl"]
    win_ctrl.reset(has_critical=True)

    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    main_win.requestActivate()
    assert QTest.qWaitForWindowActive(main_win)

    confirm_dlg = main_win.findChild(QObject, "syncConfirmDialog")
    assert confirm_dlg is not None

    main_win.close()
    assert _wait_until(lambda: confirm_dlg.property("opened") is True)

    force_btn = main_win.findChild(QObject, "forceQuitButton")
    assert force_btn is not None
    QMetaObject.invokeMethod(force_btn, "click")
    assert _wait_until(lambda: main_win.property("visible") is False)
    assert win_ctrl.forceClose is True


def test_main_page_instance_retention_and_directional_interrupt(qapp, qml_create, shell_fakes, qml_theme_controller):
    nav = shell_fakes["nav"]
    qml_theme_controller.set_reduce_motion(False)

    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    main_win.requestActivate()
    assert QTest.qWaitForWindowActive(main_win)

    lib_slot = main_win.findChild(QObject, "pageSlot_library")
    env_slot = main_win.findChild(QObject, "pageSlot_environment")
    settings_slot = main_win.findChild(QObject, "pageSlot_settings")
    assert lib_slot is not None and env_slot is not None and settings_slot is not None

    initial_lib = lib_slot.property("loadedItem")
    assert initial_lib is not None
    assert lib_slot.property("visible") is True
    assert env_slot.property("loadedItem") is None

    # 切到右侧页面（environment）：首次访问加载，且原 library 实例保持存活
    nav.activate("environment")
    assert _wait_until(lambda: env_slot.property("loadedItem") is not None, timeout_ms=800)
    assert lib_slot.property("loadedItem") is initial_lib

    # 快速连点打断到更右侧 settings，再切回 library，最终不应残留半透明旧页
    nav.activate("settings")
    QTest.qWait(30)
    nav.activate("library")
    assert _wait_until(
        lambda: (
            lib_slot.property("visible") is True
            and abs(float(lib_slot.property("opacity")) - 1.0) < 0.01
            and env_slot.property("visible") is False
            and settings_slot.property("visible") is False
        ),
        timeout_ms=1200,
    )
    assert lib_slot.property("loadedItem") is initial_lib
    assert env_slot.property("loadedItem") is not None
    assert settings_slot.property("loadedItem") is not None


def test_main_loads_pages_on_demand_and_releases_idle_ones(qapp, qml_create, shell_fakes):
    nav = shell_fakes["nav"]
    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)

    slots = {item["id"]: main_win.findChild(QObject, f"pageSlot_{item['id']}") for item in nav.dockItems}
    QTest.qWait(600)
    assert [pid for pid, slot in slots.items() if slot.property("loadedItem") is not None] == ["library"]

    # 悬停 Dock 图标时后台创建，不改变当前页
    dock = main_win.findChild(QObject, "mainDock")
    dock.itemHovered.emit("statistics")
    assert _wait_until(lambda: slots["statistics"].property("loadedItem") is not None, timeout_ms=4000)
    assert nav.currentPageId == "library"
    assert slots["statistics"].property("visible") is False

    nav.activate("environment")
    assert _wait_until(lambda: slots["environment"].property("loadedItem") is not None)
    released = []
    main_win.pagesReleased.connect(lambda: released.append(True))
    for slot in slots.values():
        slot.findChild(QObject, "pageReleaseTimer").setProperty("interval", 20)
    assert _wait_until(lambda: slots["statistics"].property("loadedItem") is None)
    QTest.qWait(100)
    # 当前页与默认页不回收
    assert slots["environment"].property("loadedItem") is not None
    assert slots["library"].property("loadedItem") is not None
    assert released


def test_unloaded_page_errors_are_shown_by_main_window(qapp, qml_create, shell_fakes):
    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    assert main_win.findChild(QObject, "pageSlot_collections").property("loadedItem") is None

    shell_fakes["collections_vm"].errorOccurred.emit("Title", "Message")
    assert _wait_until(lambda: main_win.property("_shellErrorMessage") == "Message")


def test_detail_page_released_after_close_keeps_note_drafts(qapp, qml_create, shell_fakes):
    editor = shell_fakes["game_editor"]
    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")
    shell_fakes["library_vm"].refresh()
    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    assert main_win.findChild(QObject, "gameDetailPage") is None

    editor.load("CLANNAD")
    assert _wait_until(lambda: main_win.findChild(QObject, "gameDetailPage") is not None)
    main_win.findChild(QObject, "detailNoteInputArea").setProperty("text", "draft")
    main_win.findChild(QObject, "detailReleaseTimer").setProperty("interval", 20)
    QMetaObject.invokeMethod(main_win, "closeCurrentDetail")
    assert _wait_until(lambda: main_win.findChild(QObject, "gameDetailPage") is None, timeout_ms=3000)

    editor.load("CLANNAD")
    assert _wait_until(lambda: main_win.findChild(QObject, "gameDetailPage") is not None)
    assert _wait_until(lambda: main_win.findChild(QObject, "detailNoteInputArea").property("text") == "draft")


def test_main_toolbar_and_dock_float_over_content(qapp, qml_create, shell_fakes):
    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)

    toolbar = main_win.findChild(QObject, "floatingToolbar")
    dock = main_win.findChild(QObject, "mainDock")
    assert toolbar is not None and dock is not None
    assert toolbar.property("x") > 0
    assert toolbar.property("y") > 0
    assert dock.property("width") < main_win.width() - 2 * toolbar.property("x")
    assert abs(dock.property("x") * 2 + dock.property("width") - main_win.width()) <= 1
    assert dock.property("y") + dock.property("height") < main_win.height()


def _sample_opacity(item, duration_ms: int = 400) -> list[float]:
    samples = []
    for _ in range(duration_ms // 10):
        samples.append(float(item.property("opacity")))
        QTest.qWait(10)
    return samples


def test_first_page_enter_and_sub_route_are_animated(qapp, qml_create, shell_fakes):
    nav = shell_fakes["nav"]
    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    env = main_win.findChild(QObject, "pageSlot_environment")

    nav.activate("environment")
    assert any(0.05 < v < 0.95 for v in _sample_opacity(env))
    assert _wait_until(lambda: env.property("opacity") > 0.99)

    stack = main_win.findChild(QObject, "pageStack")
    QMetaObject.invokeMethod(main_win, "openSavedataPage")
    assert any(0.05 < v < 0.95 for v in _sample_opacity(stack))
    assert _wait_until(lambda: stack.property("visible") is False)
    assert main_win.findChild(QObject, "savedataPage") is not None

    # 退场期间页面保留，淡出完成后才卸载
    QMetaObject.invokeMethod(main_win, "goBack")
    assert main_win.findChild(QObject, "savedataPage") is not None
    assert _wait_until(lambda: stack.property("opacity") > 0.99)
    assert _wait_until(lambda: main_win.findChild(QObject, "savedataPage") is None)


def test_detail_fades_with_library_when_switching_page(qapp, qml_create, shell_fakes):
    nav = shell_fakes["nav"]
    editor = shell_fakes["game_editor"]
    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    editor.startCreate()
    spring = main_win.findChild(QObject, "detailExpandSpring")
    assert _wait_until(lambda: spring.property("value") > 0.99)
    assert editor.mode == "create"

    nav.activate("environment")
    # 淡出期间保留内容，结束后清空编辑器
    assert editor.mode == "create"
    assert _wait_until(lambda: editor.mode == "", timeout_ms=3000)

    # 淡出途中切回资料库则保留详情
    nav.activate("library")
    editor.startCreate()
    assert _wait_until(lambda: spring.property("value") > 0.99)
    nav.activate("environment")
    QTest.qWait(60)
    nav.activate("library")
    QTest.qWait(600)
    assert editor.mode == "create"
    assert spring.property("value") > 0.99

    # 从子路由直接切到其他页面时也要清空
    QMetaObject.invokeMethod(main_win, "openSavedataPage")
    assert _wait_until(lambda: main_win.findChild(QObject, "pageStack").property("visible") is False)
    nav.activate("statistics")
    assert _wait_until(lambda: editor.mode == "", timeout_ms=3000)
