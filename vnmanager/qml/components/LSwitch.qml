import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 液态开关：静止时为白色实体滑块，拖动或切换穿越时膨胀为折射透镜并显露轨道开/关颜色分界
Switch {
    id: root

    readonly property int _trackWidth: Theme.space3xl + Theme.spaceSm
    readonly property int _trackHeight: Theme.spaceXl
    readonly property int _thumbSize: Theme.spaceLg
    readonly property int _thumbPad: (_trackHeight - _thumbSize) / 2
    readonly property int _travel: Math.max(1, _trackWidth - _thumbSize - _thumbPad * 2)
    readonly property alias thumbSpring: thumbSpring
    readonly property bool _opticsEnabled: Theme.liquidOptics && !Theme.performanceMode

    implicitWidth: indicator.implicitWidth + (root.text.length > 0 ? contentItem.implicitWidth + Theme.spaceSm : 0)
    implicitHeight: Math.max(Theme.controlHeightSm, _trackHeight)
    spacing: Theme.spaceSm
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    SpringValue {
        id: thumbSpring
        epsilon: Motion.pixelEpsilon
        objectName: "thumbSpring"
        preset: Motion.lens
        target: root.checked ? (root._trackWidth - root._thumbSize - root._thumbPad) : root._thumbPad
    }

    readonly property real _ratio: Math.max(0.0, Math.min(1.0, (thumbSpring.value - root._thumbPad) / root._travel))
    readonly property bool _lensTargetActive: root._opticsEnabled && (root.down || !thumbSpring.arrived)

    SpringValue {
        id: lensSpring
        objectName: "lensSpring"
        preset: Motion.lens
        value: 0.0
        target: root._lensTargetActive ? 1.0 : 0.0
    }

    readonly property real _lensValue: root._opticsEnabled ? Math.max(0.0, Math.min(1.0, lensSpring.value)) : 0.0
    readonly property real _thumbCenterX: thumbSpring.value + root._thumbSize / 2

    Component.onCompleted: {
        thumbSpring.value = thumbSpring.target
        thumbSpring.velocity = 0
    }

    indicator: Item {
        id: trackHost
        implicitWidth: root._trackWidth
        implicitHeight: root._trackHeight
        y: (root.height - height) / 2

        // 独立轨道底层（兄弟层，供透镜滑块安全采样且避免自采样）
        Item {
            id: trackUnderlay
            anchors.fill: parent

            Rectangle {
                id: trackBg
                anchors.fill: parent
                radius: Theme.radiusCapsule
                color: Theme.fill
                border.width: Theme.borderWidth
                border.color: Theme.separator

                // 开启色填充条：胶囊左端圆角，宽度随滑块中心延伸，确保透镜下可见开/关颜色分界
                Rectangle {
                    id: trackFill
                    height: parent.height
                    width: root._ratio > 0.01
                        ? (root._ratio >= 0.99
                            ? parent.width
                            : Math.max(height, Math.min(parent.width, root._thumbCenterX)))
                        : 0
                    radius: Theme.radiusCapsule
                    color: Theme.accent
                    visible: width > 0
                }

                // 透镜态下把填充条右半圆裁平，呈现利落的竖直开/关色分界（仅作用于胶囊直边区）
                Rectangle {
                    x: Math.max(trackFill.height / 2, root._thumbCenterX)
                    width: Math.max(0, Math.min(parent.width - parent.height / 2 - x, trackFill.x + trackFill.width - x))
                    height: parent.height
                    color: Theme.fill
                    visible: root._ratio > 0.01 && root._ratio < 0.99 && width > 0
                }

                // 静止态外描边保持清晰一致
                Rectangle {
                    anchors.fill: parent
                    radius: Theme.radiusCapsule
                    color: Qt.rgba(0, 0, 0, 0)
                    border.width: Theme.borderWidth
                    border.color: root.checked ? Qt.rgba(1, 1, 1, 0.18) : Theme.separator
                }

                // 分界处极细高光线，仅在透镜过渡时显现，增强折射弯曲观感
                Rectangle {
                    x: Math.max(Theme.borderWidth, Math.min(parent.width - width - Theme.borderWidth, root._thumbCenterX - width / 2))
                    y: Theme.borderWidth * 2
                    width: Theme.borderWidth
                    height: parent.height - Theme.borderWidth * 4
                    color: Theme.glassHighlight
                    visible: root._lensValue > 0.05 && root._ratio > 0.04 && root._ratio < 0.96
                }
            }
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

        // 滑块：静止实体白球，切换/拖动中膨胀为透明折射透镜
        Item {
            id: thumbHost
            x: thumbSpring.value
            y: root._thumbPad
            width: root._thumbSize
            height: root._thumbSize
            scale: 1.0 + Theme.switchLensScale * root._lensValue
            z: 2

            LGlass {
                anchors.fill: parent
                level: "thin"
                material: "clear"
                radius: Theme.radiusCapsule
                sourceItem: trackUnderlay
                lens: root._lensValue
                showShadow: true
                interactiveSpecular: false
                captureSyncValue: thumbHost.x + root._lensValue * 10 + root._ratio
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
                id: thumb
                anchors.fill: parent
                radius: Theme.radiusCapsule
                color: Theme.thumbColor
                opacity: Math.max(0.0, 1.0 - root._lensValue * 1.35)
                border.width: Theme.borderWidth
                border.color: Qt.rgba(0, 0, 0, 0.06)
            }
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
