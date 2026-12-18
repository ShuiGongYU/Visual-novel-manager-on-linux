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
    property string tooltipText: ""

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
    leftPadding: text !== "" ? Theme.spaceLg : Theme.spaceSm
    rightPadding: text !== "" ? Theme.spaceLg : Theme.spaceSm
    topPadding: 0
    bottomPadding: 0
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    SpringValue {
        id: scaleSpring
        preset: Motion.quick
        value: 1
        target: (root.down && root.enabled) ? 0.97 : 1.0
    }

    SpringValue {
        id: hoverSheenSpring
        preset: Motion.quick
        value: 0
        target: (root.hovered && root.enabled && Theme.liquidOptics) ? 1.0 : 0.0
    }

    scale: scaleSpring.value

    background: Rectangle {
        radius: Theme.radiusCapsule
        color: root._bgColor
        border.width: root.variant === "bordered" ? Theme.borderWidth : 0
        border.color: root.variant === "bordered" ? Theme.separator : Qt.rgba(0, 0, 0, 0)

        Behavior on color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
        }
        Behavior on border.color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
        }

        // 胶囊顶边微光泽，模拟液态玻璃表面反光
        Rectangle {
            anchors.fill: parent
            anchors.margins: Theme.borderWidth
            radius: Theme.radiusCapsule
            visible: root.variant !== "plain" && !Theme.reduceTransparency
            opacity: (root.variant === "prominent" ? 0.28 : 0.45) + 0.25 * hoverSheenSpring.value
            gradient: Gradient {
                GradientStop { position: 0.0; color: Theme.dark ? Qt.rgba(1, 1, 1, 0.24) : Qt.rgba(1, 1, 1, 0.72) }
                GradientStop { position: 0.48; color: Qt.rgba(1, 1, 1, 0.0) }
                GradientStop { position: 1.0; color: Qt.rgba(1, 1, 1, 0.0) }
            }
        }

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

    LToolTip {
        visible: root.tooltipText !== "" && root.hovered && root.enabled
        text: root.tooltipText
    }
}
