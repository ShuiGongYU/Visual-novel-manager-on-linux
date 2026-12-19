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

    nav_rail = main_win.findChild(QObject, "navRail")
    assert nav_rail is not None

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

        # 右键 folders 分组头 -> 新建文件夹
        folders_group_menu = main_win.findChild(QObject, "sidebarFoldersGroupContextMenu")
        new_folder_item = main_win.findChild(QObject, "sidebarNewFolderItem")
        new_folder_sheet = main_win.findChild(QObject, "newSidebarFolderSheet")
        new_folder_input = main_win.findChild(QObject, "newSidebarFolderInput")
        new_folder_btn = main_win.findChild(QObject, "newSidebarFolderAcceptButton")
        assert all(
            x is not None
            for x in (folders_group_menu, new_folder_item, new_folder_sheet, new_folder_input, new_folder_btn)
        )

        # 目录或开发商分组头不应弹出文件夹分组菜单
        nav_rail.groupContextMenuRequested.emit("sources", {"id": "sources"}, 20, 20)
        qapp.processEvents()
        assert folders_group_menu.property("opened") is False

        nav_rail.groupContextMenuRequested.emit("folders", {"id": "folders"}, 20, 20)
        assert _wait_until(lambda: folders_group_menu.property("opened") is True)
        QMetaObject.invokeMethod(new_folder_item, "click")
        assert _wait_until(lambda: new_folder_sheet.property("opened") is True)
        new_folder_input.setProperty("text", "Nakige")
        QMetaObject.invokeMethod(new_folder_btn, "click")
        assert _wait_until(lambda: new_folder_sheet.property("opened") is False)
        assert any(
            it["text"] == "Nakige"
            for it in next(g for g in lib.sidebarGroups if g["id"] == "folders")["items"]
        )

        # 右键文件夹项 -> 重命名 / 删除（仅删文件夹不删游戏）
        folder_menu = main_win.findChild(QObject, "sidebarFolderContextMenu")
        rename_item = main_win.findChild(QObject, "sidebarFolderRenameItem")
        delete_item = main_win.findChild(QObject, "sidebarFolderDeleteItem")
        rename_sheet = main_win.findChild(QObject, "renameFolderSheet")
        rename_input = main_win.findChild(QObject, "renameFolderInput")
        rename_btn = main_win.findChild(QObject, "renameFolderAcceptButton")
        delete_dlg = main_win.findChild(QObject, "deleteFolderConfirmDialog")
        assert all(
            x is not None
            for x in (folder_menu, rename_item, delete_item, rename_sheet, rename_input, rename_btn, delete_dlg)
        )

        nav_rail.itemContextMenuRequested.emit(
            0, {"filterKind": "folder", "filterValue": fid, "text": "Drama"}, 20, 20
        )
        assert _wait_until(lambda: folder_menu.property("opened") is True)
        QMetaObject.invokeMethod(rename_item, "click")
        assert _wait_until(lambda: rename_sheet.property("opened") is True)
        rename_input.setProperty("text", "KeyDrama")
        QMetaObject.invokeMethod(rename_btn, "click")
        assert _wait_until(
            lambda: any(
                it["text"] == "KeyDrama"
                for it in next(g for g in lib.sidebarGroups if g["id"] == "folders")["items"]
            )
        )

        nav_rail.itemContextMenuRequested.emit(
            0, {"filterKind": "folder", "filterValue": fid, "text": "KeyDrama"}, 20, 20
        )
        assert _wait_until(lambda: folder_menu.property("opened") is True)
        QMetaObject.invokeMethod(delete_item, "click")
        assert _wait_until(lambda: delete_dlg.property("opened") is True)
        QMetaObject.invokeMethod(delete_dlg, "accept")
        delete_dlg.confirmed.emit()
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
        assert _wait_until(lambda: _find_visual_child(root_item, f"folderDropArea_{fid}") is not None, timeout_ms=3000)
        assert _wait_until(lambda: _find_visual_child(root_item, "gameDragProxy") is not None, timeout_ms=3000)
        grid = _find_visual_child(root_item, "flatGridView")
        drop_area = _find_visual_child(root_item, f"folderDropArea_{fid}")
        drag_proxy = _find_visual_child(root_item, "gameDragProxy")
        assert all(x is not None for x in (grid, drop_area, drag_proxy))

        # 找到网格中的第一个卡片并计算窗口坐标
        assert _wait_until(lambda: len(grid.property("contentItem").childItems()) > 0)
        card_item = next(
            c for c in grid.property("contentItem").childItems()
            if c.property("name") == "CLANNAD"
        )
        start_pt = card_item.mapToScene(QPointF(card_item.width() / 2, card_item.height() / 2)).toPoint()
        drop_pt = drop_area.mapToScene(QPointF(drop_area.width() / 2, drop_area.height() / 2)).toPoint()

        # 1. 无效区域松手：超越阈值后在空白处释放，不应加入文件夹，代理弹回并淡出
        QTest.mousePress(main_win, Qt.MouseButton.LeftButton, pos=start_pt)
        QTest.mouseMove(main_win, QPoint(start_pt.x() + 24, start_pt.y() + 24))
        assert _wait_until(lambda: drag_proxy.property("dragging") is True)
        QTest.mouseRelease(main_win, Qt.MouseButton.LeftButton, pos=QPoint(start_pt.x() + 30, start_pt.y() + 30))
        assert _wait_until(lambda: drag_proxy.property("dragging") is False)
        assert _wait_until(lambda: drag_proxy.property("visible") is False, timeout_ms=1500)
        assert lib.foldersOfGame("CLANNAD") == []

        # 等待超过系统双击间隔，避免二次按下被识别为双击
        QTest.qWait(450)

        # 2. 拖到侧栏文件夹行释放：应加入文件夹且更新计数
        QTest.mousePress(main_win, Qt.MouseButton.LeftButton, pos=start_pt)
        QTest.mouseMove(main_win, QPoint(start_pt.x() + 24, start_pt.y()))
        assert _wait_until(lambda: drag_proxy.property("dragging") is True)
        QTest.mouseMove(main_win, drop_pt)
        assert _wait_until(lambda: drop_area.property("containsDrag") is True)
        QTest.mouseRelease(main_win, Qt.MouseButton.LeftButton, pos=drop_pt)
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

    requests = []
    shell_fakes["import_center"].folderPickerRequested.connect(lambda: requests.append(True))
    QMetaObject.invokeMethod(folder_item, "click")
    assert _wait_until(lambda: requests == [True])
    assert shell_fakes["import_center"].opened is True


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
