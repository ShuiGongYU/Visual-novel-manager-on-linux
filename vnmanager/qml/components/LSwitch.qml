import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// macOS 风格开关：2:1 轨道比例与带阴影白色滑块，quick 弹簧无回弹
Switch {
    id: root

    readonly property int _trackWidth: Theme.space3xl + Theme.spaceSm
    readonly property int _trackHeight: Theme.spaceXl
    readonly property int _thumbSize: Theme.spaceLg
    readonly property int _thumbPad: (_trackHeight - _thumbSize) / 2
    readonly property alias thumbSpring: thumbSpring

    implicitWidth: indicator.implicitWidth + (root.text.length > 0 ? contentItem.implicitWidth + Theme.spaceSm : 0)
    implicitHeight: Math.max(Theme.controlHeightSm, _trackHeight)
    spacing: Theme.spaceSm
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    SpringValue {
        id: thumbSpring
        objectName: "thumbSpring"
        preset: Motion.quick
        target: root.checked ? (root._trackWidth - root._thumbSize - root._thumbPad) : root._thumbPad
    }

    // 实时光学交互开启时，按下滑块产生液态胶囊横向弹性拉伸
    SpringValue {
        id: stretchSpring
        preset: Motion.quick
        value: 0
        target: (root.down && root.enabled && Theme.liquidOptics) ? Theme.spaceXs : 0
    }

    readonly property real _thumbWidth: root._thumbSize + stretchSpring.value
    readonly property real _thumbX: root.checked
        ? Math.max(root._thumbPad, thumbSpring.value - stretchSpring.value)
        : thumbSpring.value

    Component.onCompleted: {
        thumbSpring.value = thumbSpring.target
        thumbSpring.velocity = 0
    }

    indicator: Rectangle {
        id: track
        implicitWidth: root._trackWidth
        implicitHeight: root._trackHeight
        y: (root.height - height) / 2
        radius: Theme.radiusCapsule
        color: root.checked ? Theme.accent : Theme.fill
        border.width: Theme.borderWidth
        border.color: root.checked ? Qt.rgba(1, 1, 1, 0.18) : Theme.separator

        Behavior on color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
        }
        Behavior on border.color {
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

        Rectangle {
            x: root._thumbX
            y: root._thumbPad + Theme.borderWidth
            width: root._thumbWidth
            height: root._thumbSize
            radius: Theme.radiusCapsule
            color: Theme.thumbShadow
        }

        Rectangle {
            id: thumb
            x: root._thumbX
            y: root._thumbPad
            width: root._thumbWidth
            height: root._thumbSize
            radius: Theme.radiusCapsule
            color: Theme.thumbColor
            border.width: Theme.borderWidth
            border.color: Qt.rgba(0, 0, 0, 0.06)
        }
    }

    contentItem: Text {
        text: root.text
        font: Theme.body
        color: Theme.label
        verticalAlignment: Text.AlignVCenter
        leftPadding: root.indicator.width + (root.text.length > 0 ? root.spacing : 0)
    }
}
