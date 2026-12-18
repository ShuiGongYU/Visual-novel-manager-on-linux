import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 胶囊按钮：prominent / bordered / plain 三种风格，按下即时缩放 0.97
Button {
    id: root

    property string variant: "bordered"
    property string iconName: ""
    property int iconSize: Theme.iconSm
    property bool destructive: false

    readonly property color _fgColor: {
        if (destructive && variant !== "prominent")
            return Theme.danger
        if (variant === "prominent")
            return Theme.accentOn
        return Theme.label
    }

    readonly property color _bgColor: {
        if (variant === "prominent") {
            if (destructive)
                return root.down ? Qt.darker(Theme.danger, 1.12) : Theme.danger
            return root.down ? Theme.accentPressed : Theme.accent
        }
        if (variant === "bordered") {
            if (root.down)
                return Theme.pressedFill
            return root.hovered ? Theme.hoverFill : Theme.fill
        }
        if (root.down)
            return Theme.pressedFill
        return root.hovered ? Theme.hoverFill : Qt.rgba(0, 0, 0, 0)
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
        preset: Motion.quick
        value: 1
        target: (root.down && root.enabled) ? 0.97 : 1.0
    }

    scale: scaleSpring.value

    background: Rectangle {
        radius: Theme.radiusCapsule
        color: root._bgColor

        Rectangle {
            anchors.fill: parent
            anchors.margins: -(Theme.focusRingWidth + Theme.borderWidth)
            radius: Theme.radiusCapsule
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
            font: Theme.headline
            color: root._fgColor
        }
    }
}
