import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 个性化画像视图：口味画像、游玩习惯、进度与待玩三组卡片
Item {
    id: root

    property Item backdropSource: null
    property Item overlayParent: null
    property int topContentInset: 0
    property int bottomContentInset: 0
    property int headerHeight: Theme.controlHeightMd + Theme.spaceMd
    readonly property alias scrollItem: profileScroll

    signal jumpToFilter(string kind, string value)
    signal jumpToGames(string title, var names)

    readonly property int _contentWidth: Math.min(width - Theme.contentInset * 2, Theme.detailContentMaxWidth)
    readonly property int _contentX: Math.max(Theme.contentInset, Math.round((width - _contentWidth) / 2))
    readonly property real _contentTop: topContentInset + headerHeight
    readonly property int _columns: _contentWidth >= Theme.statsProfileTwoColBreakpoint ? 2 : 1

    function _openDrill(item, rect) {
        var pos = item.mapToItem(drillAnchor.parent, rect.x, rect.y)
        drillAnchor.x = pos.x
        drillAnchor.y = pos.y
        drillAnchor.width = rect.width
        drillAnchor.height = rect.height
        drillPopup.open()
    }

    function _statusColor(key) {
        switch (key) {
        case "completed": return Theme.statsStatusCompleted
        case "playing": return Theme.statsStatusPlaying
        case "on_hold": return Theme.statsStatusOnHold
        default: return Theme.statsStatusNotStarted
        }
    }

    Connections {
        target: Profile
        function onNavigateToFilter(kind, value) {
            root.jumpToFilter(kind, value)
        }
        function onNavigateToGames(title, names) {
            root.jumpToGames(title, names)
        }
    }

    component SectionHeading: Text {
        Layout.fillWidth: true
        Layout.topMargin: Theme.spaceSm
        font: Theme.title3
        color: Theme.label
    }

    component RecordTile: Rectangle {
        id: rec
        property string title: ""
        property string value: ""
        property string detail: ""
        property bool clickable: false
        signal activated()

        Layout.fillWidth: true
        Layout.fillHeight: true
        implicitHeight: recCol.implicitHeight + Theme.spaceMd * 2
        radius: Theme.radiusCard
        color: recMouse.pressed ? Theme.pressedFill : (recMouse.containsMouse ? Theme.hoverFill : "transparent")
        border.width: rec.activeFocus ? Theme.focusRingWidth : 0
        border.color: Theme.focusRing
        activeFocusOnTab: rec.clickable
        Accessible.role: rec.clickable ? Accessible.Button : Accessible.StaticText
        Accessible.name: rec.title + " " + rec.value

        Keys.onReturnPressed: if (rec.clickable) rec.activated()
        Keys.onEnterPressed: if (rec.clickable) rec.activated()
        Keys.onSpacePressed: if (rec.clickable) rec.activated()

        ColumnLayout {
            id: recCol
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.spaceMd
            spacing: Theme.spaceXs / 2

            Text {
                Layout.fillWidth: true
                text: rec.title
                font: Theme.callout
                color: Theme.secondaryLabel
                elide: Text.ElideRight
            }

            Text {
                Layout.fillWidth: true
                // 纯数字与中文行高不同，固定后三块的说明文字才在一条线上
                Layout.preferredHeight: Theme.digitRollHeight
                verticalAlignment: Text.AlignVCenter
                text: rec.value
                font: Theme.title2
                color: Theme.label
                elide: Text.ElideRight
            }

            Text {
                Layout.fillWidth: true
                visible: rec.detail !== ""
                text: rec.detail
                font: Theme.callout
                color: Theme.secondaryLabel
                elide: Text.ElideRight
            }
        }

        MouseArea {
            id: recMouse
            anchors.fill: parent
            enabled: rec.clickable
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: rec.activated()
        }
    }

    component ChartLegend: Row {
        property alias color: swatch.color
        property alias text: caption.text

        spacing: Theme.spaceXs

        Rectangle {
            id: swatch
            anchors.verticalCenter: parent.verticalCenter
            width: Theme.statsHeatmapLegendSize
            height: Theme.statsHeatmapLegendSize
            radius: Theme.statsHeatmapRadius
        }

        Text {
            id: caption
            font: Theme.footnote
            color: Theme.secondaryLabel
        }
    }

    component EmptyHint: Text {
        Layout.fillWidth: true
        Layout.topMargin: Theme.spaceMd
        Layout.bottomMargin: Theme.spaceMd
        font: Theme.callout
        color: Theme.secondaryLabel
        wrapMode: Text.WordWrap
    }

    Flickable {
        id: profileScroll
        objectName: "statsProfileScroll"
        anchors.fill: parent
        clip: true
        contentWidth: width
        contentHeight: mainCol.implicitHeight + root._contentTop + root.bottomContentInset + Theme.spaceLg
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: LScrollBar {
            topPadding: root.topContentInset
            bottomPadding: root.bottomContentInset
        }
        onOriginYChanged: if (atYBeginning) contentY = originY

        // 首次结果到达前留空，避免闪空状态
        ColumnLayout {
            id: mainCol
            x: root._contentX
            y: root._contentTop
            width: root._contentWidth
            visible: Profile.loaded && Profile.totalGames > 0
            spacing: Theme.spaceMd

            SectionHeading { text: qsTr("Taste") }

            GridLayout {
                Layout.fillWidth: true
                columns: root._columns
                columnSpacing: Theme.spaceMd
                rowSpacing: Theme.spaceMd

                StatsCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceSm

                        Text {
                            text: qsTr("Themes")
                            font: Theme.headline
                            color: Theme.label
                        }

                        LSegmented {
                            objectName: "profileTagTabSegmented"
                            compact: true
                            model: [qsTr("Themes", "tab"), qsTr("Characters")]
                            currentIndex: Profile.tagTab === "character" ? 1 : 0
                            onActivated: function(idx) {
                                Profile.setTagTab(idx === 1 ? "character" : "theme")
                            }
                        }

                        Item { Layout.fillWidth: true }

                        LIconButton {
                            objectName: "profileRevealAllButton"
                            visible: Profile.hasHiddenTags
                            iconName: Profile.allHiddenRevealed ? "eye-off" : "eye"
                            iconSize: Theme.iconSm
                            implicitWidth: Theme.controlHeightSm + Theme.spaceXs
                            implicitHeight: Theme.controlHeightSm + Theme.spaceXs
                            tooltipText: Profile.allHiddenRevealed ? qsTr("Blur hidden tags") : qsTr("Reveal hidden tags")
                            onClicked: Profile.toggleAllHiddenTags()
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        visible: Profile.hasTags
                        text: Profile.tagSubtitle
                        font: Theme.callout
                        color: Theme.secondaryLabel
                        wrapMode: Text.WordWrap
                    }

                    Repeater {
                        model: Profile.tagModel
                        delegate: ProfileBarRow {
                            Layout.fillWidth: true
                            backdropSource: root.backdropSource
                            name: model.name
                            valueText: model.valueText
                            ratio: model.ratio
                            hidden: model.hidden
                            valueWidth: Theme.statsTagValueWidth
                            onActivated: Profile.clickTag(model.key)
                        }
                    }

                    EmptyHint {
                        visible: !Profile.hasTags
                        text: Profile.hasTagData
                            ? qsTr("No clear preference yet.")
                            : qsTr("Themes come from VNDB. Match your games there to see them.")
                    }
                }

                StatsCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    Text {
                        text: qsTr("Ratings")
                        font: Theme.headline
                        color: Theme.label
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: Profile.hasRatings
                        spacing: Theme.spaceXs

                        Row {
                            spacing: Theme.spaceXs
                            Text {
                                text: Profile.ratingAvgText
                                font: Theme.largeTitle
                                color: Theme.label
                            }
                            Text {
                                anchors.bottom: parent.bottom
                                anchors.bottomMargin: Theme.spaceXs
                                text: qsTr("your average")
                                font: Theme.callout
                                color: Theme.secondaryLabel
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            visible: text !== ""
                            text: Profile.ratingCompareText
                            font: Theme.callout
                            color: Theme.secondaryLabel
                            wrapMode: Text.WordWrap
                        }

                        StatsBarChart {
                            objectName: "profileRatingChart"
                            Layout.fillWidth: true
                            series: Profile.ratingChart
                            backdropSource: root.backdropSource
                            clickable: true
                            onColumnActivated: function(idx) {
                                Profile.clickRatingColumn(idx)
                            }
                        }

                        Row {
                            spacing: Theme.spaceMd
                            ChartLegend { color: Theme.accent; text: qsTr("You") }
                            ChartLegend { color: Theme.statsChartRef; text: qsTr("Public") }
                        }
                    }

                    EmptyHint {
                        visible: !Profile.hasRatings
                        text: qsTr("Rate a few games to see how your scores compare.")
                    }
                }

                StatsCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    Text {
                        text: qsTr("Top developers")
                        font: Theme.headline
                        color: Theme.label
                    }

                    Repeater {
                        model: Profile.devModel
                        delegate: ProfileBarRow {
                            Layout.fillWidth: true
                            backdropSource: root.backdropSource
                            name: model.name
                            valueText: model.valueText
                            ratio: model.ratio
                            onActivated: Profile.clickDeveloper(model.key)
                        }
                    }

                    EmptyHint {
                        visible: !Profile.hasDevelopers
                        text: qsTr("No developer data yet.")
                    }
                }

                StatsCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    Text {
                        text: qsTr("Most heard voice actors")
                        font: Theme.headline
                        color: Theme.label
                    }

                    Repeater {
                        model: Profile.vaModel
                        delegate: ProfileBarRow {
                            Layout.fillWidth: true
                            backdropSource: root.backdropSource
                            name: model.name
                            valueText: model.valueText
                            ratio: model.ratio
                            onActivated: Profile.clickVoiceActor(model.key)
                        }
                    }

                    EmptyHint {
                        visible: !Profile.hasVoiceActors
                        text: qsTr("Match your games with metadata to see voice actors.")
                    }
                }
            }

            SectionHeading { text: qsTr("Play habits") }

            StatsCard {
                Layout.fillWidth: true
                visible: !Habits.hasData

                Text {
                    Layout.fillWidth: true
                    Layout.topMargin: Theme.spaceMd
                    Layout.bottomMargin: Theme.spaceMd
                    horizontalAlignment: Text.AlignHCenter
                    text: qsTr("Launch a game to start building your play habits.")
                    font: Theme.callout
                    color: Theme.secondaryLabel
                }
            }

            GridLayout {
                Layout.fillWidth: true
                visible: Habits.hasData
                columns: root._columns
                columnSpacing: Theme.spaceMd
                rowSpacing: Theme.spaceMd

                StatsCard {
                    Layout.fillWidth: true
                    Layout.columnSpan: root._columns

                    Text {
                        text: qsTr("Play calendar")
                        font: Theme.headline
                        color: Theme.label
                    }

                    HabitHeatmap {
                        id: heatmap
                        objectName: "habitHeatmap"
                        Layout.fillWidth: true
                        cells: Habits.heatmapCells
                        months: Habits.heatmapMonths
                        weekdayLabels: Habits.weekdayRowLabels
                        backdropSource: root.backdropSource
                        onCellActivated: function(cellIndex, cellRect) {
                            if (Habits.openDay(cellIndex))
                                root._openDrill(heatmap, cellRect)
                        }
                    }
                }

                StatsCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    Text {
                        text: qsTr("Active hours")
                        font: Theme.headline
                        color: Theme.label
                    }

                    Text {
                        Layout.fillWidth: true
                        text: Habits.hourSubtitle
                        font: Theme.callout
                        color: Theme.secondaryLabel
                        wrapMode: Text.WordWrap
                    }

                    StatsBarChart {
                        id: hourChart
                        objectName: "habitsHourChart"
                        Layout.fillWidth: true
                        series: Habits.hourChart
                        backdropSource: root.backdropSource
                        clickable: true
                        onColumnActivated: function(idx) {
                            if (Habits.openHour(idx))
                                root._openDrill(hourChart, hourChart.columnRect(idx))
                        }
                    }
                }

                StatsCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    Text {
                        text: qsTr("Days of the week")
                        font: Theme.headline
                        color: Theme.label
                    }

                    Text {
                        Layout.fillWidth: true
                        text: Habits.weekdaySubtitle
                        font: Theme.callout
                        color: Theme.secondaryLabel
                        wrapMode: Text.WordWrap
                    }

                    StatsBarChart {
                        id: weekdayChart
                        objectName: "habitsWeekdayChart"
                        Layout.fillWidth: true
                        series: Habits.weekdayChart
                        backdropSource: root.backdropSource
                        clickable: true
                        onColumnActivated: function(idx) {
                            if (Habits.openWeekday(idx))
                                root._openDrill(weekdayChart, weekdayChart.columnRect(idx))
                        }
                    }
                }

                StatsCard {
                    Layout.fillWidth: true
                    Layout.columnSpan: root._columns
                    padding: Theme.spaceXs

                    GridLayout {
                        Layout.fillWidth: true
                        columns: root._columns === 2 ? 3 : 1
                        columnSpacing: 0
                        rowSpacing: 0
                        uniformCellWidths: true

                        RecordTile {
                            id: streakTile
                            title: qsTr("Longest streak")
                            value: Habits.streakValue
                            detail: Habits.streakDetail
                            clickable: Habits.streakDetail !== ""
                            onActivated: {
                                if (Habits.openStreak())
                                    root._openDrill(streakTile, Qt.rect(0, 0, streakTile.width, streakTile.height))
                            }
                        }

                        RecordTile {
                            id: bestDayTile
                            title: qsTr("Most active day")
                            value: Habits.bestDayValue
                            detail: Habits.bestDayDetail
                            clickable: Habits.bestDayDetail !== ""
                            onActivated: {
                                if (Habits.openBestDay())
                                    root._openDrill(bestDayTile, Qt.rect(0, 0, bestDayTile.width, bestDayTile.height))
                            }
                        }

                        RecordTile {
                            title: qsTr("Latest night")
                            value: Habits.latestNightValue
                            detail: Habits.latestNightDetail
                            clickable: Habits.latestNightApp !== ""
                            onActivated: Stats.openGame(Habits.latestNightApp)
                        }
                    }
                }
            }

            SectionHeading { text: qsTr("Progress & backlog") }

            GridLayout {
                Layout.fillWidth: true
                columns: root._columns
                columnSpacing: Theme.spaceMd
                rowSpacing: Theme.spaceMd

                StatsCard {
                    Layout.fillWidth: true
                    Layout.columnSpan: root._columns

                    Text {
                        text: qsTr("Completion progress")
                        font: Theme.headline
                        color: Theme.label
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.topMargin: Theme.spaceXs
                        Layout.preferredHeight: Theme.statsStatusBarHeight
                        spacing: Theme.statsHeatmapGap

                        Repeater {
                            model: Profile.statusSegments
                            delegate: Rectangle {
                                required property var modelData
                                visible: modelData.count > 0
                                Layout.fillWidth: true
                                Layout.preferredWidth: modelData.count
                                Layout.minimumWidth: Theme.spaceXs
                                Layout.fillHeight: true
                                radius: Theme.radiusSmall / 2
                                color: root._statusColor(modelData.key)

                                Rectangle {
                                    anchors.fill: parent
                                    radius: parent.radius
                                    color: segMouse.containsMouse ? Theme.hoverFill : "transparent"
                                }

                                MouseArea {
                                    id: segMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: Profile.clickStatus(modelData.key)
                                }
                            }
                        }
                    }

                    Flow {
                        Layout.fillWidth: true
                        Layout.topMargin: Theme.spaceXs
                        Layout.leftMargin: -Theme.spaceXs
                        spacing: Theme.spaceSm

                        Repeater {
                            model: Profile.statusSegments
                            delegate: Item {
                                required property var modelData
                                readonly property bool canClick: modelData.count > 0
                                width: legRow.implicitWidth + Theme.spaceSm
                                height: Theme.controlHeightSm
                                activeFocusOnTab: canClick
                                Accessible.role: canClick ? Accessible.Button : Accessible.StaticText
                                Accessible.name: modelData.label + " " + modelData.count
                                Keys.onReturnPressed: Profile.clickStatus(modelData.key)
                                Keys.onEnterPressed: Profile.clickStatus(modelData.key)
                                Keys.onSpacePressed: Profile.clickStatus(modelData.key)

                                Rectangle {
                                    anchors.fill: parent
                                    radius: Theme.radiusSmall
                                    color: legMouse.pressed
                                        ? Theme.pressedFill
                                        : (legMouse.containsMouse ? Theme.hoverFill : "transparent")
                                    border.width: parent.activeFocus ? Theme.focusRingWidth : 0
                                    border.color: Theme.focusRing
                                }

                                Row {
                                    id: legRow
                                    anchors.centerIn: parent
                                    spacing: Theme.spaceXs

                                    Rectangle {
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: Theme.statsHeatmapLegendSize
                                        height: Theme.statsHeatmapLegendSize
                                        radius: Theme.statsHeatmapRadius
                                        color: root._statusColor(modelData.key)
                                    }

                                    Text {
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: modelData.label
                                        font: Theme.callout
                                        color: canClick ? Theme.label : Theme.tertiaryLabel
                                    }

                                    Text {
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: String(modelData.count)
                                        font: Theme.numeric
                                        color: canClick ? Theme.label : Theme.tertiaryLabel
                                    }
                                }

                                MouseArea {
                                    id: legMouse
                                    anchors.fill: parent
                                    enabled: canClick
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: Profile.clickStatus(modelData.key)
                                }
                            }
                        }
                    }
                }

                StatsCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    Text {
                        text: qsTr("Time to clear backlog")
                        font: Theme.headline
                        color: Theme.label
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: Profile.hasBacklog
                        spacing: Theme.spaceXs

                        Row {
                            visible: Profile.hasBacklogLengths
                            spacing: Theme.spaceXs
                            Text {
                                text: String(Profile.backlogHours)
                                font: Theme.largeTitle
                                color: Theme.label
                            }
                            Text {
                                anchors.bottom: parent.bottom
                                anchors.bottomMargin: Theme.spaceXs
                                text: qsTr("hr")
                                font: Theme.headline
                                color: Theme.label
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            visible: Profile.hasBacklogLengths
                            text: Profile.backlogEstimateText
                            font: Theme.callout
                            color: Theme.secondaryLabel
                            wrapMode: Text.WordWrap
                        }

                        Flow {
                            Layout.fillWidth: true
                            // 抵消按钮自带的左侧留白
                            Layout.leftMargin: -Theme.spaceLg

                            LButton {
                                objectName: "profileBacklogKnownLink"
                                variant: "plain"
                                visible: Profile.hasBacklogLengths
                                text: Profile.backlogKnownText
                                onClicked: Profile.clickBacklogBucket("known")
                            }

                            LButton {
                                objectName: "profileBacklogUnknownLink"
                                variant: "plain"
                                visible: text !== ""
                                text: Profile.backlogUnknownText
                                onClicked: Profile.clickBacklogBucket("unknown")
                            }
                        }
                    }

                    EmptyHint {
                        visible: !Profile.hasBacklog
                        text: qsTr("Nothing left in your backlog.")
                    }
                }

                StatsCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    Text {
                        text: qsTr("Backlog length")
                        font: Theme.headline
                        color: Theme.label
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: Profile.hasBacklogLengths
                        spacing: Theme.spaceXs

                        Repeater {
                            model: Profile.lengthModel
                            delegate: ProfileBarRow {
                                Layout.fillWidth: true
                                backdropSource: root.backdropSource
                                name: model.name
                                valueText: model.valueText
                                ratio: model.ratio
                                enabled: model.ratio > 0
                                onActivated: Profile.clickBacklogBucket(model.key)
                            }
                        }
                    }

                    EmptyHint {
                        visible: !Profile.hasBacklogLengths
                        text: Profile.hasBacklog
                            ? qsTr("Match your games with metadata to see their length.")
                            : qsTr("Nothing left in your backlog.")
                    }
                }
            }
        }
    }

    // 全库为空状态
    ColumnLayout {
        objectName: "profileEmptyState"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: Theme.contentInset
        anchors.verticalCenter: parent.verticalCenter
        anchors.verticalCenterOffset: (root.topContentInset - root.bottomContentInset) / 2
        visible: Profile.loaded && Profile.totalGames === 0
        spacing: Theme.spaceMd

        LIcon {
            Layout.alignment: Qt.AlignHCenter
            name: "chart-column"
            size: Theme.iconLg * 2
            opacity: Theme.tertiaryLabel.a
        }

        Text {
            Layout.alignment: Qt.AlignHCenter
            text: qsTr("Your library is empty")
            font: Theme.title2
            color: Theme.label
        }

        Text {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: qsTr("Add games to see your taste profile and backlog insights.")
            font: Theme.body
            color: Theme.secondaryLabel
        }
    }

    // 图表的格子和柱子不是独立控件，用它给弹层定位
    Item {
        id: drillAnchor
        parent: root.overlayParent ? root.overlayParent : root
        width: 1
        height: 1
    }

    LPopover {
        id: drillPopup
        objectName: "habitDrillPopup"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        popupWidth: Theme.statsPopupWidth
        popupHeight: drillCol.implicitHeight + topPadding + bottomPadding
        anchorItem: drillAnchor
        // 拿到焦点才能响应 Esc
        focus: true

        ColumnLayout {
            id: drillCol
            width: parent.width
            spacing: Theme.spaceXs

            Text {
                Layout.fillWidth: true
                Layout.leftMargin: Theme.spaceSm
                text: Habits.popupTitle
                font: Theme.headline
                color: Theme.label
                elide: Text.ElideRight
            }

            ListView {
                readonly property int rowHeight: Theme.statsRankCoverHeight + Theme.spaceSm * 2

                Layout.fillWidth: true
                implicitHeight: Math.min(count, 6) * rowHeight
                clip: true
                model: Habits.popupModel
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: LScrollBar {}

                delegate: StatsRankRow {
                    width: ListView.view.width
                    name: model.name
                    coverUrl: model.coverUrl
                    durationText: model.durationText
                    ratio: model.ratio
                    onActivated: {
                        drillPopup.close()
                        Stats.openGame(model.app)
                    }
                }
            }
        }
    }
}
