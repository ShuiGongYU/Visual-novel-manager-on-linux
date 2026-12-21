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

    # 打开右键菜单并触发 Delete -> 弹出确认对话框 -> 滑动确认删除
    page.openGameContextMenu("CLANNAD", grid, 20, 20)
    assert _wait_until(lambda: menu.property("opened") is True)

    QMetaObject.invokeMethod(del_item, "click")
    assert _wait_until(lambda: del_dialog.property("opened") is True)

    confirm_btn.confirmed.emit()
    assert _wait_until(lambda: del_dialog.property("opened") is False)
    assert _wait_until(lambda: lib.totalCount == 0)
    assert GameManager.get_game("CLANNAD") is None


def test_main_sidebar_syncs_library_filter_and_title(qapp, qml_create, shell_fakes, tmp_path):
    from core.importing import GameSource, SourceRepository

    lib = shell_fakes["library_vm"]
    src_dir = tmp_path / "vn_lib"
    src_dir.mkdir()
    SourceRepository.upsert_source(GameSource(id="src-vn", name="VN Lib", path=str(src_dir)))
    fid = lib.createFolder("Favorites")
    lib.refresh()

    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    main_win.requestActivate()
    assert QTest.qWaitForWindowActive(main_win)

    filter_btn = main_win.findChild(QObject, "filterButton")
    assert filter_btn is not None

    # 切换分类过滤应同步工具栏标题
    title_text = main_win.findChild(QObject, "pageTitleText")
    assert title_text.property("text") == "All Games"

    lib.setFilter("status", "playing")
    assert _wait_until(lambda: title_text.property("text") == "Playing")

    lib.setFilter("source", "src-vn")
    assert _wait_until(lambda: title_text.property("text") == "VN Lib")

    lib.setFilter("ungrouped")
    assert _wait_until(lambda: title_text.property("text") == "Ungrouped")

    lib.setFilter("folder", fid)
    assert _wait_until(lambda: title_text.property("text") == "Favorites")

    lib.setFilter("developer", "Key")
    assert _wait_until(lambda: title_text.property("text") == "Key")

    lib.setFilter("all")
    assert _wait_until(lambda: title_text.property("text") == "All Games")


def test_main_sidebar_collapse_counts_and_folder_context_menus(qapp, qml_engine, qml_create, shell_fakes):
    lib = shell_fakes["library_vm"]
    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")
    GameManager.update_game(
        "CLANNAD",
        {"status": "completed", "developers": ["Key"]},
    )
    GameManager.add_game("/games/b.exe", "Subahibi", config.NATIVE_PREFIX_NAME, "v5")
    GameManager.update_game("Subahibi", {"status": "playing"})
    fid = lib.createFolder("Drama")
    lib.addGameToFolder("CLANNAD", fid)
    lib.refresh()

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        filter_btn = main_win.findChild(QObject, "filterButton")
        filter_popover = main_win.findChild(QObject, "filterPopover")
        manage_btn = main_win.findChild(QObject, "manageFoldersButton")
        folder_sheet = main_win.findChild(QObject, "folderManagerSheet")
        assert all(x is not None for x in (filter_btn, filter_popover, manage_btn, folder_sheet))

        # 展开筛选 Popover -> 折叠分组头并校验持久化到 LibraryViewModel.sidebarGroups
        QMetaObject.invokeMethod(filter_btn, "click")
        assert _wait_until(lambda: filter_popover.property("opened") is True)
        status_header = _find_visual_child(filter_popover.property("contentItem"), "filterGroupHeader_status")
        assert status_header is not None
        lib.toggleGroupExpanded("status")
        assert _wait_until(
            lambda: next(g for g in lib.sidebarGroups if g["id"] == "status")["expanded"] is False
        )

        # 点击底部「管理」进入文件夹管理面板 -> 新建文件夹
        QMetaObject.invokeMethod(manage_btn, "click")
        assert _wait_until(lambda: folder_sheet.property("opened") is True)
        new_folder_btn_open = main_win.findChild(QObject, "manageNewFolderButton")
        new_folder_sheet = main_win.findChild(QObject, "newSidebarFolderSheet")
        new_folder_input = main_win.findChild(QObject, "newSidebarFolderInput")
        new_folder_btn = main_win.findChild(QObject, "newSidebarFolderAcceptButton")
        assert all(
            x is not None
            for x in (new_folder_btn_open, new_folder_sheet, new_folder_input, new_folder_btn)
        )

        QMetaObject.invokeMethod(new_folder_btn_open, "click")
        assert _wait_until(lambda: new_folder_sheet.property("opened") is True)
        new_folder_input.setProperty("text", "Nakige")
        QMetaObject.invokeMethod(new_folder_btn, "click")
        assert _wait_until(lambda: new_folder_sheet.property("opened") is False)
        assert any(
            it["text"] == "Nakige"
            for it in next(g for g in lib.sidebarGroups if g["id"] == "folders")["items"]
        )

        # 管理面板中对第一个文件夹执行重命名 / 删除（仅删文件夹不删游戏）
        rename_sheet = main_win.findChild(QObject, "renameFolderSheet")
        rename_input = main_win.findChild(QObject, "renameFolderInput")
        rename_btn = main_win.findChild(QObject, "renameFolderAcceptButton")
        delete_dlg = main_win.findChild(QObject, "deleteFolderConfirmDialog")
        assert all(x is not None for x in (rename_sheet, rename_input, rename_btn, delete_dlg))

        assert _wait_until(lambda: _find_visual_child(main_win.contentItem(), "manageFolderRename_0") is not None)
        rename_row_btn = _find_visual_child(main_win.contentItem(), "manageFolderRename_0")
        QMetaObject.invokeMethod(rename_row_btn, "click")
        assert _wait_until(lambda: rename_sheet.property("opened") is True)
        rename_input.setProperty("text", "KeyDrama")
        QMetaObject.invokeMethod(rename_btn, "click")
        assert _wait_until(
            lambda: any(
                it["text"] == "KeyDrama"
                for it in next(g for g in lib.sidebarGroups if g["id"] == "folders")["items"]
            )
        )

        assert _wait_until(lambda: _find_visual_child(main_win.contentItem(), "manageFolderDelete_0") is not None)
        delete_row_btn = _find_visual_child(main_win.contentItem(), "manageFolderDelete_0")
        QMetaObject.invokeMethod(delete_row_btn, "click")
        assert _wait_until(lambda: delete_dlg.property("opened") is True)
        del_slide = main_win.findChild(QObject, "confirmDeleteFolderButton")
        assert del_slide is not None
        del_slide.confirmed.emit()
        assert _wait_until(
            lambda: all(
                it["filterValue"] != fid
                for it in next(g for g in lib.sidebarGroups if g["id"] == "folders")["items"]
            )
        )
        assert GameManager.get_game("CLANNAD") is not None
        assert GameManager.get_game("Subahibi") is not None
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_library_page_status_and_folder_context_menus(qapp, qml_create, shell_fakes):
    lib = shell_fakes["library_vm"]
    fid_1 = lib.createFolder("Drama")
    fid_2 = lib.createFolder("Pure")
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
    folders_submenu = page.findChild(QObject, "foldersSubMenu")
    assert all(x is not None for x in (grid, menu, playing_item, folders_submenu))

    page.openGameContextMenu("CLANNAD", grid, 20, 20)
    assert _wait_until(lambda: menu.property("opened") is True)

    QMetaObject.invokeMethod(playing_item, "click")
    assert _wait_until(lambda: GameManager.get_game("CLANNAD").status == "playing")

    # 校验「加入文件夹」子菜单可多选切换并支持末项新建
    page.openGameContextMenu("CLANNAD", grid, 20, 20)
    assert _wait_until(lambda: menu.property("opened") is True)
    QMetaObject.invokeMethod(folders_submenu, "open")
    assert _wait_until(lambda: folders_submenu.property("opened") is True)
    list_view = folders_submenu.property("contentItem")
    content_parent = list_view.property("contentItem")
    assert _wait_until(
        lambda: any(c.property("text") == "Drama" for c in content_parent.childItems())
        and any(c.property("text") == "Pure" for c in content_parent.childItems())
    )
    folder_items = {
        c.property("text"): c
        for c in content_parent.childItems()
        if c.property("text") in ("Drama", "Pure")
    }
    QMetaObject.invokeMethod(folder_items["Drama"], "click")
    assert _wait_until(lambda: lib.foldersOfGame("CLANNAD") == [fid_1])
    QMetaObject.invokeMethod(folder_items["Pure"], "click")
    assert _wait_until(lambda: lib.foldersOfGame("CLANNAD") == [fid_1, fid_2])


def _find_visual_child(root_item, object_name: str):
    if root_item is None:
        return None
    if root_item.objectName() == object_name:
        return root_item
    if hasattr(root_item, "childItems"):
        for child in root_item.childItems():
            found = _find_visual_child(child, object_name)
            if found is not None:
                return found
    return None


def test_library_drag_game_to_sidebar_folder_and_invalid_drop(qapp, qml_engine, qml_create, shell_fakes):
    from PySide6.QtCore import QPoint, QPointF, Qt

    lib = shell_fakes["library_vm"]
    fid = lib.createFolder("Favorites")
    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "")
    lib.refresh()

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        root_item = main_win.contentItem()
        assert _wait_until(lambda: _find_visual_child(root_item, "flatGridView") is not None, timeout_ms=3000)
        assert _wait_until(lambda: _find_visual_child(root_item, "gameDragProxy") is not None, timeout_ms=3000)
        grid = _find_visual_child(root_item, "flatGridView")
        drag_proxy = _find_visual_child(root_item, "gameDragProxy")
        assert all(x is not None for x in (grid, drag_proxy))

        # 找到网格中的第一个卡片并计算窗口坐标
        assert _wait_until(lambda: len(grid.property("contentItem").childItems()) > 0)
        card_item = next(
            c for c in grid.property("contentItem").childItems()
            if c.property("name") == "CLANNAD"
        )
        start_pt = card_item.mapToScene(QPointF(card_item.width() / 2, card_item.height() / 2)).toPoint()

        # 1. 无效区域松手：超越阈值后在空白处释放，不应加入文件夹，代理弹回并淡出
        QTest.mousePress(main_win, Qt.MouseButton.LeftButton, pos=start_pt)
        QTest.mouseMove(main_win, QPoint(start_pt.x() + 24, start_pt.y() + 24))
        assert _wait_until(lambda: drag_proxy.property("dragging") is True)
        QTest.mouseRelease(main_win, Qt.MouseButton.LeftButton, pos=QPoint(start_pt.x() + 30, start_pt.y() + 30))
        assert _wait_until(lambda: drag_proxy.property("dragging") is False)
        assert _wait_until(lambda: drag_proxy.property("visible") is False, timeout_ms=1500)
        assert lib.foldersOfGame("CLANNAD") == []

        # 2. 加入文件夹后筛选 Popover 数据源计数同步更新
        lib.addGameToFolder("CLANNAD", fid)
        assert _wait_until(lambda: lib.foldersOfGame("CLANNAD") == [fid])
        folder_entry = next(
            it for it in next(g for g in lib.sidebarGroups if g["id"] == "folders")["items"]
            if it["filterValue"] == fid
        )
        assert folder_entry["count"] == 1
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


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

        filter_popover = main_win.findChild(QObject, "filterPopover")
        popover_fill_btn = main_win.findChild(QObject, "popoverFillDevelopersButton")
        folder_sheet = main_win.findChild(QObject, "folderManagerSheet")
        manage_fill_btn = main_win.findChild(QObject, "manageFillDevelopersButton")
        assert all(x is not None for x in (filter_popover, popover_fill_btn, folder_sheet, manage_fill_btn))

        # 筛选 Popover 底部按钮即可触发从 VNDB 补全开发商
        QMetaObject.invokeMethod(popover_fill_btn, "click")
        assert _wait_until(lambda: GameManager.get_game("CLANNAD").developers == ["Key", "Visual Arts"])
        assert called_batches == [["v4"]]

        # 管理面板顶部按钮同样可触发补全
        QMetaObject.invokeMethod(manage_fill_btn, "click")
        assert _wait_until(lambda: len(called_batches) == 2 and lib.fillingDevelopers is False)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_library_page_add_game_menu_folder_item_requests_picker(qapp, qml_create, shell_fakes):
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
    page = win.findChild(QObject, "pageLoader").property("item")
    folder_item = page.findChild(QObject, "addGameFromFolderItem")
    manual_item = page.findChild(QObject, "addGameManuallyItem")
    assert folder_item is not None
    assert manual_item is not None
    assert folder_item.property("text") == "Add Game Library…"

    requests = []
    shell_fakes["import_center"].libraryPickerRequested.connect(lambda: requests.append(True))
    QMetaObject.invokeMethod(folder_item, "click")
    assert _wait_until(lambda: requests == [True])


def test_library_page_context_menu_rematch_calls_vm(qapp, qml_create, shell_fakes, monkeypatch):
    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "")
    lib = shell_fakes["library_vm"]
    lib.refresh()

    called = []
    monkeypatch.setattr(lib, "rematch", lambda name: called.append(name))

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
    page = win.findChild(QObject, "pageLoader").property("item")
    grid = page.findChild(QObject, "flatGridView")
    menu = page.findChild(QObject, "gameContextMenu")
    rematch_item = page.findChild(QObject, "menuRematchItem")
    assert all(x is not None for x in (grid, menu, rematch_item))

    page.openGameContextMenu("CLANNAD", grid, 20, 20)
    assert _wait_until(lambda: menu.property("opened") is True)
    QMetaObject.invokeMethod(rematch_item, "click")
    assert _wait_until(lambda: called == ["CLANNAD"])


def _menu_item_label_x_positions(menu_obj) -> list[float]:
    content_lv = menu_obj.property("contentItem")
    content_parent = content_lv.property("contentItem")
    xs = []
    for child in content_parent.childItems():
        if not child.property("visible"):
            continue
        lbl = _find_visual_child(child, "menuItemLabel")
        if lbl is not None:
            xs.append(round(float(lbl.mapToItem(child, 0, 0).x()), 1))
    return xs


def test_menu_check_column_alignment_across_sort_and_folder_menus(qapp, qml_create, shell_fakes):
    lib = shell_fakes["library_vm"]
    lib.createFolder("Reading")
    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "")
    lib.refresh()

    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    main_win.requestActivate()
    assert QTest.qWaitForWindowActive(main_win)

    for menu_name in ("sortMenu", "prefixSortMenu", "runnerSortMenu"):
        menu = main_win.findChild(QObject, menu_name)
        assert menu is not None
        QMetaObject.invokeMethod(menu, "open")
        assert _wait_until(lambda m=menu: m.property("opened") is True)
        assert menu.property("hasCheckableItems") is True
        xs = _menu_item_label_x_positions(menu)
        assert len(xs) >= 2 and len(set(xs)) == 1
        QMetaObject.invokeMethod(menu, "close")
        assert _wait_until(lambda m=menu: m.property("visible") is False)

    # 非 checkable 菜单（addGameMenu）不预留对钩列
    add_menu = main_win.findChild(QObject, "addGameMenu")
    assert add_menu is not None
    QMetaObject.invokeMethod(add_menu, "open")
    assert _wait_until(lambda: add_menu.property("opened") is True)
    assert add_menu.property("hasCheckableItems") is False
    QMetaObject.invokeMethod(add_menu, "close")
    assert _wait_until(lambda: add_menu.property("visible") is False)

    # 游戏右键「加入文件夹」子菜单中，checkable 文件夹项与末项「New Folder...」文字严格对齐
    root_item = main_win.contentItem()
    assert _wait_until(lambda: _find_visual_child(root_item, "flatGridView") is not None)
    grid = _find_visual_child(root_item, "flatGridView")
    lib_page = grid.parent()
    while lib_page is not None and not hasattr(lib_page, "openGameContextMenu"):
        lib_page = lib_page.parent()
    assert lib_page is not None

    lib_page.openGameContextMenu("CLANNAD", grid, 20, 20)
    game_menu = main_win.findChild(QObject, "gameContextMenu")
    assert game_menu is not None
    assert _wait_until(lambda: game_menu.property("opened") is True)

    folders_submenu = main_win.findChild(QObject, "foldersSubMenu")
    assert folders_submenu is not None
    QMetaObject.invokeMethod(folders_submenu, "open")
    assert _wait_until(lambda: folders_submenu.property("opened") is True)
    assert folders_submenu.property("hasCheckableItems") is True
    assert _wait_until(
        lambda: len(_menu_item_label_x_positions(folders_submenu)) == 2
        and len(set(_menu_item_label_x_positions(folders_submenu))) == 1
    )


def test_main_sidebar_folder_menu_actions_picker_and_drag_reorder(qapp, qml_engine, qml_create, shell_fakes):
    from PySide6.QtCore import QPoint, QPointF, Qt

    lib = shell_fakes["library_vm"]
    f1 = lib.createFolder("First")
    f2 = lib.createFolder("Second")
    GameManager.add_game("/games/a.exe", "Alpha", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game("/games/b.exe", "Beta", config.NATIVE_PREFIX_NAME, "")
    lib.addGameToFolder("Alpha", f1)
    lib.refresh()

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        folder_sheet = main_win.findChild(QObject, "folderManagerSheet")
        pick_sheet = main_win.findChild(QObject, "folderPickGamesSheet")
        pick_search = main_win.findChild(QObject, "folderPickGamesSearch")
        pick_accept = main_win.findChild(QObject, "folderPickGamesAcceptButton")
        assert all(x is not None for x in (folder_sheet, pick_sheet, pick_search, pick_accept))

        QMetaObject.invokeMethod(folder_sheet, "open")
        assert _wait_until(lambda: folder_sheet.property("opened") is True)
        root_item = main_win.contentItem()

        # 1. 上移/下移禁用态与执行
        assert _wait_until(lambda: _find_visual_child(root_item, "manageFolderMoveUp_0") is not None)
        move_up_0 = _find_visual_child(root_item, "manageFolderMoveUp_0")
        move_down_0 = _find_visual_child(root_item, "manageFolderMoveDown_0")
        assert move_up_0.property("enabled") is False
        assert move_down_0.property("enabled") is True
        QMetaObject.invokeMethod(move_down_0, "click")
        assert _wait_until(
            lambda: [it["filterValue"] for it in next(g for g in lib.sidebarGroups if g["id"] == "folders")["items"]] == [f2, f1]
        )

        # 2. 添加库中游戏选择面板：搜索 + 勾选 + 确认（此时 First 在 index 1）
        add_existing_1 = _find_visual_child(root_item, "manageFolderAddExisting_1")
        assert add_existing_1 is not None
        QMetaObject.invokeMethod(add_existing_1, "click")
        assert _wait_until(lambda: pick_sheet.property("opened") is True)

        pick_search.setProperty("text", "Bet")
        assert _wait_until(lambda: lib.folderPickerModel.rowCount() == 1)
        assert _wait_until(lambda: _find_visual_child(root_item, "folderPickGameCheck_0") is not None)
        chk_0 = _find_visual_child(root_item, "folderPickGameCheck_0")
        QMetaObject.invokeMethod(chk_0, "click")
        QMetaObject.invokeMethod(pick_accept, "click")
        assert _wait_until(lambda: pick_sheet.property("visible") is False)
        assert set(lib.foldersOfGame("Beta")) == {f1}
        assert set(lib.foldersOfGame("Alpha")) == {f1}

        # 3. 通过上移恢复顺序 [f1, f2]
        move_up_1 = _find_visual_child(root_item, "manageFolderMoveUp_1")
        assert move_up_1 is not None
        QMetaObject.invokeMethod(move_up_1, "click")
        assert _wait_until(
            lambda: [it["filterValue"] for it in next(g for g in lib.sidebarGroups if g["id"] == "folders")["items"]] == [f1, f2]
        )

        # 4. 新建游戏… 记录待归入文件夹（此时 Second 在 index 1）
        new_game_1 = _find_visual_child(root_item, "manageFolderNewGame_1")
        assert new_game_1 is not None
        QMetaObject.invokeMethod(new_game_1, "click")
        assert _wait_until(lambda: shell_fakes["game_editor"].mode == "create")
        assert lib._pending_new_game_folder_id == f2
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_main_sidebar_match_progress_visibility(qapp, qml_create, shell_fakes):
    auto_match = shell_fakes["auto_match"]
    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)

    match_box = main_win.findChild(QObject, "sidebarMatchProgress")
    status_text = main_win.findChild(QObject, "sidebarMatchStatusText")
    assert match_box is not None and status_text is not None
    assert match_box.property("visible") is False

    auto_match._on_running_changed(True)
    auto_match._on_progress(3, 10)
    assert _wait_until(lambda: match_box.property("visible") is True)
    assert "3/10" in status_text.property("text")

    auto_match._on_matched("Game1", "v1")
    auto_match._on_skipped("Game2")
    auto_match._on_finished()
    assert _wait_until(lambda: "1" in status_text.property("text"))

    auto_match.dismiss()
    assert _wait_until(lambda: match_box.property("visible") is False)


def test_continue_games_model_orders_recent_and_limits_three(qapp, shell_fakes):
    lib = shell_fakes["library_vm"]
    games = [
        ("Old", "2026-01-01 10:00:00"),
        ("Mid", "2026-06-01 10:00:00"),
        ("New", "2026-12-01 10:00:00"),
        ("Newest", "2026-12-20 10:00:00"),
    ]
    for name, lp in games:
        GameManager.add_game(f"/games/{name}.exe", name, config.NATIVE_PREFIX_NAME, "")
        GameManager.update_game(name, {"last_played": lp})
    lib.refresh()

    cont = lib.continueModel
    assert cont.rowCount() == 3
    names = [cont.data(cont.index(i, 0), cont._source.NameRole) for i in range(3)]
    assert names == ["Newest", "New", "Mid"]

    GameManager.delete_game("Newest")
    lib.refresh()
    names_after = [cont.data(cont.index(i, 0), cont._source.NameRole) for i in range(3)]
    assert names_after == ["New", "Mid", "Old"]


def test_backdrop_preview_overrides_selected_and_clears(qapp, shell_fakes, tmp_path):
    lib = shell_fakes["library_vm"]
    cover_a = tmp_path / "a.png"
    cover_b = tmp_path / "b.png"
    cover_a.write_bytes(b"a")
    cover_b.write_bytes(b"b")
    GameManager.add_game("/games/a.exe", "Alpha", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("Alpha", {"cover_path": str(cover_a)})
    GameManager.add_game("/games/b.exe", "Beta", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("Beta", {"cover_path": str(cover_b)})
    lib.refresh()

    lib.set_selected_name("Alpha")
    assert lib._active_backdrop_name() == "Alpha"
    lib.setBackdropPreview("Beta")
    assert lib._active_backdrop_name() == "Beta"
    lib.clearBackdropPreview()
    assert lib._active_backdrop_name() == "Alpha"


def test_game_detail_page_escape_and_slide_delete(qapp, qml_engine, qml_create, shell_fakes):
    from PySide6.QtCore import Qt

    lib = shell_fakes["library_vm"]
    editor = shell_fakes["game_editor"]
    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")
    lib.refresh()

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        win = qml_create(
            f"""
import QtQuick
import QtQuick.Controls.Basic

ApplicationWindow {{
    width: 1100
    height: 760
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

        editor.load("CLANNAD")
        detail = win.findChild(QObject, "gameDetailPage")
        assert detail is not None
        assert _wait_until(lambda: detail.property("opened") is True)

        # Esc 返回资料库并关闭编辑模式
        QTest.keyClick(win, Qt.Key.Key_Escape)
        assert _wait_until(lambda: detail.property("opened") is False)
        assert _wait_until(lambda: editor.mode == "")

        # 重新打开后滑动确认删除游戏
        editor.load("CLANNAD")
        assert _wait_until(lambda: detail.property("opened") is True)
        del_slide = win.findChild(QObject, "detailDeleteSlideConfirm")
        assert del_slide is not None
        del_slide.confirmed.emit()
        assert _wait_until(lambda: lib.totalCount == 0)
        assert GameManager.get_game("CLANNAD") is None
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_main_toolbar_switches_to_game_title_in_detail(qapp, qml_engine, qml_create, shell_fakes):
    lib = shell_fakes["library_vm"]
    editor = shell_fakes["game_editor"]
    GameManager.add_game("/games/a.exe", "Summer Pockets", config.NATIVE_PREFIX_NAME, "v4")
    lib.refresh()

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        title_text = main_win.findChild(QObject, "pageTitleText")
        filter_btn = main_win.findChild(QObject, "filterButton")
        add_btn = main_win.findChild(QObject, "addGameButton")
        assert all(x is not None for x in (title_text, filter_btn, add_btn))
        assert title_text.property("text") == "All Games"
        assert filter_btn.property("enabled") is True

        editor.load("Summer Pockets")
        assert _wait_until(lambda: title_text.property("text") == "Summer Pockets")
        assert _wait_until(lambda: filter_btn.property("enabled") is False)
        assert _wait_until(lambda: add_btn.property("enabled") is False)

        editor.close()
        assert _wait_until(lambda: title_text.property("text") == "All Games")
        assert _wait_until(lambda: filter_btn.property("enabled") is True)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)
