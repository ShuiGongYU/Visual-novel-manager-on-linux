import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// macOS 风格复选框：支持选中与 tristate 部分选中
CheckBox {
    id: root

    readonly property bool _filled: root.checkState !== Qt.Unchecked

    implicitWidth: indicator.implicitWidth + (root.text.length > 0 ? contentItem.implicitWidth + spacing : 0)
    implicitHeight: Math.max(Theme.controlHeightSm, Theme.spaceLg)
    spacing: Theme.spaceSm
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    SpringValue {
        id: checkSpring
        preset: Motion.quick
        value: root._filled ? 1.0 : 0.0
        target: root._filled ? 1.0 : 0.0
    }

    indicator: Rectangle {
        implicitWidth: Theme.spaceLg
        implicitHeight: Theme.spaceLg
        y: (root.height - height) / 2
        radius: Theme.radiusSmall
        color: root._filled ? Theme.accent : (root.hovered ? Theme.hoverFill : Theme.secondaryFill)
        border.width: root._filled ? 0 : Theme.borderWidth
        border.color: Theme.separator

        Behavior on color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: -(Theme.focusRingWidth + Theme.borderWidth)
            radius: Theme.radiusSmall + Theme.borderWidth
            color: Qt.rgba(0, 0, 0, 0)
            border.width: Theme.focusRingWidth
            border.color: Theme.focusRing
            visible: root.visualFocus
        }

        LIcon {
            anchors.centerIn: parent
            visible: root.checkState === Qt.Checked && checkSpring.value > 0.01
            scale: Motion.reduceMotion ? 1.0 : (0.65 + 0.35 * checkSpring.value)
            opacity: checkSpring.value
            name: "check"
            size: Theme.iconSm - Theme.borderWidth * 2
            color: Theme.accentOn
        }

        Rectangle {
            anchors.centerIn: parent
            visible: root.checkState === Qt.PartiallyChecked && checkSpring.value > 0.01
            scale: Motion.reduceMotion ? 1.0 : (0.65 + 0.35 * checkSpring.value)
            opacity: checkSpring.value
            width: Theme.spaceSm
            height: Theme.borderWidth * 2
            radius: Theme.radiusCapsule
            color: Theme.accentOn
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
