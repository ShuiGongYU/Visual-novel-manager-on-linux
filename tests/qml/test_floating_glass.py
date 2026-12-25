from datetime import datetime, timedelta
import time

import pytest
from PySide6.QtCore import QMetaObject, QObject, QPointF, Q_ARG
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.game_manager import GameManager
from core.timetracker.log_manager import LogManager
from services.game_process_manager import GameProcessManager


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _open_main(qml_create):
    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    return main_win


def _item(root, name: str) -> QQuickItem:
    assert _wait_until(lambda: root.findChild(QQuickItem, name) is not None), name
    return root.findChild(QQuickItem, name)


def _is_ancestor(ancestor, item) -> bool:
    node = item
    while node is not None:
        if node == ancestor:
            return True
        node = node.parentItem()
    return False


def _flickable_above(item: QQuickItem) -> QQuickItem:
    node = item.parentItem()
    while node is not None and node.property("contentY") is None:
        node = node.parentItem()
    assert node is not None
    return node


def _flickable_below(item: QQuickItem) -> QQuickItem:
    stack = [item]
    while stack:
        node = stack.pop()
        if node is not item and node.property("contentY") is not None:
            return node
        stack.extend(node.childItems())
    raise AssertionError("未找到滚动视图")


def _scroll_to_end(flick: QQuickItem) -> None:
    end = flick.property("originY") + flick.property("contentHeight") - flick.property("height")
    flick.setProperty("contentY", max(flick.property("originY"), end))


def _assert_fills_page(view: QQuickItem, page: QQuickItem) -> None:
    assert view.mapToItem(page, QPointF(0, 0)).y() == 0
    assert view.height() == page.height()


def _track_glass_active(segmented) -> bool:
    background = segmented.property("background")
    loader = background.findChild(QObject, "glassBlurLoader")
    return bool(loader.property("active"))


def test_segmented_glass_track_and_self_sampling(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    width: 500
    height: 300
    visible: true

    Rectangle { id: sibling; anchors.fill: parent }

    Item {
        id: holder
        anchors.fill: parent

        LSegmented {
            objectName: "glass"
            sourceItem: sibling
            model: [{ "text": "One", "icon": "cpu" }, { "text": "Two", "icon": "layers" }]
        }
        LSegmented { objectName: "selfSampling"; y: 50; sourceItem: holder; model: ["A", "B"] }
        LSegmented { objectName: "solid"; y: 100; model: ["A", "B"] }
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    glass = _item(win, "glass")

    assert _wait_until(lambda: _track_glass_active(glass))
    assert not _track_glass_active(_item(win, "selfSampling"))
    assert not _track_glass_active(_item(win, "solid"))

    full_width = glass.property("fullImplicitWidth")
    assert full_width >= glass.property("implicitWidth")
    glass.setProperty("iconOnly", True)
    assert _wait_until(lambda: glass.property("implicitWidth") < full_width)
    # 完整宽度估算不随图标模式变化
    assert glass.property("fullImplicitWidth") == full_width


def test_floating_controls_stay_opaque_when_transparency_reduced(qapp, qml_create, qml_theme_controller):
    qml_theme_controller.set_reduce_transparency(True)
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    width: 400
    height: 200
    visible: true
    color: "#000000"

    Rectangle { id: scene; anchors.fill: parent; color: "#ff0000" }
    LSegmented { objectName: "bar"; x: 20; y: 20; sourceItem: scene; model: ["One", "Two"] }
    LButton { objectName: "button"; x: 20; y: 80; width: 120; sourceItem: scene }
    LTextField { objectName: "field"; x: 20; y: 140; width: 200; sourceItem: scene }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    QTest.qWait(100)
    image = win.grabWindow()
    ratio = image.devicePixelRatio()
    for name in ("bar", "button", "field"):
        item = _item(win, name)
        # 右侧无文字处取样，红底不得透出
        x = item.x() + item.width() - item.height() / 2
        color = image.pixelColor(int(x * ratio), int((item.y() + item.height() - 6) * ratio))
        assert abs(color.red() - color.green()) < 12, name


def test_settings_segmented_lives_in_toolbar_and_collapses(qapp, qml_create, shell_fakes):
    nav = shell_fakes["nav"]
    settings_nav = shell_fakes["settings_nav"]
    main_win = _open_main(qml_create)
    main_win.resize(1200, 800)
    toolbar = _item(main_win, "floatingToolbar")
    segmented = _item(main_win, "settingsSegmented")
    assert segmented.parentItem() == toolbar
    assert segmented.property("visible") is False

    nav.activate("settings")
    assert _wait_until(lambda: segmented.property("visible") is True)
    assert segmented.height() == toolbar.height()
    assert _wait_until(lambda: _track_glass_active(segmented))
    assert _item(main_win, "settingsPage").findChild(QObject, "settingsSegmented") is None

    window_controls = _item(main_win, "windowMinimizeButton").parentItem().parentItem()

    def _clear_of_window_controls() -> bool:
        controls_x = window_controls.mapToItem(toolbar, QPointF(0, 0)).x()
        return segmented.x() + segmented.width() <= controls_x

    assert _wait_until(lambda: segmented.property("iconOnly") is False)
    assert abs(segmented.x() * 2 + segmented.width() - toolbar.width()) <= 1
    assert _wait_until(_clear_of_window_controls)

    main_win.resize(main_win.property("minimumWidth"), 600)
    assert _wait_until(lambda: segmented.property("iconOnly") is True)
    assert _wait_until(_clear_of_window_controls)

    main_win.resize(1200, 800)
    assert _wait_until(lambda: segmented.property("iconOnly") is False)

    segmented.activated.emit(1)
    assert _wait_until(lambda: settings_nav.currentPageId == "settings.metadata")

    QMetaObject.invokeMethod(main_win, "openSavedataPage")
    assert _wait_until(lambda: segmented.property("visible") is False)


def test_detail_page_sits_inside_sampled_layer(qapp, qml_create, shell_fakes):
    lib = shell_fakes["library_vm"]
    editor = shell_fakes["game_editor"]
    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")
    lib.refresh()
    main_win = _open_main(qml_create)

    editor.load("CLANNAD")
    detail = _item(main_win, "gameDetailPage")
    assert _wait_until(lambda: detail.property("opened") is True)
    assert _is_ancestor(_item(main_win, "detailLayer"), detail)

    dock_source = _item(main_win, "mainDock").property("sourceItem")
    assert _is_ancestor(dock_source, detail)
    toolbar_source = _item(main_win, "importButton").property("sourceItem").property("sourceItem")
    assert toolbar_source == dock_source

    for name in ("detailLogsButton", "detailBrowseFilesButton", "inspectorExportButton"):
        assert _item(main_win, name).property("sourceItem") is None, name
    assert _item(main_win, "detailBackButton").property("sourceItem") is not None

    QMetaObject.invokeMethod(main_win, "openLogPage", Q_ARG("QVariant", "CLANNAD"))
    assert _wait_until(lambda: detail.property("visible") is False)
    QMetaObject.invokeMethod(main_win, "goBack")
    assert _wait_until(lambda: detail.property("visible") is True)


def _scene_captures(root, scene) -> list[QObject]:
    return [
        item
        for item in root.findChildren(QObject)
        if item.metaObject().className().startswith("QQuickShaderEffectSource")
        and item.property("sourceItem") == scene
    ]


def test_glass_reuses_scene_layer_instead_of_recapturing(
    qapp, qml_create, shell_fakes, qml_theme_controller
):
    main_win = _open_main(qml_create)
    dock = _item(main_win, "mainDock")
    scene = dock.property("sourceItem")
    assert _wait_until(lambda: _track_glass_active(dock))
    assert _scene_captures(main_win, scene) == []

    qml_theme_controller.set_performance_mode(True)
    QTest.qWait(100)
    assert _scene_captures(main_win, scene) == []

    qml_theme_controller.set_reduce_transparency(True)
    assert _wait_until(lambda: not _track_glass_active(dock))
    assert _scene_captures(main_win, scene) == []


def test_performance_mode_glass_stops_rendering_when_idle(qapp, qml_create, qml_theme_controller):
    qml_theme_controller.set_performance_mode(True)
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    width: 400
    height: 200
    visible: true

    Rectangle { id: scene; anchors.fill: parent }
    LGlassBackdrop { id: strip; width: 400; height: 60; sourceItem: scene }
    LGlass { width: 100; height: 40; sourceItem: strip }
    LGlass { y: 80; width: 100; height: 40; sourceItem: scene }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    QTest.qWait(1000)
    frames = []
    win.frameSwapped.connect(lambda: frames.append(1))
    QTest.qWait(500)
    assert len(frames) <= 1


def test_layered_glass_follows_ancestor_move_and_scale(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    width: 400
    height: 200
    visible: true

    Rectangle { id: scene; anchors.fill: parent; layer.enabled: true; layer.mipmap: true }
    Item {
        objectName: "outer"
        transformOrigin: Item.TopLeft
        Item {
            LGlass { objectName: "glass"; width: 100; height: 40; sourceItem: scene }
        }
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    outer = _item(win, "outer")
    glass = _item(win, "glass")
    shader = _item(win, "liquidGlassShader")
    assert _wait_until(lambda: glass.property("shaderActive") and glass.scale() == 1.0)

    def _uv() -> tuple[float, float]:
        return shader.property("uvOffset").x(), shader.property("uvScale").x()

    assert _wait_until(lambda: _uv() == pytest.approx((0.0, 0.25)))
    # 祖先位移不触发玻璃自身的坐标信号
    outer.setProperty("x", 100)
    assert _wait_until(lambda: _uv() == pytest.approx((0.25, 0.25)))
    outer.setProperty("scale", 2.0)
    assert _wait_until(lambda: _uv() == pytest.approx((0.25, 0.5)))


def test_popups_receive_backdrop_and_inline_buttons_stay_solid(qapp, qml_create, shell_fakes):
    nav = shell_fakes["nav"]
    main_win = _open_main(qml_create)

    assert main_win.findChild(QObject, "syncConfirmDialog").property("sourceItem") is not None
    shell_fakes["import_center"].openCenter()
    assert main_win.findChild(QObject, "manualAddMenu").property("sourceItem") is not None
    assert _item(main_win, "emptyLibraryImportButton").property("sourceItem") is None

    nav.activate("statistics")
    assert _item(main_win, "statsRangeSegmented").property("sourceItem") is not None

    QMetaObject.invokeMethod(main_win, "openSavedataPage")
    assert _wait_until(lambda: main_win.findChild(QObject, "savedataNoticeDialog") is not None)
    assert main_win.findChild(QObject, "savedataNoticeDialog").property("sourceItem") is not None


def test_runners_list_scrolls_under_floating_bars(qapp, qml_create, shell_fakes):
    for index in range(20):
        runner = config.WINE_RUNNERS_DIR / f"wine-8.{index}-amd64" / "bin"
        runner.mkdir(parents=True)
        (runner / "wine").touch()
    shell_fakes["runners"].refresh()
    main_win = _open_main(qml_create)
    shell_fakes["win_ctrl"].set_environment_tab("runners")
    shell_fakes["nav"].activate("environment")

    view = _item(main_win, "runnersListView")
    page = view.parentItem()
    top_inset = page.property("topContentInset")
    bottom_inset = page.property("bottomContentInset")

    assert _wait_until(lambda: view.height() == page.height())
    _assert_fills_page(view, page)

    header = view.property("headerItem")
    assert header.height() == top_inset
    assert _wait_until(lambda: view.property("contentY") == view.property("originY"))
    assert view.property("footerItem").height() == bottom_inset

    assert view.property("contentHeight") > view.height()
    _scroll_to_end(view)
    footer_top = view.property("footerItem").mapToItem(page, QPointF(0, 0)).y()
    assert footer_top <= page.height() - bottom_inset + 1


def test_statistics_views_scroll_under_floating_bars(qapp, qml_create, shell_fakes):
    now = datetime.now().replace(microsecond=0)
    rows = ["Timestamp_Start;Timestamp_End;Duration;ActiveTime;App;Title;Status;Tags"]
    for days_ago in range(8):
        start = now - timedelta(days=days_ago, hours=1)
        rows.append(f"{start};{start + timedelta(hours=1)};1:00:00;1:00:00;sample.exe_1;Sample;Tracked;")
    LogManager().get_app_file("sample.exe_1").write_text("\n".join(rows) + "\n", encoding="utf-8")

    main_win = _open_main(qml_create)
    main_win.resize(960, 600)
    shell_fakes["nav"].activate("statistics")

    segmented = _item(main_win, "statsRangeSegmented")
    overview = _item(main_win, "statsOverview")
    top_inset = overview.property("topContentInset")
    assert segmented.parentItem().parentItem().y() == top_inset

    overview_scroll = _item(main_win, "statsOverviewScroll")
    assert _wait_until(lambda: overview_scroll.height() == overview.height())
    _assert_fills_page(overview_scroll, overview)
    assert _wait_until(lambda: _track_glass_active(segmented))
    assert segmented.property("sourceItem") == overview_scroll

    shell_fakes["stats"].openGame("sample.exe_1")
    game_scroll = _item(main_win, "gameStatsScroll")
    game_view = _item(main_win, "gameStatsView")
    assert _wait_until(lambda: game_scroll.isVisible() and game_scroll.height() == game_view.height())
    _assert_fills_page(game_scroll, game_view)
    assert _wait_until(lambda: game_scroll.property("contentHeight") > game_scroll.height())
    _scroll_to_end(game_scroll)
    add_button = _item(main_win, "addEntryButton")
    assert add_button.mapToItem(game_view, QPointF(0, 0)).y() < top_inset

    # 再次进入时回到顶部
    shell_fakes["stats"].closeGame()
    shell_fakes["stats"].openGame("sample.exe_1")
    assert _wait_until(lambda: game_scroll.property("contentY") == game_scroll.property("originY"))


def test_savedata_texts_and_table_scroll_together(qapp, qml_create, shell_fakes):
    for index in range(20):
        GameManager.add_game(f"/games/{index}.exe", f"Game {index:02d}", config.NATIVE_PREFIX_NAME, "v4")
    main_win = _open_main(qml_create)
    QMetaObject.invokeMethod(main_win, "openSavedataPage")

    view = _item(main_win, "savedataScroll")
    page = view.parentItem()
    table = _item(main_win, "savedataTable")
    top_inset = page.property("topContentInset")
    bottom_inset = page.property("bottomContentInset")

    assert _wait_until(lambda: view.height() == page.height())
    _assert_fills_page(view, page)
    assert _wait_until(lambda: view.property("contentHeight") > view.height())
    assert _is_ancestor(view, table)
    assert table.height() >= table.property("fullHeight")

    assert any(child.y() == top_inset for child in view.property("contentItem").childItems())

    _scroll_to_end(view)
    table_bottom = table.mapToItem(page, QPointF(0, table.height())).y()
    assert table_bottom <= page.height() - bottom_inset + 1


def test_log_page_scrolls_under_bars_and_follows_bottom(qapp, qml_create, shell_fakes):
    manager = GameProcessManager.get_instance()
    manager.runners_logs["Long"] = "\n".join(f"line {i}" for i in range(200))
    try:
        main_win = _open_main(qml_create)
        QMetaObject.invokeMethod(main_win, "openLogPage", Q_ARG("QVariant", "Long"))

        area = _item(main_win, "logTextArea")
        page = area.parentItem()
        flick = _flickable_below(area)
        top_inset = area.property("topContentInset")
        bottom_inset = page.property("bottomContentInset")

        def _end() -> float:
            return flick.property("contentHeight") + bottom_inset - flick.height()

        assert _wait_until(lambda: area.height() == page.height())
        _assert_fills_page(area, page)
        assert top_inset > page.property("topContentInset")
        assert flick.property("topMargin") == top_inset
        assert flick.property("bottomMargin") == bottom_inset
        assert _wait_until(lambda: abs(flick.property("contentY") - _end()) <= 1)

        before = flick.property("contentHeight")
        manager.runners_logs["Long"] += "\nappended"
        assert _wait_until(lambda: flick.property("contentHeight") > before, timeout_ms=3000)
        assert _wait_until(lambda: abs(flick.property("contentY") - _end()) <= 1)

        # 离开底部后不再自动跟随
        flick.setProperty("contentY", -top_inset)
        before = flick.property("contentHeight")
        manager.runners_logs["Long"] += "\nmore"
        assert _wait_until(lambda: flick.property("contentHeight") > before, timeout_ms=3000)
        QTest.qWait(50)
        assert flick.property("contentY") < _end() - 100
    finally:
        manager.runners_logs.pop("Long", None)
