import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 图标按钮：支持方形圆角或正圆，内置悬停提示
Button {
    id: root

    property string iconName: ""
    property int iconSize: Theme.iconMd
    property bool circular: false
    property string tooltipText: ""

    implicitWidth: Theme.controlHeightMd
    implicitHeight: Theme.controlHeightMd
    padding: 0
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    SpringValue {
        id: scaleSpring
        preset: Motion.pop
        value: 1
        target: root.down ? 0.92 : 1.0
    }

    scale: scaleSpring.value

    background: Rectangle {
        radius: root.circular ? Theme.radiusPill : Theme.radiusSm
        color: root.down ? Theme.bgFill : (root.hovered ? Theme.bgHover : Qt.rgba(0, 0, 0, 0))
        border.width: Theme.borderWidth
        border.color: root.hovered ? Theme.borderMedium : Theme.borderSubtle

        Rectangle {
            anchors.fill: parent
            anchors.margins: -(Theme.focusRingWidth + Theme.borderWidth)
            radius: root.circular ? Theme.radiusPill : (Theme.radiusSm + Theme.focusRingWidth)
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
            color: root.hovered ? Theme.textPrimary : Theme.textSecondary
        }
    }

    LToolTip {
        visible: root.tooltipText !== "" && root.hovered && root.enabled
        text: root.tooltipText
    }
}
