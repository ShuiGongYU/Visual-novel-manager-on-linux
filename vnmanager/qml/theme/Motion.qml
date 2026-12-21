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
    readonly property int hoverPreviewDelay: 300
    readonly property int barStaggerMs: 45
    // Popup.exit 保活时长：与对应 SpringValue 退场曲线对齐，确保关闭动画完整播放
    readonly property int exitDurationQuick: reduceMotion ? fadeDuration : 180
    readonly property int exitDurationFade: reduceMotion ? fadeDuration : 220
    readonly property int exitDurationSheet: reduceMotion ? fadeDuration : 280

    // 弹簧预设：{ dampingRatio, response }
    readonly property var standard: ({ dampingRatio: 1.0, response: 0.4 })
    readonly property var quick: ({ dampingRatio: 1.0, response: 0.2 })
    readonly property var fade: ({ dampingRatio: 1.0, response: 0.25 })
    readonly property var sheet: ({ dampingRatio: 1.0, response: 0.35 })
    readonly property var momentum: ({ dampingRatio: 0.8, response: 0.3 })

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
