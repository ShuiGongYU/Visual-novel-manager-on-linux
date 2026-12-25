import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 单游戏下钻视图：头部信息卡 + 近 30 天柱状图 + 游玩记录列表
Item {
    id: root

    property Item backdropSource: null
    property int topContentInset: 0
    property int bottomContentInset: 0
    readonly property alias menuOpened: gameMenu.opened
    readonly property bool _gameOpened: Stats.gameOpened

    signal deleteLogRequested()
    signal entryMenuRequested(int rowIndex, Item anchorItem, real x, real y)

    on_GameOpenedChanged: if (_gameOpened) gameScroll.contentY = gameScroll.originY

    Flickable {
        id: gameScroll
        objectName: "gameStatsScroll"
        anchors.fill: parent
        clip: true
        contentWidth: width
        contentHeight: mainCol.implicitHeight + root.topContentInset + root.bottomContentInset + Theme.spaceMd
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: LScrollBar {
            topPadding: root.topContentInset
            bottomPadding: root.bottomContentInset
        }
        onOriginYChanged: if (atYBeginning) contentY = originY

        ColumnLayout {
            id: mainCol
            x: Math.max(Theme.contentInset, Math.round((gameScroll.width - width) / 2))
            y: root.topContentInset
            width: Math.min(gameScroll.width - Theme.contentInset * 2, Theme.detailContentMaxWidth)
            spacing: Theme.spaceMd

            StatsCard {
                Layout.fillWidth: true

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceLg

                    Item {
                        Layout.preferredWidth: Theme.statsGameCoverWidth
                        Layout.preferredHeight: Theme.statsGameCoverHeight

                        Rectangle {
                            anchors.fill: parent
                            radius: Theme.radiusCard
                            color: Theme.accentSubtle
                            visible: !gameCoverImg.visible

                            Text {
                                anchors.centerIn: parent
                                text: Stats.gameName.charAt(0).toUpperCase()
                                font: Theme.largeTitle
                                color: Theme.accent
                            }
                        }

                        LRoundedImage {
                            id: gameCoverImg
                            anchors.fill: parent
                            radius: Theme.radiusCard
                            source: Stats.gameCoverUrl
                            fillMode: Image.PreserveAspectCrop
                            asynchronous: true
                            visible: status === Image.Ready
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignVCenter
                        spacing: Theme.spaceXs

                        Text {
                            Layout.fillWidth: true
                            text: Stats.gameName
                            font: Theme.title2
                            color: Theme.label
                            elide: Text.ElideRight
                        }

                        StatsDuration {
                            hours: Stats.gameTotalHours
                            minutes: Stats.gameTotalMinutes
                        }

                        Text {
                            Layout.fillWidth: true
                            text: Stats.gameSummaryText
                            font: Theme.callout
                            color: Theme.secondaryLabel
                            elide: Text.ElideRight
                        }
                    }

                    LIconButton {
                        id: gameMenuBtn
                        objectName: "gameStatsMenuButton"
                        Layout.alignment: Qt.AlignTop
                        iconName: "ellipsis"
                        enabled: TrackingEntries.editable && TrackingEntries.canDeleteLog
                        tooltipText: qsTr("More actions")
                        onClicked: gameMenu.popup(gameMenuBtn, 0, gameMenuBtn.height)
                    }
                }
            }

            StatsCard {
                Layout.fillWidth: true

                Text {
                    text: qsTr("Last 30 days")
                    font: Theme.headline
                    color: Theme.label
                }

                StatsBarChart {
                    objectName: "gameStatsChart"
                    Layout.fillWidth: true
                    series: Stats.gameChart
                    backdropSource: root.backdropSource
                    emptyText: qsTr("No playtime in the last 30 days")
                }
            }

            StatsCard {
                Layout.fillWidth: true
                horizontalPadding: Theme.spaceSm

                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: Theme.spaceSm

                    Text {
                        text: qsTr("Sessions")
                        font: Theme.headline
                        color: Theme.label
                    }

                    Item { Layout.fillWidth: true }

                    LButton {
                        objectName: "addEntryButton"
                        variant: "plain"
                        iconName: "plus"
                        text: qsTr("Add Entry")
                        enabled: TrackingEntries.editable && TrackingEntries.currentApp !== ""
                        onClicked: TrackingEntries.openAdd()
                    }
                }

                Text {
                    objectName: "sessionsLockNotice"
                    Layout.fillWidth: true
                    Layout.leftMargin: Theme.spaceSm
                    Layout.rightMargin: Theme.spaceSm
                    visible: !TrackingEntries.editable
                    text: TrackingEntries.lockReason
                    font: Theme.callout
                    color: Theme.warning
                    wrapMode: Text.WordWrap
                }

                Repeater {
                    model: TrackingEntries.sessions

                    delegate: SessionRow {
                        Layout.fillWidth: true
                        rowIndex: model.rowIndex
                        dayText: model.dayText
                        firstOfDay: model.firstOfDay
                        timeText: model.timeText
                        durationText: model.durationText
                        tags: model.tags
                        isShort: model.isShort
                        editable: TrackingEntries.editable
                        showDivider: index > 0
                        onEditRequested: TrackingEntries.openEdit(rowIndex)
                        onMenuRequested: function(anchorItem, x, y) {
                            root.entryMenuRequested(rowIndex, anchorItem, x, y)
                        }
                    }
                }

                Text {
                    Layout.fillWidth: true
                    Layout.topMargin: Theme.spaceMd
                    Layout.bottomMargin: Theme.spaceMd
                    visible: TrackingEntries.totalRowCount === 0
                    horizontalAlignment: Text.AlignHCenter
                    text: qsTr("No tracking entries available")
                    font: Theme.callout
                    color: Theme.secondaryLabel
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: Theme.spaceSm
                    visible: TrackingEntries.foldedShortCount > 0 || TrackingEntries.hiddenSessionCount > 0

                    LButton {
                        objectName: "toggleShortSessionsButton"
                        visible: TrackingEntries.foldedShortCount > 0
                        variant: "plain"
                        text: TrackingEntries.showShort
                            ? qsTr("Hide short sessions")
                            : qsTr("Show %1 sessions under 1 minute").arg(TrackingEntries.foldedShortCount)
                        onClicked: TrackingEntries.showShort = !TrackingEntries.showShort
                    }

                    Item { Layout.fillWidth: true }

                    LButton {
                        objectName: "showMoreSessionsButton"
                        visible: TrackingEntries.hiddenSessionCount > 0
                        variant: "plain"
                        text: qsTr("Show more (%1)").arg(TrackingEntries.hiddenSessionCount)
                        onClicked: TrackingEntries.showMore()
                    }
                }
            }
        }
    }

    LMenu {
        id: gameMenu
        objectName: "gameStatsMenu"
        sourceItem: root.backdropSource

        LMenuItem {
            objectName: "deleteLogMenuItem"
            iconName: "trash-2"
            destructive: true
            text: qsTr("Delete Log File")
            onTriggered: root.deleteLogRequested()
        }
    }
}
