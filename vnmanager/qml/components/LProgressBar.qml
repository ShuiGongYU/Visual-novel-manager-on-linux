import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 细进度条：确定模式用 standard 弹簧，不确定模式为平滑往复高光
ProgressBar {
    id: root

    property real _pulsePhase: 0

    implicitWidth: Theme.space3xl * 6
    implicitHeight: Theme.spaceXs
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    SpringValue {
        id: progressSpring
        preset: Motion.standard
        target: root.visualPosition
    }

    Component.onCompleted: {
        progressSpring.value = progressSpring.target
        progressSpring.velocity = 0
    }

    FrameAnimation {
        running: root.indeterminate && root.visible && !Motion.reduceMotion
        onTriggered: {
            root._pulsePhase = (root._pulsePhase + frameTime * 1.6) % (Math.PI * 2)
        }
    }

    background: Rectangle {
        implicitWidth: root.implicitWidth
        implicitHeight: root.implicitHeight
        radius: Theme.radiusCapsule
        color: Theme.fill
    }

    contentItem: Item {
        clip: true

        Rectangle {
            visible: !root.indeterminate
            width: parent.width * Math.max(0, Math.min(1, progressSpring.value))
            height: parent.height
            radius: Theme.radiusCapsule
            color: Theme.accent
        }

        Rectangle {
            visible: root.indeterminate
            width: parent.width * 0.32
            height: parent.height
            radius: Theme.radiusCapsule
            color: Theme.accent
            x: Motion.reduceMotion
                ? (parent.width - width) / 2
                : (parent.width - width) * (0.5 - 0.5 * Math.cos(root._pulsePhase))
        }
    }
}
