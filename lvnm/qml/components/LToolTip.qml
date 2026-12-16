import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 悬停提示框：淡入由 fade 弹簧驱动
ToolTip {
    id: root

    padding: Theme.spaceSm

    SpringValue {
        id: fadeSpring
        preset: Motion.fade
        value: 0
        target: root.visible ? 1 : 0
    }

    opacity: fadeSpring.value

    background: Rectangle {
        radius: Theme.radiusSm
        color: Theme.bgElevated
        border.width: Theme.borderWidth
        border.color: Theme.borderMedium
    }

    contentItem: Text {
        text: root.text
        font: Theme.caption
        color: Theme.textPrimary
    }
}
