pragma Singleton
import QtQuick
import vnmanager.app 1.0

// Apple 动效预设（阻尼比 + 响应时间）与手势物理计算
QtObject {
    readonly property bool reduceMotion: ThemeController.reduceMotion
    readonly property int fadeDuration: 120
    readonly property int colorDuration: 140
    // 循环类动画周期与结果停留时长
    readonly property int spinnerPeriod: 750
    readonly property int shimmerPeriod: 2200
    readonly property int resultHoldDuration: 1400
    readonly property int barStaggerMs: 45
    readonly property int pageSlideOffset: 16
    readonly property int itemMoveDuration: 280
    // 以像素为单位的弹簧用此精度，默认值会多画约半秒不可见的变化
    readonly property real pixelEpsilon: 0.05
    // 隐藏页面保留多久后卸载
    readonly property int idleReleaseInterval: 30000
    // Popup.exit 保活时长：与对应 SpringValue 退场曲线对齐，确保关闭动画完整播放
    readonly property int exitDurationQuick: reduceMotion ? fadeDuration : 180
    readonly property int exitDurationFade: reduceMotion ? fadeDuration : 220
    readonly property int exitDurationSheet: reduceMotion ? fadeDuration : 280
    readonly property int exitDurationDroplet: reduceMotion ? fadeDuration : 280

    // 通用弹簧预设：{ dampingRatio, response }，不回弹
    readonly property var standard: ({ dampingRatio: 1.0, response: 0.4 })
    readonly property var quick: ({ dampingRatio: 1.0, response: 0.2 })
    readonly property var fade: ({ dampingRatio: 1.0, response: 0.25 })
    readonly property var sheet: ({ dampingRatio: 1.0, response: 0.35 })
    readonly property var momentum: ({ dampingRatio: 0.8, response: 0.3 })

    // 弹层水滴形变预设：打开约 380–420ms 带轻微回弹，关闭约 220–260ms 无回弹
    readonly property var dropletOpen: ({ dampingRatio: 0.72, response: 0.36 })
    readonly property var dropletClose: ({ dampingRatio: 1.0, response: 0.22 })

    // 玻璃控件液态预设：{ omega, zeta }，允许轻微回弹
    readonly property var press: ({ omega: 16, zeta: 0.6 })
    readonly property var hoverX: ({ omega: 17, zeta: 0.42 })
    readonly property var hoverY: ({ omega: 12, zeta: 0.34 })
    readonly property var lens: ({ omega: 15, zeta: 0.7 })
    readonly property var check: ({ omega: 24, zeta: 0.68 })
    readonly property var track: ({ omega: 40, zeta: 1.0 })
    readonly property var value: ({ omega: 30, zeta: 1.0 })

    // 甩动速度投影落点（减速率 0.998）
    function project(velocity) {
        return (velocity / 1000.0) * 0.998 / (1.0 - 0.998)
    }

    // 越界橡皮筋阻尼（常数 0.55）
    function rubberband(overshoot, dimension) {
        if (dimension <= 0)
            return 0
        return (overshoot * dimension * 0.55) / (dimension + 0.55 * Math.abs(overshoot))
    }
}
