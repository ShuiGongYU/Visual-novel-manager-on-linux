import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 细滚动条：悬停加宽，闲置淡出
ScrollBar {
    id: root

    readonly property bool _isVertical: orientation === Qt.Vertical
    readonly property bool _activeState: root.active || root.hovered || root.pressed

    implicitWidth: _isVertical ? Theme.spaceSm : 0
    implicitHeight: _isVertical ? 0 : Theme.spaceSm
    padding: 0

    SpringValue {
        id: thicknessSpring
        preset: Motion.pop
        value: Theme.spaceXs
        target: (root.hovered || root.pressed) ? Theme.spaceSm : Theme.spaceXs
    }

    SpringValue {
        id: opacitySpring
        preset: Motion.fade
        value: 0
        target: root._activeState ? 1.0 : 0.2
    }

    contentItem: Rectangle {
        implicitWidth: root._isVertical ? thicknessSpring.value : Theme.space3xl
        implicitHeight: root._isVertical ? Theme.space3xl : thicknessSpring.value
        radius: Theme.radiusPill
        color: (root.hovered || root.pressed) ? Theme.textSecondary : Theme.textMuted
        opacity: opacitySpring.value
    }
}
