import QtQuick
import theme 1.0

// 胶囊徽标：系统色淡底 + 实色文字，numeric 开启 tnum
Rectangle {
    id: root

    property string text: ""
    property string variant: "neutral"
    property bool numeric: false
    property bool removable: false

    signal removed()

    readonly property color _fgColor: {
        switch (variant) {
        case "accent": return Theme.accent
        case "success": return Theme.successText
        case "warning": return Theme.warning
        case "danger": return Theme.danger
        default: return Theme.secondaryLabel
        }
    }

    readonly property color _bgColor: {
        switch (variant) {
        case "accent": return Theme.accentSubtle
        case "success": return Theme.successBadgeBg
        case "warning": return Theme.warningSubtle
        case "danger": return Theme.dangerSubtle
        default: return Theme.fill
        }
    }

    implicitWidth: badgeRow.implicitWidth + Theme.spaceSm * 2
    implicitHeight: Math.max(badgeText.implicitHeight, root.removable ? Theme.iconSm : 0) + Theme.spaceXs * 2
    radius: Theme.radiusCapsule
    color: _bgColor
    border.width: variant === "success" ? Theme.borderWidth : 0
    border.color: variant === "success" ? Theme.successBorder : "transparent"

    Row {
        id: badgeRow
        anchors.centerIn: parent
        spacing: Theme.spaceXs

        Text {
            id: badgeText
            anchors.verticalCenter: parent.verticalCenter
            text: root.text
            font: root.numeric ? Theme.numeric : Theme.subheadline
            color: root._fgColor
        }

        Item {
            visible: root.removable
            width: Theme.iconSm
            height: Theme.iconSm
            anchors.verticalCenter: parent.verticalCenter

            LIcon {
                anchors.centerIn: parent
                name: "x"
                size: Theme.fontSizeSubheadline
                color: removeMouse.containsMouse ? Theme.label : root._fgColor
            }

            MouseArea {
                id: removeMouse
                objectName: "badgeRemoveArea"
                anchors.fill: parent
                anchors.margins: -Theme.spaceXs
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: root.removed()
            }
        }
    }
}
