import QtQuick
import QtQuick.Layouts
import theme 1.0
import components 1.0

// 53 周游玩日历热力图：单处理器按坐标命中格子，避免创建大量 MouseArea
Item {
    id: root

    property var cells: []
    property var months: []
    property var weekdayLabels: []
    property Item backdropSource: null

    signal cellActivated(int cellIndex, rect cellRect)

    readonly property int _weeks: Math.ceil(cells.length / _rows)
    readonly property int _rows: 7
    readonly property real _gap: Theme.statsHeatmapGap
    readonly property real _gridWidth: Math.max(0, width - Theme.statsHeatmapRowLabelWidth - Theme.spaceXs)
    readonly property real _cellSize: Math.max(4, Math.floor((_gridWidth - (_weeks - 1) * _gap) / _weeks))
    readonly property real _gridTotalH: _rows * _cellSize + (_rows - 1) * _gap

    property int _hoveredIndex: -1
    readonly property var _hoveredCell: (_hoveredIndex >= 0 && _hoveredIndex < cells.length) ? cells[_hoveredIndex] : null
    readonly property string _hoveredTip: (_hoveredCell && !_hoveredCell.isFuture) ? String(_hoveredCell.tooltip || "") : ""

    activeFocusOnTab: true
    Accessible.role: Accessible.Chart
    Accessible.name: _hoveredTip
    Keys.onLeftPressed: _stepPlayedDay(-1)
    Keys.onRightPressed: _stepPlayedDay(1)
    Keys.onReturnPressed: _activate(_hoveredIndex)
    Keys.onEnterPressed: _activate(_hoveredIndex)
    Keys.onSpacePressed: _activate(_hoveredIndex)
    onActiveFocusChanged: {
        if (!activeFocus) {
            _hoveredIndex = -1
        } else if (_hoveredIndex < 0) {
            _hoveredIndex = cells.length
            _stepPlayedDay(-1)
        }
    }

    implicitHeight: tipStrip.height + monthStrip.height + Theme.spaceXs + _gridTotalH + Theme.spaceSm + legendRow.height

    function _stepPlayedDay(direction) {
        for (var i = _hoveredIndex + direction; i >= 0 && i < cells.length; i += direction) {
            if (cells[i].seconds > 0) {
                _hoveredIndex = i
                return
            }
        }
    }

    function _activate(idx) {
        if (idx >= 0 && idx < cells.length && cells[idx].seconds > 0)
            cellActivated(idx, _rectFor(idx))
    }

    function _cellColor(level) {
        switch (level) {
        case 1: return Theme.statsHeat1
        case 2: return Theme.statsHeat2
        case 3: return Theme.statsHeat3
        case 4: return Theme.statsHeat4
        default: return Theme.statsHeat0
        }
    }

    function _indexAt(pos) {
        var step = _cellSize + _gap
        if (step <= 0 || pos.x < 0 || pos.y < 0)
            return -1
        var col = Math.floor(pos.x / step)
        var row = Math.floor(pos.y / step)
        if (col < 0 || col >= _weeks || row < 0 || row >= _rows)
            return -1
        var idx = col * _rows + row
        return idx >= cells.length || cells[idx].isFuture ? -1 : idx
    }

    function _rectFor(idx) {
        var col = Math.floor(idx / _rows)
        var row = idx % _rows
        var step = _cellSize + _gap
        return Qt.rect(gridArea.x + col * step, gridArea.y + row * step, _cellSize, _cellSize)
    }

    Item {
        id: tipStrip
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: Theme.statsChartTipStripHeight

        LToolTip {
            sourceItem: root.backdropSource
            visible: root._hoveredIndex >= 0 && root._hoveredTip !== ""
            text: root._hoveredTip
            y: Math.max(0, Math.round((tipStrip.height - height) / 2))
            x: {
                if (root._hoveredIndex < 0)
                    return 0
                var r = root._rectFor(root._hoveredIndex)
                return Math.max(0, Math.min(tipStrip.width - width, Math.round(r.x + r.width / 2 - width / 2)))
            }
        }
    }

    Item {
        id: monthStrip
        x: Theme.statsHeatmapRowLabelWidth + Theme.spaceXs
        anchors.top: tipStrip.bottom
        width: root._weeks * (root._cellSize + root._gap)
        height: Theme.spaceLg

        Repeater {
            model: root.months
            delegate: Text {
                required property var modelData
                x: modelData.week * (root._cellSize + root._gap)
                text: modelData.label
                font: Theme.footnote
                color: Theme.secondaryLabel
            }
        }
    }

    Item {
        x: 0
        y: gridArea.y
        width: Theme.statsHeatmapRowLabelWidth
        height: root._gridTotalH

        Repeater {
            model: [0, 2, 4]
            delegate: Text {
                required property int modelData
                y: modelData * (root._cellSize + root._gap) + Math.round((root._cellSize - height) / 2)
                text: root.weekdayLabels[modelData] || ""
                font: Theme.footnote
                color: Theme.secondaryLabel
            }
        }
    }

    Item {
        id: gridArea
        x: Theme.statsHeatmapRowLabelWidth + Theme.spaceXs
        anchors.top: monthStrip.bottom
        anchors.topMargin: Theme.spaceXs
        width: root._weeks * (root._cellSize + root._gap) - root._gap
        height: root._gridTotalH

        Repeater {
            model: root.cells
            delegate: Rectangle {
                required property var modelData
                required property int index
                readonly property int col: Math.floor(index / root._rows)
                readonly property int row: index % root._rows
                x: col * (root._cellSize + root._gap)
                y: row * (root._cellSize + root._gap)
                width: root._cellSize
                height: root._cellSize
                radius: Theme.statsHeatmapRadius
                visible: !modelData.isFuture
                color: root._cellColor(modelData.level)
                border.width: root._hoveredIndex === index ? Theme.borderWidth : 0
                border.color: Theme.label
            }
        }

        HoverHandler {
            cursorShape: (root._hoveredCell && root._hoveredCell.seconds > 0) ? Qt.PointingHandCursor : Qt.ArrowCursor
            onPointChanged: {
                if (hovered)
                    root._hoveredIndex = root._indexAt(point.position)
            }
            onHoveredChanged: {
                if (!hovered)
                    root._hoveredIndex = -1
            }
        }

        TapHandler {
            onTapped: function(eventPoint) {
                root._activate(root._indexAt(eventPoint.position))
            }
        }
    }

    Row {
        id: legendRow
        anchors.right: parent.right
        anchors.top: gridArea.bottom
        anchors.topMargin: Theme.spaceSm
        spacing: Theme.spaceXs

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Less")
            font: Theme.footnote
            color: Theme.secondaryLabel
        }

        Repeater {
            model: [0, 1, 2, 3, 4]
            delegate: Rectangle {
                required property int modelData
                anchors.verticalCenter: parent.verticalCenter
                width: Theme.statsHeatmapLegendSize
                height: Theme.statsHeatmapLegendSize
                radius: Theme.statsHeatmapRadius
                color: root._cellColor(modelData)
            }
        }

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("More")
            font: Theme.footnote
            color: Theme.secondaryLabel
        }
    }
}
