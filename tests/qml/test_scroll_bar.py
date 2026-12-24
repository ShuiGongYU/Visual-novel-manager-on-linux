import pytest
from PySide6.QtCore import QObject, QPoint, QUrl
from PySide6.QtQml import QQmlComponent
from PySide6.QtTest import QTest

QML = b"""
import QtQuick
import QtQuick.Window
import QtQuick.Controls.Basic
import components 1.0

Window {
    width: 200
    height: 200
    visible: true
    ListView {
        objectName: "list"
        anchors.fill: parent
        property int rows: 2
        model: rows
        delegate: Item { width: 200; height: 40 }
        ScrollBar.vertical: LScrollBar { objectName: "bar"; hoverEnabled: true }
    }
}
"""


@pytest.mark.parametrize(("rows", "shown"), [(2, False), (50, True)])
def test_scroll_bar_only_appears_on_hover_when_scrollable(qapp, qml_engine, rows, shown):
    component = QQmlComponent(qml_engine)
    component.setData(QML, QUrl())
    win = component.create()
    assert win is not None, component.errorString()
    try:
        assert QTest.qWaitForWindowExposed(win)
        win.findChild(QObject, "list").setProperty("rows", rows)
        QTest.qWait(100)
        for y in range(20, 26):
            QTest.mouseMove(win, QPoint(196, y))
            QTest.qWait(20)
        QTest.qWait(1000)
        bar = win.findChild(QObject, "bar")
        assert bar.property("hovered") is True
        assert (bar.property("contentItem").property("opacity") > 0.9) is shown
    finally:
        win.close()
        win.deleteLater()
