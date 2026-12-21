import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 胶囊按钮：Pull 按压形变与液态回弹；主按钮强调色实底，次按钮玻璃或中性填充
Button {
    id: root

    property string variant: "bordered"
    property string iconName: ""
    property int iconSize: Theme.iconSm
    property bool destructive: false
    property string tooltipText: ""
    property Item sourceItem: null

    readonly property bool _pullEnabled: Theme.liquidOptics && !Theme.performanceMode && root.enabled && root.variant !== "plain"

    property real _pointerX: width / 2
    property real _pointerY: height / 2
    property real _pullTargetX: 0
    property real _pullTargetY: 0

    readonly property color _fgColor: {
        if (destructive && variant !== "prominent")
            return Theme.danger
        if (variant === "prominent")
            return Theme.accentOn
        return Theme.label
    }

    readonly property color _bgColor: {
        if (variant === "prominent") {
            if (destructive)
                return root.down ? Qt.darker(Theme.danger, 1.12) : Theme.danger
            return root.down ? Theme.accentPressed : Theme.accent
        }
        if (variant === "bordered") {
            if (root.down)
                return Theme.pressedFill
            return root.hovered ? Theme.hoverFill : Theme.fill
        }
        if (root.down)
            return Theme.pressedFill
        return root.hovered ? Theme.hoverFill : Qt.rgba(0, 0, 0, 0)
    }

    function _updatePull() {
        if (!_pullEnabled || !root.down || width <= 0 || height <= 0) {
            _pullTargetX = 0
            _pullTargetY = 0
            return
        }
        var dx = (_pointerX - width / 2) / Math.max(1, width / 2)
        var dy = (_pointerY - height / 2) / Math.max(1, height / 2)
        var maxX = Math.min(Theme.pullMaxOffset, Math.max(2, width * 0.1))
        _pullTargetX = Math.max(-1, Math.min(1, dx)) * maxX
        _pullTargetY = Math.max(-1, Math.min(1, dy)) * (maxX * Theme.pullYFactor)
    }

    onDownChanged: _updatePull()

    implicitHeight: Theme.controlHeightMd
    implicitWidth: Math.max(Theme.controlHeightMd, contentItem.implicitWidth + leftPadding + rightPadding)
    leftPadding: text !== "" ? Theme.spaceLg : Theme.spaceSm
    rightPadding: text !== "" ? Theme.spaceLg : Theme.spaceSm
    topPadding: 0
    bottomPadding: 0
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    HoverHandler {
        id: btnHover
        onPointChanged: {
            root._pointerX = point.position.x
            root._pointerY = point.position.y
            if (root.down)
                root._updatePull()
        }
    }

    SpringValue {
        id: scaleSpring
        preset: Motion.press
        value: 1.0
        target: (root.down && root.enabled) ? Theme.pullPressScale : 1.0
    }

    SpringValue {
        id: pullX
        preset: Motion.press
        value: 0
        target: root._pullEnabled ? root._pullTargetX : 0
    }

    SpringValue {
        id: pullY
        preset: Motion.press
        value: 0
        target: root._pullEnabled ? root._pullTargetY : 0
    }

    SpringValue {
        id: hoverSheenSpring
        preset: Motion.quick
        value: 0
        target: (root.hovered && root.enabled && Theme.liquidOptics) ? 1.0 : 0.0
    }

    readonly property real _stretchAmt: root._pullEnabled
        ? Math.min(1.0, Math.hypot(pullX.value, pullY.value) / Math.max(1, Theme.pullMaxOffset))
        : 0.0
    readonly property real _sx: (Motion.reduceMotion ? 1.0 : scaleSpring.value)
        + _stretchAmt * Theme.pullStretchScale * (Math.abs(pullX.value) >= Math.abs(pullY.value) ? 1.0 : -0.65)
    readonly property real _sy: (Motion.reduceMotion ? 1.0 : scaleSpring.value)
        + _stretchAmt * Theme.pullStretchScale * (Math.abs(pullY.value) > Math.abs(pullX.value) ? 1.0 : -0.65)

    transform: [
        Translate {
            x: pullX.value
            y: pullY.value
        },
        Scale {
            origin.x: root.width / 2
            origin.y: root.height / 2
            xScale: root._sx
            yScale: root._sy
        }
    ]

    background: Item {
        readonly property bool _useGlass: root.variant === "bordered" && root.sourceItem !== null && !Theme.reduceTransparency

        LGlass {
            anchors.fill: parent
            visible: parent._useGlass
            level: "thin"
            material: "tinted"
            radius: Theme.radiusCapsule
            sourceItem: root.sourceItem
            showShadow: false
            captureSyncValue: pullX.value + pullY.value
        }

        Rectangle {
            anchors.fill: parent
            visible: !parent._useGlass
            radius: Theme.radiusCapsule
            color: root._bgColor
            border.width: root.variant === "bordered" ? Theme.borderWidth : 0
            border.color: root.variant === "bordered" ? Theme.separator : Qt.rgba(0, 0, 0, 0)

            Behavior on color {
                enabled: !Motion.reduceMotion
                ColorAnimation { duration: Motion.colorDuration }
            }
            Behavior on border.color {
                enabled: !Motion.reduceMotion
                ColorAnimation { duration: Motion.colorDuration }
            }
        }

        // 玻璃模式下的悬停/按下微着色层
        Rectangle {
            anchors.fill: parent
            visible: parent._useGlass && (root.hovered || root.down)
            radius: Theme.radiusCapsule
            color: root.down ? Theme.pressedFill : Theme.hoverFill

            Behavior on color {
                enabled: !Motion.reduceMotion
                ColorAnimation { duration: Motion.colorDuration }
            }
        }

        // 胶囊顶边微光泽，模拟液态玻璃表面反光
        Rectangle {
            anchors.fill: parent
            anchors.margins: Theme.borderWidth
            radius: Theme.radiusCapsule
            visible: root.variant !== "plain" && !Theme.reduceTransparency && !parent._useGlass
            opacity: (root.variant === "prominent" ? 0.28 : 0.45) + 0.25 * hoverSheenSpring.value
            gradient: Gradient {
                GradientStop { position: 0.0; color: Theme.dark ? Qt.rgba(1, 1, 1, 0.24) : Qt.rgba(1, 1, 1, 0.72) }
                GradientStop { position: 0.48; color: Qt.rgba(1, 1, 1, 0.0) }
                GradientStop { position: 1.0; color: Qt.rgba(1, 1, 1, 0.0) }
            }
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: -(Theme.focusRingWidth + Theme.borderWidth)
            radius: Theme.radiusCapsule
            color: Qt.rgba(0, 0, 0, 0)
            border.width: Theme.focusRingWidth
            border.color: Theme.focusRing
            visible: root.visualFocus
        }
    }

    contentItem: Row {
        spacing: Theme.spaceSm
        anchors.centerIn: parent

        LIcon {
            anchors.verticalCenter: parent.verticalCenter
            visible: root.iconName !== ""
            name: root.iconName
            size: root.iconSize
            color: root._fgColor
        }

        Text {
            anchors.verticalCenter: parent.verticalCenter
            visible: root.text !== ""
            text: root.text
            font: Theme.headline
            color: root._fgColor
        }
    }

    LToolTip {
        visible: root.tooltipText !== "" && root.hovered && root.enabled
        text: root.tooltipText
        sourceItem: root.sourceItem
    }
}
