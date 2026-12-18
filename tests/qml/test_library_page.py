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


def test_main_sidebar_syncs_library_filter_and_title(qapp, qml_create, shell_fakes):
    lib = shell_fakes["library_vm"]
    SettingsManager().set(config.USER_CONF_SAVED_LABELS, ["Playing", "Planned"])
    lib.refresh()

    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    main_win.requestActivate()
    assert QTest.qWaitForWindowActive(main_win)

    nav_rail = main_win.findChild(QObject, "navRail")
    assert nav_rail is not None

    # 切换分类过滤应同步工具栏标题
    title_text = main_win.findChild(QObject, "pageTitleText")
    assert title_text.property("text") == "All Games"

    lib.setFilter("status", "playing")
    assert _wait_until(lambda: title_text.property("text") == "Playing")

    lib.setFilter("tag", "Playing")
    assert _wait_until(lambda: title_text.property("text") == "Playing")

    lib.setFilter("untagged")
    assert _wait_until(lambda: title_text.property("text") == "Untagged")

    lib.setFilter("developer", "Key")
    assert _wait_until(lambda: title_text.property("text") == "Key")

    lib.setFilter("all")
    assert _wait_until(lambda: title_text.property("text") == "All Games")


def test_main_sidebar_collapse_counts_and_tag_context_menus(qapp, qml_engine, qml_create, shell_fakes):
    lib = shell_fakes["library_vm"]
    SettingsManager().set(config.USER_CONF_SAVED_LABELS, ["Drama", "Pure"])
    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")
    GameManager.update_game(
        "CLANNAD",
        {"status": "completed", "tags": ["Drama", "Pure"], "developers": ["Key"]},
    )
    GameManager.add_game("/games/b.exe", "Subahibi", config.NATIVE_PREFIX_NAME, "v5")
    GameManager.update_game("Subahibi", {"status": "playing", "tags": ["Drama"]})
    lib.refresh()

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        brand_text = main_win.findChild(QObject, "sidebarBrandText")
        assert brand_text is not None
        assert brand_text.property("text") == "VN Manager"

        nav_rail = main_win.findChild(QObject, "navRail")
        assert nav_rail is not None

        # 折叠分组头并校验持久化到 LibraryViewModel.sidebarGroups
        nav_rail.groupToggled.emit("status")
        assert _wait_until(
            lambda: next(g for g in lib.sidebarGroups if g["id"] == "status")["expanded"] is False
        )

        # 右键 tags 分组头 -> 新建标签
        tags_group_menu = main_win.findChild(QObject, "sidebarTagsGroupContextMenu")
        new_tag_item = main_win.findChild(QObject, "sidebarNewTagItem")
        new_tag_sheet = main_win.findChild(QObject, "newSidebarTagSheet")
        new_tag_input = main_win.findChild(QObject, "newSidebarTagInput")
        new_tag_btn = main_win.findChild(QObject, "newSidebarTagAcceptButton")
        assert all(
            x is not None for x in (tags_group_menu, new_tag_item, new_tag_sheet, new_tag_input, new_tag_btn)
        )

        # 开发商分组头在 Stage 2 不应弹出标签分组菜单
        nav_rail.groupContextMenuRequested.emit("developers", {"id": "developers"}, 20, 20)
        qapp.processEvents()
        assert tags_group_menu.property("opened") is False

        nav_rail.groupContextMenuRequested.emit("tags", {"id": "tags"}, 20, 20)
        assert _wait_until(lambda: tags_group_menu.property("opened") is True)
        QMetaObject.invokeMethod(new_tag_item, "click")
        assert _wait_until(lambda: new_tag_sheet.property("opened") is True)
        new_tag_input.setProperty("text", "Nakige")
        QMetaObject.invokeMethod(new_tag_btn, "click")
        assert _wait_until(lambda: new_tag_sheet.property("opened") is False)
        assert "Nakige" in lib.allTags

        # 右键标签项 -> 下移 / 重命名 / 删除（仅删标签不删游戏）
        tag_menu = main_win.findChild(QObject, "sidebarTagContextMenu")
        move_down_item = main_win.findChild(QObject, "sidebarTagMoveDownItem")
        rename_item = main_win.findChild(QObject, "sidebarTagRenameItem")
        delete_item = main_win.findChild(QObject, "sidebarTagDeleteItem")
        rename_sheet = main_win.findChild(QObject, "renameTagSheet")
        rename_input = main_win.findChild(QObject, "renameTagInput")
        rename_btn = main_win.findChild(QObject, "renameTagAcceptButton")
        delete_dlg = main_win.findChild(QObject, "deleteTagConfirmDialog")
        assert all(
            x is not None
            for x in (tag_menu, move_down_item, rename_item, delete_item, rename_sheet, rename_input, rename_btn, delete_dlg)
        )

        nav_rail.itemContextMenuRequested.emit(
            0, {"filterKind": "tag", "filterValue": "Drama", "canMoveUp": False, "canMoveDown": True}, 20, 20
        )
        assert _wait_until(lambda: tag_menu.property("opened") is True)
        QMetaObject.invokeMethod(move_down_item, "click")
        assert _wait_until(lambda: lib.allTags.index("Drama") == 1)

        nav_rail.itemContextMenuRequested.emit(
            0, {"filterKind": "tag", "filterValue": "Drama", "canMoveUp": True, "canMoveDown": True}, 20, 20
        )
        assert _wait_until(lambda: tag_menu.property("opened") is True)
        QMetaObject.invokeMethod(rename_item, "click")
        assert _wait_until(lambda: rename_sheet.property("opened") is True)
        rename_input.setProperty("text", "KeyDrama")
        QMetaObject.invokeMethod(rename_btn, "click")
        assert _wait_until(lambda: "KeyDrama" in lib.allTags and "Drama" not in lib.allTags)

        nav_rail.itemContextMenuRequested.emit(
            0, {"filterKind": "tag", "filterValue": "KeyDrama", "canMoveUp": True, "canMoveDown": True}, 20, 20
        )
        assert _wait_until(lambda: tag_menu.property("opened") is True)
        QMetaObject.invokeMethod(delete_item, "click")
        assert _wait_until(lambda: delete_dlg.property("opened") is True)
        QMetaObject.invokeMethod(delete_dlg, "accept")
        delete_dlg.confirmed.emit()
        assert _wait_until(lambda: "KeyDrama" not in lib.allTags)
        assert GameManager.get_game("CLANNAD") is not None
        assert GameManager.get_game("Subahibi") is not None
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_library_page_status_and_multitag_context_menus(qapp, qml_create, shell_fakes):
    lib = shell_fakes["library_vm"]
    SettingsManager().set(config.USER_CONF_SAVED_LABELS, ["Drama", "Pure"])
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
    playing_item = page.findChild(QObject, "menuStatusPlayingItem")
    tags_submenu = page.findChild(QObject, "tagsSubMenu")
    assert all(x is not None for x in (grid, menu, playing_item, tags_submenu))

    page.openGameContextMenu("CLANNAD", grid, 20, 20)
    assert _wait_until(lambda: menu.property("opened") is True)

    QMetaObject.invokeMethod(playing_item, "click")
    assert _wait_until(lambda: GameManager.get_game("CLANNAD").status == "playing")

    # 校验标签子菜单勾选式多选可叠加标签
    page.openGameContextMenu("CLANNAD", grid, 20, 20)
    assert _wait_until(lambda: menu.property("opened") is True)
    QMetaObject.invokeMethod(tags_submenu, "open")
    assert _wait_until(lambda: tags_submenu.property("opened") is True)
    list_view = tags_submenu.property("contentItem")
    content_parent = list_view.property("contentItem")
    assert _wait_until(
        lambda: any(c.property("text") == "Drama" for c in content_parent.childItems())
        and any(c.property("text") == "Pure" for c in content_parent.childItems())
    )
    tag_items = {
        c.property("text"): c
        for c in content_parent.childItems()
        if c.property("text") in ("Drama", "Pure")
    }
    QMetaObject.invokeMethod(tag_items["Drama"], "click")
    assert _wait_until(lambda: GameManager.get_game("CLANNAD").tags == ["Drama"])
    QMetaObject.invokeMethod(tag_items["Pure"], "click")
    assert _wait_until(lambda: GameManager.get_game("CLANNAD").tags == ["Drama", "Pure"])


def test_main_sidebar_developer_and_all_games_fill_menus(
    qapp, qml_engine, qml_create, shell_fakes, monkeypatch
):
    from core.vndb_manager import VndbManager

    lib = shell_fakes["library_vm"]
    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")
    lib.refresh()

    called_batches = []

    def _fake_batch(ids):
        called_batches.append(list(ids))
        return {"v4": ["Key", "Visual Arts"]}

    monkeypatch.setattr(VndbManager, "fetch_developers_batch", staticmethod(_fake_batch))

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        nav_rail = main_win.findChild(QObject, "navRail")
        all_menu = main_win.findChild(QObject, "sidebarAllGamesContextMenu")
        all_fill_item = main_win.findChild(QObject, "sidebarAllGamesFillDevelopersItem")
        devs_menu = main_win.findChild(QObject, "sidebarDevelopersGroupContextMenu")
        devs_fill_item = main_win.findChild(QObject, "sidebarFillDevelopersItem")
        assert all(x is not None for x in (nav_rail, all_menu, all_fill_item, devs_menu, devs_fill_item))

        # 开发商组尚空被隐藏时，“全部游戏”右键即可补全开发商
        nav_rail.itemContextMenuRequested.emit(0, {"filterKind": "all", "filterValue": ""}, 20, 20)
        assert _wait_until(lambda: all_menu.property("opened") is True)
        QMetaObject.invokeMethod(all_fill_item, "click")
        assert _wait_until(lambda: GameManager.get_game("CLANNAD").developers == ["Key", "Visual Arts"])
        assert called_batches == [["v4"]]

        # 开发商分组出现后，组标题右键菜单也能触发补全
        nav_rail.groupContextMenuRequested.emit("developers", {"id": "developers"}, 20, 20)
        assert _wait_until(lambda: devs_menu.property("opened") is True)
        QMetaObject.invokeMethod(devs_fill_item, "click")
        assert _wait_until(lambda: len(called_batches) == 2 and lib.fillingDevelopers is False)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)
