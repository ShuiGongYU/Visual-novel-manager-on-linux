import QtQuick
import QtQuick.Layouts
import theme 1.0
import components 1.0

// 单游戏游玩记录行：同一天仅首行显示日期，支持双击编辑、右键与行尾菜单
Item {
    id: root

    property int rowIndex: -1
    property string dayText: ""
    property bool firstOfDay: true
    property string timeText: ""
    property string durationText: ""
    property var tags: []
    property bool isShort: false
    property bool editable: true
    property bool showDivider: true

    signal editRequested()
    signal menuRequested(Item anchorItem, real x, real y)

    implicitHeight: Theme.controlHeightLg + Theme.spaceXs * 2

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: Theme.borderWidth
        color: Theme.separator
        visible: root.showDivider
    }

    Rectangle {
        anchors.fill: parent
        anchors.topMargin: Theme.borderWidth
        radius: Theme.radiusControl
        color: rowMouse.containsMouse ? Theme.hoverFill : "transparent"

        Behavior on color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
        }
    }

    MouseArea {
        id: rowMouse
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onDoubleClicked: function(mouse) {
            if (mouse.button === Qt.LeftButton && root.editable)
                root.editRequested()
        }
        onClicked: function(mouse) {
            if (mouse.button === Qt.RightButton && root.editable)
                root.menuRequested(root, mouse.x, mouse.y)
        }
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceSm
        anchors.rightMargin: Theme.spaceXs
        spacing: Theme.spaceMd

        Text {
            Layout.preferredWidth: Theme.statsSessionDayWidth
            text: root.firstOfDay ? root.dayText : ""
            font: Theme.body
            color: Theme.label
            elide: Text.ElideRight
        }

        Text {
            text: root.timeText
            font: Theme.numeric
            color: Theme.secondaryLabel
        }

        Row {
            Layout.fillWidth: true
            spacing: Theme.spaceXs
            clip: true

            Repeater {
                model: root.tags
                delegate: LBadge {
                    required property string modelData
                    text: modelData
                }
            }
        }

        Text {
            text: root.durationText
            font: Theme.numeric
            color: root.isShort ? Theme.secondaryLabel : Theme.label
        }

        LIconButton {
            id: moreBtn
            iconName: "ellipsis"
            iconSize: Theme.iconSm
            implicitWidth: Theme.controlHeightSm + Theme.spaceXs
            implicitHeight: Theme.controlHeightSm + Theme.spaceXs
            enabled: root.editable
            tooltipText: qsTr("Actions")
            onClicked: root.menuRequested(moreBtn, 0, moreBtn.height)
        }
    }
}
