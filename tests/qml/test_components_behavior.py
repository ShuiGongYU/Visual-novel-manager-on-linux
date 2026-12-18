import math
import time

import pytest
from PySide6.QtCore import Q_ARG, QMetaObject, QObject, Qt
from PySide6.QtGui import QColor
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


def test_lnavrail_selection_and_keyboard_skips_sections(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import components 1.0

Window {
    width: 300
    height: 360
    visible: true

    LNavRail {
        objectName: "rail"
        focus: true
        model: [
            { section: "Group 1" },
            { text: "Item A", icon: "play" },
            { section: "Group 2" },
            { text: "Item B", icon: "settings" },
            { text: "Item C", icon: "clock" }
        ]
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    win.requestActivate()
    assert QTest.qWaitForWindowActive(win)
    rail = win.findChild(QObject, "rail")
    assert rail is not None
    rail.forceActiveFocus()
    qapp.processEvents()

    # 初始选中应自动跳过分组标题 0，停在 1
    assert _wait_until(lambda: rail.property("currentIndex") == 1)
    spring = rail.findChild(QObject, "pillSpring")
    assert spring is not None
    y1 = spring.property("target")

    # 向下按应跳过索引 2（Group 2）直达索引 3
    QTest.keyClick(win, Qt.Key.Key_Down)
    assert _wait_until(lambda: rail.property("currentIndex") == 3)
    assert spring.property("target") > y1

    # 向上按应跳过索引 2 回到索引 1
    QTest.keyClick(win, Qt.Key.Key_Up)
    assert _wait_until(lambda: rail.property("currentIndex") == 1)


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

    assert _wait_until(lambda: abs(glass.property("_captureRect").x() - 170.0) < 1.0)

    root.setProperty("offsetX", 0.0)
    assert _wait_until(lambda: abs(glass.property("_captureRect").x() - 50.0) < 1.0)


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
    expected_x = float(drawer.property("x"))
    assert _wait_until(lambda: abs(glass.property("_captureRect").x() - expected_x) < 2.0)


def test_lambient_backdrop_respects_toggle_and_reduce_transparency(qapp, qml_create, qml_theme_controller):
    qml_theme_controller.set_reduce_transparency(False)
    qml_theme_controller.set_ambient_glow(True)
    root = qml_create(
        """
import QtQuick
import components 1.0

Item {
    width: 400
    height: 300
    LAmbientBackdrop {
        objectName: "ambient"
        anchors.fill: parent
    }
}
"""
    )
    ambient = root.findChild(QObject, "ambient")
    loader = ambient.findChild(QObject, "ambientGlowLoader")
    assert loader is not None
    assert _wait_until(lambda: loader.property("active") is True)

    qml_theme_controller.set_ambient_glow(False)
    assert _wait_until(lambda: loader.property("active") is False and loader.property("item") is None)

    qml_theme_controller.set_ambient_glow(True)
    assert _wait_until(lambda: loader.property("active") is True)

    qml_theme_controller.set_reduce_transparency(True)
    assert _wait_until(lambda: loader.property("active") is False and loader.property("item") is None)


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
            backgroundItem: host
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


def test_lnavrail_collapsible_groups_counts_and_context_menu(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import components 1.0

Window {
    id: testWin
    width: 300
    height: 400
    visible: true
    property string toggledGroup: ""
    property int rightClickIndex: -1
    property string rightClickGroup: ""
    property bool groupExpanded: true

    LNavRail {
        objectName: "rail"
        width: 260
        focus: true
        model: [
            { text: "All Games", icon: "gamepad-2", count: 12 },
            { section: "Status", groupId: "status", collapsible: true, expanded: testWin.groupExpanded },
            { text: "Playing", icon: "play", count: 5 },
            { text: "Completed", icon: "check", count: 7 },
            { section: "Manage" },
            { text: "Prefixes", icon: "hard-drive" }
        ]
        onGroupToggled: function(groupId) {
            testWin.toggledGroup = groupId
            testWin.groupExpanded = !testWin.groupExpanded
        }
        onItemContextMenuRequested: function(index, _data, _x, _y) {
            testWin.rightClickIndex = index
        }
        onGroupContextMenuRequested: function(groupId, _data, _x, _y) {
            testWin.rightClickGroup = groupId
        }
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    win.requestActivate()
    assert QTest.qWaitForWindowActive(win)

    rail = win.findChild(QObject, "rail")
    assert rail is not None
    rail.forceActiveFocus()
    qapp.processEvents()

    # 展开态下 Down 从索引 0 跳过折叠组头 1 到达索引 2
    assert rail.property("currentIndex") == 0
    QTest.keyClick(win, Qt.Key.Key_Down)
    assert _wait_until(lambda: rail.property("currentIndex") == 2)

    # 折叠后，键盘导航跳过隐藏的子项 2、3 和普通分组头 4，直接落到 5
    win.setProperty("groupExpanded", False)
    rail.setProperty("currentIndex", 0)
    qapp.processEvents()
    QTest.keyClick(win, Qt.Key.Key_Down)
    assert _wait_until(lambda: rail.property("currentIndex") == 5)

    # 右键信号和分组点击折叠信号可直接触发
    rail.groupToggled.emit("status")
    assert _wait_until(lambda: win.property("toggledGroup") == "status")
    assert win.property("groupExpanded") is True

    rail.itemContextMenuRequested.emit(2, {}, 10, 10)
    rail.groupContextMenuRequested.emit("status", {}, 10, 10)
    assert _wait_until(lambda: win.property("rightClickIndex") == 2)
    assert _wait_until(lambda: win.property("rightClickGroup") == "status")
