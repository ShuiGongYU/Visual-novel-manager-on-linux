import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 圆形图标按钮：plain 风格，悬停显示中性填充，按下即时缩放
Button {
    id: root

    property string iconName: ""
    property int iconSize: Theme.iconMd
    property real iconRotation: 0
    property string tooltipText: ""

    implicitWidth: Theme.controlHeightMd
    implicitHeight: Theme.controlHeightMd
    padding: 0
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
        color: root.down ? Theme.pressedFill : (root.hovered ? Theme.hoverFill : Qt.rgba(0, 0, 0, 0))
        border.width: (root.hovered || root.down) ? Theme.borderWidth : 0
        border.color: Theme.separator

        Behavior on color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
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

    contentItem: Item {
        LIcon {
            anchors.centerIn: parent
            name: root.iconName
            size: root.iconSize
            rotation: root.iconRotation
            color: root.hovered ? Theme.label : Theme.secondaryLabel
        }
    }

    LToolTip {
        visible: root.tooltipText !== "" && root.hovered && root.enabled
        text: root.tooltipText
    }
}
