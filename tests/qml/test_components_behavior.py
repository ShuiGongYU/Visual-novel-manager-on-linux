import math
import time

import pytest
from PySide6.QtCore import Q_ARG, QMetaObject, QObject, QPoint, QPointF, Qt
from PySide6.QtGui import QColor
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest


def _wait_until(predicate, timeout_ms: int = 1000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def test_lsegmented_indicator_target(qapp, qml_create):
    seg = qml_create(
        """
import QtQuick
import components 1.0

LSegmented {
    model: ["Alpha", "Beta", "Gamma"]
    currentIndex: 0
}
"""
    )
    qapp.processEvents()
    spring = seg.findChild(QObject, "indicatorSpring")
    assert spring is not None
    x0 = spring.property("target")

    seg.setProperty("currentIndex", 2)
    qapp.processEvents()
    x2 = spring.property("target")
    assert x2 > x0


def test_lsegmented_select_keeps_external_binding(qapp, qml_create):
    host = qml_create(
        """
import QtQuick
import components 1.0

Item {
    property int tab: 0
    LSegmented {
        objectName: "seg"
        model: ["Alpha", "Beta", "Gamma"]
        currentIndex: parent.tab
        onActivated: function(idx) { parent.tab = idx }
    }
}
"""
    )
    seg = host.findChild(QObject, "seg")
    QMetaObject.invokeMethod(seg, "_select", Q_ARG("QVariant", 2))
    assert host.property("tab") == 2
    assert seg.property("currentIndex") == 2

    host.setProperty("tab", 0)
    assert seg.property("currentIndex") == 0


def test_lswitch_thumb_target(qapp, qml_create):
    sw = qml_create(
        """
import QtQuick
import components 1.0

LSwitch {
    checked: false
}
"""
    )
    qapp.processEvents()
    spring = sw.findChild(QObject, "thumbSpring")
    assert spring is not None
    off_target = spring.property("target")

    sw.setProperty("checked", True)
    qapp.processEvents()
    on_target = spring.property("target")
    assert on_target > off_target


def test_crossfade_opacity_targets_and_reduce_motion(qapp, qml_create, qml_theme_controller):
    fade = qml_create(
        """
import QtQuick
import components 1.0

CrossFade {
    width: 200
    height: 100
    currentIndex: 0
    Item { objectName: "layer0" }
    Item { objectName: "layer1" }
}
"""
    )
    qapp.processEvents()
    enter_spring = fade.findChild(QObject, "enterSpring")
    exit_spring = fade.findChild(QObject, "exitSpring")
    assert enter_spring is not None
    assert exit_spring is not None

    fade.setProperty("currentIndex", 1)
    qapp.processEvents()
    assert enter_spring.property("target") == pytest.approx(1.0)
    assert exit_spring.property("target") == pytest.approx(0.0)

    # reduceMotion 下切换也能完成
    qml_theme_controller.set_reduce_motion(True)
    fade.setProperty("currentIndex", 0)
    layer0 = fade.findChild(QObject, "layer0")
    layer1 = fade.findChild(QObject, "layer1")
    assert _wait_until(lambda: abs(layer0.property("opacity") - 1.0) < 1e-3)
    assert layer1.property("opacity") == pytest.approx(0.0)


def test_ldrawer_escape_closes(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    width: 600
    height: 400
    visible: true

    LDrawer {
        objectName: "drawer"
        title: "测试检查器"
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    win.requestActivate()
    assert QTest.qWaitForWindowActive(win)
    drawer = win.findChild(QObject, "drawer")
    assert drawer is not None
    drawer.open()
    assert _wait_until(lambda: drawer.property("opened") is True)

    QTest.keyClick(win, Qt.Key.Key_Escape)
    assert _wait_until(lambda: drawer.property("opened") is False)


def test_ldrawer_drag_close_and_rebound(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    width: 800
    height: 500
    visible: true

    LDrawer {
        objectName: "drawer"
        title: "拖动关闭测试"
    }
}
"""
    )
    drawer = win.findChild(QObject, "drawer")
    assert drawer is not None
    slide = drawer.findChild(QObject, "slideSpring")
    assert slide is not None

    # 1. 小幅拖动且无速度 -> 回弹保留打开
    drawer.open()
    assert _wait_until(lambda: drawer.property("opened") is True)
    QMetaObject.invokeMethod(drawer, "beginDrag", Qt.ConnectionType.DirectConnection)
    QMetaObject.invokeMethod(drawer, "updateDrag", Qt.ConnectionType.DirectConnection, Q_ARG("QVariant", 40.0))
    QMetaObject.invokeMethod(drawer, "endDrag", Qt.ConnectionType.DirectConnection, Q_ARG("QVariant", 0.0))
    qapp.processEvents()
    assert drawer.property("opened") is True
    assert slide.property("target") == pytest.approx(0.0)

    # 2. 速度足够甩出 -> 关闭
    QMetaObject.invokeMethod(drawer, "beginDrag", Qt.ConnectionType.DirectConnection)
    QMetaObject.invokeMethod(drawer, "updateDrag", Qt.ConnectionType.DirectConnection, Q_ARG("QVariant", 60.0))
    QMetaObject.invokeMethod(drawer, "endDrag", Qt.ConnectionType.DirectConnection, Q_ARG("QVariant", 800.0))
    assert _wait_until(lambda: drawer.property("opened") is False)


def test_lglass_reduce_transparency_disables_blur(qapp, qml_create, qml_theme_controller):
    root = qml_create(
        """
import QtQuick
import components 1.0

Item {
    width: 200
    height: 200
    Rectangle { id: bg; anchors.fill: parent }
    LGlass {
        objectName: "glass"
        anchors.fill: parent
        sourceItem: bg
    }
}
"""
    )
    glass = root.findChild(QObject, "glass")
    loader = glass.findChild(QObject, "glassBlurLoader")
    assert loader is not None

    qapp.processEvents()
    assert loader.property("active") is True
    assert loader.property("item") is not None

    qml_theme_controller.set_reduce_transparency(True)
    assert _wait_until(lambda: loader.property("active") is False and loader.property("item") is None)


def test_lglass_loads_liquid_glass_shader_and_syncs_capture_rect(qapp, qml_create, qml_theme_controller):
    qml_theme_controller.set_reduce_transparency(False)
    root = qml_create(
        """
import QtQuick
import components 1.0

Item {
    id: rootItem
    width: 400
    height: 300
    property real offsetX: 120
    Rectangle { id: bg; anchors.fill: parent }
    LGlass {
        objectName: "glass"
        x: 50
        y: 40
        width: 160
        height: 120
        sourceItem: bg
        captureSyncValue: rootItem.offsetX
        transform: Translate { x: rootItem.offsetX }
    }
}
"""
    )
    glass = root.findChild(QObject, "glass")
    assert _wait_until(lambda: glass.findChild(QObject, "liquidGlassShader") is not None)
    shader = glass.findChild(QObject, "liquidGlassShader")
    assert "liquid_glass.frag.qsb" in str(shader.property("fragmentShader").toString())

    ov = int(glass.property("overscanPx"))
    assert _wait_until(lambda: abs(glass.property("_captureRect").x() - (170.0 - ov)) < 1.0)

    root.setProperty("offsetX", 0.0)
    assert _wait_until(lambda: abs(glass.property("_captureRect").x() - (50.0 - ov)) < 1.0)


def test_ldrawer_syncs_glass_capture_rect_after_slide(qapp, qml_create, qml_theme_controller):
    qml_theme_controller.set_reduce_transparency(False)
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    width: 900
    height: 600
    visible: true
    Item {
        id: canvas
        anchors.fill: parent
        Rectangle { id: bg; anchors.fill: parent; color: "#ECECEC" }
        LDrawer {
            objectName: "drawer"
            parent: canvas
            sourceItem: bg
            title: "Test"
            drawerWidth: 320
        }
    }
}
"""
    )
    drawer = win.findChild(QObject, "drawer")
    assert drawer is not None
    QMetaObject.invokeMethod(drawer, "open", Qt.ConnectionType.DirectConnection)
    assert _wait_until(lambda: drawer.property("opened") is True)

    slide = drawer.findChild(QObject, "slideSpring")
    assert _wait_until(lambda: abs(float(slide.property("value"))) < 1.0, timeout_ms=2000)

    glass = drawer.property("background")
    ov = int(glass.property("overscanPx"))
    expected_x = float(drawer.property("x")) - ov
    assert _wait_until(lambda: abs(glass.property("_captureRect").x() - expected_x) < 2.0)


def test_ldialog_keeps_visible_during_exit_animation_then_closes(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    width: 600
    height: 400
    visible: true
    Item {
        id: host
        anchors.fill: parent
        LDialog {
            objectName: "dlg"
            parent: host
            title: "Test Exit"
            Text { text: "Body" }
        }
    }
}
"""
    )
    dlg = win.findChild(QObject, "dlg")
    assert dlg is not None
    QMetaObject.invokeMethod(dlg, "open", Qt.ConnectionType.DirectConnection)
    assert _wait_until(lambda: dlg.property("opened") is True)

    QMetaObject.invokeMethod(dlg, "close", Qt.ConnectionType.DirectConnection)
    # 触发关闭瞬间应由 exit Transition 保活（不会立刻硬切隐藏），随后在退场动画结束后隐藏
    assert dlg.property("visible") is True
    assert _wait_until(lambda: dlg.property("visible") is False, timeout_ms=1500)


def test_theme_tracking_and_accent_color(qapp, qml_create, qml_theme_controller):
    probe = qml_create(
        """
import QtQuick
import theme 1.0

QtObject {
    readonly property real t13: Theme.tracking(13)
    readonly property real t26: Theme.tracking(26)
    readonly property color accentColor: Theme.accent
}
"""
    )
    expected13 = (-0.0223 + 0.185 * math.exp(-0.1745 * 13.0)) * 13.0
    expected26 = (-0.0223 + 0.185 * math.exp(-0.1745 * 26.0)) * 26.0
    assert probe.property("t13") == pytest.approx(expected13, rel=1e-4)
    assert probe.property("t26") == pytest.approx(expected26, rel=1e-4)

    qml_theme_controller.set_mode("light")
    qapp.processEvents()
    assert probe.property("accentColor") == QColor("#007AFF")

    qml_theme_controller.set_mode("dark")
    qapp.processEvents()
    assert probe.property("accentColor") == QColor("#0A84FF")


def test_lmenu_keyboard_navigation_and_trigger(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    width: 400
    height: 300
    visible: true
    property int triggeredItem: -1

    LMenu {
        objectName: "menu"
        LMenuItem {
            text: "第一项"
            onTriggered: triggeredItem = 0
        }
        LMenuItem {
            text: "第二项"
            onTriggered: triggeredItem = 1
        }
    }
}
"""
    )
    win.requestActivate()
    assert QTest.qWaitForWindowActive(win)
    menu = win.findChild(QObject, "menu")
    assert menu is not None

    QMetaObject.invokeMethod(menu, "open", Qt.ConnectionType.DirectConnection)
    assert _wait_until(lambda: menu.property("opened") is True)
    # 弹出后焦点转移是异步的，按键前须等菜单拿到焦点
    assert _wait_until(lambda: menu.property("activeFocus") is True)

    QTest.keyClick(win, Qt.Key.Key_Down)
    QTest.keyClick(win, Qt.Key.Key_Down)
    assert _wait_until(lambda: menu.property("currentIndex") == 1)
    QTest.keyClick(win, Qt.Key.Key_Return)
    assert _wait_until(lambda: win.property("triggeredItem") == 1)


def test_lcombobox_selection(qapp, qml_create):
    combo = qml_create(
        """
import QtQuick
import components 1.0

LComboBox {
    textRole: "name"
    valueRole: "val"
    model: [
        { name: "Wine 9.0", val: "wine" },
        { name: "Proton-GE", val: "proton" }
    ]
}
"""
    )
    qapp.processEvents()
    assert combo.property("currentIndex") == 0
    assert combo.property("currentValue") == "wine"

    combo.setProperty("currentIndex", 1)
    qapp.processEvents()
    assert combo.property("currentText") == "Proton-GE"
    assert combo.property("currentValue") == "proton"


def test_lcheckbox_toggle_and_tristate(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import components 1.0

Window {
    width: 300
    height: 200
    visible: true

    LCheckBox {
        objectName: "cb"
        focus: true
        text: "同步"
        tristate: true
    }
}
"""
    )
    win.requestActivate()
    assert QTest.qWaitForWindowActive(win)
    cb = win.findChild(QObject, "cb")
    assert cb is not None
    cb.forceActiveFocus()
    qapp.processEvents()
    assert cb.property("checkState") == Qt.CheckState.Unchecked

    QTest.keyClick(win, Qt.Key.Key_Space)
    assert _wait_until(lambda: cb.property("checkState") == Qt.CheckState.PartiallyChecked)

    QTest.keyClick(win, Qt.Key.Key_Space)
    assert _wait_until(lambda: cb.property("checkState") == Qt.CheckState.Checked)
    assert cb.property("checked") is True


def test_lspinbox_step_and_bounds(qapp, qml_create):
    spin = qml_create(
        """
import QtQuick
import components 1.0

LSpinBox {
    from: 0
    to: 10
    value: 9
    suffix: "分钟"
}
"""
    )
    qapp.processEvents()
    assert spin.property("displayText") == "9 分钟"

    QMetaObject.invokeMethod(spin, "increase", Qt.ConnectionType.DirectConnection)
    qapp.processEvents()
    assert spin.property("value") == 10

    QMetaObject.invokeMethod(spin, "increase", Qt.ConnectionType.DirectConnection)
    qapp.processEvents()
    assert spin.property("value") == 10

    spin.setProperty("value", 0)
    QMetaObject.invokeMethod(spin, "decrease", Qt.ConnectionType.DirectConnection)
    qapp.processEvents()
    assert spin.property("value") == 0


def test_lsheet_escape_closes(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    width: 600
    height: 450
    visible: true

    LSheet {
        objectName: "sheet"
        title: "表单面板"
    }
}
"""
    )
    win.requestActivate()
    assert QTest.qWaitForWindowActive(win)
    sheet = win.findChild(QObject, "sheet")
    assert sheet is not None

    sheet.open()
    assert _wait_until(lambda: sheet.property("opened") is True)

    QTest.keyClick(win, Qt.Key.Key_Escape)
    assert _wait_until(lambda: sheet.property("opened") is False)


def test_ltoast_auto_dismiss(qapp, qml_create):
    toast = qml_create(
        """
import QtQuick
import components 1.0

LToast {
    width: 400
    height: 200
}
"""
    )
    qapp.processEvents()
    assert toast.property("count") == 0

    QMetaObject.invokeMethod(
        toast,
        "show",
        Qt.ConnectionType.DirectConnection,
        Q_ARG("QVariant", "同步成功"),
        Q_ARG("QVariant", "success"),
        Q_ARG("QVariant", 80),
    )
    qapp.processEvents()
    assert toast.property("count") == 1
    assert _wait_until(lambda: toast.property("count") == 0, timeout_ms=1000)


def test_lpopover_toggle_and_vertical_anchor_gap(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import theme 1.0
import components 1.0

Window {
    width: 600
    height: 480
    visible: true

    Item {
        id: canvas
        anchors.fill: parent

        Rectangle {
            id: toolbar
            anchors.top: parent.top
            anchors.topMargin: Theme.floatInset
            anchors.left: parent.left
            anchors.right: parent.right
            height: 52

            LButton {
                id: triggerBtn
                objectName: "triggerBtn"
                anchors.left: parent.left
                anchors.leftMargin: 16
                anchors.verticalCenter: parent.verticalCenter
                text: "Filter"
                onClicked: pop.toggleFromAnchor()
            }
        }

        LPopover {
            id: pop
            objectName: "testPopover"
            parent: canvas
            anchorItem: triggerBtn
            verticalAnchorItem: toolbar
            sourceItem: canvas
            popupWidth: 220
            popupHeight: 160
        }
    }
}
"""
    )
    qapp.processEvents()
    btn = win.findChild(QObject, "triggerBtn")
    pop = win.findChild(QObject, "testPopover")
    assert btn is not None and pop is not None

    pt = btn.mapToScene(QPoint(int(btn.width() / 2), int(btn.height() / 2)))
    click_pos = QPoint(int(pt.x()), int(pt.y()))

    # 第一次点击打开，且位于工具栏底边下方 8px（不重合）
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, click_pos)
    assert _wait_until(lambda: bool(pop.property("opened")), timeout_ms=500)
    assert pop.property("y") == 8 + 52 + 8

    # 第二次点击关闭，不能被立即重开
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, click_pos)
    assert _wait_until(
        lambda: not bool(pop.property("opened")) and not bool(pop.property("_active")),
        timeout_ms=600,
    )
    QTest.qWait(80)
    assert not bool(pop.property("opened"))

    # 第三次点击重新打开
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, click_pos)
    assert _wait_until(lambda: bool(pop.property("opened")), timeout_ms=500)


def test_lmenu_toggle_opens_and_closes(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import theme 1.0
import components 1.0

Window {
    width: 600
    height: 480
    visible: true

    Item {
        id: canvas
        anchors.fill: parent

        Rectangle {
            id: toolbar
            anchors.top: parent.top
            anchors.topMargin: Theme.floatInset
            anchors.left: parent.left
            anchors.right: parent.right
            height: 52

            LButton {
                id: menuBtn
                objectName: "menuBtn"
                anchors.left: parent.left
                anchors.leftMargin: 16
                anchors.verticalCenter: parent.verticalCenter
                text: "Sort"
                onClicked: menu.toggleAt(
                    menuBtn,
                    0,
                    toolbar.mapToItem(menuBtn, 0, toolbar.height + Theme.spaceSm).y
                )
            }
        }

        LMenu {
            id: menu
            objectName: "testMenu"
            sourceItem: canvas
            LMenuItem { text: "Name" }
            LMenuItem { text: "Recent" }
        }
    }
}
"""
    )
    qapp.processEvents()
    btn = win.findChild(QObject, "menuBtn")
    menu = win.findChild(QObject, "testMenu")
    assert btn is not None and menu is not None

    pt = btn.mapToScene(QPoint(int(btn.width() / 2), int(btn.height() / 2)))
    click_pos = QPoint(int(pt.x()), int(pt.y()))

    # 第一次点击打开
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, click_pos)
    assert _wait_until(lambda: bool(menu.property("opened")), timeout_ms=500)

    # 第二次点击关闭，不能被立即重开
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, click_pos)
    assert _wait_until(
        lambda: not bool(menu.property("opened")) and not bool(menu.property("_active")),
        timeout_ms=600,
    )
    QTest.qWait(80)
    assert not bool(menu.property("opened"))

    # 第三次点击重新打开
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, click_pos)
    assert _wait_until(lambda: bool(menu.property("opened")), timeout_ms=500)


def test_lglass_overscan_capture_rect(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import theme 1.0
import components 1.0

Window {
    width: 600
    height: 400
    visible: true

    Rectangle {
        id: bg
        anchors.fill: parent
        color: Theme.windowBackground
    }

    LGlass {
        id: glass
        objectName: "testGlass"
        x: 100
        y: 80
        width: 200
        height: 120
        level: "thick"
        sourceItem: bg
    }
}
"""
    )
    qapp.processEvents()
    glass = win.findChild(QObject, "testGlass")
    assert glass is not None
    ov = glass.property("overscanPx")
    assert ov >= 16
    assert _wait_until(lambda: glass.property("captureRect").width() > 200, timeout_ms=500)
    rect = glass.property("captureRect")
    assert rect.x() == 100 - ov
    assert rect.y() == 80 - ov
    assert rect.width() == 200 + ov * 2
    assert rect.height() == 120 + ov * 2


def test_lglass_shared_backdrop_maps_uv_after_ancestor_move(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import theme 1.0
import components 1.0

Window {
    width: 600
    height: 400
    visible: true

    Rectangle {
        id: bg
        anchors.fill: parent
        color: Theme.windowBackground
    }

    LGlassBackdrop {
        id: strip
        width: 600
        height: 64
        sourceItem: bg
    }

    Item {
        objectName: "holder"
        x: 100
        y: 10

        Item {
            LGlass {
                objectName: "sharedGlass"
                width: 120
                height: 40
                sourceItem: strip
            }
        }
    }
}
"""
    )
    glass = win.findChild(QObject, "sharedGlass")
    holder = win.findChild(QObject, "holder")

    def _left_in_scene():
        rect = glass.property("captureRect")
        return rect.x() + glass.property("_uvOffset").x() * rect.width()

    assert glass.property("shaderActive") is True
    assert _wait_until(lambda: abs(_left_in_scene() - 100) < 3)
    holder.setProperty("x", 300)
    assert _wait_until(lambda: abs(_left_in_scene() - 300) < 3)
    assert glass.property("captureRect").width() > 600


def test_licon_keeps_logical_size_in_layout_on_hidpi(qapp, qml_create):
    # 以两倍 sourceSize 模拟高分屏
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import components 1.0

ApplicationWindow {
    width: 200
    height: 100
    visible: true

    RowLayout {
        LIcon { objectName: "icon"; name: "check"; size: 16; sourceSize: Qt.size(32, 32) }
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    QTest.qWait(50)
    icon = win.findChild(QObject, "icon")
    assert icon.property("implicitWidth") == 32
    assert (icon.property("width"), icon.property("height")) == (16, 16)


def test_button_content_stays_centered_when_wider_than_content(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    width: 400
    height: 200
    visible: true

    Column {
        LButton { objectName: "iconOnly"; iconName: "download"; height: 40; width: 40 }
        LButton { objectName: "stretched"; iconName: "plus"; text: "Add"; width: 300 }
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    QTest.qWait(50)
    for name in ("iconOnly", "stretched"):
        button = win.findChild(QQuickItem, name)
        row = button.property("contentItem").childItems()[0]
        center = row.mapToItem(button, QPointF(row.width() / 2, row.height() / 2))
        assert abs(center.x() - button.width() / 2) <= 0.5
        assert abs(center.y() - button.height() / 2) <= 0.5


def test_menu_item_draws_single_check(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    width: 200
    height: 100
    visible: true

    LMenuItem { objectName: "item"; text: "Name"; checkable: true; checked: true }
}
"""
    )
    assert win.findChild(QObject, "item").property("indicator") is None


def test_display_sharpness_slider_commits_once_on_release(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0
import vnmanager.app 1.0

ApplicationWindow {
    id: win
    width: 900
    height: 1000
    visible: true
    property string params: "-W 1920 -H 1080 -f -F fsr"
    property int commits: 0

    LDisplayEnhancements {
        objectName: "panel"
        width: parent.width
        displayParams: AppSettings.displayParams
        gamescopeSupported: true
        gamescopeAvailable: true
        gamescopeEnabled: true
        gamescopeParams: win.params
        _advancedExpanded: true
        onParamsChangedByControl: function(tool, params) {
            win.commits += 1
            win.params = params
        }
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    slider = win.findChild(QQuickItem, "DisplaySharpnessSlider")
    label = win.findChild(QQuickItem, "DisplaySharpnessValue")
    assert _wait_until(lambda: slider.isVisible() and slider.width() > 0)
    QTest.qWait(600)
    assert round(slider.property("value")) == 18
    auto_text = label.property("text")
    assert not auto_text.isdigit()

    def at(ratio):
        return slider.mapToScene(QPointF(slider.width() * ratio, slider.height() / 2)).toPoint()

    # 拖动中只更新显示
    QTest.mousePress(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(0.8))
    for ratio in (0.7, 0.6, 0.5, 0.4, 0.3):
        QTest.mouseMove(win, at(ratio))
    dragged = round(slider.property("value"))
    assert slider.property("pressed") is True
    assert 0 < dragged < 18
    assert label.property("text") == str(dragged)
    assert win.property("commits") == 0

    # 松手只提交一次
    QTest.mouseRelease(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(0.3))
    saved = round(slider.property("value"))
    assert win.property("commits") == 1
    assert win.property("params") == f"-W 1920 -H 1080 -f -F fsr --sharpness {20 - saved}"
    assert label.property("text") == str(saved)

    # 外部改动仍能同步
    win.setProperty("params", "-W 1920 -H 1080 -f -F fsr --sharpness 5")
    assert round(slider.property("value")) == 15
    win.setProperty("params", "-W 1920 -H 1080 -f -F fsr")
    assert label.property("text") == auto_text

    # 键盘调节直接提交
    slider.forceActiveFocus()
    QTest.keyClick(win, Qt.Key.Key_Left)
    assert win.property("commits") == 2
    assert win.property("params").endswith("--sharpness 3")
