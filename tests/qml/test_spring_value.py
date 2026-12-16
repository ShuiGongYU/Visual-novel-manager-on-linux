import pytest
from PySide6.QtCore import Q_ARG, QMetaObject, Qt
from PySide6.QtQml import QQmlComponent


def _create_spring(qml_engine, preset_expr: str):
    comp = QQmlComponent(qml_engine)
    qml = f"""
import QtQuick
import theme 1.0

SpringValue {{
    target: 0
    preset: {preset_expr}
}}
""".encode("utf-8")
    comp.setData(qml, "")
    assert comp.errors() == []
    obj = comp.create()
    assert obj is not None
    return comp, obj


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


def test_soft_converges_to_target(qml_engine):
    _comp, spring = _create_spring(qml_engine, "Motion.soft")
    spring.setProperty("target", 100.0)
    for _ in range(180):
        _step(spring, 1.0 / 60.0)
    assert spring.property("settled") is True
    assert spring.property("value") == pytest.approx(100.0, abs=1e-3)


def test_settle_overshoots_then_converges(qml_engine):
    _comp, spring = _create_spring(qml_engine, "Motion.settle")
    spring.setProperty("target", 100.0)
    max_val = 0.0
    for _ in range(240):
        _step(spring, 1.0 / 60.0)
        max_val = max(max_val, spring.property("value"))
    assert max_val > 100.0
    assert spring.property("settled") is True
    assert spring.property("value") == pytest.approx(100.0, abs=1e-3)


def test_fade_no_noticeable_overshoot(qml_engine):
    _comp, spring = _create_spring(qml_engine, "Motion.fade")
    spring.setProperty("target", 100.0)
    max_val = 0.0
    for _ in range(180):
        _step(spring, 1.0 / 60.0)
        max_val = max(max_val, spring.property("value"))
    assert max_val <= 101.0
    assert spring.property("settled") is True
    assert spring.property("value") == pytest.approx(100.0, abs=1e-3)


def test_jump_sets_immediately(qml_engine):
    _comp, spring = _create_spring(qml_engine, "Motion.soft")
    _jump(spring, 250.0)
    assert spring.property("target") == pytest.approx(250.0)
    assert spring.property("value") == pytest.approx(250.0)
    assert spring.property("velocity") == pytest.approx(0.0)
    assert spring.property("settled") is True
