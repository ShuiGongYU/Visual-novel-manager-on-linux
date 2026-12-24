import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 圆形图标按钮：hover 轻微浮起，press 液态回弹缩放
Button {
    id: root

    property string iconName: ""
    property int iconSize: Theme.iconMd
    property real iconRotation: 0
    property string tooltipText: ""
    property Item sourceItem: null

    readonly property bool _liftEnabled: Theme.liquidOptics && !Theme.performanceMode && root.enabled

    implicitWidth: Theme.controlHeightMd
    implicitHeight: Theme.controlHeightMd
    padding: 0
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    SpringValue {
        id: scaleSpring
        preset: Motion.press
        value: 1.0
        target: (root.down && root.enabled) ? Theme.pullPressScale : 1.0
    }

    SpringValue {
        id: liftSpring
        epsilon: Motion.pixelEpsilon
        preset: Motion.press
        value: 0.0
        target: (root._liftEnabled && root.hovered && !root.down) ? Theme.hoverLiftOffset : 0.0
    }

    transform: [
        Translate { y: liftSpring.value },
        Scale {
            origin.x: root.width / 2
            origin.y: root.height / 2
            xScale: Motion.reduceMotion ? 1.0 : scaleSpring.value
            yScale: Motion.reduceMotion ? 1.0 : scaleSpring.value
        }
    ]

    background: Item {
        readonly property bool _useGlass: root.sourceItem !== null && (root.hovered || root.down) && !Theme.reduceTransparency

        Loader {
            anchors.fill: parent
            active: parent._useGlass || item !== null
            visible: parent._useGlass
            sourceComponent: LGlass {
                level: "thin"
                material: "tinted"
                radius: Theme.radiusCapsule
                sourceItem: root.sourceItem
                showShadow: false
                captureSyncValue: liftSpring.value
            }
        }

        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusCapsule
            color: root.down ? Theme.pressedFill : (root.hovered ? Theme.hoverFill : Qt.rgba(0, 0, 0, 0))
            border.width: (!parent._useGlass && (root.hovered || root.down)) ? Theme.borderWidth : 0
            border.color: Theme.separator

            Behavior on color {
                enabled: !Motion.reduceMotion
                ColorAnimation { duration: Motion.colorDuration }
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
    }

    contentItem: Item {
        LIcon {
            anchors.centerIn: parent
            name: root.iconName
            size: root.iconSize
            rotation: root.iconRotation
            color: root.hovered ? Theme.label : Theme.secondaryLabel
        }
    }

    // 首次悬停才创建，创建后保留
    Loader {
        id: tipLoader
        readonly property bool _wanted: root.tooltipText !== "" && root.hovered && root.enabled
        active: _wanted || item !== null

        sourceComponent: LToolTip {
            parent: root
            visible: tipLoader._wanted
            text: root.tooltipText
            sourceItem: root.sourceItem && root.sourceItem.isGlassBackdrop ? root.sourceItem.sourceItem : root.sourceItem
        }
    }
}
