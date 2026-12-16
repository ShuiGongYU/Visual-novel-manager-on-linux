import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 进度条控件：支持确定进度（soft 弹簧）与不确定滚动模式
ProgressBar {
    id: root

    property real _pulsePhase: 0

    implicitWidth: Theme.space3xl * 6
    implicitHeight: Theme.spaceSm
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    SpringValue {
        id: progressSpring
        preset: Motion.soft
        target: root.visualPosition
    }

    Component.onCompleted: {
        progressSpring.value = progressSpring.target
        progressSpring.velocity = 0
    }

    FrameAnimation {
        running: root.indeterminate && root.visible && !Motion.reduceMotion
        onTriggered: {
            root._pulsePhase = (root._pulsePhase + frameTime * 0.85) % 1.0
        }
    }

    background: Rectangle {
        implicitWidth: root.implicitWidth
        implicitHeight: root.implicitHeight
        radius: Theme.radiusPill
        color: Theme.bgFill
    }

    contentItem: Item {
        clip: true

        Rectangle {
            visible: !root.indeterminate
            width: parent.width * Math.max(0, Math.min(1, progressSpring.value))
            height: parent.height
            radius: Theme.radiusPill
            color: Theme.accent
        }

        Rectangle {
            visible: root.indeterminate
            width: parent.width * 0.35
            height: parent.height
            radius: Theme.radiusPill
            color: Theme.accent
            x: Motion.reduceMotion
                ? (parent.width - width) / 2
                : (-width + (parent.width + width) * root._pulsePhase)
        }
    }
}
