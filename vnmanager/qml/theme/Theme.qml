pragma Singleton
import QtQuick
import vnmanager.app 1.0

// 全局视觉令牌（Apple 原生 Liquid Glass 规范）
QtObject {
    id: root

    readonly property bool dark: ThemeController.dark
    readonly property string accentKey: ThemeController.accent
    readonly property bool reduceTransparency: ThemeController.reduceTransparency
    readonly property bool performanceMode: ThemeController.performanceMode
    readonly property bool liquidOptics: ThemeController.liquidOptics && !reduceTransparency && !Motion.reduceMotion

    // 亮暗切换弹簧插值，避免色彩瞬间跳变
    readonly property SpringValue _darkSpring: SpringValue {
        preset: Motion.fade
        settleOnLoad: true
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

    // 实色控件表面
    readonly property color controlFill: _mix(Qt.rgba(0, 0, 0, 0.06), Qt.rgba(1, 1, 1, 0.09))
    readonly property color controlHoverFill: _mix(Qt.rgba(0, 0, 0, 0.09), Qt.rgba(1, 1, 1, 0.13))
    readonly property color controlPressedFill: _mix(Qt.rgba(0, 0, 0, 0.13), Qt.rgba(1, 1, 1, 0.17))
    readonly property color controlSheen: _mix(Qt.rgba(1, 1, 1, 0.55), Qt.rgba(1, 1, 1, 0.12))
    readonly property real controlSheenRestOpacity: 0.75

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
    // 滑块恒为白色，图标不随暗色翻转
    readonly property color thumbIconColor: "#D9000000"
    readonly property color thumbShadow: Qt.rgba(0, 0, 0, 0.20)
    readonly property color segmentedThumb: _mix("#FFFFFF", "#3A3A3C")
    readonly property color scrim: _mix(Qt.rgba(0, 0, 0, 0.28), Qt.rgba(0, 0, 0, 0.45))
    readonly property color cardShadow: _mix(Qt.rgba(0, 0, 0, 0.08), Qt.rgba(0, 0, 0, 0.35))

    // 系统语义色
    readonly property color success: _mix("#34C759", "#30D158")
    readonly property color successText: _mix("#116629", "#4AE371")
    readonly property color successBadgeBg: _mix(Qt.rgba(0.92, 0.99, 0.93, 0.92), Qt.rgba(0.06, 0.22, 0.11, 0.88))
    readonly property color successBorder: _mix(Qt.rgba(0.07, 0.40, 0.16, 0.38), Qt.rgba(0.29, 0.89, 0.44, 0.55))
    readonly property color warning: _mix("#FF9500", "#FF9F0A")
    readonly property color danger: _mix("#FF3B30", "#FF453A")
    readonly property color successSubtle: Qt.rgba(success.r, success.g, success.b, dark ? 0.22 : 0.14)
    readonly property color warningSubtle: Qt.rgba(warning.r, warning.g, warning.b, dark ? 0.22 : 0.14)
    readonly property color dangerSubtle: Qt.rgba(danger.r, danger.g, danger.b, dark ? 0.22 : 0.14)

    // 玻璃管线共享令牌（单阶段 mipmap LOD 折射管线）
    readonly property real glassDarkMix: _t
    readonly property color glassFrostCenter: _mix("#f9fafc", "#34363c")
    readonly property color glassFrostEdge: _mix("#e2e4e9", "#2c2e34")
    readonly property int glassOverscanMin: 16
    readonly property int glassOverscanMax: 64
    readonly property color glassTintClear: _mix(Qt.rgba(1.0, 1.0, 1.0, 0.14), Qt.rgba(0.12, 0.13, 0.16, 0.20))
    readonly property color glassTintNeutral: _mix(Qt.rgba(0.98, 0.98, 1.0, 0.24), Qt.rgba(0.27, 0.28, 0.32, 0.24))
    readonly property color glassHighlight: _mix(Qt.rgba(1, 1, 1, 0.94), Qt.rgba(1, 1, 1, 0.46))
    readonly property color glassBorder: _mix(Qt.rgba(0, 0, 0, 0.10), Qt.rgba(1, 1, 1, 0.18))
    readonly property real glassInnerShadow: 0.03
    readonly property real glassShadowPad: 64
    readonly property real glassShadowRefHeight: 54
    readonly property real glassShadowMinScale: 0.28
    // 弹层水滴形变：画布外扩余量与液颈融合半径范围
    readonly property real glassMorphPad: 28
    readonly property real glassMorphBlendMin: 26
    readonly property real glassMorphBlendMax: 52
    // 透镜态（lens = 1）参数：强折射、放大与彩边
    readonly property real glassLensBevel: 18
    readonly property real glassLensRefract: 18
    readonly property real glassLensDispersion: 0.4
    readonly property real glassLensMagnification: 0.3
    // 磨砂态边缘色散
    readonly property real glassFrostDispersion: 0.18
    // 性能模式：固定 LOD 磨砂，低频刷新背景截取
    readonly property real glassPerformanceTextureScale: 0.5

    // 玻璃三档令牌：磨砂 LOD、bevel、投影与实色降级色
    readonly property var glassThick: ({
        solid: _mix("#ECECEC", "#242426"),
        lodCenter: 0.5,
        frostLod: 5.2,
        refract: 26,
        frostOpacity: dark ? 0.80 : 0.82,
        lodEdge: 2.8,
        bevelWidth: 28,
        saturationBoost: 1.16,
        brightnessBoost: dark ? 1.04 : 1.03,
        rimOpacity: dark ? 0.85 : 0.95,
        shadowOpacity: dark ? 0.42 : 0.14,
        shadowOffsetY: 22,
        shadowSoftness: 34
    })
    readonly property var glassRegular: ({
        solid: _mix("#FFFFFF", "#2A2A2D"),
        lodCenter: 0.35,
        frostLod: 4.2,
        refract: 22,
        frostOpacity: dark ? 0.54 : 0.56,
        lodEdge: 2.2,
        bevelWidth: 22,
        saturationBoost: 1.18,
        brightnessBoost: dark ? 1.05 : 1.04,
        rimOpacity: dark ? 0.82 : 0.92,
        shadowOpacity: dark ? 0.36 : 0.12,
        shadowOffsetY: 16,
        shadowSoftness: 26
    })
    readonly property var glassThin: ({
        solid: _mix("#F5F5F7", "#303034"),
        lodCenter: 0.25,
        frostLod: 2.4,
        refract: 18,
        frostOpacity: dark ? 0.24 : 0.38,
        lodEdge: 1.8,
        bevelWidth: 18,
        saturationBoost: 1.20,
        brightnessBoost: dark ? 1.06 : 1.05,
        rimOpacity: dark ? 0.85 : 0.95,
        shadowOpacity: dark ? 0.30 : 0.10,
        shadowOffsetY: 10,
        shadowSoftness: 18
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
    // 悬浮导航组件与窗口边缘的留白
    readonly property int navInset: 12
    readonly property real navEdgeFade: 0.72

    // 控件标准尺寸与状态参数
    readonly property int controlHeightSm: 24
    readonly property int controlHeightMd: 32
    readonly property int controlHeightLg: 40
    readonly property int controlHeightXl: 48
    readonly property int iconSm: 14
    readonly property int iconMd: 16
    readonly property int iconLg: 20
    readonly property int borderWidth: 1
    readonly property int focusRingWidth: 2
    readonly property real disabledOpacity: 0.45

    // 控件液态交互令牌
    readonly property real pullMaxOffset: 10
    readonly property real pullYFactor: 0.65
    readonly property real pullStretchScale: 0.055
    readonly property real pullPressScale: 0.97
    readonly property real hoverLiftOffset: -1
    readonly property real switchLensScale: 0.52
    readonly property real sliderLensScale: 0.52
    readonly property real sliderVelStretchMax: 0.04
    readonly property real segmentedLensStretch: 10
    readonly property real segmentedLensHeightBoost: 4

    // P7.3 新组件令牌
    readonly property int dockHeight: 56
    readonly property int dockPadding: 6
    readonly property int dockItemMinWidth: 72
    readonly property real dockLensStretch: 12
    readonly property real dockLensHeightBoost: 4
    readonly property real dockHoverOffset: 4
    readonly property real slideConfirmThreshold: 0.9
    readonly property real slideConfirmLensScale: 0.14
    readonly property int dateReelRowHeight: 34
    readonly property int dateReelVisibleRows: 5
    readonly property color reelBand: _mix(Qt.rgba(0, 0, 0, 0.06), Qt.rgba(1, 1, 1, 0.09))
    readonly property color backdropScrimLight: Qt.rgba(1, 1, 1, 0.42)
    readonly property color backdropScrimDark: Qt.rgba(0.06, 0.07, 0.09, 0.56)

    // 游戏库与英雄详情页尺寸及过渡令牌
    readonly property int featuredCardHeight: 158
    readonly property int featuredCardMaxCount: 3
    readonly property int cardMinWidth: 192
    readonly property real itemEnterScale: 0.94
    readonly property real cardAspectRatio: 1.38
    readonly property real cardHoverLift: 4
    readonly property real cardHoverScale: 1.02
    readonly property real cardSheenHeightRatio: 0.35
    readonly property real cardSheenBaseOpacity: 0.08
    readonly property real cardSheenHoverOpacity: 0.16
    readonly property real gridSheenHeightRatio: 0.34
    readonly property real gridSheenBaseOpacity: 0.06
    readonly property real gridSheenHoverOpacity: 0.22
    readonly property real dragProxyHoverScale: 1.04
    readonly property real dragProxyDropScale: 0.25
    readonly property real dragProxyStartOpacity: 0.85
    readonly property real dragProxyHeightRatio: 1.4
    readonly property int heroCoverWidth: 228
    readonly property int heroStatCardHeight: 82
    readonly property int detailContentMaxWidth: 1080
    readonly property int slideConfirmWidth: 312
    readonly property real transitionEpsilon: 0.005
    readonly property real detailTransitionDone: 0.995
    readonly property real detailFadeSpan: 0.72
    readonly property real detailContentFadeStart: 0.32
    readonly property real detailContentFadeSpan: 0.52
    readonly property real gridFadeOutMultiplier: 2.2
    readonly property color spinnerTrackOnAccent: Qt.rgba(1, 1, 1, 0.35)
    readonly property color maskColor: "#FFFFFF"
    readonly property color mediaGradientTop: Qt.rgba(0, 0, 0, 0.08)
    readonly property color mediaGradientBottom: Qt.rgba(0, 0, 0, 0.78)
    readonly property color textOnMedia: "#FFFFFF"
    readonly property color textOnMediaSecondary: Qt.rgba(1, 1, 1, 0.78)
    readonly property color heroPillBg: Qt.rgba(1, 1, 1, 0.88)
    readonly property color heroPillPressedBg: Qt.rgba(0.92, 0.92, 0.94, 0.96)
    readonly property color heroPillBorder: Qt.rgba(0, 0, 0, 0.12)
    readonly property color heroPillFg: "#1C1C1E"
    readonly property color detailStatCardBg: _mix(Qt.rgba(1, 1, 1, 0.72), Qt.rgba(1, 1, 1, 0.06))
    readonly property color detailSectionBg: _mix(Qt.rgba(1, 1, 1, 0.68), Qt.rgba(1, 1, 1, 0.05))
    readonly property color detailTransitionSurface: _mix(Qt.rgba(0.95, 0.96, 0.99, 0.96), Qt.rgba(0.11, 0.11, 0.12, 0.96))
    readonly property color tableAltRow: _mix(Qt.rgba(0, 0, 0, 0.03), Qt.rgba(1, 1, 1, 0.04))
    readonly property color listRowSurface: _mix(Qt.rgba(1, 1, 1, 0.68), Qt.rgba(1, 1, 1, 0.05))
    readonly property color listRowHoverSurface: _mix(Qt.rgba(1, 1, 1, 0.90), Qt.rgba(1, 1, 1, 0.10))
    readonly property int formSectionMaxWidth: 920
    readonly property int listCardHeight: 62
    readonly property int listCardIconBox: 36
    readonly property int digitRollHeight: 24
    readonly property real cardLiftRatio: 0.5
    // QtGraphs 会对半透明网格色重复乘 alpha，必须用不透明色
    readonly property color statsChartGrid: _mix("#E0E0E0", "#3E3E3E")
    readonly property int statsRightColWidth: 184
    readonly property int statsChartHeight: 168
    readonly property int statsChartTipStripHeight: 28
    readonly property int statsChartMaxBarPx: 24
    readonly property int statsRankCoverWidth: 36
    readonly property int statsRankCoverHeight: 48
    readonly property int statsGameCoverWidth: 72
    readonly property int statsGameCoverHeight: 96
    readonly property int statsSessionDayWidth: 112
    readonly property int statsChartBarRadius: 4
    readonly property int statsHeroDigitHeight: 32
    readonly property color statsChartRef: _mix("#98989D", "#787880")
    // 热力图分级使用不透明色，深浅色均需能分辨相邻两级
    readonly property color statsHeat0: _mix("#EAEAEF", "#333336")
    readonly property color statsHeat1: _mix("#BDD7FF", "#1E3A5F")
    readonly property color statsHeat2: _mix("#7AB0FF", "#215AA6")
    readonly property color statsHeat3: _mix("#3886FF", "#2E78E0")
    readonly property color statsHeat4: _mix("#0060D6", "#5DA2FF")
    readonly property color statsStatusCompleted: accent
    readonly property color statsStatusPlaying: _mix("#6BB0FF", "#2A6BC4")
    readonly property color statsStatusOnHold: _mix("#8E8E93", "#787880")
    readonly property color statsStatusNotStarted: _mix("#DFDFE4", "#3A3A3E")
    readonly property int statsBarLabelWidth: 132
    readonly property int statsStatusBarHeight: 14
    readonly property int statsHeatmapGap: 2
    readonly property int statsHeatmapRowLabelWidth: 28
    readonly property int statsHeatmapLegendSize: 9
    readonly property int statsHeatmapRadius: 2
    readonly property int statsProfileTwoColBreakpoint: 720
    readonly property int statsBarValueWidth: 52
    readonly property int statsTagValueWidth: 76
    readonly property int statsTagBlurRadius: 32
    readonly property int statsTagMaskWidth: 10
    readonly property int statsTagMaskGap: 3
    readonly property int statsPopupWidth: 340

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
            // 原生渲染下微调会让小字号中文明显变粗
            hintingPreference: Font.PreferNoHinting,
            // 该轴下限为 14，更小的值画面相同，却会各自多载入一套字体
            variableAxes: ({ "opsz": Math.max(14, size) })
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
        weight: Font.Normal,
        hintingPreference: Font.PreferNoHinting
    })
    readonly property font numeric: _makeFont(fontSizeBody, Font.DemiBold, ({ "tnum": 1 }))
}
