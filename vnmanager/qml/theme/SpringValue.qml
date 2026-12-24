import QtQuick

// 弹簧数值对象：支持阻尼比/响应时间与角频率/阻尼比两种预设，以 1/120 秒子步长半隐式欧拉积分
QtObject {
    id: root

    property real target: 0
    property real value: 0
    property real velocity: 0

    property var preset: Motion.standard
    property real epsilon: 0.001

    // 像素类数值视觉上已到位，早于 settled
    readonly property bool arrived: Math.abs(target - value) < 0.5

    // 创建完成时直接落在目标值；勿把 value 绑定到与 target 相同的条件，否则不会产生动画
    property bool settleOnLoad: false

    // 过冲幅度约为 velocity / ω，各预设 ω 均大于 10，低于此速度时剩余位移不超过 epsilon
    readonly property real _restVelocity: epsilon * 10
    readonly property bool settled: Math.abs(target - value) < epsilon && Math.abs(velocity) < _restVelocity

    onTargetChanged: {
        if (Motion.reduceMotion) {
            value = target
            velocity = 0
        }
    }

    // 同时改写目标，会解除外部对 target 的绑定
    function jump(v) {
        target = v
        snap(v)
    }

    // 只重置当前值，保留 target 绑定
    function snap(v) {
        value = Motion.reduceMotion ? target : v
        velocity = 0
    }

    // 动画中途开启减少动效时直接落定，避免停在半途
    readonly property bool _reduceMotion: Motion.reduceMotion
    on_ReduceMotionChanged: if (_reduceMotion) snap(target)

    Component.onCompleted: if (settleOnLoad) snap(target)

    // 手势松手时交接速度并重设目标
    function retarget(newTarget, newVelocity) {
        if (Motion.reduceMotion) {
            jump(newTarget)
            return
        }
        if (newVelocity !== undefined)
            velocity = newVelocity
        target = newTarget
    }

    function step(dt) {
        if (dt <= 0)
            return
        if (Motion.reduceMotion) {
            value = target
            velocity = 0
            return
        }

        // { omega, zeta } 预设：k = ω²，c = 2ζω；弹簧实例极多，积分时现算而不逐个绑定
        var angular = Boolean(preset) && preset.omega !== undefined
        var omega = angular ? preset.omega
            : (2.0 * Math.PI) / Math.max(0.01, (preset && preset.response !== undefined) ? preset.response : 0.4)
        var zeta = angular ? (preset.zeta !== undefined ? preset.zeta : 1.0)
            : ((preset && preset.dampingRatio !== undefined) ? preset.dampingRatio : 1.0)
        var stiffness = omega * omega
        var damping = 2.0 * zeta * omega

        // 单帧步长上限 1/30 秒，防止切后台后数值发散
        var remaining = Math.min(dt, 1.0 / 30.0)
        var subStep = 1.0 / 120.0

        while (remaining > 1e-9) {
            var h = Math.min(remaining, subStep)
            var accel = stiffness * (target - value) - damping * velocity
            velocity += accel * h
            value += velocity * h
            remaining -= h
        }

        if (Math.abs(target - value) < epsilon && Math.abs(velocity) < _restVelocity) {
            value = target
            velocity = 0
        }
    }

    readonly property FrameAnimation _frameAnim: FrameAnimation {
        running: !root.settled && !Motion.reduceMotion
        onTriggered: root.step(frameTime)
    }
}
