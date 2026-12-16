import pytest
from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QTest


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    # 轮询等待异步状态，避免固定等待时长导致的偶发失败
    elapsed = 0
    while elapsed < timeout_ms:
        if predicate():
            return True
        QTest.qWait(10)
        elapsed += 10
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


def test_lnavrail_lead_trail_and_targets(qapp, qml_create):
    rail = qml_create(
        """
import QtQuick
import components 1.0

LNavRail {
    width: 220
    model: [
        { text: "Item 0", icon: "play" },
        { text: "Item 1", icon: "settings" },
        { text: "Item 2", icon: "clock" }
    ]
    currentIndex: 0
}
"""
    )
    qapp.processEvents()
    top_spring = rail.findChild(QObject, "pillTopSpring")
    bottom_spring = rail.findChild(QObject, "pillBottomSpring")
    assert top_spring is not None
    assert bottom_spring is not None
    top0 = top_spring.property("target")
    bot0 = bottom_spring.property("target")

    # 向下移动：下沿用 lead (stiffness 620)，上沿用 trail (stiffness 190)
    rail.setProperty("currentIndex", 2)
    qapp.processEvents()
    assert bottom_spring.property("stiffness") == 620
    assert top_spring.property("stiffness") == 190
    assert top_spring.property("target") > top0
    assert bottom_spring.property("target") > bot0

    # 向上移动：上沿用 lead (620)，下沿用 trail (190)
    rail.setProperty("currentIndex", 0)
    qapp.processEvents()
    assert top_spring.property("stiffness") == 620
    assert bottom_spring.property("stiffness") == 190
    assert top_spring.property("target") == pytest.approx(top0)
    assert bottom_spring.property("target") == pytest.approx(bot0)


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
    assert _wait_until(lambda: layer0.property("opacity") == pytest.approx(1.0) and layer1.property("opacity") == pytest.approx(0.0))


def test_lnavrail_keyboard_navigation(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import components 1.0

Window {
    width: 300
    height: 300
    visible: true

    LNavRail {
        objectName: "rail"
        focus: true
        model: [
            { text: "A", icon: "play" },
            { text: "B", icon: "settings" },
            { text: "C", icon: "clock" }
        ]
    }
}
"""
    )
    win.requestActivate()
    assert QTest.qWaitForWindowActive(win)
    rail = win.findChild(QObject, "rail")
    assert rail is not None
    rail.forceActiveFocus()
    qapp.processEvents()
    assert rail.property("currentIndex") == 0

    QTest.keyClick(win, Qt.Key.Key_Down)
    qapp.processEvents()
    assert rail.property("currentIndex") == 1

    QTest.keyClick(win, Qt.Key.Key_Up)
    qapp.processEvents()
    assert rail.property("currentIndex") == 0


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
        title: "测试抽屉"
    }
}
"""
    )
    win.requestActivate()
    # Esc 需要弹层持有活动焦点，必须等窗口真正激活
    assert QTest.qWaitForWindowActive(win)
    drawer = win.findChild(QObject, "drawer")
    assert drawer is not None
    drawer.open()
    assert _wait_until(lambda: drawer.property("opened") is True)

    QTest.keyClick(win, Qt.Key.Key_Escape)
    assert _wait_until(lambda: drawer.property("opened") is False)
