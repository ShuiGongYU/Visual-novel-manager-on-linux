import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 小号玻璃提示框：thin 材质，footnote 字号，fade 弹簧出现
ToolTip {
    id: root

    property Item sourceItem: null

    padding: Theme.spaceSm

    SpringValue {
        id: fadeSpring
        preset: Motion.fade
        value: 0
        target: root.visible ? 1 : 0
    }

    opacity: fadeSpring.value

    background: LGlass {
        level: "thin"
        radius: Theme.radiusSmall
        sourceItem: root.sourceItem
        active: root.visible
    }

    contentItem: Text {
        text: root.text
        font: Theme.footnote
        color: Theme.label
    }
}
