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
    // 独立悬浮在内容上时开启玻璃投影
    property bool floating: false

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
    implicitWidth: Math.max(height, contentItem.implicitWidth + leftPadding + rightPadding)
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
        epsilon: Motion.pixelEpsilon
        preset: Motion.press
        value: 0
        target: root._pullEnabled ? root._pullTargetX : 0
    }

    SpringValue {
        id: pullY
        epsilon: Motion.pixelEpsilon
        preset: Motion.press
        value: 0
        target: root._pullEnabled ? root._pullTargetY : 0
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
        readonly property bool _useGlass: root.variant === "bordered" && root.sourceItem !== null
        readonly property bool _prominent: root.variant === "prominent"

        Loader {
            anchors.fill: parent
            active: root.floating && parent._prominent
            sourceComponent: LGlassShadow { radius: Theme.radiusCapsule }
        }

        Loader {
            anchors.fill: parent
            active: parent._useGlass
            sourceComponent: LGlass {
                level: "thin"
                material: "tinted"
                radius: Theme.radiusCapsule
                sourceItem: root.sourceItem
                showShadow: root.floating
                captureSyncValue: pullX.value + pullY.value
            }
        }

        LControlSurface {
            anchors.fill: parent
            radius: Theme.radiusCapsule
            filled: root.variant !== "plain" && !parent._useGlass
            outlined: filled && root.variant === "bordered"
            hovered: root.hovered
            pressed: root.down
            restColor: parent._prominent ? (root.destructive ? Theme.danger : Theme.accent) : Theme.controlFill
            hoverColor: parent._prominent ? restColor : Theme.controlHoverFill
            pressedColor: !parent._prominent ? Theme.controlPressedFill
                : (root.destructive ? Qt.darker(Theme.danger, 1.12) : Theme.accentPressed)
            sheenStrength: parent._prominent ? 0.6 : 1.0
            focusRingVisible: root.visualFocus
        }
    }

    contentItem: Item {
        implicitWidth: contentRow.implicitWidth
        implicitHeight: contentRow.implicitHeight

        Row {
            id: contentRow
            anchors.centerIn: parent
            spacing: Theme.spaceSm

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
    }

    // 首次悬停才创建，创建后保留
    Loader {
        id: tipLoader
        readonly property bool _wanted: root.tooltipText !== "" && root.hovered && root.enabled
        active: _wanted || item !== null

        sourceComponent: LToolTip {
            parent: root
            visible: tipLoader._wanted
            text: root.tooltipText
            sourceItem: root.sourceItem && root.sourceItem.isGlassBackdrop ? root.sourceItem.sourceItem : root.sourceItem
        }
    }
}
