import QtQuick
import theme 1.0

// 可复用折叠容器：弹簧驱动高度、保留左右焦点环留白并支持部分展开高度
Item {
    id: root

    property bool expanded: false
    property real collapsedHeight: 0
    // 水平外扩裁剪框，避免切掉内部控件外围焦点环
    property real bleed: Theme.focusRingWidth + Theme.borderWidth * 2
    default property alias contentData: inner.data

    readonly property real expandedHeight: inner.implicitHeight
    readonly property real _closedTarget: Math.min(collapsedHeight, expandedHeight)
    readonly property real targetHeight: expanded ? expandedHeight : _closedTarget
    readonly property bool settled: heightSpring.settled
    readonly property bool contentActive: expanded || heightSpring.value > 0.5
    readonly property real progress: {
        var span = expandedHeight - _closedTarget
        if (span <= 0.5)
            return expanded ? 1.0 : 0.0
        return Math.max(0.0, Math.min(1.0, (heightSpring.value - _closedTarget) / span))
    }

    implicitHeight: Math.max(0, heightSpring.value)
    clip: false

    SpringValue {
        id: heightSpring
        preset: Motion.sheet
        epsilon: 0.5
        settleOnLoad: true
        target: root.targetHeight
    }

    // 上次静止时的展开状态，用于区分用户开合与内容自身变化
    property bool _restExpanded: expanded
    property bool _toggling: false
    onSettledChanged: {
        if (settled) {
            _restExpanded = expanded
            _toggling = false
        }
    }
    Component.onCompleted: _restExpanded = expanded

    // 内容增减或窗口缩放引起的高度变化直接落位
    onTargetHeightChanged: {
        if (visible && (_toggling || expanded !== _restExpanded))
            _toggling = true
        else
            heightSpring.snap(targetHeight)
    }

    Item {
        id: clipWrapper
        anchors.fill: parent
        anchors.leftMargin: -root.bleed
        anchors.rightMargin: -root.bleed
        anchors.topMargin: root.expanded && root.settled ? -root.bleed : 0
        anchors.bottomMargin: root.expanded && root.settled ? -root.bleed : 0
        // 完全展开且静止时关闭裁剪，完整保留上下外围焦点环
        clip: !(root.expanded && root.settled)
        visible: root.collapsedHeight > 0 || root.contentActive

        Item {
            id: inner
            x: root.bleed
            y: root.expanded && root.settled ? root.bleed : 0
            width: root.width
            implicitHeight: childrenRect.height
        }
    }
}
