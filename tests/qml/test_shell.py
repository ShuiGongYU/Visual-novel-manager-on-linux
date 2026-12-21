import time

from PySide6.QtCore import QMetaObject, QObject, Qt
from PySide6.QtTest import QTest

from app import QML_DIR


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

        # Dock 含 5 个导航项（包含 settings）
        dock = main_win.findChild(QObject, "mainDock")
        assert dock is not None
        dock_ids = [item["id"] for item in nav.dockItems]
        assert dock_ids == ["library", "prefixes", "runners", "statistics", "settings"]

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
