import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 滑块控件：细轨道与带阴影白色圆形手柄，拖动 1:1 跟手
Slider {
    id: root

    implicitWidth: Theme.space3xl * 6
    implicitHeight: Theme.controlHeightSm
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    background: Rectangle {
        x: root.leftPadding
        y: root.topPadding + root.availableHeight / 2 - height / 2
        width: root.availableWidth
        height: Theme.spaceXs
        radius: Theme.radiusCapsule
        color: Theme.fill

        Rectangle {
            width: root.visualPosition * parent.width
            height: parent.height
            radius: Theme.radiusCapsule
            color: Theme.accent
        }
    }

    handle: Item {
        x: root.leftPadding + root.visualPosition * (root.availableWidth - width)
        y: root.topPadding + root.availableHeight / 2 - height / 2
        width: Theme.spaceLg
        height: Theme.spaceLg

        Rectangle {
            anchors.fill: parent
            anchors.topMargin: Theme.borderWidth
            anchors.bottomMargin: -Theme.borderWidth
            radius: Theme.radiusCapsule
            color: Theme.thumbShadow
        }

        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusCapsule
            color: Theme.thumbColor
            border.width: root.visualFocus ? Theme.focusRingWidth : 0
            border.color: Theme.focusRing
        }
    }
}
