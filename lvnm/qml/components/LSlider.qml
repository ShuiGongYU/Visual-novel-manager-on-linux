import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 滑块控件：拖动或悬停时手柄由 pop 弹簧放大
Slider {
    id: root

    implicitWidth: Theme.space3xl * 6
    implicitHeight: Theme.controlHeightSm
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    SpringValue {
        id: handleScale
        preset: Motion.pop
        value: 1
        target: root.pressed ? 1.25 : (root.hovered ? 1.1 : 1.0)
    }

    background: Rectangle {
        x: root.leftPadding
        y: root.topPadding + root.availableHeight / 2 - height / 2
        width: root.availableWidth
        height: Theme.spaceXs
        radius: Theme.radiusPill
        color: Theme.bgFill

        Rectangle {
            width: root.visualPosition * parent.width
            height: parent.height
            radius: Theme.radiusPill
            color: Theme.accent
        }
    }

    handle: Rectangle {
        x: root.leftPadding + root.visualPosition * (root.availableWidth - width)
        y: root.topPadding + root.availableHeight / 2 - height / 2
        width: Theme.spaceLg
        height: Theme.spaceLg
        radius: Theme.radiusPill
        color: Theme.thumbColor
        scale: handleScale.value
        border.width: root.visualFocus ? Theme.focusRingWidth : Theme.borderWidth
        border.color: root.visualFocus ? Theme.focusRing : Theme.borderMedium
    }
}
