import pytest
from PySide6.QtCore import Q_ARG, QMetaObject, QObject, Qt


def test_ldate_reel_leap_year_and_clamp(qapp, qml_create):
    reel = qml_create(
        """
import QtQuick
import components 1.0

LDateReel {
    mode: "date"
    minYear: 2020
    maxYear: 2030
    selectedYear: 2024
    selectedMonth: 2
    selectedDay: 29
}
"""
    )
    qapp.processEvents()

    assert QMetaObject.invokeMethod(
        reel, "isLeapYear", Qt.ConnectionType.DirectConnection, Q_ARG("QVariant", 2024)
    ) is not None

    feb_2024 = reel.daysInMonth(2024, 2)
    feb_2023 = reel.daysInMonth(2023, 2)
    feb_2000 = reel.daysInMonth(2000, 2)
    feb_1900 = reel.daysInMonth(1900, 2)
    apr_days = reel.daysInMonth(2026, 4)

    assert feb_2024 == 29
    assert feb_2023 == 28
    assert feb_2000 == 29
    assert feb_1900 == 28
    assert apr_days == 30

    # 从闰年 2 月 29 日切到平年应自动夹紧到 28 日
    reel.setDate(2025, 2, 29)
    qapp.processEvents()
    assert reel.property("selectedYear") == 2025
    assert reel.property("selectedMonth") == 2
    assert reel.property("selectedDay") == 28


def test_ldock_current_id_and_indicator_target(qapp, qml_create):
    dock = qml_create(
        """
import QtQuick
import components 1.0

LDock {
    currentId: "library"
    model: [
        { id: "library", title: "Library", icon: "gamepad-2" },
        { id: "prefixes", title: "Prefixes", icon: "layers" },
        { id: "settings", title: "Settings", icon: "settings" }
    ]
}
"""
    )
    qapp.processEvents()
    spring = dock.findChild(QObject, "indicatorSpring")
    assert spring is not None
    x0 = spring.property("target")

    dock.setProperty("currentId", "settings")
    qapp.processEvents()
    assert spring.property("target") > x0


def test_lslide_to_confirm_signal_and_reset(qapp, qml_create):
    host = qml_create(
        """
import QtQuick
import components 1.0

Item {
    width: 320
    height: 60
    property int count: 0

    LSlideToConfirm {
        id: slide
        objectName: "slide"
        anchors.fill: parent
        text: "Confirm"
        onConfirmed: hostCount()
    }

    function hostCount() {
        count += 1
    }
}
"""
    )
    qapp.processEvents()
    slide = host.findChild(QObject, "slide")
    assert slide is not None
    assert slide.property("phase") == "idle"

    slide._triggerConfirm()
    qapp.processEvents()
    assert host.property("count") == 1
    assert slide.property("phase") == "busy"

    slide.finish()
    qapp.processEvents()
    assert slide.property("phase") == "done"

    slide.reset()
    qapp.processEvents()
    assert slide.property("phase") == "idle"
