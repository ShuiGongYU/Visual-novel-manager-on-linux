import QtQuick
import theme 1.0

// 小胶囊徽标：支持 neutral / accent / success / warning / danger 变体与等宽数字
Rectangle {
    id: root

    property string text: ""
    property string variant: "neutral"
    property bool numeric: false

    readonly property color _fgColor: {
        switch (variant) {
        case "accent": return Theme.accentHover
        case "success": return Theme.success
        case "warning": return Theme.warning
        case "danger": return Theme.danger
        default: return Theme.textSecondary
        }
    }

    readonly property color _bgColor: {
        switch (variant) {
        case "accent": return Theme.accentSubtle
        case "success": return Theme.successSubtle
        case "warning": return Theme.warningSubtle
        case "danger": return Theme.dangerSubtle
        default: return Theme.bgFill
        }
    }

    implicitWidth: badgeText.implicitWidth + Theme.spaceSm * 2
    implicitHeight: badgeText.implicitHeight + Theme.spaceXs * 2
    radius: Theme.radiusPill
    color: _bgColor

    Text {
        id: badgeText
        anchors.centerIn: parent
        text: root.text
        font: root.numeric
            ? Theme.numeric
            : Qt.font({
                family: Theme.fontSans,
                pixelSize: Theme.fontSizeCaption,
                weight: Theme.weightDemiBold
            })
        color: root._fgColor
    }
}
