import time

from PySide6.QtCore import Q_ARG, QMetaObject, QObject, QPoint, QPointF, Qt
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.folder_manager import FAVORITES_ID
from core.game_manager import GameManager
from viewmodels.language_manager import LanguageManager


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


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


def _game_names(collections) -> list[str]:
    model = collections.currentGamesModel
    roles = {name.decode(): role for role, name in model.roleNames().items()}
    return [model.data(model.index(r, 0), roles["name"]) for r in range(model.rowCount())]


def test_collections_wall_split_detail_crud_and_builtin(qapp, qml_engine, qml_create, shell_fakes):
    nav = shell_fakes["nav"]
    lib = shell_fakes["library_vm"]
    col = shell_fakes["collections_vm"]

    GameManager.add_game("/games/a.exe", "Alpha", config.NATIVE_PREFIX_NAME, "v4")
    GameManager.add_game("/games/b.exe", "Beta", config.NATIVE_PREFIX_NAME, "v5")
    lib.refresh()
    col.refresh()

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        nav.activate("collections")
        assert _wait_until(lambda: main_win.findChild(QObject, "collectionsPage") is not None)
        col_page = main_win.findChild(QObject, "collectionsPage")
        view_seg = main_win.findChild(QObject, "collectionsViewModeSegmented")
        assert view_seg is not None and view_seg.property("visible") is True

        # 默认歌单墙，切分栏自动选中内置「我喜欢的游戏」
        assert col.viewMode == "wall"
        view_seg.activated.emit(1)
        assert _wait_until(lambda: col.viewMode == "split")
        assert _wait_until(lambda: col.currentId == FAVORITES_ID)

        # 内置项不显示更多/删除按钮，编辑弹窗隐藏名称输入框
        more_btn = main_win.findChild(QObject, "collectionMoreButton")
        assert more_btn.property("visible") is False
        QMetaObject.invokeMethod(col_page, "openEditSheet")
        edit_sheet = main_win.findChild(QObject, "collectionEditSheet")
        name_input = main_win.findChild(QObject, "collectionNameInput")
        assert _wait_until(lambda: edit_sheet.property("opened") is True)
        assert name_input.property("visible") is False
        QMetaObject.invokeMethod(main_win.findChild(QObject, "collectionEditCancelButton"), "click")
        assert _wait_until(lambda: edit_sheet.property("opened") is False)

        # 新建收藏夹 -> 编辑取消不改动 -> 重名失败保持弹窗打开
        QMetaObject.invokeMethod(col_page, "openCreateSheet")
        assert _wait_until(lambda: edit_sheet.property("opened") is True)
        name_input.setProperty("text", "Tearjerkers")
        main_win.findChild(QObject, "collectionDescriptionInput").setProperty("text", "Sad stories")
        QMetaObject.invokeMethod(main_win.findChild(QObject, "collectionEditSaveButton"), "click")
        assert _wait_until(lambda: edit_sheet.property("opened") is False)
        cid = col.currentId
        assert cid and cid != FAVORITES_ID
        assert col.currentCollection["name"] == "Tearjerkers"
        assert col.currentCollection["description"] == "Sad stories"

        # 侧栏折叠为图标窄条，详情区随之变宽，再次点击恢复
        sidebar = main_win.findChild(QObject, "collectionsSplitSidebar")
        toggle = main_win.findChild(QObject, "collectionsSidebarToggle")
        detail_area = main_win.findChild(QObject, "collectionDetailView")
        full_width, detail_x = sidebar.property("width"), detail_area.property("x")
        QMetaObject.invokeMethod(toggle, "click")
        assert col.sidebarCollapsed is True
        assert _wait_until(lambda: 64 < sidebar.property("width") < full_width - 5)
        assert _wait_until(lambda: abs(sidebar.property("width") - 64) < 0.5)
        assert detail_area.property("x") < detail_x
        QMetaObject.invokeMethod(toggle, "click")
        assert _wait_until(lambda: abs(sidebar.property("width") - full_width) < 0.5)

        # 切回歌单墙时详情先淡出再清空选中
        wall_view = main_win.findChild(QObject, "collectionsWallView")
        detail_view = main_win.findChild(QObject, "collectionDetailView")
        assert _wait_until(lambda: detail_view.property("opacity") > 0.99)
        view_seg.activated.emit(0)
        assert col.viewMode == "wall"
        assert col.currentId == cid
        assert _wait_until(lambda: 0.1 < wall_view.property("opacity") < 0.9)
        assert _wait_until(lambda: col.currentId == "")
        assert _wait_until(lambda: wall_view.property("opacity") > 0.99)
        assert _wait_until(lambda: detail_view.property("visible") is False)

        # 快速来回切换后停在分栏
        view_seg.activated.emit(1)
        view_seg.activated.emit(0)
        view_seg.activated.emit(1)
        QTest.qWait(600)
        assert col.currentId != ""
        assert detail_view.property("x") > 0
        assert wall_view.property("visible") is False
        view_seg.activated.emit(0)
        assert _wait_until(lambda: col.currentId == "")

        # 从歌单墙进入收藏夹，顶栏返回按钮回到歌单墙
        QMetaObject.invokeMethod(col_page, "openCollection", Q_ARG("QVariant", cid))
        assert _wait_until(lambda: detail_view.property("opacity") > 0.99)
        assert detail_view.property("x") == 0
        back_btn = main_win.findChild(QObject, "collectionsBackButton")
        assert _wait_until(lambda: back_btn.property("visible") is True)
        QMetaObject.invokeMethod(back_btn, "click")
        assert _wait_until(lambda: col.currentId == "")

        # 搜索收藏夹过滤 & 切换回详情
        search_field = main_win.findChild(QObject, "searchField")
        search_field.setProperty("text", "tear")
        assert _wait_until(lambda: col.collectionsModel.rowCount() == 1)
        col.currentId = cid
        assert _wait_until(lambda: col.searchText == "")

        # 通过选择弹窗添加游戏
        QMetaObject.invokeMethod(col_page, "openPickerForCurrent")
        pick_sheet = main_win.findChild(QObject, "folderPickGamesSheet")
        assert _wait_until(lambda: pick_sheet.property("opened") is True)
        root_item = main_win.contentItem()
        main_win.findChild(QObject, "folderPickGamesSearch").setProperty("text", "Alp")
        assert _wait_until(lambda: col.pickerModel.rowCount() == 1)
        QMetaObject.invokeMethod(_find_visual_child(root_item, "folderPickGameCheck_0"), "click")
        QMetaObject.invokeMethod(main_win.findChild(QObject, "folderPickGamesAcceptButton"), "click")
        assert _wait_until(lambda: pick_sheet.property("visible") is False)
        assert _game_names(col) == ["Alpha"]

        # 新建游戏直接加入当前收藏夹
        col.setPendingNewGameCollection(cid)
        GameManager.add_game("/games/c.exe", "Gamma", config.NATIVE_PREFIX_NAME, "v6")
        col.onGameSaved("", "Gamma")
        lib.refresh()
        assert set(_game_names(col)) == {"Alpha", "Gamma"}

        # 删除收藏夹不删除游戏
        QMetaObject.invokeMethod(col_page, "confirmDeleteCurrent")
        del_dlg = main_win.findChild(QObject, "deleteCollectionDialog")
        assert _wait_until(lambda: del_dlg.property("opened") is True)
        main_win.findChild(QObject, "confirmDeleteCollectionButton").confirmed.emit()
        assert _wait_until(lambda: del_dlg.property("opened") is False)
        assert col.currentId == ""
        assert GameManager.get_game("Alpha") is not None
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_collections_drag_reorder_detail_and_localized_errors(qapp, qml_engine, qml_create, shell_fakes):
    nav = shell_fakes["nav"]
    lib = shell_fakes["library_vm"]
    col = shell_fakes["collections_vm"]
    editor = shell_fakes["game_editor"]

    for name in ("Alpha", "Beta", "Gamma"):
        GameManager.add_game(f"/games/{name}.exe", name, config.NATIVE_PREFIX_NAME, "")
    lib.refresh()
    cid = col.create("OrderTest", "Reorder check")
    col._folder_mgr.set_games(cid, ["Alpha", "Beta", "Gamma"])
    col.refresh()
    col.currentId = cid

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        nav.activate("collections")
        assert _wait_until(lambda: main_win.findChild(QObject, "collectionGamesGrid") is not None)
        grid = main_win.findChild(QObject, "collectionGamesGrid")
        drag_proxy = _find_visual_child(main_win.contentItem(), "collectionDragProxy")
        assert grid is not None and drag_proxy is not None
        def _get_cards():
            return {
                c.property("name"): c
                for c in grid.property("contentItem").childItems()
                if c.property("name") in ("Alpha", "Beta", "Gamma")
            }

        assert _wait_until(lambda: len(_get_cards()) == 3)
        cards = _get_cards()
        start_pt = cards["Alpha"].mapToScene(QPointF(cards["Alpha"].width() / 2, cards["Alpha"].height() / 2)).toPoint()
        end_pt = cards["Gamma"].mapToScene(QPointF(cards["Gamma"].width() * 0.85, cards["Gamma"].height() / 2)).toPoint()

        # 真实鼠标拖动：Alpha 拖到 Gamma 后
        QTest.mousePress(main_win, Qt.MouseButton.LeftButton, pos=start_pt)
        QTest.mouseMove(main_win, QPoint(start_pt.x() + 24, start_pt.y()))
        assert _wait_until(lambda: drag_proxy.property("dragging") is True)
        QTest.mouseMove(main_win, end_pt)
        QTest.qWait(40)
        QTest.mouseRelease(main_win, Qt.MouseButton.LeftButton, pos=end_pt)
        assert _wait_until(lambda: drag_proxy.property("dragging") is False)
        assert _wait_until(lambda: _game_names(col) == ["Beta", "Gamma", "Alpha"])

        # 拖出网格松手不改动顺序
        before = _game_names(col)
        cards = {
            c.property("name"): c
            for c in grid.property("contentItem").childItems()
            if c.property("name") in ("Alpha", "Beta", "Gamma")
        }
        p_start = cards["Beta"].mapToScene(QPointF(cards["Beta"].width() / 2, cards["Beta"].height() / 2)).toPoint()
        QTest.mousePress(main_win, Qt.MouseButton.LeftButton, pos=p_start)
        QTest.mouseMove(main_win, QPoint(p_start.x() + 24, p_start.y()))
        assert _wait_until(lambda: drag_proxy.property("dragging") is True)
        QTest.mouseMove(main_win, QPoint(-20, -20))
        QTest.mouseRelease(main_win, Qt.MouseButton.LeftButton, pos=QPoint(-20, -20))
        assert _wait_until(lambda: drag_proxy.property("dragging") is False)
        assert _game_names(col) == before

        # 搜索时禁用重排
        col.searchText = "be"
        assert col.canReorderGames is False
        assert col.moveGame(cid, "Beta", 0) is False
        col.searchText = ""

        # 等清空搜索的重排动画结束再点击
        QTest.qWait(400)

        # 从收藏夹点击卡片打开共享详情页并返回原收藏夹
        cards = _get_cards()
        alpha_pt = cards["Alpha"].mapToScene(QPointF(cards["Alpha"].width() / 2, cards["Alpha"].height() / 2)).toPoint()
        QTest.mouseClick(main_win, Qt.MouseButton.LeftButton, pos=alpha_pt)
        detail = main_win.findChild(QObject, "gameDetailPage")
        assert _wait_until(lambda: detail.property("opened") is True)
        assert editor.originalName == "Alpha"
        QMetaObject.invokeMethod(main_win, "closeCurrentDetail")
        assert _wait_until(lambda: detail.property("opened") is False)
        assert nav.currentPageId == "collections"
        assert col.currentId == cid

        # 中文错误提示（保留名/重名/空名）
        lang = LanguageManager.get_instance(qapp)
        lang.apply("zh_CN")
        errors = []
        col.errorOccurred.connect(lambda t, m: errors.append((t, m)))
        try:
            assert col.create("") == ""
            assert col.create("OrderTest") == ""
            assert col.create("我喜欢的游戏") == ""
            assert len(errors) == 3
            assert all(any("\u4e00" <= ch <= "\u9fff" for ch in msg) for _, msg in errors)
        finally:
            lang.apply("en")

        # 喜欢 / 取消喜欢
        assert col.toggleFavorite("Alpha") is True
        assert lib.menuStateFor("Alpha")["isFavorite"] is True
        assert col.toggleFavorite("Alpha") is False
        assert lib.menuStateFor("Alpha")["isFavorite"] is False

        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def _drag(win, start, end, steps: int = 10) -> None:
    QTest.mousePress(win, Qt.MouseButton.LeftButton, pos=start)
    for i in range(1, steps + 1):
        QTest.mouseMove(win, start + (end - start) * i / steps)
        QTest.qWait(15)


def test_collections_wall_refresh_precise_drag_and_context_delete(
    qapp, qml_engine, qml_create, shell_fakes, ensure_popup
):
    col = shell_fakes["collections_vm"]
    lib = shell_fakes["library_vm"]
    names = list("ABCDEFGH")
    for name in names:
        GameManager.add_game(f"/games/{name}.exe", name, config.NATIVE_PREFIX_NAME, "")
    lib.refresh()

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(win)
        shell_fakes["nav"].activate("collections")
        assert _wait_until(lambda: win.findChild(QObject, "collectionsWallGrid") is not None)
        wall = win.findChild(QObject, "collectionsWallGrid")
        add_tile = _find_visual_child(win.contentItem(), "collectionsWallAddTile")
        assert wall.property("count") == 1

        # 停留在歌单墙时新建与改名即时刷新，新建入口顺延
        old_x = add_tile.x()
        cid = col.create("Order")
        assert _wait_until(lambda: wall.property("count") == 2)
        assert _wait_until(lambda: add_tile.x() > old_x)
        assert col.updateDetails(cid, "Renamed", "") is True
        assert _wait_until(
            lambda: any(t.property("title") == "Renamed" for t in wall.property("contentItem").childItems())
        )

        col._folder_mgr.set_games(cid, names)
        col.refresh()
        col.currentId = cid
        grid = win.findChild(QObject, "collectionGamesGrid")
        QTest.qWait(300)
        assert abs(grid.property("contentY") - grid.property("originY")) < 1
        proxy = _find_visual_child(win.contentItem(), "collectionDragProxy")
        indicator = _find_visual_child(win.contentItem(), "collectionDropIndicator")

        def card(name):
            return next(
                (c for c in grid.property("contentItem").childItems() if c.property("name") == name), None
            )

        def point(name, rx, ry=0.5):
            c = card(name)
            return c.mapToScene(QPointF(c.width() * rx, c.height() * ry)).toPoint()

        assert _wait_until(lambda: card("H") is not None)
        QTest.qWait(400)
        cols = int(grid.property("columns"))
        assert 2 < cols < len(names)

        # 向后拖到 B 右半边：恰好落在 B 之后，指示条与卡片边缘对齐
        end = point("B", 0.8)
        _drag(win, point("A", 0.5), end)
        assert indicator.property("visible") is True
        edge = card("C").mapToScene(QPointF(0, 0))
        bar = indicator.mapToScene(QPointF(indicator.width() / 2, 0))
        assert abs(bar.x() - edge.x()) <= 2
        assert abs(bar.y() - edge.y()) <= 8
        QTest.mouseRelease(win, Qt.MouseButton.LeftButton, pos=end)
        assert _wait_until(lambda: _game_names(col) == ["B", "A", *names[2:]])
        assert _wait_until(lambda: proxy.property("visible") is False)
        QTest.qWait(300)

        # 纵向拖动不被列表滚动抢走，可跨行移动到行首
        second_row = _game_names(col)[cols]
        end = point("B", 0.2)
        _drag(win, point(second_row, 0.5, 0.2), end)
        assert proxy.property("dragging") is True
        QTest.mouseRelease(win, Qt.MouseButton.LeftButton, pos=end)
        assert _wait_until(lambda: _game_names(col)[:2] == [second_row, "B"])

        # 在收藏夹内删除游戏后确认弹窗自动关闭
        ctx = ensure_popup(proxy, "gameContextMenu")
        ctx.setProperty("_pendingDeleteName", "H")
        dialog = ctx.findChild(QObject, "deleteConfirmDialog")
        QMetaObject.invokeMethod(dialog, "open")
        assert _wait_until(lambda: dialog.property("opened") is True)
        lib.delete("H")
        assert _wait_until(lambda: dialog.property("opened") is False, timeout_ms=4000)
        assert "H" not in _game_names(col)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)
