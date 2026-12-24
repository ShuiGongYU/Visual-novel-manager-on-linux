import QtQuick
import theme 1.0

// 列表与网格共用的增删重排过渡：移除淡出、新增淡入、其余滑到新位置
QtObject {
    id: root

    property bool enabled: true
    readonly property bool _active: enabled && !Motion.reduceMotion

    readonly property Transition add: Transition {
        enabled: root._active
        NumberAnimation {
            property: "opacity"
            from: 0.0
            to: 1.0
            duration: Motion.itemMoveDuration
            easing.type: Easing.OutCubic
        }
        NumberAnimation {
            property: "scale"
            from: Theme.itemEnterScale
            to: 1.0
            duration: Motion.itemMoveDuration
            easing.type: Easing.OutCubic
        }
    }

    readonly property Transition remove: Transition {
        enabled: root._active
        NumberAnimation {
            property: "opacity"
            to: 0.0
            duration: Motion.exitDurationQuick
            easing.type: Easing.OutCubic
        }
        NumberAnimation {
            property: "scale"
            to: Theme.itemEnterScale
            duration: Motion.exitDurationQuick
            easing.type: Easing.OutCubic
        }
    }

    readonly property Transition displaced: Transition {
        enabled: root._active
        NumberAnimation {
            properties: "x,y"
            duration: Motion.itemMoveDuration
            easing.type: Easing.OutCubic
        }
        // 淡入被重排打断时补齐到完全显示
        NumberAnimation {
            properties: "opacity,scale"
            to: 1.0
            duration: Motion.itemMoveDuration
            easing.type: Easing.OutCubic
        }
    }
}
