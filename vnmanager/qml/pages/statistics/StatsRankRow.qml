import QtQuick
import QtQuick.Layouts
import theme 1.0
import components 1.0

// 游戏排行行：竖版 3:4 封面/首字缩略图、名称、时长与相对第一名比例条，支持鼠标与键盘触发
Item {
    id: root

    property string name: ""
    property url coverUrl: ""
    property string durationText: ""
    property real ratio: 0.0

    signal activated()

    implicitHeight: Theme.statsRankCoverHeight + Theme.spaceSm * 2
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: root.name

    Keys.onReturnPressed: root.activated()
    Keys.onEnterPressed: root.activated()
    Keys.onSpacePressed: root.activated()

    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusCard
        color: rowMouse.pressed
            ? Theme.pressedFill
            : (rowMouse.containsMouse ? Theme.hoverFill : "transparent")
        border.width: root.activeFocus ? Theme.focusRingWidth : 0
        border.color: Theme.focusRing

        Behavior on color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
        }
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceSm
        anchors.rightMargin: Theme.spaceSm
        spacing: Theme.spaceMd

        Item {
            Layout.preferredWidth: Theme.statsRankCoverWidth
            Layout.preferredHeight: Theme.statsRankCoverHeight

            Rectangle {
                anchors.fill: parent
                radius: Theme.radiusSmall
                color: Theme.accentSubtle
                visible: !coverImg.visible

                Text {
                    anchors.centerIn: parent
                    text: root.name.charAt(0).toUpperCase()
                    font: Theme.headline
                    color: Theme.accent
                }
            }

            LRoundedImage {
                id: coverImg
                anchors.fill: parent
                radius: Theme.radiusSmall
                source: root.coverUrl
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                visible: status === Image.Ready
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceXs

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                Text {
                    Layout.fillWidth: true
                    text: root.name
                    font: Theme.headline
                    color: Theme.label
                    elide: Text.ElideRight
                }

                Text {
                    text: root.durationText
                    font: Theme.numeric
                    color: Theme.label
                }
            }

            LProgressBar {
                Layout.fillWidth: true
                value: root.ratio
            }
        }
    }

    MouseArea {
        id: rowMouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: root.activated()
    }
}
