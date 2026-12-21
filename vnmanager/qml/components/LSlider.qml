import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 液态滑块：轨道填充用 track 预设、数值用 value 预设，拖动时滑块膨胀为折射透镜
Slider {
    id: root

    readonly property bool _opticsEnabled: Theme.liquidOptics && !Theme.performanceMode

    implicitWidth: Theme.space3xl * 6
    implicitHeight: Theme.controlHeightSm
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    SpringValue {
        id: trackSpring
        preset: Motion.track
        value: root.visualPosition
        target: root.visualPosition
    }

    SpringValue {
        id: valueSpring
        preset: Motion.value
        value: root.visualPosition
        target: root.visualPosition
    }

    SpringValue {
        id: lensSpring
        objectName: "lensSpring"
        preset: Motion.lens
        value: 0.0
        target: (root.pressed && root._opticsEnabled) ? 1.0 : 0.0
    }

    readonly property real _lensValue: root._opticsEnabled ? Math.max(0.0, Math.min(1.0, lensSpring.value)) : 0.0
    readonly property real _velStretch: root._opticsEnabled
        ? Math.max(-Theme.sliderVelStretchMax, Math.min(Theme.sliderVelStretchMax, valueSpring.velocity * 0.018))
        : 0.0

    background: Item {
        id: trackUnderlay
        x: root.leftPadding
        y: root.topPadding
        width: root.availableWidth
        height: root.availableHeight

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            anchors.left: parent.left
            anchors.right: parent.right
            height: Theme.spaceXs
            radius: Theme.radiusCapsule
            color: Theme.fill

            Rectangle {
                width: Math.max(0, Math.min(parent.width, trackSpring.value * parent.width))
                height: parent.height
                radius: Theme.radiusCapsule
                color: Theme.accent
            }
        }

        // 细刻度点供透镜折射弯曲
        Row {
            anchors.verticalCenter: parent.verticalCenter
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: Theme.spaceSm
            anchors.rightMargin: Theme.spaceSm
            spacing: Math.max(Theme.spaceXs, (parent.width - Theme.spaceSm * 2 - 11 * 3) / 10)
            Repeater {
                model: 11
                Rectangle {
                    width: 3
                    height: 3
                    radius: Theme.radiusCapsule
                    color: Theme.dark ? Qt.rgba(1, 1, 1, 0.32) : Qt.rgba(0, 0, 0, 0.16)
                }
            }
        }
    }

    handle: Item {
        id: thumbHost
        x: root.leftPadding + valueSpring.value * (root.availableWidth - width)
        y: root.topPadding + root.availableHeight / 2 - height / 2
        width: Theme.spaceLg
        height: Theme.spaceLg
        z: 2

        transform: Scale {
            origin.x: thumbHost.width / 2
            origin.y: thumbHost.height / 2
            xScale: 1.0 + Theme.sliderLensScale * root._lensValue + Math.abs(root._velStretch)
            yScale: 1.0 + Theme.sliderLensScale * root._lensValue - Math.abs(root._velStretch) * 0.8
        }

        LGlass {
            anchors.fill: parent
            level: "thin"
            material: "clear"
            radius: Theme.radiusCapsule
            sourceItem: root.background
            lens: root._lensValue
            showShadow: true
            interactiveSpecular: false
            captureSyncValue: thumbHost.x + root._lensValue * 10 + valueSpring.value
            visible: root._lensValue > 0.02
        }

        Rectangle {
            anchors.fill: parent
            anchors.topMargin: Theme.borderWidth
            anchors.bottomMargin: -Theme.borderWidth
            radius: Theme.radiusCapsule
            color: Theme.thumbShadow
            opacity: Math.max(0.0, 1.0 - root._lensValue * 1.2)
        }

        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusCapsule
            color: Theme.thumbColor
            opacity: Math.max(0.0, 1.0 - root._lensValue * 1.35)
            border.width: root.visualFocus ? Theme.focusRingWidth : Theme.borderWidth
            border.color: root.visualFocus ? Theme.focusRing : Qt.rgba(0, 0, 0, 0.08)
        }
    }
}
