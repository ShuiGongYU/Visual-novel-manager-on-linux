from pathlib import Path
import time

import pytest
from PySide6.QtCore import Q_ARG, QMetaObject, QObject, QPointF, Qt
from PySide6.QtTest import QTest

QML_DIR = Path(__file__).resolve().parents[2] / "vnmanager" / "qml"


def _step_spring(spring: QObject, dt: float) -> None:
    QMetaObject.invokeMethod(
        spring,
        "step",
        Qt.ConnectionType.DirectConnection,
        Q_ARG("QVariant", dt),
    )


def _wait_until(predicate, timeout_ms: int = 1000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _find_item(root: QObject, object_name: str):
    if root.objectName() == object_name:
        return root
    children = list(root.children())
    if hasattr(root, "childItems"):
        children.extend(root.childItems())
    seen = set()
    for ch in children:
        cid = id(ch)
        if cid in seen:
            continue
        seen.add(cid)
        found = _find_item(ch, object_name)
        if found is not None:
            return found
    return None


def test_lcheckbox_stroke_fill_and_tristate_springs(qapp, qml_create):
    cb = qml_create(
        """
import QtQuick
import components 1.0

LCheckBox {
    tristate: true
    checkState: Qt.Unchecked
    text: "Option"
}
"""
    )
    qapp.processEvents()
    fill_spring = cb.findChild(QObject, "fillSpring")
    stroke_spring = cb.findChild(QObject, "checkStrokeSpring")
    partial_spring = cb.findChild(QObject, "partialSpring")

    assert fill_spring is not None
    assert stroke_spring is not None
    assert partial_spring is not None
    # 首次创建直接落位，不播动画
    assert fill_spring.property("settled") is True
    assert fill_spring.property("value") == pytest.approx(0.0)

    cb.setProperty("checkState", Qt.CheckState.Checked)
    qapp.processEvents()
    # 切换后经过中间态且底色允许轻微回弹
    seen_fill_mid = False
    seen_stroke_mid = False
    max_fill = 0.0
    for _ in range(40):
        _step_spring(fill_spring, 1.0 / 60.0)
        _step_spring(stroke_spring, 1.0 / 60.0)
        fv = fill_spring.property("value")
        sv = stroke_spring.property("value")
        max_fill = max(max_fill, fv)
        if 0.05 < fv < 0.95:
            seen_fill_mid = True
        if 0.05 < sv < 0.95:
            seen_stroke_mid = True
    assert seen_fill_mid
    assert seen_stroke_mid
    assert max_fill > 1.0

    # 切到部分选中：底色保持填充不闪，对钩收回、横线伸出
    cb.setProperty("checkState", Qt.CheckState.PartiallyChecked)
    qapp.processEvents()
    assert fill_spring.property("target") == pytest.approx(1.0)
    assert stroke_spring.property("target") == pytest.approx(0.0)
    assert partial_spring.property("target") == pytest.approx(1.0)
    seen_partial_mid = False
    for _ in range(25):
        _step_spring(stroke_spring, 1.0 / 60.0)
        _step_spring(partial_spring, 1.0 / 60.0)
        pv = partial_spring.property("value")
        if 0.05 < pv < 0.95:
            seen_partial_mid = True
    assert seen_partial_mid


def test_app_settings_toggle_env_preserves_checkbox_delegate(qapp, qml_create, shell_fakes):
    settings = shell_fakes["app_settings"]
    env_vars = settings.globalEnvVars
    assert len(env_vars) >= 3
    first_id = env_vars[0]["id"]
    initial_checked = bool(settings.globalEnvStates[first_id])

    vars_changed_count = 0
    states_changed_count = 0
    settings.globalEnvVarsChanged.connect(lambda: nonlocal_inc_vars())
    settings.globalEnvStatesChanged.connect(lambda: nonlocal_inc_states())

    def nonlocal_inc_vars():
        nonlocal vars_changed_count
        vars_changed_count += 1

    def nonlocal_inc_states():
        nonlocal states_changed_count
        states_changed_count += 1

    win = qml_create(
        f"""
import QtQuick
import QtQuick.Controls.Basic

ApplicationWindow {{
    width: 900
    height: 700
    visible: true
    Loader {{
        anchors.fill: parent
        source: "{(QML_DIR / "pages" / "settings" / "GeneralPage.qml").as_uri()}"
    }}
}}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    qapp.processEvents()

    cb_before = _find_item(win, f"envCheckBox_{first_id}")
    assert cb_before is not None
    assert bool(cb_before.property("checked")) == initial_checked

    settings.setGlobalEnv(first_id, not initial_checked)
    qapp.processEvents()

    cb_after = _find_item(win, f"envCheckBox_{first_id}")
    assert cb_after is cb_before
    assert bool(cb_after.property("checked")) == (not initial_checked)
    assert vars_changed_count == 0
    assert states_changed_count == 1

    # 恢复原值
    settings.setGlobalEnv(first_id, initial_checked)
    qapp.processEvents()


def test_general_page_env_collapsible_and_focus_guard(qapp, qml_create, shell_fakes):
    settings = shell_fakes["app_settings"]
    env_vars = settings.globalEnvVars
    assert len(env_vars) > 2
    extra_id = env_vars[2]["id"]

    win = qml_create(
        f"""
import QtQuick
import QtQuick.Controls.Basic

ApplicationWindow {{
    width: 900
    height: 700
    visible: true
    Loader {{
        anchors.fill: parent
        source: "{(QML_DIR / "pages" / "settings" / "GeneralPage.qml").as_uri()}"
    }}
}}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    qapp.processEvents()

    collapsible = _find_item(win, "envCollapsible")
    toggle_btn = _find_item(win, "envShowMoreButton")
    extra_cb = _find_item(win, f"envCheckBox_{extra_id}")
    assert collapsible is not None
    assert toggle_btn is not None
    assert extra_cb is not None

    # 收起态隐藏项不可聚焦、不可响应点击
    collapsed_h = collapsible.property("implicitHeight")
    expanded_h = collapsible.property("expandedHeight")
    first_cb = _find_item(win, f"envCheckBox_{env_vars[0]['id']}")
    assert collapsed_h == pytest.approx(first_cb.property("height"))
    assert expanded_h > collapsed_h + 1
    assert extra_cb.property("enabled") is False
    assert extra_cb.property("focusPolicy") == Qt.FocusPolicy.NoFocus

    # 展开后高度经过中间态并启用隐藏项
    QMetaObject.invokeMethod(toggle_btn, "clicked")
    heights = []
    for _ in range(30):
        qapp.processEvents()
        heights.append(collapsible.property("implicitHeight"))
        QTest.qWait(16)
    assert any(collapsed_h + 1 < h < expanded_h - 1 for h in heights)
    assert extra_cb.property("enabled") is True
    assert extra_cb.property("focusPolicy") == Qt.FocusPolicy.StrongFocus


def test_collapsible_reverses_mid_flight_and_respects_reduce_motion(qapp, qml_create, qml_theme_controller):
    item = qml_create(
        """
import QtQuick
import components 1.0

LCollapsible {
    width: 240
    expanded: false
    collapsedHeight: 20

    Rectangle {
        width: 240
        height: 120
    }
}
"""
    )
    qapp.processEvents()
    spring = next(c for c in item.children() if c.metaObject().className().startswith("SpringValue"))
    # 首次加载直接到位
    assert item.property("implicitHeight") == pytest.approx(20.0)
    assert spring.property("settled") is True

    item.setProperty("expanded", True)
    qapp.processEvents()
    for _ in range(6):
        _step_spring(spring, 1.0 / 60.0)
    mid_h = item.property("implicitHeight")
    assert 25.0 < mid_h < 115.0

    # 中途反向从当前位置折返，不重置为 120
    item.setProperty("expanded", False)
    qapp.processEvents()
    assert item.property("implicitHeight") == pytest.approx(mid_h, abs=0.5)
    assert spring.property("target") == pytest.approx(20.0)

    # reduceMotion 下直接到位
    qml_theme_controller.set_reduce_motion(True)
    item.setProperty("expanded", True)
    qapp.processEvents()
    assert item.property("implicitHeight") == pytest.approx(120.0)
    assert spring.property("settled") is True
    qml_theme_controller.set_reduce_motion(False)


def test_ltooltip_right_placement_no_overlap_and_single_active(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    width: 640
    height: 300
    visible: true

    Column {
        x: 20
        y: 60
        spacing: 8

        Item {
            id: row1
            objectName: "row1"
            width: 120
            height: 24
            LToolTip {
                id: tip1
                objectName: "tip1"
                placement: "right"
                text: "FOO=1"
            }
        }
        Item {
            id: row2
            objectName: "row2"
            width: 120
            height: 24
            LToolTip {
                id: tip2
                objectName: "tip2"
                placement: "right"
                text: "BAR=2"
            }
        }
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    qapp.processEvents()

    row1 = win.findChild(QObject, "row1")
    row2 = win.findChild(QObject, "row2")
    tip1 = win.findChild(QObject, "tip1")
    tip2 = win.findChild(QObject, "tip2")

    QMetaObject.invokeMethod(tip1, "open")
    assert _wait_until(lambda: bool(tip1.property("visible")))
    qapp.processEvents()

    # 右侧定位：不遮挡上一行/当前行/下一行
    tip1_x = tip1.property("x")
    assert tip1_x >= row1.property("width")

    # 快速切到第二行：旧提示立即关闭，不能叠加
    QMetaObject.invokeMethod(tip2, "open")
    qapp.processEvents()
    assert bool(tip1.property("visible")) is False
    assert bool(tip2.property("visible")) is True
    assert tip2.property("x") >= row2.property("width")


def test_sidebar_group_collapsible_destroys_delegates_when_collapsed(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    id: win
    width: 320
    height: 400
    visible: true
    property bool expanded: true
    property var items: ["A", "B", "C", "D"]

    LCollapsible {
        id: col
        objectName: "groupCol"
        width: 280
        expanded: win.expanded
        collapsedHeight: 0
        readonly property bool keepLoaded: win.expanded || col.contentActive

        Column {
            width: parent.width
            Repeater {
                id: rep
                objectName: "groupRep"
                model: col.keepLoaded ? win.items : []
                Item {
                    width: 200
                    height: 28
                }
            }
        }
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    col = _find_item(win, "groupCol")
    rep = _find_item(win, "groupRep")
    assert col is not None and rep is not None
    assert rep.property("count") == 4

    win.setProperty("expanded", False)
    assert _wait_until(lambda: rep.property("count") == 0, timeout_ms=1500)
    assert col.property("implicitHeight") == pytest.approx(0.0, abs=0.6)



def test_collapsible_content_change_does_not_animate(qapp, qml_create):
    item = qml_create(
        """
import QtQuick
import components 1.0

LCollapsible {
    property real bodyHeight: 120
    width: 240
    expanded: true

    Rectangle { width: 240; height: parent.parent.parent.bodyHeight }
}
"""
    )
    qapp.processEvents()
    item.setProperty("bodyHeight", 200)
    qapp.processEvents()
    assert item.property("implicitHeight") == pytest.approx(200.0)


def test_tooltip_stays_clear_of_same_row_neighbour(qapp, qml_create):
    win = qml_create(
        """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    width: 700
    height: 200
    visible: true

    Item {
        x: 250
        y: 80
        Item {
            id: first
            width: 100
            height: 24
            LToolTip { objectName: "shortTip"; placement: "right"; text: "A=1" }
            LToolTip { objectName: "longTip"; placement: "right"; text: "LONG_VARIABLE_NAME=1" }
        }
        Item { x: 190; width: 100; height: 24 }
    }
}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    for name, on_right in (("shortTip", True), ("longTip", False)):
        tip = win.findChild(QObject, name)
        tip.setProperty("visible", True)
        qapp.processEvents()
        left, right = tip.property("x"), tip.property("x") + tip.property("width")
        if on_right:
            assert left >= 100 and right <= 190
        else:
            assert right <= 0


def test_env_manager_row_edit_keeps_rows_and_updates_states(shell_fakes):
    vm = shell_fakes["env_var_manager"]
    vm.openFor("")
    rebuilds = []
    vm.rowsChanged.connect(lambda: rebuilds.append(1))
    before = bool(vm.rowStates["0"]["global"])
    vm.setField(0, "global", not before)
    assert rebuilds == []
    assert bool(vm.rowStates["0"]["global"]) is not before
