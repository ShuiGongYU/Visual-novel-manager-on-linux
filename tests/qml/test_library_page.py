import time

from PySide6.QtCore import QMetaObject, QObject
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.game_manager import GameManager
from core.settings_manager import SettingsManager


def _wait_until(predicate, timeout_ms: int = 1500) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def test_library_page_smoke_states_no_warnings(qapp, qml_engine, qml_create, shell_fakes):
    lib = shell_fakes["library_vm"]
    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        # 1. 空库状态
        win_empty = qml_create(
            f"""
import QtQuick
import QtQuick.Controls.Basic

ApplicationWindow {{
    width: 900
    height: 640
    visible: true
    Loader {{
        objectName: "pageLoader"
        anchors.fill: parent
        source: "{(QML_DIR / "pages" / "LibraryPage.qml").as_uri()}"
    }}
}}
"""
        )
        assert QTest.qWaitForWindowExposed(win_empty)
        win_empty.requestActivate()
        assert QTest.qWaitForWindowActive(win_empty)

        page = win_empty.findChild(QObject, "pageLoader").property("item")
        assert page is not None
        empty_card = page.findChild(QObject, "emptyLibraryCard")
        no_res_card = page.findChild(QObject, "noSearchResultsCard")
        assert empty_card.property("visible") is True
        assert no_res_card.property("visible") is False

        # 2. 有游戏状态 -> 搜索无结果状态
        GameManager.add_game("/games/a.exe", "Summer Pockets", config.NATIVE_PREFIX_NAME, "")
        lib.refresh()
        assert _wait_until(lambda: empty_card.property("visible") is False)
        assert no_res_card.property("visible") is False

        lib.set_search_text("no_such_title")
        assert _wait_until(lambda: no_res_card.property("visible") is True)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_library_page_context_menu_and_delete_confirmation(qapp, qml_create, shell_fakes):
    lib = shell_fakes["library_vm"]
    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "")
    lib.refresh()

    win = qml_create(
        f"""
import QtQuick
import QtQuick.Controls.Basic

ApplicationWindow {{
    width: 900
    height: 640
    visible: true
    Loader {{
        objectName: "pageLoader"
        anchors.fill: parent
        source: "{(QML_DIR / "pages" / "LibraryPage.qml").as_uri()}"
    }}
}}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    win.requestActivate()
    assert QTest.qWaitForWindowActive(win)

    page = win.findChild(QObject, "pageLoader").property("item")
    grid = page.findChild(QObject, "flatGridView")
    menu = page.findChild(QObject, "gameContextMenu")
    del_item = page.findChild(QObject, "menuDeleteItem")
    del_dialog = page.findChild(QObject, "deleteConfirmDialog")
    confirm_btn = page.findChild(QObject, "confirmDeleteButton")
    assert all(x is not None for x in (grid, menu, del_item, del_dialog, confirm_btn))

    # 打开右键菜单并触发 Delete -> 弹出确认对话框 -> 点击确认删除
    page.openGameContextMenu("CLANNAD", grid, 20, 20)
    assert _wait_until(lambda: menu.property("opened") is True)

    QMetaObject.invokeMethod(del_item, "click")
    assert _wait_until(lambda: del_dialog.property("opened") is True)

    QMetaObject.invokeMethod(confirm_btn, "click")
    assert _wait_until(lambda: del_dialog.property("opened") is False)
    assert _wait_until(lambda: lib.totalCount == 0)
    assert GameManager.get_game("CLANNAD") is None


def test_main_sidebar_syncs_library_labels_and_highlight(qapp, qml_create, shell_fakes):
    lib = shell_fakes["library_vm"]
    SettingsManager().set(config.USER_CONF_SAVED_LABELS, ["Playing", "Planned"])
    lib.refresh()

    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    main_win.requestActivate()
    assert QTest.qWaitForWindowActive(main_win)

    nav_rail = main_win.findChild(QObject, "navRail")
    assert nav_rail is not None

    raw_model = nav_rail.property("model")
    model = raw_model.toVariant() if hasattr(raw_model, "toVariant") else raw_model
    library_entries = [m for m in model if isinstance(m, dict) and m.get("pageId") == "library"]
    assert [m.get("text") for m in library_entries] == [
        "All Games",
        "Planned",
        "Playing",
        "Uncategorized",
    ]

    # 切换 labelFilter 应更新侧栏选中索引与工具栏标题
    lib.set_label_filter("Playing")
    assert _wait_until(lambda: nav_rail.property("currentIndex") == 3)
    title_text = main_win.findChild(QObject, "pageTitleText")
    assert title_text.property("text") == "Playing"
