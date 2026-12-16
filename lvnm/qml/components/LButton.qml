import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 按钮控件：支持 primary / ink / ghost 三种变体与可选图标
Button {
    id: root

    property string variant: "ink"
    property string iconName: ""
    property int iconSize: Theme.iconSm

    readonly property color _fgColor: {
        if (variant === "primary")
            return Theme.accentOn
        if (variant === "ink")
            return Theme.inkOn
        return Theme.textPrimary
    }

    readonly property color _bgColor: {
        if (variant === "primary") {
            if (root.down)
                return Qt.darker(Theme.accent, 1.12)
            return root.hovered ? Theme.accentHover : Theme.accent
        }
        if (variant === "ink") {
            if (root.down)
                return Qt.darker(Theme.ink, 1.08)
            return root.hovered ? Qt.tint(Theme.ink, Theme.bgHover) : Theme.ink
        }
        if (root.down)
            return Theme.bgFill
        return root.hovered ? Theme.bgHover : Qt.rgba(0, 0, 0, 0)
    }

    implicitHeight: Theme.controlHeightMd
    implicitWidth: Math.max(Theme.controlHeightMd, contentItem.implicitWidth + leftPadding + rightPadding)
    leftPadding: Theme.spaceLg
    rightPadding: Theme.spaceLg
    topPadding: 0
    bottomPadding: 0
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    SpringValue {
        id: scaleSpring
        preset: Motion.pop
        value: 1
        target: root.down ? 0.96 : (root.hovered && root.enabled ? 1.01 : 1.0)
    }

    scale: scaleSpring.value

    background: Rectangle {
        radius: Theme.radiusSm
        color: root._bgColor
        border.width: root.variant === "ghost" ? Theme.borderWidth : 0
        border.color: root.hovered ? Theme.borderMedium : Theme.borderSubtle

        Rectangle {
            anchors.fill: parent
            anchors.margins: -(Theme.focusRingWidth + Theme.borderWidth)
            radius: Theme.radiusSm + Theme.focusRingWidth
            color: Qt.rgba(0, 0, 0, 0)
            border.width: Theme.focusRingWidth
            border.color: Theme.focusRing
            visible: root.visualFocus
        }
    }

    contentItem: Row {
        spacing: Theme.spaceSm
        anchors.centerIn: parent

        LIcon {
            anchors.verticalCenter: parent.verticalCenter
            visible: root.iconName !== ""
            name: root.iconName
            size: root.iconSize
            color: root._fgColor
        }

        Text {
            anchors.verticalCenter: parent.verticalCenter
            visible: root.text !== ""
            text: root.text
            font: Qt.font({
                family: Theme.fontSans,
                pixelSize: Theme.fontSizeBody,
                weight: Theme.weightDemiBold
            })
            color: root._fgColor
        }
    }
}
