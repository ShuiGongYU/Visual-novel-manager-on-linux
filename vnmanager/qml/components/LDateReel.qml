import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 滚轮式日期/范围选择器：支持预设范围（mode: "range"）与年月日三列（mode: "date"），甩动使用 Motion.project 投影吸附
Control {
    id: root

    // "range" | "date"
    property string mode: "range"
    // range 模式数据与选中项
    property var options: [qsTr("Today"), qsTr("Last 3 days"), qsTr("Last 7 days"), qsTr("Last 30 days"), qsTr("Last 90 days"), qsTr("This year"), qsTr("All time")]
    property int currentIndex: 2
    // date 模式范围与选中日期
    property int minYear: 2000
    property int maxYear: 2035
    property int selectedYear: 2026
    property int selectedMonth: 1
    property int selectedDay: 1
    readonly property date selectedDate: new Date(selectedYear, selectedMonth - 1, clampDay(selectedYear, selectedMonth, selectedDay))

    signal selected(int index)
    signal changed()

    function isLeapYear(year) {
        return (year % 4 === 0 && year % 100 !== 0) || (year % 400 === 0)
    }

    function daysInMonth(year, month) {
        var m = Math.max(1, Math.min(12, Math.round(month)))
        if (m === 2)
            return isLeapYear(Math.round(year)) ? 29 : 28
        if (m === 4 || m === 6 || m === 9 || m === 11)
            return 30
        return 31
    }

    function clampDay(year, month, day) {
        var maxD = daysInMonth(year, month)
        return Math.max(1, Math.min(maxD, Math.round(day)))
    }

    function setDate(year, month, day) {
        var y = Math.max(minYear, Math.min(maxYear, Math.round(year)))
        var m = Math.max(1, Math.min(12, Math.round(month)))
        var d = clampDay(y, m, day)
        var diff = (y !== selectedYear || m !== selectedMonth || d !== selectedDay)
        selectedYear = y
        selectedMonth = m
        selectedDay = d
        if (diff)
            changed()
    }

    function _numberOptions(start, end, padTwo) {
        var arr = []
        for (var i = start; i <= end; ++i) {
            arr.push(padTwo && i < 10 ? ("0" + i) : String(i))
        }
        return arr
    }

    readonly property var _yearOptions: _numberOptions(minYear, maxYear, false)
    readonly property var _monthOptions: _numberOptions(1, 12, true)
    readonly property var _dayOptions: _numberOptions(1, daysInMonth(selectedYear, selectedMonth), true)

    onSelectedYearChanged: {
        var clamped = clampDay(selectedYear, selectedMonth, selectedDay)
        if (clamped !== selectedDay)
            selectedDay = clamped
    }
    onSelectedMonthChanged: {
        var clamped = clampDay(selectedYear, selectedMonth, selectedDay)
        if (clamped !== selectedDay)
            selectedDay = clamped
    }

    component ReelColumn: Item {
        id: col
        property var items: []
        property int index: 0
        property bool numericText: false
        signal indexCommitted(int newIndex)

        implicitHeight: Theme.dateReelRowHeight * Theme.dateReelVisibleRows
        readonly property real rowH: Theme.dateReelRowHeight
        property bool _dragging: false
        property real _lastY: 0
        property real _lastT: 0
        property real _velocityPx: 0

        SpringValue {
            id: offsetSpring
            preset: col._dragging ? Motion.track : Motion.standard
            settleOnLoad: true
            target: col.index
        }

        onIndexChanged: {
            if (!_dragging)
                offsetSpring.target = index
        }

        Item {
            id: viewport
            anchors.fill: parent
            clip: true

            Repeater {
                model: col.items
                delegate: Item {
                    required property var modelData
                    required property int index

                    readonly property real delta: index - offsetSpring.value
                    readonly property real absD: Math.abs(delta)
                    readonly property bool isCurrent: Math.round(offsetSpring.value) === index

                    visible: absD < 3.4
                    anchors.left: parent.left
                    anchors.right: parent.right
                    height: col.rowH
                    y: (viewport.height - height) / 2 + delta * (col.rowH * 0.90)
                    opacity: Motion.reduceMotion ? (isCurrent ? 1.0 : 0.45) : Math.max(0.0, 1.0 - absD * 0.30)
                    scale: Motion.reduceMotion ? 1.0 : Math.max(0.78, 1.0 - absD * 0.08)

                    transform: Rotation {
                        origin.x: width / 2
                        origin.y: height / 2
                        axis { x: 1; y: 0; z: 0 }
                        angle: Motion.reduceMotion ? 0 : Math.max(-68, Math.min(68, delta * 20.0))
                    }

                    Text {
                        anchors.centerIn: parent
                        text: String(modelData)
                        font: isCurrent
                            ? (col.numericText ? Theme.numeric : Theme.headline)
                            : (col.numericText ? Theme.numeric : Theme.body)
                        color: isCurrent ? Theme.label : Theme.secondaryLabel
                    }
                }
            }
        }

        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.SizeVerCursor
            onPressed: (m) => {
                root.forceActiveFocus()
                col._dragging = true
                col._lastY = m.y
                col._lastT = Date.now()
                col._velocityPx = 0
            }
            onPositionChanged: (m) => {
                if (!col._dragging)
                    return
                var now = Date.now()
                var dt = Math.max(0.008, (now - col._lastT) / 1000.0)
                var dy = col._lastY - m.y
                var raw = offsetSpring.target + dy / col.rowH
                var maxIdx = Math.max(0, col.items.length - 1)
                if (raw < 0)
                    raw = -Motion.rubberband(-raw, maxIdx > 0 ? 1.2 : 0.5)
                else if (raw > maxIdx)
                    raw = maxIdx + Motion.rubberband(raw - maxIdx, 1.2)
                offsetSpring.target = raw
                col._velocityPx = dy / dt
                col._lastY = m.y
                col._lastT = now
            }
            onReleased: {
                col._dragging = false
                var maxIdx = Math.max(0, col.items.length - 1)
                var projectedIdx = Motion.reduceMotion
                    ? Math.round(offsetSpring.target)
                    : Math.round(offsetSpring.target + Motion.project(col._velocityPx) / col.rowH)
                var next = Math.max(0, Math.min(maxIdx, projectedIdx))
                col.index = next
                offsetSpring.target = next
                col.indexCommitted(next)
            }
            onCanceled: {
                col._dragging = false
                offsetSpring.target = col.index
            }
            onWheel: (w) => {
                var maxIdx = Math.max(0, col.items.length - 1)
                var step = w.angleDelta.y > 0 ? -1 : 1
                var next = Math.max(0, Math.min(maxIdx, col.index + step))
                if (next !== col.index) {
                    col.index = next
                    col.indexCommitted(next)
                }
            }
        }
    }

    focusPolicy: Qt.StrongFocus
    implicitWidth: mode === "date" ? Theme.space3xl * 8 : Theme.space3xl * 6 + Theme.spaceSm
    implicitHeight: Theme.dateReelRowHeight * Theme.dateReelVisibleRows
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    Keys.onUpPressed: {
        if (mode === "range") {
            var prev = Math.max(0, currentIndex - 1)
            if (prev !== currentIndex) {
                currentIndex = prev
                selected(prev)
                changed()
            }
        } else {
            setDate(selectedYear, selectedMonth, Math.max(1, selectedDay - 1))
        }
    }
    Keys.onDownPressed: {
        if (mode === "range") {
            var next = Math.min(Math.max(0, options.length - 1), currentIndex + 1)
            if (next !== currentIndex) {
                currentIndex = next
                selected(next)
                changed()
            }
        } else {
            setDate(selectedYear, selectedMonth, Math.min(daysInMonth(selectedYear, selectedMonth), selectedDay + 1))
        }
    }

    contentItem: Item {
        // 中间选中带为平涂色带（明确非玻璃）
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            height: Theme.dateReelRowHeight
            radius: Theme.radiusControl
            color: Theme.reelBand
            border.width: root.visualFocus ? Theme.focusRingWidth : 0
            border.color: Theme.focusRing
        }

        ReelColumn {
            anchors.fill: parent
            visible: root.mode === "range"
            items: root.options
            index: root.currentIndex
            onIndexCommitted: (idx) => {
                root.currentIndex = idx
                root.selected(idx)
                root.changed()
            }
        }

        Row {
            anchors.fill: parent
            visible: root.mode === "date"
            spacing: Theme.spaceXs

            ReelColumn {
                width: parent.width * 0.44
                height: parent.height
                items: root._yearOptions
                index: Math.max(0, root.selectedYear - root.minYear)
                numericText: true
                onIndexCommitted: (idx) => root.setDate(root.minYear + idx, root.selectedMonth, root.selectedDay)
            }

            ReelColumn {
                width: parent.width * 0.28 - Theme.spaceXs
                height: parent.height
                items: root._monthOptions
                index: Math.max(0, root.selectedMonth - 1)
                numericText: true
                onIndexCommitted: (idx) => root.setDate(root.selectedYear, idx + 1, root.selectedDay)
            }

            ReelColumn {
                width: parent.width * 0.28 - Theme.spaceXs
                height: parent.height
                items: root._dayOptions
                index: Math.max(0, root.selectedDay - 1)
                numericText: true
                onIndexCommitted: (idx) => root.setDate(root.selectedYear, root.selectedMonth, idx + 1)
            }
        }
    }
}
