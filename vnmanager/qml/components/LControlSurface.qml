import QtQuick
import theme 1.0

// 实色控件表面；filled 为 false 时只叠加状态色（玻璃底或 plain 控件）
Rectangle {
    id: root

    property bool filled: true
    property bool outlined: filled
    property bool hovered: false
    property bool pressed: false
    property bool editing: false
    property bool focusRingVisible: false
    property color restColor: Theme.controlFill
    property color hoverColor: Theme.controlHoverFill
    property color pressedColor: Theme.controlPressedFill
    property real sheenStrength: 1.0

    radius: Theme.radiusControl
    color: {
        if (pressed)
            return filled ? pressedColor : Theme.pressedFill
        if (hovered || editing)
            return filled ? hoverColor : Theme.hoverFill
        return filled ? restColor : Qt.rgba(0, 0, 0, 0)
    }
    border.width: editing ? Theme.focusRingWidth : (outlined ? Theme.borderWidth : 0)
    border.color: editing ? Theme.focusRing : (outlined ? Theme.separator : Qt.rgba(0, 0, 0, 0))

    Behavior on color {
        enabled: !Motion.reduceMotion
        ColorAnimation { duration: Motion.colorDuration }
    }
    Behavior on border.color {
        enabled: !Motion.reduceMotion
        ColorAnimation { duration: Motion.colorDuration }
    }

    SpringValue {
        id: sheenSpring
        preset: Motion.quick
        value: 0
        target: (root.hovered && Theme.liquidOptics) ? 1.0 : 0.0
    }

    Rectangle {
        anchors.fill: parent
        anchors.margins: Theme.borderWidth
        radius: Math.max(2, root.radius - Theme.borderWidth)
        visible: root.filled && !Theme.reduceTransparency
        opacity: root.sheenStrength
            * (Theme.controlSheenRestOpacity + (1.0 - Theme.controlSheenRestOpacity) * sheenSpring.value)
        gradient: Gradient {
            GradientStop { position: 0.0; color: Theme.controlSheen }
            GradientStop { position: 0.48; color: Qt.rgba(1, 1, 1, 0.0) }
        }
    }

    Rectangle {
        anchors.fill: parent
        anchors.margins: -(Theme.focusRingWidth + Theme.borderWidth)
        radius: root.radius
        color: Qt.rgba(0, 0, 0, 0)
        border.width: Theme.focusRingWidth
        border.color: Theme.focusRing
        visible: root.focusRingVisible
    }
}
