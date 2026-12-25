import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 统计总览视图：悬浮范围分段控件 + 周期主卡与右侧三数据块 + 游戏排行
Item {
    id: root

    property Item backdropSource: null
    property int topContentInset: 0
    property int bottomContentInset: 0
    property int headerHeight: Theme.controlHeightMd + Theme.spaceMd
    readonly property alias scrollItem: overviewScroll

    signal addAppRequested()

    readonly property int _contentWidth: Math.min(width - Theme.contentInset * 2, Theme.detailContentMaxWidth)
    readonly property int _contentX: Math.max(Theme.contentInset, Math.round((width - _contentWidth) / 2))
    readonly property real _contentTop: topContentInset + headerHeight

    component StatTile: Rectangle {
        id: tile

        property string title: ""
        property string value: ""
        property string detail: ""

        Layout.fillWidth: true
        Layout.fillHeight: true
        radius: Theme.radiusCard
        color: Theme.detailSectionBg
        border.width: Theme.borderWidth
        border.color: Theme.separator

        ColumnLayout {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.margins: Theme.spaceMd
            spacing: Theme.spaceXs / 2

            Text {
                Layout.fillWidth: true
                text: tile.title
                font: Theme.callout
                color: Theme.secondaryLabel
                elide: Text.ElideRight
            }

            Text {
                Layout.fillWidth: true
                text: tile.value
                font: Theme.title2
                color: Theme.label
                elide: Text.ElideRight
            }

            Text {
                Layout.fillWidth: true
                visible: text !== ""
                text: tile.detail
                font: Theme.callout
                color: Theme.secondaryLabel
                elide: Text.ElideRight
            }
        }
    }

    Flickable {
        id: overviewScroll
        objectName: "statsOverviewScroll"
        anchors.fill: parent
        clip: true
        contentWidth: width
        contentHeight: Stats.hasAnyData
            ? mainCol.implicitHeight + root._contentTop + root.bottomContentInset + Theme.spaceMd
            : height
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: LScrollBar {
            topPadding: root.topContentInset
            bottomPadding: root.bottomContentInset
        }
        onOriginYChanged: if (atYBeginning) contentY = originY

        ColumnLayout {
            id: mainCol
            x: root._contentX
            y: root._contentTop
            width: root._contentWidth
            visible: Stats.hasAnyData
            spacing: Theme.spaceMd

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                StatsCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    Text {
                        Layout.fillWidth: true
                        text: Stats.periodTitle
                        font: Theme.callout
                        color: Theme.secondaryLabel
                    }

                    StatsDuration {
                        hours: Stats.totalHours
                        minutes: Stats.totalMinutes
                    }

                    // 无对比数据时透明占位，切换范围不跳高
                    Text {
                        Layout.fillWidth: true
                        text: Stats.compareText || Stats.periodTitle
                        opacity: Stats.compareText ? 1 : 0
                        font: Theme.callout
                        color: Theme.secondaryLabel
                        elide: Text.ElideRight
                    }

                    StatsBarChart {
                        objectName: "overviewChart"
                        Layout.fillWidth: true
                        series: Stats.chart
                        backdropSource: root.backdropSource
                        emptyText: qsTr("No playtime in this period")
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: false
                    Layout.preferredWidth: Theme.statsRightColWidth
                    Layout.fillHeight: true
                    spacing: Theme.spaceMd

                    StatTile {
                        title: qsTr("Active days")
                        value: Stats.activeDaysText
                    }

                    StatTile {
                        title: qsTr("Average per active day")
                        value: Stats.dailyAverageText
                    }

                    StatTile {
                        title: qsTr("Longest session")
                        value: Stats.longestText
                        detail: Stats.longestDateText
                    }
                }
            }

            StatsCard {
                Layout.fillWidth: true
                padding: Theme.spaceMd
                horizontalPadding: Theme.spaceSm

                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: Theme.spaceSm
                    Layout.rightMargin: Theme.spaceXs

                    Text {
                        text: qsTr("Games")
                        font: Theme.headline
                        color: Theme.label
                    }

                    Item { Layout.fillWidth: true }

                    LIconButton {
                        objectName: "statsAddAppButton"
                        iconName: "plus"
                        iconSize: Theme.iconSm
                        implicitWidth: Theme.controlHeightSm + Theme.spaceXs
                        implicitHeight: Theme.controlHeightSm + Theme.spaceXs
                        enabled: TrackingEntries.editable
                        tooltipText: qsTr("Add entry for another app")
                        onClicked: root.addAppRequested()
                    }
                }

                Repeater {
                    model: Stats.ranking

                    delegate: StatsRankRow {
                        Layout.fillWidth: true
                        name: model.name
                        coverUrl: model.coverUrl
                        durationText: model.durationText
                        ratio: model.ratio
                        onActivated: Stats.openGame(model.app)
                    }
                }

                Text {
                    Layout.fillWidth: true
                    Layout.topMargin: Theme.spaceSm
                    Layout.bottomMargin: Theme.spaceSm
                    visible: !Stats.hasPeriodData
                    horizontalAlignment: Text.AlignHCenter
                    text: qsTr("No games played in this period")
                    font: Theme.callout
                    color: Theme.secondaryLabel
                }

                LButton {
                    objectName: "statsShowAllRankingButton"
                    Layout.alignment: Qt.AlignHCenter
                    Layout.topMargin: Theme.spaceXs
                    visible: Stats.hiddenRankingCount > 0
                    variant: "plain"
                    text: qsTr("Show %1 more").arg(Stats.hiddenRankingCount)
                    onClicked: Stats.showAllRanking()
                }
            }
        }
    }

    ColumnLayout {
        objectName: "statsEmptyState"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: Theme.contentInset
        anchors.verticalCenter: parent.verticalCenter
        anchors.verticalCenterOffset: (root.topContentInset - root.bottomContentInset) / 2
        visible: !Stats.hasAnyData
        spacing: Theme.spaceMd

        LIcon {
            Layout.alignment: Qt.AlignHCenter
            name: "chart-column"
            size: Theme.iconLg * 2
            // 图标渲染会丢弃颜色自带的透明度
            opacity: Theme.tertiaryLabel.a
        }

        Text {
            Layout.alignment: Qt.AlignHCenter
            text: qsTr("No playtime recorded yet")
            font: Theme.title2
            color: Theme.label
        }

        Text {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: qsTr("Launch a game to start tracking, or add a manual entry for any app.")
            font: Theme.body
            color: Theme.secondaryLabel
        }

        LButton {
            objectName: "statsEmptyAddButton"
            Layout.alignment: Qt.AlignHCenter
            variant: "bordered"
            iconName: "plus"
            text: qsTr("Add Entry")
            enabled: TrackingEntries.editable
            onClicked: root.addAppRequested()
        }
    }
}
