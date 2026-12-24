import re
from pathlib import Path

import pytest
from PySide6.QtCore import Q_ARG, QMetaObject, Qt


def _create_spring(qml_create, preset_expr: str):
    return qml_create(
        f"""
import QtQuick
import theme 1.0

SpringValue {{
    target: 0
    preset: {preset_expr}
}}
"""
    )


def _step(spring, dt: float) -> None:
    QMetaObject.invokeMethod(
        spring,
        "step",
        Qt.ConnectionType.DirectConnection,
        Q_ARG("QVariant", dt),
    )


def _jump(spring, value: float) -> None:
    QMetaObject.invokeMethod(
        spring,
        "jump",
        Qt.ConnectionType.DirectConnection,
        Q_ARG("QVariant", value),
    )


def _retarget(spring, new_target: float, new_velocity: float) -> None:
    QMetaObject.invokeMethod(
        spring,
        "retarget",
        Qt.ConnectionType.DirectConnection,
        Q_ARG("QVariant", new_target),
        Q_ARG("QVariant", new_velocity),
    )


def test_standard_converges_without_overshoot(qml_create):
    spring = _create_spring(qml_create, "Motion.standard")
    spring.setProperty("target", 100.0)
    max_val = 0.0
    for _ in range(240):
        _step(spring, 1.0 / 60.0)
        max_val = max(max_val, spring.property("value"))
    assert max_val <= 100.05
    assert spring.property("settled") is True
    assert spring.property("value") == pytest.approx(100.0, abs=1e-3)


def test_momentum_overshoots_then_converges(qml_create):
    spring = _create_spring(qml_create, "Motion.momentum")
    spring.setProperty("target", 100.0)
    max_val = 0.0
    for _ in range(240):
        _step(spring, 1.0 / 60.0)
        max_val = max(max_val, spring.property("value"))
    assert max_val > 100.0
    assert spring.property("settled") is True
    assert spring.property("value") == pytest.approx(100.0, abs=1e-3)


def test_smaller_response_converges_faster(qml_create):
    fast = _create_spring(qml_create, "Motion.quick")
    slow = _create_spring(qml_create, "Motion.standard")
    fast.setProperty("target", 100.0)
    slow.setProperty("target", 100.0)
    for _ in range(12):
        _step(fast, 1.0 / 60.0)
        _step(slow, 1.0 / 60.0)
    assert fast.property("value") > slow.property("value")


def test_retarget_preserves_velocity(qml_create):
    spring = _create_spring(qml_create, "Motion.standard")
    _jump(spring, 50.0)
    _retarget(spring, 200.0, 500.0)
    assert spring.property("target") == pytest.approx(200.0)
    assert spring.property("velocity") == pytest.approx(500.0)
    _step(spring, 1.0 / 60.0)
    assert spring.property("value") > 50.0


def test_motion_project_and_rubberband(qml_create):
    helper = qml_create(
        """
import QtQuick
import theme 1.0

QtObject {
    readonly property real proj1000: Motion.project(1000)
    readonly property real projNeg500: Motion.project(-500)
    readonly property real rb100: Motion.rubberband(100, 200)
    readonly property real rbZeroDim: Motion.rubberband(100, 0)
}
"""
    )
    assert helper.property("proj1000") == pytest.approx(499.0, rel=1e-4)
    assert helper.property("projNeg500") == pytest.approx(-249.5, rel=1e-4)
    expected_rb = (100.0 * 200.0 * 0.55) / (200.0 + 0.55 * 100.0)
    assert helper.property("rb100") == pytest.approx(expected_rb, rel=1e-4)
    assert helper.property("rbZeroDim") == pytest.approx(0.0)


def test_settle_on_load_starts_at_target_then_animates(qml_create):
    spring = qml_create(
        """
import QtQuick
import theme 1.0

SpringValue {
    property bool on: true
    preset: Motion.fade
    settleOnLoad: true
    target: on ? 1 : 0
}
"""
    )
    assert spring.property("value") == 1.0
    spring.setProperty("on", False)
    assert spring.property("target") == 0.0
    assert spring.property("value") > 0.5


def test_snap_keeps_target_binding(qml_create):
    spring = qml_create(
        """
import QtQuick
import theme 1.0

SpringValue {
    property bool on: false
    target: on ? 1 : 0
}
"""
    )
    QMetaObject.invokeMethod(spring, "snap", Qt.ConnectionType.DirectConnection, Q_ARG("QVariant", 0.5))
    assert spring.property("value") == 0.5
    spring.setProperty("on", True)
    assert spring.property("target") == 1.0


def test_reduce_motion_mid_animation_settles(qml_create, qml_theme_controller):
    qml_theme_controller.set_reduce_motion(False)
    spring = _create_spring(qml_create, "Motion.fade")
    spring.setProperty("target", 1.0)
    try:
        qml_theme_controller.set_reduce_motion(True)
        assert spring.property("value") == 1.0
        QMetaObject.invokeMethod(spring, "snap", Qt.ConnectionType.DirectConnection, Q_ARG("QVariant", 0.0))
        assert spring.property("value") == 1.0
    finally:
        qml_theme_controller.set_reduce_motion(False)


def test_glass_presets_overshoot(qml_create):
    for name in ("press", "hoverX", "hoverY", "lens"):
        spring = _create_spring(qml_create, f"Motion.{name}")
        spring.setProperty("target", 1.0)
        peak = 0.0
        for _ in range(240):
            _step(spring, 1.0 / 60.0)
            peak = max(peak, spring.property("value"))
        assert peak > 1.01, name
        assert spring.property("value") == pytest.approx(1.0, abs=1e-3)


@pytest.mark.parametrize("singleton", ["Motion", "Theme"])
def test_referenced_tokens_are_defined(singleton):
    # QML 引用未定义的令牌只得到 undefined，不会报错
    qml_dir = Path(__file__).resolve().parents[2] / "vnmanager" / "qml"
    source = (qml_dir / "theme" / f"{singleton}.qml").read_text(encoding="utf-8")
    defined = set(re.findall(r"(?:property \w+|property alias|function) (\w+)", source))
    used = set()
    for path in qml_dir.rglob("*.qml"):
        used |= set(re.findall(rf"(?<![\w.]){singleton}\.([a-zA-Z_]\w*)", path.read_text(encoding="utf-8")))
    assert used - defined == set()


@pytest.mark.parametrize(
    "preset",
    ["Motion.standard", "Motion.quick", "Motion.dropletOpen", "Motion.press", "Motion.hoverX", "Motion.hoverY"],
)
def test_pixel_spring_stops_early_without_visible_jump(qml_create, preset):
    spring = qml_create(
        f"""
import QtQuick
import theme 1.0

SpringValue {{
    epsilon: Motion.pixelEpsilon
    preset: {preset}
}}
"""
    )
    spring.setProperty("target", 200.0)
    previous = 0.0
    frames = 0
    while not spring.property("settled") and frames < 240:
        previous = spring.property("value")
        _step(spring, 1.0 / 60.0)
        frames += 1

    assert spring.property("settled") is True
    assert spring.property("value") == 200.0
    # 停下的那一帧位移不可察觉
    assert abs(200.0 - previous) < 0.2


def test_standard_pixel_spring_settles_within_a_second(qml_create):
    spring = qml_create(
        """
import QtQuick
import theme 1.0

SpringValue { epsilon: Motion.pixelEpsilon }
"""
    )
    spring.setProperty("target", 200.0)
    for _ in range(54):
        _step(spring, 1.0 / 60.0)
    assert spring.property("settled") is True
