import QtQuick
import theme 1.0

// 胶囊徽标：系统色淡底 + 实色文字，numeric 开启 tnum
Rectangle {
    id: root

    property string text: ""
    property string variant: "neutral"
    property bool numeric: false

    readonly property color _fgColor: {
        switch (variant) {
        case "accent": return Theme.accent
        case "success": return Theme.success
        case "warning": return Theme.warning
        case "danger": return Theme.danger
        default: return Theme.secondaryLabel
        }
    }

    readonly property color _bgColor: {
        switch (variant) {
        case "accent": return Theme.accentSubtle
        case "success": return Theme.successSubtle
        case "warning": return Theme.warningSubtle
        case "danger": return Theme.dangerSubtle
        default: return Theme.fill
        }
    }

    implicitWidth: badgeText.implicitWidth + Theme.spaceSm * 2
    implicitHeight: badgeText.implicitHeight + Theme.spaceXs * 2
    radius: Theme.radiusCapsule
    color: _bgColor

    Text {
        id: badgeText
        anchors.centerIn: parent
        text: root.text
        font: root.numeric ? Theme.numeric : Theme.subheadline
        color: root._fgColor
    }
}
