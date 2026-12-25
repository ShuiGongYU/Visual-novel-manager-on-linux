import QtQuick
import QtGraphs
import theme 1.0
import components 1.0

// 统一柱状图组件：右轴水平网格线、最大 24px 柱宽、整列悬停条带提示与弹簧依次升起动画
Item {
    id: root

    property var series: null
    property Item backdropSource: null
    property string emptyText: ""
    property bool clickable: false

    signal columnActivated(int index)

    readonly property var _rawValues: (series && series.values) ? series.values : []
    readonly property var _rawSecondary: (series && series.secondaryValues) ? series.secondaryValues : []
    readonly property bool _hasSecondary: _rawSecondary.length > 0
    readonly property var _categories: (series && series.categories) ? series.categories : []
    readonly property var _labels: (series && series.labels) ? series.labels : []
    readonly property real _maxVal: (series && series.maxValue > 0) ? series.maxValue : 60
    readonly property real _tickInterval: (series && series.tickInterval > 0) ? series.tickInterval : 15
    readonly property string _labelFormat: (series && series.labelFormat) ? series.labelFormat : "%.0fm"
    readonly property bool _hasData: series ? Boolean(series.hasData) : false
    readonly property int _bucketCount: _categories.length
    // GraphsView 固定在底部留 40px 给坐标轴文字，日期标签自绘，用负边距收回
    readonly property int _axisReserve: 40

    property int _barRiseCount: 0
    property var _animatedValues: []
    property int _hoveredIndex: -1

    readonly property real _plotX: graph.plotArea.x
    readonly property real _plotY: graph.plotArea.y
    readonly property real _plotW: Math.max(0, graph.plotArea.width)
    readonly property real _plotH: Math.max(0, graph.plotArea.height)
    readonly property real _colW: _bucketCount > 0 ? (_plotW / _bucketCount) : 0
    readonly property real _computedBarWidth: {
        if (_bucketCount <= 0 || _colW <= 0)
            return 0.5
        return Math.max(0.08, Math.min(0.64, Theme.statsChartMaxBarPx / _colW))
    }
    readonly property bool _canClickHovered: clickable && _hoveredIndex >= 0 && _rawValues[_hoveredIndex] > 0
    readonly property string _tipText: (_hoveredIndex >= 0 && series) ? series.tooltip(_hoveredIndex) : ""

    implicitHeight: Theme.statsChartTipStripHeight + Theme.statsChartHeight + xAxisLabels.height

    activeFocusOnTab: clickable && _hasData
    Accessible.role: Accessible.Chart
    Accessible.name: _tipText
    Keys.onLeftPressed: _stepColumn(-1)
    Keys.onRightPressed: _stepColumn(1)
    Keys.onReturnPressed: _activateHovered()
    Keys.onEnterPressed: _activateHovered()
    Keys.onSpacePressed: _activateHovered()
    onActiveFocusChanged: {
        if (!activeFocus)
            _hoveredIndex = -1
        else if (_hoveredIndex < 0)
            _stepColumn(1)
    }

    function _stepColumn(direction) {
        for (var i = _hoveredIndex + direction; i >= 0 && i < _bucketCount; i += direction) {
            if (_rawValues[i] > 0) {
                _hoveredIndex = i
                return
            }
        }
    }

    function _activateHovered() {
        if (_canClickHovered)
            columnActivated(_hoveredIndex)
    }

    // 指定列在本组件内的区域，供弹层锚定
    function columnRect(index) {
        return Qt.rect(_plotX + index * _colW, graphWrap.y + _plotY, _colW, _plotH)
    }

    // 空的第二组也会占去一半柱宽，有数据时才加入
    function _syncSecondarySet() {
        if (_hasSecondary && barSeries.count < 2)
            barSeries.append(secondarySet.createObject(barSeries))
    }

    on_HasSecondaryChanged: _syncSecondarySet()

    function _syncAnimatedValues() {
        var raw = root._rawValues
        if (Motion.reduceMotion) {
            root._animatedValues = raw
            return
        }
        var out = []
        var cnt = Math.min(raw.length, barSprings.count)
        for (var i = 0; i < cnt; ++i) {
            var sp = barSprings.objectAt(i)
            out.push(sp ? Math.max(0.0, sp.value) : 0.0)
        }
        root._animatedValues = out
    }

    function restartAnimation() {
        var len = root._rawValues.length
        if (Motion.reduceMotion) {
            barRiseTimer.stop()
            root._barRiseCount = len
            root._animatedValues = root._rawValues
            return
        }
        root._barRiseCount = 0
        barRiseTimer.restart()
        root._syncAnimatedValues()
    }

    function _updateHover(pt) {
        if (root._bucketCount <= 0 || root._plotW <= 0) {
            root._hoveredIndex = -1
            return
        }
        var localX = pt.x - root._plotX
        var localY = pt.y - root._plotY
        if (localX < 0 || localX > root._plotW || localY < 0 || localY > root._plotH) {
            root._hoveredIndex = -1
            return
        }
        var idx = Math.floor(localX / root._colW)
        root._hoveredIndex = Math.max(0, Math.min(root._bucketCount - 1, idx))
    }

    Connections {
        target: root.series
        ignoreUnknownSignals: true
        function onChanged() {
            root._hoveredIndex = -1
            root.restartAnimation()
        }
    }

    Component.onCompleted: {
        _syncSecondarySet()
        restartAnimation()
    }

    Component {
        id: secondarySet

        BarSet {
            values: root._rawSecondary
            color: Theme.statsChartRef
            borderColor: "transparent"
            borderWidth: 0
        }
    }

    Instantiator {
        id: barSprings
        model: root._rawValues.length
        delegate: SpringValue {
            required property int index
            readonly property real rawTarget: Number(root._rawValues[index]) || 0.0
            preset: Motion.standard
            target: (Motion.reduceMotion || index < root._barRiseCount) ? rawTarget : 0.0
            onValueChanged: Qt.callLater(root._syncAnimatedValues)
        }
        onCountChanged: Qt.callLater(root._syncAnimatedValues)
    }

    Timer {
        id: barRiseTimer
        interval: Motion.barStaggerMs
        repeat: true
        onTriggered: {
            if (root._barRiseCount >= root._rawValues.length) {
                stop()
                return
            }
            root._barRiseCount += 1
        }
    }

    // 绘图区上方预留的悬停提示条带，不压在柱子上
    Item {
        id: tipStrip
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: Theme.statsChartTipStripHeight

        LToolTip {
            id: chartTip
            sourceItem: root.backdropSource
            visible: root._hoveredIndex >= 0 && root._tipText !== ""
            text: root._tipText
            y: Math.max(0, Math.round((tipStrip.height - height) / 2))
            x: {
                if (root._hoveredIndex < 0)
                    return 0
                var center = root._plotX + (root._hoveredIndex + 0.5) * root._colW
                return Math.max(0, Math.min(tipStrip.width - width, Math.round(center - width / 2)))
            }
        }
    }

    Item {
        id: graphWrap
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: tipStrip.bottom
        height: Theme.statsChartHeight

        // 悬停整列淡底色
        Rectangle {
            visible: root._hoveredIndex >= 0 && root._colW > 0 && root._plotH > 0
            x: root._plotX + root._hoveredIndex * root._colW
            y: root._plotY
            width: root._colW
            height: root._plotH
            radius: Theme.statsChartBarRadius
            color: Theme.hoverFill
        }

        GraphsView {
            id: graph
            objectName: "statsGraphsView"
            anchors.fill: parent
            marginTop: Theme.spaceXs
            marginBottom: Theme.spaceSm - root._axisReserve
            marginLeft: 0
            marginRight: -Theme.spaceSm

            theme: GraphsTheme {
                colorScheme: Theme.dark ? GraphsTheme.ColorScheme.Dark : GraphsTheme.ColorScheme.Light
                theme: GraphsTheme.Theme.UserDefined
                backgroundVisible: false
                plotAreaBackgroundVisible: false
                gridVisible: true
                grid.mainColor: Theme.statsChartGrid
                grid.subColor: "transparent"
                grid.mainWidth: Theme.borderWidth
                grid.subWidth: 0
                axisX.mainColor: "transparent"
                axisX.subColor: "transparent"
                axisX.mainWidth: 0
                axisX.subWidth: 0
                axisX.labelTextColor: "transparent"
                axisY.mainColor: "transparent"
                axisY.subColor: "transparent"
                axisY.mainWidth: 0
                axisY.subWidth: 0
                axisY.labelTextColor: Theme.secondaryLabel
                axisYLabelFont: Theme.footnote
            }

            axisX: BarCategoryAxis {
                categories: root._categories
                labelsVisible: false
                lineVisible: false
                gridVisible: false
                subGridVisible: false
                color: "transparent"
                subColor: "transparent"
            }

            axisY: ValueAxis {
                alignment: Qt.AlignRight
                min: 0
                max: root._maxVal
                tickInterval: root._tickInterval
                subTickCount: 0
                labelFormat: root._labelFormat
                lineVisible: false
                gridVisible: true
                subGridVisible: false
                color: "transparent"
                subColor: "transparent"
            }

            BarSeries {
                id: barSeries
                barWidth: root._hasSecondary ? Math.min(0.76, root._computedBarWidth * 2) : root._computedBarWidth

                BarSet {
                    values: Motion.reduceMotion ? root._rawValues : root._animatedValues
                    color: Theme.accent
                    borderColor: "transparent"
                    borderWidth: 0
                }
            }
        }

        Text {
            visible: !root._hasData && root.emptyText !== ""
            x: root._plotX
            y: root._plotY
            width: root._plotW
            height: root._plotH
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            text: root.emptyText
            font: Theme.callout
            color: Theme.secondaryLabel
        }

        HoverHandler {
            cursorShape: root._canClickHovered ? Qt.PointingHandCursor : Qt.ArrowCursor
            onPointChanged: {
                if (hovered)
                    root._updateHover(point.position)
            }
            onHoveredChanged: {
                if (!hovered)
                    root._hoveredIndex = -1
            }
        }

        TapHandler {
            enabled: root.clickable
            onTapped: function(eventPoint) {
                root._updateHover(eventPoint.position)
                root._activateHovered()
            }
        }
    }

    // X 轴标签与 plotArea 各列严格对齐，只渲染非空项防止重叠
    Item {
        id: xAxisLabels
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: graphWrap.bottom
        height: Theme.spaceLg

        Repeater {
            model: root._labels.length
            delegate: Text {
                required property int index
                readonly property string labelText: root._labels[index] || ""
                visible: labelText !== ""
                text: labelText
                font: Theme.footnote
                color: Theme.secondaryLabel
                x: {
                    var center = root._plotX + (index + 0.5) * root._colW
                    return Math.max(0, Math.min(xAxisLabels.width - width, center - width / 2))
                }
            }
        }
    }
}
