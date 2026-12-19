import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 小号玻璃提示框：thin 材质，footnote 字号，fade 弹簧出现
ToolTip {
    id: root

    property Item sourceItem: null
    property bool _active: false

    padding: Theme.spaceSm

    exit: Transition {
        PauseAnimation { duration: Motion.exitDurationQuick }
    }

    SpringValue {
        id: fadeSpring
        preset: Motion.fade
        value: 0
        target: root._active ? 1 : 0
    }

    onAboutToShow: {
        if (!visible) {
            fadeSpring.jump(0)
        }
        _active = true
    }

    onAboutToHide: {
        _active = false
    }

    onClosed: {
        _active = false
    }

    scale: Motion.reduceMotion ? 1.0 : (0.97 + 0.03 * fadeSpring.value)
    opacity: fadeSpring.value

    background: LGlass {
        level: "thin"
        radius: Theme.radiusSmall
        sourceItem: root.sourceItem
        active: root._active
    }

    contentItem: Text {
        text: root.text
        font: Theme.footnote
        color: Theme.label
    }
}
