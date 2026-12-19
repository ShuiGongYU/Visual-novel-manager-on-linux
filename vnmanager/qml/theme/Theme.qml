pragma Singleton
import QtQuick
import vnmanager.app 1.0

// 全局视觉令牌（Apple 原生 Liquid Glass 规范）
QtObject {
    id: root

    readonly property bool dark: ThemeController.dark
    readonly property string accentKey: ThemeController.accent
    readonly property bool reduceTransparency: ThemeController.reduceTransparency
    readonly property bool ambientGlow: ThemeController.ambientGlow && !reduceTransparency
    readonly property bool liquidOptics: ThemeController.liquidOptics && !reduceTransparency && !Motion.reduceMotion
    readonly property real ambientGlowOpacity: dark ? 0.14 : 0.09

    // 亮暗切换弹簧插值，避免色彩瞬间跳变
    readonly property SpringValue _darkSpring: SpringValue {
        preset: Motion.fade
        value: ThemeController.dark ? 1.0 : 0.0
        target: ThemeController.dark ? 1.0 : 0.0
    }
    readonly property real _t: _darkSpring.value

    function _mix(lightCol, darkCol) {
        var l = Qt.color(lightCol)
        var d = Qt.color(darkCol)
        return Qt.rgba(
            l.r + (d.r - l.r) * _t,
            l.g + (d.g - l.g) * _t,
            l.b + (d.b - l.b) * _t,
            l.a + (d.a - l.a) * _t
        )
    }

    // 字体加载（Inter 开启光学尺寸 opsz）
    readonly property FontLoader _sansLoader: FontLoader {
        source: Qt.resolvedUrl("fonts/Inter[opsz,wght].ttf")
    }
    readonly property FontLoader _monoLoader: FontLoader {
        source: Qt.resolvedUrl("fonts/JetBrainsMono[wght].ttf")
    }

    readonly property string fontSans: _sansLoader.name !== "" ? _sansLoader.name : "Noto Sans CJK SC"
    readonly property string fontMono: _monoLoader.name !== "" ? _monoLoader.name : "monospace"

    // 文字透明度层级
    readonly property color label: _mix(Qt.rgba(0, 0, 0, 0.85), Qt.rgba(1, 1, 1, 0.85))
    readonly property color secondaryLabel: _mix(Qt.rgba(0, 0, 0, 0.50), Qt.rgba(1, 1, 1, 0.55))
    readonly property color tertiaryLabel: _mix(Qt.rgba(0, 0, 0, 0.25), Qt.rgba(1, 1, 1, 0.25))
    readonly property color quaternaryLabel: _mix(Qt.rgba(0, 0, 0, 0.10), Qt.rgba(1, 1, 1, 0.10))

    // 背景与分隔线
    readonly property color windowBackground: _mix("#ECECEC", "#1E1E1E")
    readonly property color contentBackground: _mix("#FFFFFF", "#1E1E1E")
    readonly property color separator: _mix(Qt.rgba(0, 0, 0, 0.10), Qt.rgba(1, 1, 1, 0.10))

    // 控件中性填充层级（macOS systemFill）
    readonly property color fill: _mix(Qt.rgba(0, 0, 0, 0.08), Qt.rgba(1, 1, 1, 0.12))
    readonly property color secondaryFill: _mix(Qt.rgba(0, 0, 0, 0.05), Qt.rgba(1, 1, 1, 0.07))
    readonly property color hoverFill: _mix(Qt.rgba(0, 0, 0, 0.06), Qt.rgba(1, 1, 1, 0.09))
    readonly property color pressedFill: _mix(Qt.rgba(0, 0, 0, 0.12), Qt.rgba(1, 1, 1, 0.16))

    // 强调色与焦点环
    readonly property color accent: ThemeController.accentColor
    readonly property color accentPressed: Qt.darker(accent, 1.12)

    function accentColorFor(key) {
        switch (key) {
        case "purple": return dark ? "#BF5AF2" : "#AF52DE"
        case "pink": return dark ? "#FF375F" : "#FF2D55"
        case "red": return dark ? "#FF453A" : "#FF3B30"
        case "orange": return dark ? "#FF9F0A" : "#FF9500"
        case "yellow": return dark ? "#FFD60A" : "#FFCC00"
        case "green": return dark ? "#30D158" : "#34C759"
        case "graphite": return dark ? "#98989D" : "#8E8E93"
        default: return dark ? "#0A84FF" : "#007AFF"
        }
    }
    readonly property color accentSubtle: Qt.rgba(accent.r, accent.g, accent.b, dark ? 0.22 : 0.14)
    readonly property color focusRing: Qt.rgba(accent.r, accent.g, accent.b, 0.50)
    readonly property color accentOn: "#FFFFFF"
    readonly property color thumbColor: "#FFFFFF"
    readonly property color thumbShadow: Qt.rgba(0, 0, 0, 0.20)
    readonly property color segmentedThumb: _mix("#FFFFFF", "#3A3A3C")
    readonly property color scrim: _mix(Qt.rgba(0, 0, 0, 0.28), Qt.rgba(0, 0, 0, 0.45))
    readonly property color cardShadow: _mix(Qt.rgba(0, 0, 0, 0.08), Qt.rgba(0, 0, 0, 0.35))

    // 系统语义色
    readonly property color success: _mix("#34C759", "#30D158")
    readonly property color warning: _mix("#FF9500", "#FF9F0A")
    readonly property color danger: _mix("#FF3B30", "#FF453A")
    readonly property color successSubtle: Qt.rgba(success.r, success.g, success.b, dark ? 0.22 : 0.14)
    readonly property color warningSubtle: Qt.rgba(warning.r, warning.g, warning.b, dark ? 0.22 : 0.14)
    readonly property color dangerSubtle: Qt.rgba(danger.r, danger.g, danger.b, dark ? 0.22 : 0.14)

    // 玻璃材质三档令牌（含 SDF 折射与镜面高光参数）
    readonly property var glassThick: ({
        background: reduceTransparency
            ? _mix("#ECECEC", "#242426")
            : _mix(Qt.rgba(0.98, 0.98, 0.99, 0.58), Qt.rgba(0.13, 0.13, 0.15, 0.62)),
        blurRadius: reduceTransparency ? 0 : 28,
        shadowRadius: 24,
        shadowOpacity: dark ? 0.42 : 0.14,
        highlight: _mix(Qt.rgba(1, 1, 1, 0.95), Qt.rgba(1, 1, 1, 0.38)),
        bezelWidth: 28,
        refractStrength: 18,
        dispersion: 0.12,
        rimOpacity: dark ? 0.85 : 0.95,
        saturationBoost: 1.16,
        brightnessBoost: dark ? 1.04 : 1.03
    })
    readonly property var glassRegular: ({
        background: reduceTransparency
            ? _mix("#FFFFFF", "#2A2A2D")
            : _mix(Qt.rgba(0.99, 0.99, 1.0, 0.52), Qt.rgba(0.16, 0.16, 0.18, 0.56)),
        blurRadius: reduceTransparency ? 0 : 20,
        shadowRadius: 16,
        shadowOpacity: dark ? 0.36 : 0.12,
        highlight: _mix(Qt.rgba(1, 1, 1, 0.92), Qt.rgba(1, 1, 1, 0.34)),
        bezelWidth: 22,
        refractStrength: 15,
        dispersion: 0.14,
        rimOpacity: dark ? 0.82 : 0.92,
        saturationBoost: 1.18,
        brightnessBoost: dark ? 1.05 : 1.04
    })
    readonly property var glassThin: ({
        background: reduceTransparency
            ? _mix("#F5F5F7", "#303034")
            : _mix(Qt.rgba(1.0, 1.0, 1.0, 0.44), Qt.rgba(0.19, 0.19, 0.22, 0.48)),
        blurRadius: reduceTransparency ? 0 : 12,
        shadowRadius: 12,
        shadowOpacity: dark ? 0.30 : 0.10,
        highlight: _mix(Qt.rgba(1, 1, 1, 0.95), Qt.rgba(1, 1, 1, 0.36)),
        bezelWidth: 18,
        refractStrength: 13,
        dispersion: 0.16,
        rimOpacity: dark ? 0.85 : 0.95,
        saturationBoost: 1.20,
        brightnessBoost: dark ? 1.06 : 1.05
    })

    // 圆角令牌与同心圆角计算
    readonly property int radiusWindow: 26
    readonly property int radiusSheet: 22
    readonly property int radiusPanel: 16
    readonly property int radiusCard: 12
    readonly property int radiusControl: 8
    readonly property int radiusSmall: 6
    readonly property int radiusCapsule: 9999

    function inner(outer, padding) {
        return Math.max(4, outer - padding)
    }

    // 间距刻度
    readonly property int spaceXs: 4
    readonly property int spaceSm: 8
    readonly property int spaceMd: 12
    readonly property int spaceLg: 16
    readonly property int spaceXl: 20
    readonly property int space2xl: 24
    readonly property int space3xl: 32
    readonly property int floatInset: 8
    readonly property int contentInset: 20

    // 控件标准尺寸与状态参数
    readonly property int controlHeightSm: 24
    readonly property int controlHeightMd: 32
    readonly property int controlHeightLg: 40
    readonly property int iconSm: 14
    readonly property int iconMd: 16
    readonly property int iconLg: 20
    readonly property int borderWidth: 1
    readonly property int focusRingWidth: 2
    readonly property real disabledOpacity: 0.45

    // macOS 字号层级与动态字距（返回像素值）
    readonly property int fontSizeLargeTitle: 26
    readonly property int fontSizeTitle1: 22
    readonly property int fontSizeTitle2: 17
    readonly property int fontSizeTitle3: 15
    readonly property int fontSizeHeadline: 13
    readonly property int fontSizeBody: 13
    readonly property int fontSizeCallout: 12
    readonly property int fontSizeSubheadline: 11
    readonly property int fontSizeFootnote: 10

    function tracking(size) {
        return (-0.0223 + 0.185 * Math.exp(-0.1745 * size)) * size
    }

    function _makeFont(size, weight, features) {
        var spec = {
            family: fontSans,
            pixelSize: size,
            weight: weight,
            letterSpacing: tracking(size),
            variableAxes: ({ "opsz": size })
        }
        if (features !== undefined)
            spec.features = features
        return Qt.font(spec)
    }

    readonly property font largeTitle: _makeFont(fontSizeLargeTitle, Font.Bold)
    readonly property font title1: _makeFont(fontSizeTitle1, Font.Bold)
    readonly property font title2: _makeFont(fontSizeTitle2, Font.DemiBold)
    readonly property font title3: _makeFont(fontSizeTitle3, Font.DemiBold)
    readonly property font headline: _makeFont(fontSizeHeadline, Font.DemiBold)
    readonly property font body: _makeFont(fontSizeBody, Font.Normal)
    readonly property font callout: _makeFont(fontSizeCallout, Font.Normal)
    readonly property font subheadline: _makeFont(fontSizeSubheadline, Font.Normal)
    readonly property font footnote: _makeFont(fontSizeFootnote, Font.Normal)
    readonly property font mono: Qt.font({
        family: fontMono,
        pixelSize: fontSizeCallout,
        weight: Font.Normal
    })
    readonly property font numeric: _makeFont(fontSizeBody, Font.DemiBold, ({ "tnum": 1 }))
}
