pragma Singleton
import QtQuick
import lvnm.app 1.0

// 全局视觉令牌，组件颜色、圆角、间距与字体均从此读取
QtObject {
    id: root

    readonly property bool dark: ThemeController.dark
    readonly property string accentKey: ThemeController.accent

    // 字体加载
    readonly property FontLoader _sansLoader: FontLoader {
        source: Qt.resolvedUrl("fonts/PlusJakartaSans[wght].ttf")
    }
    readonly property FontLoader _monoLoader: FontLoader {
        source: Qt.resolvedUrl("fonts/JetBrainsMono[wght].ttf")
    }

    readonly property string fontSans: _sansLoader.name !== "" ? _sansLoader.name : "Noto Sans CJK SC"
    readonly property string fontMono: _monoLoader.name !== "" ? _monoLoader.name : "monospace"

    // 表面色（中性色，不带蓝调）
    readonly property color bgApp: dark ? "#09090B" : "#F7F7F5"
    readonly property color bgWindow: dark ? "#0F0F12" : "#F7F7F5"
    readonly property color bgTray: dark ? "#101014" : "#EEEEEA"
    readonly property color bgCard: dark ? "#141417" : "#FFFFFF"
    readonly property color bgElevated: dark ? "#1C1C20" : "#FFFFFF"
    readonly property color bgInput: dark ? "#101014" : "#EEEEEA"
    readonly property color bgHover: dark ? Qt.rgba(1, 1, 1, 0.06) : Qt.rgba(0, 0, 0, 0.04)
    readonly property color bgFill: dark ? Qt.rgba(1, 1, 1, 0.09) : Qt.rgba(0, 0, 0, 0.06)

    // 文字色
    readonly property color textPrimary: dark ? "#F4F4F5" : "#141416"
    readonly property color textSecondary: dark ? "#9095A2" : "#5C5C58"
    readonly property color textMuted: dark ? "#5A6070" : "#8B8B87"

    // Ink 主操作中性色
    readonly property color ink: dark ? "#F4F4F5" : "#141416"
    readonly property color inkOn: dark ? "#0F0F12" : "#FFFFFF"

    // 描边、遮罩与阴影
    readonly property color borderSubtle: dark ? Qt.rgba(1, 1, 1, 0.08) : Qt.rgba(0, 0, 0, 0.06)
    readonly property color borderMedium: dark ? Qt.rgba(1, 1, 1, 0.14) : Qt.rgba(0, 0, 0, 0.12)
    readonly property color hairline: borderSubtle
    readonly property color overlay: dark ? Qt.rgba(0, 0, 0, 0.55) : Qt.rgba(0, 0, 0, 0.35)
    readonly property color shadowColor: dark ? Qt.rgba(0, 0, 0, 0.60) : Qt.rgba(0, 0, 0, 0.08)

    // 强调色与焦点环
    readonly property color accent: ThemeController.accentColor
    readonly property color accentHover: {
        switch (accentKey) {
        case "indigo": return "#6366F1"
        case "teal": return "#14B8A6"
        case "emerald": return "#10B981"
        case "rose": return "#F43F5E"
        default: return "#3B82F6"
        }
    }
    readonly property color accentSubtle: Qt.rgba(accent.r, accent.g, accent.b, 0.16)
    readonly property color focusRing: Qt.rgba(accent.r, accent.g, accent.b, 0.45)
    readonly property color accentOn: "#FFFFFF"
    readonly property color thumbColor: "#FFFFFF"

    // 语义状态色
    readonly property color success: "#22C55E"
    readonly property color successSubtle: Qt.rgba(success.r, success.g, success.b, 0.16)
    readonly property color warning: "#F59E0B"
    readonly property color warningSubtle: Qt.rgba(warning.r, warning.g, warning.b, 0.16)
    readonly property color danger: "#EF4444"
    readonly property color dangerSubtle: Qt.rgba(danger.r, danger.g, danger.b, 0.18)
    readonly property color dangerBorder: Qt.rgba(danger.r, danger.g, danger.b, 0.35)

    // 圆角令牌与同心圆角计算
    readonly property int radiusWindow: 28
    readonly property int radiusSheet: 24
    readonly property int radiusPanel: 18
    readonly property int radiusTile: 14
    readonly property int radiusRow: 12
    readonly property int radiusSm: 8
    readonly property int radiusXs: 6
    readonly property int radiusPill: 9999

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

    // 控件标准尺寸与状态参数
    readonly property int controlHeightSm: 28
    readonly property int controlHeightMd: 36
    readonly property int controlHeightLg: 44
    readonly property int iconSm: 16
    readonly property int iconMd: 18
    readonly property int iconLg: 20
    readonly property int borderWidth: 1
    readonly property int focusRingWidth: 2
    readonly property real disabledOpacity: 0.45

    // 字号与字重
    readonly property int fontSizeDisplay: 36
    readonly property int fontSizeTitle: 22
    readonly property int fontSizeHeading: 17
    readonly property int fontSizeBody: 14
    readonly property int fontSizeCaption: 12
    readonly property int fontSizeLabel: 10

    readonly property int weightRegular: Font.Normal
    readonly property int weightMedium: Font.Medium
    readonly property int weightDemiBold: Font.DemiBold
    readonly property int weightBold: Font.Bold
    readonly property int weightExtraBold: Font.ExtraBold

    // 文本样式
    readonly property font display: Qt.font({
        family: fontSans,
        pixelSize: fontSizeDisplay,
        weight: weightExtraBold,
        letterSpacing: -1.26
    })
    readonly property font title: Qt.font({
        family: fontSans,
        pixelSize: fontSizeTitle,
        weight: weightExtraBold,
        letterSpacing: -0.66
    })
    readonly property font heading: Qt.font({
        family: fontSans,
        pixelSize: fontSizeHeading,
        weight: weightBold,
        letterSpacing: -0.425
    })
    readonly property font body: Qt.font({
        family: fontSans,
        pixelSize: fontSizeBody,
        weight: weightRegular
    })
    readonly property font caption: Qt.font({
        family: fontSans,
        pixelSize: fontSizeCaption,
        weight: weightRegular
    })
    readonly property font label: Qt.font({
        family: fontSans,
        pixelSize: fontSizeLabel,
        weight: weightDemiBold,
        capitalization: Font.AllUppercase,
        letterSpacing: 0.8
    })
    readonly property font mono: Qt.font({
        family: fontMono,
        pixelSize: fontSizeCaption,
        weight: weightRegular
    })
    readonly property font numeric: Qt.font({
        family: fontSans,
        pixelSize: fontSizeBody,
        weight: weightDemiBold,
        features: ({ "tnum": 1 })
    })
}
