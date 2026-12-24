import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// macOS 覆盖式滚动条：闲置隐藏，滚动时出现，悬停加宽
ScrollBar {
    id: root

    readonly property bool _isVertical: orientation === Qt.Vertical
    // 内容未超出时不显示，否则悬停会露出整条滑块
    readonly property bool _activeState: root.size < 1.0 && (root.active || root.hovered || root.pressed)

    implicitWidth: _isVertical ? Theme.spaceSm : 0
    implicitHeight: _isVertical ? 0 : Theme.spaceSm
    padding: 0

    SpringValue {
        id: thicknessSpring
        epsilon: Motion.pixelEpsilon
        preset: Motion.quick
        value: Theme.spaceXs
        target: (root.hovered || root.pressed) ? Theme.spaceSm : Theme.spaceXs
    }

    SpringValue {
        id: opacitySpring
        preset: Motion.fade
        value: 0
        target: root._activeState ? 1.0 : 0.0
    }

    contentItem: Rectangle {
        implicitWidth: root._isVertical ? thicknessSpring.value : Theme.space3xl
        implicitHeight: root._isVertical ? Theme.space3xl : thicknessSpring.value
        radius: Theme.radiusCapsule
        color: (root.hovered || root.pressed) ? Theme.secondaryLabel : Theme.tertiaryLabel
        opacity: opacitySpring.value
    }
}
