import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtGraphs
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "../dialogs"

// 游玩统计与时长记录页：页顶切 Individual App / Global Summary / Log Files 三视图
Item {
    id: root

    property var navModel: NavigationModel
    property Item backdropSource: null
    property Item overlayParent: null
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
    property int bottomContentInset: Theme.dockHeight + Theme.floatInset * 3

    property int currentTab: 0
    property bool _indTipVisible: false
    property point _indTipPos: Qt.point(0, 0)
    property string _indTipText: ""
    property bool _globalTipVisible: false
    property point _globalTipPos: Qt.point(0, 0)
    property string _globalTipText: ""
    readonly property real _globalLabelWidth: {
        var labels = Stats.globalLabels || []
        var widest = 0
        for (var i = 0; i < labels.length; i++)
            widest = Math.max(widest, globalLabelMetrics.advanceWidth(labels[i]))
        return widest
    }

    FontMetrics {
        id: globalLabelMetrics
        font: Theme.footnote
    }
    property string _errorTitle: ""
    property string _errorMessage: ""
    readonly property int _viewTop: topContentInset + tabSegmented.height + Theme.spaceMd
    readonly property int _chartMinHeight: Theme.space3xl * 10

    readonly property var _timeframeLabels: {
        var opts = Stats.timeframeOptions || []
        var out = []
        for (var i = 0; i < opts.length; i++)
            out.push(String(opts[i].label || ""))
        return out
    }
    readonly property int _timeframeIndex: {
        var opts = Stats.timeframeOptions || []
        for (var i = 0; i < opts.length; i++) {
            if (opts[i].key === Stats.timeframe)
                return i
        }
        return 0
    }
    readonly property string _currentTimeframeLabel: {
        var labels = root._timeframeLabels
        return (root._timeframeIndex >= 0 && root._timeframeIndex < labels.length)
            ? labels[root._timeframeIndex]
            : ""
    }
    property int _barRiseCount: 0
    property var _animatedDailyHours: []

    function _syncAnimatedDailyBars() {
        var raw = Stats.dailyHours || []
        if (Motion.reduceMotion) {
            root._animatedDailyHours = raw
            return
        }
        var out = []
        var cnt = Math.min(raw.length, barSprings.count)
        for (var i = 0; i < cnt; i++) {
            var sp = barSprings.objectAt(i)
            out.push(sp ? Math.max(0.0, sp.value) : 0.0)
        }
        root._animatedDailyHours = out
    }

    function _restartBarRise() {
        var len = (Stats.dailyHours || []).length
        if (Motion.reduceMotion) {
            barRiseTimer.stop()
            root._barRiseCount = len
            root._animatedDailyHours = Stats.dailyHours || []
            return
        }
        // 从当前值继续过渡，不强制清零，支持数据变化随时打断
        root._barRiseCount = 0
        barRiseTimer.restart()
        root._syncAnimatedDailyBars()
    }

    LReveal { id: dailyEmptyReveal; shown: !Stats.hasDailyData }
    LReveal { id: globalEmptyReveal; shown: !Stats.hasGlobalData }

    Instantiator {
        id: barSprings
        model: (Stats.dailyHours || []).length
        delegate: SpringValue {
            required property int index
            readonly property real rawTarget: Number((Stats.dailyHours || [])[index]) || 0.0
            preset: Motion.standard
            target: (Motion.reduceMotion || index < root._barRiseCount) ? rawTarget : 0.0
            onValueChanged: root._syncAnimatedDailyBars()
        }
        onCountChanged: Qt.callLater(root._syncAnimatedDailyBars)
    }

    Timer {
        id: barRiseTimer
        interval: Motion.barStaggerMs
        repeat: true
        onTriggered: {
            var len = (Stats.dailyHours || []).length
            if (root._barRiseCount >= len) {
                stop()
                return
            }
            root._barRiseCount += 1
        }
    }

    readonly property var _entriesComboModel: {
        var list = TrackingEntries.apps || []
        var out = []
        for (var i = 0; i < list.length; i++)
            out.push(list[i])
        out.push({ label: qsTr("New app..."), app: "__new__" })
        return out
    }

    function _syncTimeframeCombo() {
        if (timeframeReel)
            timeframeReel.currentIndex = root._timeframeIndex
    }

    function _syncEntriesAppCombo() {
        var idx = TrackingEntries.currentAppIndex
        if (entriesAppCombo.currentIndex !== idx)
            entriesAppCombo.currentIndex = idx
    }

    function _isRowSelected(rows) {
        var target = Number(TrackingEntries.selectedRow.rowIndex)
        if (target < 0 || !rows)
            return -1
        for (var i = 0; i < rows.length; i++) {
            if (Number(rows[i].rowIndex) === target)
                return i
        }
        return -1
    }

    function _tableColWidth(totalW, col) {
        var weights = [136, 136, 74, 86, 94, 114, 66, 94]
        var totalWeight = 0
        for (var i = 0; i < weights.length; i++)
            totalWeight += weights[i]
        var targetW = Math.max(Theme.space3xl * 12, totalW)
        return Math.max(Theme.space3xl + Theme.spaceMd, Math.floor(weights[col] * targetW / totalWeight))
    }

    onVisibleChanged: {
        if (visible) {
            root._restartBarRise()
            showRefreshTimer.restart()
        } else {
            showRefreshTimer.stop()
        }
    }

    // 重算统计较重，等切页动画结束再刷新
    Timer {
        id: showRefreshTimer
        interval: Motion.exitDurationSheet
        onTriggered: Stats.refresh()
    }

    Component.onCompleted: {
        _syncTimeframeCombo()
        _syncEntriesAppCombo()
        _restartBarRise()
    }

    Connections {
        target: Stats
        function onTimeframeChanged() {
            root._syncTimeframeCombo()
        }
        function onTimeframeOptionsChanged() {
            root._syncTimeframeCombo()
        }
        function onIndividualChanged() {
            root._restartBarRise()
        }
    }

    Connections {
        target: TrackingEntries
        function onAppsChanged() {
            root._syncEntriesAppCombo()
        }
        function onCurrentAppChanged() {
            root._syncEntriesAppCombo()
        }
        function onErrorOccurred(title, text) {
            root._errorTitle = title
            root._errorMessage = text
            errorDialog.open()
        }
    }

    // 带锁定原因提示的按钮容器（禁用状态下仍可通过 HoverHandler 触发 LToolTip）
    component LockedActionButton: Item {
        id: btnWrap
        property alias text: innerBtn.text
        property alias variant: innerBtn.variant
        property alias destructive: innerBtn.destructive
        property alias iconName: innerBtn.iconName
        property alias btnEnabled: innerBtn.enabled
        property alias sourceItem: innerBtn.sourceItem
        property string lockTip: ""
        signal clicked()

        function click() {
            innerBtn.click()
        }

        implicitWidth: innerBtn.implicitWidth
        implicitHeight: innerBtn.implicitHeight

        LButton {
            id: innerBtn
            anchors.fill: parent
            floating: true
            onClicked: btnWrap.clicked()
        }

        HoverHandler {
            id: wrapHover
        }

        LToolTip {
            sourceItem: root.backdropSource
            visible: !innerBtn.enabled && btnWrap.lockTip !== "" && wrapHover.hovered
            text: btnWrap.lockTip
        }
    }

    CrossFade {
        id: viewFade
        anchors.fill: parent
        anchors.leftMargin: Theme.contentInset
        anchors.rightMargin: Theme.contentInset
        currentIndex: root.currentTab

        // 视图一：单游戏每日柱状图
        Flickable {
            id: individualScroll
            anchors.fill: parent
            clip: true
            contentWidth: width
            contentHeight: individualColumn.implicitHeight + root._viewTop + root.bottomContentInset
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: LScrollBar {
                topPadding: root.topContentInset
                bottomPadding: root.bottomContentInset
            }

            ColumnLayout {
                id: individualColumn
                y: root._viewTop
                width: individualScroll.width
                spacing: Theme.spaceMd

                RowLayout {
                    id: appRow
                    Layout.fillWidth: true
                    spacing: Theme.spaceSm

                    LComboBox {
                        id: appCombo
                        objectName: "statsAppCombo"
                        Layout.fillWidth: true
                        sourceItem: root.backdropSource
                        model: Stats.appLabels
                        currentIndex: Stats.appIndex
                        onActivated: function(idx) {
                            Stats.selectApp(idx)
                        }
                    }

                    LIconButton {
                        objectName: "statsRefreshButton"
                        iconName: "refresh-cw"
                        tooltipText: qsTr("Refresh")
                        onClicked: Stats.refresh()
                    }
                }

                LRollingNumber {
                    id: totalText
                    objectName: "statsTotalText"
                    Layout.fillWidth: true
                    text: Stats.totalText
                    font: Theme.title2
                    color: Theme.accent
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.max(root._chartMinHeight, individualScroll.height - root._viewTop
                        - root.bottomContentInset - appRow.height - totalText.height - individualColumn.spacing * 2)
                    radius: Theme.radiusPanel
                    color: Theme.detailSectionBg
                    border.width: Theme.borderWidth
                    border.color: Theme.separator

                    GraphsView {
                        id: indGraph
                        objectName: "individualGraph"
                        anchors.fill: parent
                        anchors.margins: Theme.spaceMd
                        visible: Stats.hasDailyData

                        theme: GraphsTheme {
                            colorScheme: Theme.dark ? GraphsTheme.ColorScheme.Dark : GraphsTheme.ColorScheme.Light
                            theme: GraphsTheme.Theme.UserDefined
                            backgroundVisible: false
                            plotAreaBackgroundVisible: false
                            gridVisible: true
                            grid.mainColor: Theme.separator
                            grid.subColor: Theme.separator
                            grid.mainWidth: Theme.borderWidth
                            grid.subWidth: Theme.borderWidth
                            axisX.mainColor: Theme.separator
                            axisY.mainColor: Theme.separator
                            axisX.mainWidth: Theme.borderWidth
                            axisY.mainWidth: Theme.borderWidth
                            axisX.labelTextColor: Theme.secondaryLabel
                            axisY.labelTextColor: Theme.secondaryLabel
                            axisXLabelFont: Theme.footnote
                            axisYLabelFont: Theme.footnote
                        }

                        axisX: BarCategoryAxis {
                            categories: Stats.dailyLabels
                        }

                        axisY: ValueAxis {
                            min: 0
                            max: Stats.dailyMax
                            labelFormat: "%.1fh"
                        }

                        BarSeries {
                            hoverable: true
                            barWidth: Theme.barWidthRatio

                            BarSet {
                                values: Motion.reduceMotion ? Stats.dailyHours : root._animatedDailyHours
                                color: Theme.accent
                                borderColor: Theme.accent
                                selectedColor: Theme.accentPressed
                            }
                        }

                        onHoverEnter: function(_seriesName, pos, val) {
                            var count = (Stats.dailyLabels || []).length
                            var idx = Math.max(0, Math.min(count - 1, Math.round(val.x)))
                            root._indTipText = Stats.dailyTooltip(idx)
                            root._indTipPos = pos
                            root._indTipVisible = root._indTipText !== ""
                        }

                        onHover: function(_seriesName, pos, val) {
                            var count = (Stats.dailyLabels || []).length
                            var idx = Math.max(0, Math.min(count - 1, Math.round(val.x)))
                            root._indTipText = Stats.dailyTooltip(idx)
                            root._indTipPos = pos
                            root._indTipVisible = root._indTipText !== ""
                        }

                        onHoverExit: function() {
                            root._indTipVisible = false
                        }

                        LToolTip {
                            id: indToolTip
                            sourceItem: root.backdropSource
                            visible: root._indTipVisible && Stats.hasDailyData
                            x: Math.max(Theme.spaceXs, Math.min(indGraph.width - width - Theme.spaceXs, root._indTipPos.x - width / 2))
                            y: Math.max(Theme.spaceXs, root._indTipPos.y - height - Theme.spaceSm)
                            text: root._indTipText
                        }
                    }

                    Text {
                        objectName: "individualEmptyText"
                        anchors.centerIn: parent
                        visible: dailyEmptyReveal.present
                        opacity: dailyEmptyReveal.value
                        text: qsTr("No data available")
                        font: Theme.headline
                        color: Theme.secondaryLabel
                    }
                }
            }
        }

        // 视图二：全局时间范围排行（橙色横向柱状图，Top 15）
        Flickable {
            id: globalScroll
            anchors.fill: parent
            clip: true
            contentWidth: width
            contentHeight: globalColumn.implicitHeight + root._viewTop + root.bottomContentInset
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: LScrollBar {
                topPadding: root.topContentInset
                bottomPadding: root.bottomContentInset
            }

            ColumnLayout {
                id: globalColumn
                y: root._viewTop
                width: globalScroll.width
                spacing: Theme.spaceMd

                RowLayout {
                    id: timeframeRow
                    Layout.fillWidth: true
                    spacing: Theme.spaceSm

                    Text {
                        text: qsTr("Timeframe:")
                        font: Theme.body
                        color: Theme.label
                    }

                    LButton {
                        id: timeframeButton
                        objectName: "statsTimeframeCombo"
                        variant: "bordered"
                        iconName: "clock"
                        text: root._currentTimeframeLabel
                        onClicked: timeframePopover.toggleFromAnchor()
                    }

                    Item { Layout.fillWidth: true }

                    LPopover {
                        id: timeframePopover
                        objectName: "statsTimeframePopover"
                        parent: root.overlayParent ? root.overlayParent : root
                        anchorItem: timeframeButton
                        sourceItem: root.backdropSource
                        preferredEdge: "bottom"
                        popupWidth: Theme.space3xl * 7
                        popupHeight: timeframeReel.implicitHeight + Theme.spaceMd * 2

                        LDateReel {
                            id: timeframeReel
                            objectName: "statsTimeframeReel"
                            anchors.centerIn: parent
                            mode: "range"
                            options: root._timeframeLabels
                            currentIndex: root._timeframeIndex
                            onSelected: function(idx) {
                                var opts = Stats.timeframeOptions || []
                                if (idx >= 0 && idx < opts.length)
                                    Stats.setTimeframe(opts[idx].key)
                            }
                        }
                    }
                }

                LRollingNumber {
                    id: summaryText
                    objectName: "statsSummaryText"
                    Layout.fillWidth: true
                    text: Stats.summaryText
                    font: Theme.title2
                    color: Theme.accent
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.max(root._chartMinHeight, globalScroll.height - root._viewTop
                        - root.bottomContentInset - timeframeRow.height - summaryText.height - globalColumn.spacing * 2)
                    radius: Theme.radiusPanel
                    color: Theme.detailSectionBg
                    border.width: Theme.borderWidth
                    border.color: Theme.separator
                    clip: true

                    GraphsView {
                        id: globalGraph
                        objectName: "globalGraph"
                        anchors.fill: parent
                        anchors.margins: Theme.spaceMd
                        // 分类标签宽度不参与自动布局，按最长标签预留左边距
                        marginLeft: Math.min(width * 0.45, root._globalLabelWidth + Theme.spaceMd)
                        orientation: Qt.Horizontal
                        visible: Stats.hasGlobalData

                        theme: GraphsTheme {
                            colorScheme: Theme.dark ? GraphsTheme.ColorScheme.Dark : GraphsTheme.ColorScheme.Light
                            theme: GraphsTheme.Theme.UserDefined
                            backgroundVisible: false
                            plotAreaBackgroundVisible: false
                            gridVisible: true
                            grid.mainColor: Theme.separator
                            grid.subColor: Theme.separator
                            grid.mainWidth: Theme.borderWidth
                            grid.subWidth: Theme.borderWidth
                            axisX.mainColor: Theme.separator
                            axisY.mainColor: Theme.separator
                            axisX.mainWidth: Theme.borderWidth
                            axisY.mainWidth: Theme.borderWidth
                            axisX.labelTextColor: Theme.secondaryLabel
                            axisY.labelTextColor: Theme.secondaryLabel
                            axisXLabelFont: Theme.footnote
                            axisYLabelFont: Theme.footnote
                        }

                        axisX: BarCategoryAxis {
                            alignment: Qt.AlignTop
                            categories: Stats.globalLabels
                        }

                        axisY: ValueAxis {
                            alignment: Qt.AlignRight
                            min: 0
                            max: Stats.globalMax
                            labelFormat: "%.1fh"
                        }

                        BarSeries {
                            hoverable: true
                            barWidth: Theme.globalBarWidthRatio

                            BarSet {
                                values: Stats.globalHours
                                color: Theme.accent
                                borderColor: Theme.accent
                                selectedColor: Theme.accentPressed
                            }
                        }

                        onHoverEnter: function(_seriesName, pos, val) {
                            var count = (Stats.globalTooltips || []).length
                            var idx = Math.max(0, Math.min(count - 1, Math.round(val.x)))
                            root._globalTipText = Stats.globalTooltip(idx)
                            root._globalTipPos = pos
                            root._globalTipVisible = root._globalTipText !== ""
                        }

                        onHover: function(_seriesName, pos, val) {
                            var count = (Stats.globalTooltips || []).length
                            var idx = Math.max(0, Math.min(count - 1, Math.round(val.x)))
                            root._globalTipText = Stats.globalTooltip(idx)
                            root._globalTipPos = pos
                            root._globalTipVisible = root._globalTipText !== ""
                        }

                        onHoverExit: function() {
                            root._globalTipVisible = false
                        }

                        LToolTip {
                            id: globalToolTip
                            sourceItem: root.backdropSource
                            visible: root._globalTipVisible && Stats.hasGlobalData
                            x: Math.max(Theme.spaceXs, Math.min(globalGraph.width - width - Theme.spaceXs, root._globalTipPos.x - width / 2))
                            y: Math.max(Theme.spaceXs, root._globalTipPos.y - height - Theme.spaceSm)
                            text: root._globalTipText
                        }
                    }

                    Text {
                        objectName: "globalEmptyText"
                        anchors.centerIn: parent
                        visible: globalEmptyReveal.present
                        opacity: globalEmptyReveal.value
                        text: qsTr("No data available")
                        font: Theme.headline
                        color: Theme.secondaryLabel
                    }
                }
            }
        }

        // 视图三：按天分组时长日志记录（表格只读，双击或右键单条编辑）
        Item {
            anchors.fill: parent

            Flickable {
                id: daysScroll
                objectName: "entriesDaysScroll"
                anchors.fill: parent
                clip: true
                contentWidth: width
                contentHeight: logColumn.implicitHeight + root._viewTop + root.bottomContentInset
                    + entryActions.height + Theme.spaceMd
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: LScrollBar {
                    topPadding: root.topContentInset
                    bottomPadding: root.bottomContentInset
                }
                onOriginYChanged: if (atYBeginning) contentY = originY

                ColumnLayout {
                    id: logColumn
                    y: root._viewTop
                    width: daysScroll.width
                    spacing: Theme.spaceMd

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceSm

                        LComboBox {
                            id: entriesAppCombo
                            objectName: "entriesAppCombo"
                            Layout.fillWidth: true
                            sourceItem: root.backdropSource
                            textRole: "label"
                            model: root._entriesComboModel
                            currentIndex: TrackingEntries.currentAppIndex
                            onModelChanged: root._syncEntriesAppCombo()
                            onActivated: function(idx) {
                                var item = root._entriesComboModel[idx]
                                if (!item)
                                    return
                                if (item.app === "__new__") {
                                    root._syncEntriesAppCombo()
                                    newAppNameField.text = ""
                                    newAppSheet.open()
                                } else {
                                    TrackingEntries.selectApp(item.app)
                                }
                            }
                        }

                        LButton {
                            objectName: "entriesRefreshButton"
                            variant: "bordered"
                            iconName: "refresh-cw"
                            text: qsTr("Refresh")
                            onClicked: TrackingEntries.refreshApps()
                        }
                    }

                    ColumnLayout {
                        id: daysCol
                        Layout.fillWidth: true
                        spacing: Theme.spaceLg

                        Repeater {
                            model: TrackingEntries.days

                            delegate: ColumnLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: Theme.spaceXs

                                Text {
                                    Layout.fillWidth: true
                                    text: String(modelData.day || "")
                                    font: Theme.headline
                                    color: Theme.accent
                                }

                                LTable {
                                    id: dayTable
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: Theme.controlHeightMd * (Number(modelData.rowCount || 0) + 1) + Theme.borderWidth * 2 + Theme.spaceXs
                                    model: modelData.tableModel
                                    selectedRow: root._isRowSelected(modelData.rows)
                                    columnWidthProvider: function(col) {
                                        return root._tableColWidth(dayTable.width, col)
                                    }
                                    onRowClicked: function(row) {
                                        var ri = modelData.tableModel.rowIndexAt(row)
                                        if (ri >= 0)
                                            TrackingEntries.select(ri)
                                    }
                                    onRowDoubleClicked: function(row) {
                                        var ri = modelData.tableModel.rowIndexAt(row)
                                        if (ri >= 0)
                                            TrackingEntries.openEdit(ri)
                                    }
                                    onRowContextMenuRequested: function(row, x, y) {
                                        var ri = modelData.tableModel.rowIndexAt(row)
                                        if (ri >= 0) {
                                            TrackingEntries.select(ri)
                                            if (TrackingEntries.editable)
                                                entryContextMenu.popup(dayTable, x, y)
                                        }
                                    }
                                }
                            }
                        }

                        Item {
                            Layout.fillWidth: true
                            Layout.preferredHeight: Theme.space3xl * 5
                            visible: (TrackingEntries.days || []).length === 0

                            Text {
                                anchors.centerIn: parent
                                text: qsTr("No tracking entries available")
                                font: Theme.body
                                color: Theme.secondaryLabel
                            }
                        }
                    }
                }
            }

            // 操作栏固定在 Dock 上方，玻璃采样下方滚动内容
            RowLayout {
                id: entryActions
                anchors.left: parent.left
                anchors.bottom: parent.bottom
                anchors.bottomMargin: root.bottomContentInset
                spacing: Theme.spaceSm

                LockedActionButton {
                    objectName: "addEntryButton"
                    sourceItem: daysScroll
                    variant: "bordered"
                    iconName: "plus"
                    text: qsTr("Add Entry")
                    btnEnabled: TrackingEntries.editable && TrackingEntries.currentApp !== ""
                    lockTip: TrackingEntries.lockReason
                    onClicked: TrackingEntries.openAdd()
                }

                LockedActionButton {
                    objectName: "deleteEntryButton"
                    sourceItem: daysScroll
                    variant: "bordered"
                    destructive: true
                    iconName: "trash-2"
                    text: qsTr("Delete Selected")
                    btnEnabled: TrackingEntries.editable && TrackingEntries.hasSelection
                    lockTip: TrackingEntries.lockReason
                    onClicked: {
                        deleteEntrySlide.reset()
                        deleteEntryDialog.open()
                    }
                }

                LockedActionButton {
                    objectName: "deleteLogFileButton"
                    sourceItem: daysScroll
                    variant: "bordered"
                    destructive: true
                    iconName: "trash-2"
                    text: qsTr("Delete Log File")
                    btnEnabled: TrackingEntries.editable && TrackingEntries.canDeleteLog
                    lockTip: TrackingEntries.lockReason
                    onClicked: {
                        deleteLogSlide.reset()
                        deleteLogDialog.open()
                    }
                }
            }
        }
    }

    LSegmented {
        id: tabSegmented
        objectName: "statsSegmented"
        x: Theme.contentInset
        y: root.topContentInset
        sourceItem: viewFade
        floating: true
        model: [qsTr("Individual App"), qsTr("Global Summary"), qsTr("Log Files")]
        currentIndex: root.currentTab
        onActivated: function(idx) {
            root.currentTab = idx
            root._indTipVisible = false
            root._globalTipVisible = false
        }
    }

    TrackingEntrySheet {
        id: trackingEntrySheet
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
    }

    // 新增追踪应用名称输入弹窗
    LSheet {
        id: newAppSheet
        objectName: "newTrackingAppSheet"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        title: qsTr("New App")
        sheetWidth: Theme.space3xl * 12

        LFormSection {
            Layout.fillWidth: true

            LFormRow {
                label: qsTr("App name:")
                LTextField {
                    id: newAppNameField
                    objectName: "newAppNameField"
                    Layout.preferredWidth: Theme.space3xl * 7
                    onAccepted: {
                        if (TrackingEntries.addApp(text) !== "")
                            newAppSheet.close()
                    }
                }
            }
        }

        footerData: [
            Item { Layout.fillWidth: true },
            LButton {
                objectName: "cancelNewAppButton"
                variant: "bordered"
                text: qsTr("Cancel")
                onClicked: newAppSheet.close()
            },
            LButton {
                objectName: "confirmNewAppButton"
                variant: "prominent"
                text: qsTr("OK")
                onClicked: {
                    if (TrackingEntries.addApp(newAppNameField.text) !== "")
                        newAppSheet.close()
                }
            }
        ]
    }

    LMenu {
        id: entryContextMenu
        objectName: "entryContextMenu"
        sourceItem: root.backdropSource

        LMenuItem {
            iconName: "pencil"
            text: qsTr("Edit Entry")
            onTriggered: TrackingEntries.openEdit(TrackingEntries.selectedRow.rowIndex)
        }
        LMenuItem {
            iconName: "trash-2"
            text: qsTr("Delete Entry")
            onTriggered: {
                deleteEntrySlide.reset()
                deleteEntryDialog.open()
            }
        }
    }

    LDialog {
        id: deleteEntryDialog
        objectName: "deleteEntryDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Math.max(Theme.space3xl * 12, Theme.slideConfirmWidth + leftPadding + rightPadding)
        title: qsTr("Delete Tracking Entry")

        ColumnLayout {
            width: deleteEntryDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Delete this tracking entry?")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LSlideToConfirm {
                id: deleteEntrySlide
                objectName: "confirmDeleteEntryButton"
                Layout.fillWidth: true
                text: qsTr("Slide to delete entry")
                busyText: qsTr("Deleting...")
                doneText: qsTr("Deleted")
                destructive: true
                sourceItem: root.backdropSource
                onConfirmed: {
                    TrackingEntries.deleteSelected()
                    deleteEntrySlide.finish()
                    deleteEntryDialog.accept()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                Item { Layout.fillWidth: true }

                LButton {
                    objectName: "cancelDeleteEntryButton"
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: deleteEntryDialog.reject()
                }
            }
        }
    }

    LDialog {
        id: deleteLogDialog
        objectName: "deleteLogDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Math.max(Theme.space3xl * 13, Theme.slideConfirmWidth + leftPadding + rightPadding)
        title: qsTr("Delete Tracking Log")

        ColumnLayout {
            width: deleteLogDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Delete the entire log file and all its entries?\n%1").arg(TrackingEntries.deleteLogFileName)
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LSlideToConfirm {
                id: deleteLogSlide
                objectName: "confirmDeleteLogButton"
                Layout.fillWidth: true
                text: qsTr("Slide to delete log file")
                busyText: qsTr("Deleting...")
                doneText: qsTr("Deleted")
                destructive: true
                sourceItem: root.backdropSource
                onConfirmed: {
                    TrackingEntries.deleteLog()
                    deleteLogSlide.finish()
                    deleteLogDialog.accept()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                Item { Layout.fillWidth: true }

                LButton {
                    objectName: "cancelDeleteLogButton"
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: deleteLogDialog.reject()
                }
            }
        }
    }

    LDialog {
        id: errorDialog
        objectName: "trackingErrorDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Theme.space3xl * 12
        title: root._errorTitle

        ColumnLayout {
            width: errorDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: root._errorMessage
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                LButton {
                    variant: "prominent"
                    text: qsTr("OK")
                    onClicked: errorDialog.accept()
                }
            }
        }
    }
}
