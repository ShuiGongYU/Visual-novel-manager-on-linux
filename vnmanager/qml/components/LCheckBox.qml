import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Shapes
import theme 1.0

// macOS 风格复选框：支持选中与 tristate 部分选中，带笔画描绘与底色扩散回弹动画
CheckBox {
    id: root

    readonly property bool _filled: root.checkState !== Qt.Unchecked
    // 底色铺开后再落笔，避免白色笔画先出现在灰底上
    readonly property real _checkProgress: Math.max(0, Math.min(1,
        checkStrokeSpring.value, (fillSpring.value - 0.5) * 2))
    readonly property real _partialProgress: Math.max(0, Math.min(1, partialSpring.value))

    implicitWidth: indicator.implicitWidth + (root.text.length > 0 ? contentItem.implicitWidth + spacing : 0)
    implicitHeight: Math.max(Theme.controlHeightSm, Theme.spaceLg)
    spacing: Theme.spaceSm
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    SpringValue {
        id: fillSpring
        objectName: "fillSpring"
        preset: Motion.check
        settleOnLoad: true
        target: root._filled ? 1.0 : 0.0
    }

    SpringValue {
        id: checkStrokeSpring
        objectName: "checkStrokeSpring"
        preset: Motion.quick
        settleOnLoad: true
        target: root.checkState === Qt.Checked ? 1.0 : 0.0
    }

    SpringValue {
        id: partialSpring
        objectName: "partialSpring"
        preset: Motion.quick
        settleOnLoad: true
        target: root.checkState === Qt.PartiallyChecked ? 1.0 : 0.0
    }

    SpringValue {
        id: pressSpring
        preset: Motion.press
        value: 1.0
        target: (root.down && root.enabled) ? Theme.pullPressScale : 1.0
    }

    indicator: Rectangle {
        id: indicatorBox
        implicitWidth: Theme.spaceLg
        implicitHeight: Theme.spaceLg
        y: (root.height - height) / 2
        radius: Theme.radiusSmall
        scale: Motion.reduceMotion ? 1.0 : pressSpring.value
        color: root.hovered ? Theme.hoverFill : Theme.secondaryFill
        border.width: Theme.borderWidth
        border.color: root.hovered && !root._filled ? Theme.accentSubtle : Theme.separator

        Behavior on color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
        }
        Behavior on border.color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
        }

        // 强调色底从中心扩散填满并带轻微回弹，取消时反向收回
        Rectangle {
            id: accentFill
            anchors.fill: parent
            radius: Theme.radiusSmall
            color: Theme.accent
            scale: Motion.reduceMotion ? (root._filled ? 1.0 : 0.0) : Math.max(0, fillSpring.value)
            opacity: Motion.reduceMotion ? (root._filled ? 1.0 : 0.0) : Math.min(1, Math.max(0, fillSpring.value) * 1.4)
            visible: opacity > Theme.transitionEpsilon
        }

        // 顶部微光泽
        Rectangle {
            anchors.fill: parent
            anchors.margins: Theme.borderWidth
            radius: Math.max(2, Theme.radiusSmall - Theme.borderWidth)
            visible: !Theme.reduceTransparency
            opacity: root._filled ? 0.30 : 0.45
            gradient: Gradient {
                GradientStop { position: 0.0; color: Theme.dark ? Qt.rgba(1, 1, 1, 0.20) : Qt.rgba(1, 1, 1, 0.65) }
                GradientStop { position: 0.5; color: Qt.rgba(1, 1, 1, 0.0) }
            }
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: -(Theme.focusRingWidth + Theme.borderWidth)
            radius: Theme.radiusSmall + Theme.borderWidth
            color: Qt.rgba(0, 0, 0, 0)
            border.width: Theme.focusRingWidth
            border.color: Theme.focusRing
            visible: root.visualFocus
        }

        // 对钩形状与 theme/icons/check.svg (M4 12 -> 9 17 -> 20 6, viewBox 24x24) 一致
        Shape {
            id: checkShape
            anchors.centerIn: parent
            width: Theme.iconSm - Theme.borderWidth * 2
            height: width
            visible: root._checkProgress > Theme.transitionEpsilon
            preferredRendererType: Shape.CurveRenderer

            readonly property real _sx: width / 24.0
            readonly property real _sy: height / 24.0
            // 第一段 (4,12)->(9,17) 与第二段 (9,17)->(20,6) 的弧长占比
            readonly property real _knee: 0.3125

            ShapePath {
                fillColor: "transparent"
                strokeColor: Theme.accentOn
                strokeWidth: Math.max(1.6, checkShape.width * (2.6 / 24.0))
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin

                PathPolyline {
                    path: {
                        var p = root._checkProgress
                        if (p <= 0)
                            return []
                        var sx = checkShape._sx
                        var sy = checkShape._sy
                        var p0 = Qt.point(4 * sx, 12 * sy)
                        var knee = checkShape._knee
                        if (p <= knee) {
                            var u1 = p / knee
                            return [p0, Qt.point((4 + 5 * u1) * sx, (12 + 5 * u1) * sy)]
                        }
                        var u2 = (p - knee) / (1.0 - knee)
                        return [
                            p0,
                            Qt.point(9 * sx, 17 * sy),
                            Qt.point((9 + 11 * u2) * sx, (17 - 11 * u2) * sy)
                        ]
                    }
                }
            }
        }

        // 部分选中横线从中心水平伸缩过渡
        Rectangle {
            id: partialDash
            anchors.centerIn: parent
            visible: root._partialProgress > Theme.transitionEpsilon
            opacity: root._partialProgress
            width: Theme.spaceSm * root._partialProgress
            height: Theme.borderWidth * 2
            radius: Theme.radiusCapsule
            color: Theme.accentOn
        }
    }

    contentItem: Text {
        text: root.text
        font: Theme.body
        color: Theme.label
        verticalAlignment: Text.AlignVCenter
        leftPadding: root.indicator.width + (root.text.length > 0 ? root.spacing : 0)
    }
}
