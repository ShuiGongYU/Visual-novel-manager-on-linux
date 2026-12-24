import math
import time

import pytest
from PySide6.QtCore import QMetaObject, QObject, QPoint, Qt, Q_ARG
from PySide6.QtTest import QTest


def _wait_until(predicate, timeout_ms: int = 1200) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def test_lglass_morph_settled_matches_normal_glass_and_guards_bounds(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import components 1.0

Window {
    width: 400
    height: 300
    visible: true

    Rectangle { id: bg; anchors.fill: parent; color: "#ECECEC" }

    LGlass {
        objectName: "normalGlass"
        x: 40; y: 40; width: 160; height: 120
        sourceItem: bg
    }

    LGlass {
        objectName: "morphGlass"
        x: 40; y: 40; width: 160; height: 120
        sourceItem: bg
        morphEnabled: true
        morphHasNeck: true
        morphSourceRect: Qt.rect(0, -48, 100, 40)
        morphSourceRadius: 20
        morphProgress: 1.0
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    normal = win.findChild(QObject, "normalGlass")
    morph = win.findChild(QObject, "morphGlass")
    assert normal is not None and morph is not None

    # 静止状态（morphProgress == 1.0）与普通玻璃完全一致
    assert morph.property("_morphActive") is False
    assert morph.property("_morphNeckActive") is False
    assert _wait_until(lambda: morph.property("captureRect") == normal.property("captureRect"))

    # 进度超出 [0, 1] 或异常值时，尺寸/圆角/融合半径均有保护，无负值或 NaN
    for val in (-0.5, 1.35, float("nan"), float("inf")):
        morph.setProperty("morphProgress", val)
        qapp.processEvents()
        state = morph.property("_morphState")
        if hasattr(state, "toVariant"):
            state = state.toVariant()
        pr = state["panelRect"]
        assert pr.width() >= 1.0 and math.isfinite(pr.width())
        assert pr.height() >= 1.0 and math.isfinite(pr.height())
        assert state["panelRadius"] >= 0.0 and math.isfinite(state["panelRadius"])
        assert state["blend"] >= 0.0 and math.isfinite(state["blend"])


def test_lglass_morph_degrades_neck_in_perf_or_no_source(qapp, qml_create, qml_theme_controller):
    win = qml_create(
        """
import QtQuick
import components 1.0

Window {
    width: 400
    height: 300
    visible: true

    Rectangle { id: bg; anchors.fill: parent; color: "#ECECEC" }

    LGlass {
        objectName: "perfGlass"
        x: 40; y: 80; width: 160; height: 120
        sourceItem: bg
        morphEnabled: true
        morphHasNeck: true
        morphSourceRect: Qt.rect(0, -48, 100, 40)
        morphSourceRadius: 20
        morphProgress: 0.3
    }

    LGlass {
        objectName: "solidGlass"
        x: 220; y: 80; width: 160; height: 120
        morphEnabled: true
        morphHasNeck: true
        morphSourceRect: Qt.rect(0, -48, 100, 40)
        morphSourceRadius: 20
        morphProgress: 0.3
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    perf_glass = win.findChild(QObject, "perfGlass")
    solid_glass = win.findChild(QObject, "solidGlass")

    assert perf_glass.property("_morphNeckActive") is True
    assert solid_glass.property("_morphNeckActive") is False

    qml_theme_controller.set_performance_mode(True)
    qapp.processEvents()
    assert perf_glass.property("_morphNeckActive") is False

    qml_theme_controller.set_performance_mode(False)
    qml_theme_controller.set_reduce_transparency(True)
    qapp.processEvents()
    assert perf_glass.property("_morphNeckActive") is False


def test_lmenu_anchor_rect_and_no_stale_anchor_for_context_menu(qapp, qml_create):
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

        LButton {
            id: topBtn
            objectName: "topBtn"
            x: 24; y: 20; width: 96; height: 36
            text: "Sort"
        }

        Item {
            id: bigRow
            objectName: "bigRow"
            x: 20; y: 200; width: 400; height: 120
        }

        LMenu {
            id: menu
            objectName: "sharedMenu"
            sourceItem: canvas
            LMenuItem { text: "One" }
            LMenuItem { text: "Two" }
        }
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    btn = win.findChild(QObject, "topBtn")
    row = win.findChild(QObject, "bigRow")
    menu = win.findChild(QObject, "sharedMenu")
    droplet = menu.findChild(QObject, "menuDropletMorph")
    assert droplet is not None

    # 1. toggleAt：启用液颈，sourceRect 为真实按钮矩形（位于菜单上方 y < 0）
    QMetaObject.invokeMethod(
        menu,
        "toggleAt",
        Qt.ConnectionType.DirectConnection,
        Q_ARG("QVariant", btn),
        Q_ARG("QVariant", 0),
        Q_ARG("QVariant", 44),
    )
    assert _wait_until(lambda: bool(menu.property("opened")))
    assert droplet.property("neckActive") is True
    src = droplet.property("sourceRect")
    assert src.y() < 0
    assert abs(src.width() - 96) < 2
    assert abs(src.height() - 36) < 2

    # 2. 关闭后同一个实例改用 openAt（右键传入整行）：不残留按钮锚点，也不拿整行当触发源
    menu.close()
    assert _wait_until(lambda: not bool(menu.property("visible")), timeout_ms=1000)

    QMetaObject.invokeMethod(
        menu,
        "openAt",
        Qt.ConnectionType.DirectConnection,
        Q_ARG("QVariant", row),
        Q_ARG("QVariant", 120),
        Q_ARG("QVariant", 30),
    )
    assert _wait_until(lambda: bool(menu.property("opened")))
    assert droplet.property("neckActive") is False
    ctx_src = droplet.property("sourceRect")
    assert abs(ctx_src.width() - 16) < 1
    assert abs(ctx_src.height() - 16) < 1

    # 3. 关闭后直接调用 popup()：同样不残留锚点
    menu.close()
    assert _wait_until(lambda: not bool(menu.property("visible")), timeout_ms=1000)
    QMetaObject.invokeMethod(
        menu,
        "popup",
        Qt.ConnectionType.DirectConnection,
        Q_ARG("QQuickItem*", row),
        Q_ARG("double", 80.0),
        Q_ARG("double", 20.0),
    )
    assert _wait_until(lambda: bool(menu.property("opened")))
    assert droplet.property("neckActive") is False


def test_droplet_fast_reverse_and_reduce_motion(qapp, qml_create, qml_theme_controller):
    win = qml_create(
        """
import QtQuick
import components 1.0

Window {
    width: 600
    height: 400
    visible: true

    Item {
        id: canvas
        anchors.fill: parent

        LButton {
            id: btn
            x: 24; y: 20; width: 96; height: 36
            text: "Filter"
        }

        LPopover {
            id: pop
            objectName: "pop"
            parent: canvas
            anchorItem: btn
            sourceItem: canvas
            popupWidth: 200
            popupHeight: 160
        }
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    pop = win.findChild(QObject, "pop")
    droplet = pop.findChild(QObject, "popoverDropletMorph")
    assert droplet is not None

    # 1. 打开动画中途反向关闭：应从当前中间值平滑折返，不能瞬间跳回 0 或 1
    pop.open()
    QTest.qWait(80)
    mid_open = float(droplet.property("progress"))
    assert 0.0 < mid_open < 1.0
    pop.close()
    qapp.processEvents()
    after_reverse = float(droplet.property("progress"))
    assert abs(after_reverse - mid_open) < 0.25
    assert _wait_until(lambda: not bool(pop.property("visible")), timeout_ms=1200)

    # 2. reduceMotion 开启后直接到位
    qml_theme_controller.set_reduce_motion(True)
    pop.open()
    qapp.processEvents()
    assert droplet.property("progress") == pytest.approx(1.0)
    assert droplet.property("contentOpacity") == pytest.approx(1.0)
    pop.close()
    assert _wait_until(lambda: not bool(pop.property("visible")), timeout_ms=800)


def test_lcombobox_and_lpopover_above_anchor_rects(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import components 1.0

Window {
    width: 600
    height: 480
    visible: true

    Item {
        id: canvas
        anchors.fill: parent

        LComboBox {
            id: combo
            objectName: "combo"
            x: 30; y: 30; width: 160
            sourceItem: canvas
            model: ["A", "B", "C"]
        }

        LButton {
            id: bottomBtn
            x: 260; y: 400; width: 100; height: 36
            text: "Up"
        }

        LPopover {
            id: topPop
            objectName: "topPop"
            parent: canvas
            anchorItem: bottomBtn
            sourceItem: canvas
            preferredEdge: "top"
            popupWidth: 180
            popupHeight: 140
        }
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    combo = win.findChild(QObject, "combo")
    top_pop = win.findChild(QObject, "topPop")

    combo_popup = combo.findChild(QObject, "comboPopup")
    combo_droplet = combo_popup.findChild(QObject, "comboDropletMorph")
    combo_popup.open()
    assert _wait_until(lambda: bool(combo_popup.property("opened")))
    assert combo_droplet.property("neckActive") is True
    c_src = combo_droplet.property("sourceRect")
    assert c_src.y() < 0
    assert abs(c_src.width() - combo.width()) < 2

    top_droplet = top_pop.findChild(QObject, "popoverDropletMorph")
    top_pop.open()
    assert _wait_until(lambda: bool(top_pop.property("opened")))
    assert top_droplet.property("neckActive") is True
    t_src = top_droplet.property("sourceRect")
    # 面板在按钮上方时，按钮位于 LGlass 本地坐标系的下方（y > 0）
    assert t_src.y() > 0


def test_double_click_on_anchor_does_not_trigger_menu_item(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import components 1.0

Window {
    id: win
    property int triggered: 0
    width: 400
    height: 300
    visible: true

    LButton {
        id: btn
        objectName: "btn"
        x: 20
        y: 20
        text: "Sort"
        onClicked: menu.toggleAt(btn, 0, btn.height + 8)
    }
    LMenu {
        id: menu
        objectName: "menu"
        LMenuItem { text: "A"; onTriggered: win.triggered += 1 }
        LMenuItem { text: "B"; onTriggered: win.triggered += 1 }
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    pos = QPoint(45, 40)
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    assert win.property("triggered") == 0
