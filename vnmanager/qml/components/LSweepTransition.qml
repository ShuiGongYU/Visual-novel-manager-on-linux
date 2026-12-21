import QtQuick
import theme 1.0

// Sweep 折射波前转场容器：减少动效、性能模式或减少透明度时退化为交叉淡化
Item {
    id: root

    property Item sourceItem: null
    readonly property bool running: _sweeping && !sweepSpring.settled
    readonly property real progress: sweepSpring.value

    property bool _sweeping: false
    readonly property bool _fallback: Motion.reduceMotion || Theme.performanceMode || Theme.reduceTransparency

    function trigger() {
        if (!sourceItem)
            return
        if (_fallback) {
            fadeSpring.jump(Theme.sweepFadeFrom)
            fadeSpring.target = 0.0
            return
        }
        _sweeping = true
        sweepSpring.jump(0.0)
        sweepSpring.target = 1.0
    }

    SpringValue {
        id: sweepSpring
        objectName: "sweepSpring"
        preset: Motion.sheet
        value: 0.0
        target: 0.0
        onSettledChanged: if (settled && root._sweeping && target >= 1.0) root._sweeping = false
    }

    // 交叉淡化兜底：覆盖层从半透明淡出，不改写 sourceItem 自身属性
    SpringValue {
        id: fadeSpring
        objectName: "sweepFadeSpring"
        preset: Motion.fade
        value: 0.0
        target: 0.0
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.windowBackground
        opacity: fadeSpring.value
        visible: opacity > 0.001
    }

    ShaderEffectSource {
        id: snap
        anchors.fill: parent
        sourceItem: root.running ? root.sourceItem : null
        mipmap: true
        live: root.running
        visible: false
    }

    ShaderEffect {
        anchors.fill: parent
        visible: root.running && !root._fallback
        blending: true
        property variant source: snap
        property vector2d resolution: Qt.vector2d(Math.max(1, width), Math.max(1, height))
        property real progress: root.progress
        property real darkMode: Theme.dark ? 1.0 : 0.0
        property color accentColor: Theme.accent

        fragmentShader: Qt.resolvedUrl("shaders/sweep_transition.frag.qsb")
    }
}
