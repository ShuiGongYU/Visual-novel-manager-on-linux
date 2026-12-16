import QtQuick

// 弹簧数值对象：以 1/120 秒子步长做半隐式欧拉积分
QtObject {
    id: root

    property real target: 0
    property real value: 0
    property real velocity: 0

    property var preset: Motion.soft
    property real stiffness: preset ? preset.stiffness : 260
    property real damping: preset ? preset.damping : 24
    property real mass: 1
    property real epsilon: 0.001

    readonly property bool settled: Math.abs(target - value) < epsilon && Math.abs(velocity) < epsilon

    onTargetChanged: {
        if (Motion.reduceMotion) {
            value = target
            velocity = 0
        }
    }

    function jump(v) {
        target = v
        value = v
        velocity = 0
    }

    function step(dt) {
        if (dt <= 0)
            return
        if (Motion.reduceMotion) {
            value = target
            velocity = 0
            return
        }

        // 单帧步长上限 1/30 秒，防止切后台后数值发散
        var remaining = Math.min(dt, 1.0 / 30.0)
        var subStep = 1.0 / 120.0
        var m = mass > 0 ? mass : 1.0

        while (remaining > 1e-9) {
            var h = Math.min(remaining, subStep)
            var accel = (stiffness * (target - value) - damping * velocity) / m
            velocity += accel * h
            value += velocity * h
            remaining -= h
        }

        if (Math.abs(target - value) < epsilon && Math.abs(velocity) < epsilon) {
            value = target
            velocity = 0
        }
    }

    readonly property FrameAnimation _frameAnim: FrameAnimation {
        running: !root.settled && !Motion.reduceMotion
        onTriggered: root.step(frameTime)
    }
}
