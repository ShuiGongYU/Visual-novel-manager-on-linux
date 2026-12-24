import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 滑动确认控件（危险操作）：滑块为中性玻璃透镜，拖动至阈值触发 confirmed()，未达阈值以 momentum 弹回
Control {
    id: root

    property string text: qsTr("Slide to confirm")
    property string busyText: qsTr("Processing...")
    property string doneText: qsTr("Confirmed")
    property bool destructive: true
    // 叠在图片上时改用不透明浅色轨道
    property bool onMedia: false
    property real threshold: Theme.slideConfirmThreshold
    property Item sourceItem: null
    property real _progress: 0.0
    property bool _dragging: false
    // idle | busy | done
    property string phase: "idle"

    readonly property color _fillColor: destructive ? Theme.danger : Theme.accent
    readonly property bool _opticsEnabled: Theme.liquidOptics && !Theme.performanceMode
    readonly property real _pad: Theme.spaceXs
    readonly property real _thumbSize: Math.max(Theme.controlHeightSm, height - _pad * 2)
    readonly property real _travel: Math.max(1, width - _thumbSize - _pad * 2)
    readonly property real progress: posSpring.value

    signal confirmed()

    // 调用方在操作完成后调用，短暂显示完成态后复位
    function finish() {
        if (phase !== "busy")
            return
        phase = "done"
        resetTimer.restart()
    }

    function reset() {
        resetTimer.stop()
        phase = "idle"
        _dragging = false
        _progress = 0.0
    }

    function _triggerConfirm() {
        _progress = 1.0
        phase = "busy"
        confirmed()
    }

    focusPolicy: Qt.StrongFocus
    implicitWidth: Theme.space3xl * 9
    implicitHeight: Theme.controlHeightXl
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    Keys.onRightPressed: {
        if (!root.enabled || phase !== "idle")
            return
        var next = Math.min(1.0, _progress + 0.25)
        if (next >= threshold)
            _triggerConfirm()
        else
            _progress = next
    }
    Keys.onLeftPressed: {
        if (!root.enabled || phase !== "idle")
            return
        _progress = Math.max(0.0, _progress - 0.25)
    }
    Keys.onReturnPressed: {
        if (root.enabled && phase === "idle")
            _triggerConfirm()
    }
    Keys.onSpacePressed: {
        if (root.enabled && phase === "idle")
            _triggerConfirm()
    }

    SpringValue {
        id: posSpring
        objectName: "slideSpring"
        preset: root._dragging ? Motion.track : Motion.momentum
        value: 0.0
        target: root._progress
    }

    SpringValue {
        id: lensSpring
        objectName: "lensSpring"
        preset: Motion.lens
        value: 0.0
        target: (root._opticsEnabled && (root._dragging || root._progress > 0.01)) ? 1.0 : 0.0
    }

    readonly property real _lensValue: root._opticsEnabled ? Math.max(0.0, Math.min(1.0, lensSpring.value)) : 0.0
    readonly property real _thumbCenterX: root._pad + root._thumbSize / 2 + root._travel * Math.max(0.0, Math.min(1.0, posSpring.value))

    Timer {
        id: resetTimer
        interval: Motion.resultHoldDuration
        onTriggered: root.reset()
    }

    contentItem: Item {
        // 独立轨道层供中性玻璃滑块采样，避免自采样与红球化
        Item {
            id: trackUnderlay
            anchors.fill: parent

            Rectangle {
                anchors.fill: parent
                radius: Theme.radiusCapsule
                color: root.onMedia ? Theme.heroPillBg : Theme.fill
                border.width: Theme.borderWidth
                border.color: root.onMedia ? Theme.heroPillBorder : Theme.separator

                // 填充色止于滑块中心，滑块本身始终保持中性透明玻璃质感
                Rectangle {
                    id: fillBar
                    height: parent.height
                    width: posSpring.value <= 0.01
                        ? 0
                        : (posSpring.value >= 0.99 ? parent.width : Math.max(height, Math.min(parent.width, root._thumbCenterX)))
                    radius: Theme.radiusCapsule
                    color: root._fillColor
                    opacity: root.phase === "idle" ? Math.min(0.88, 0.45 + 0.43 * posSpring.value) : 0.90
                }

                Rectangle {
                    x: Math.max(fillBar.height / 2, root._thumbCenterX)
                    width: Math.max(0, Math.min(parent.width - parent.height / 2 - x, fillBar.width - x))
                    height: parent.height
                    color: Theme.fill
                    visible: posSpring.value > 0.01 && posSpring.value < 0.99 && width > 0
                }

                Rectangle {
                    anchors.fill: parent
                    radius: Theme.radiusCapsule
                    color: Qt.rgba(0, 0, 0, 0)
                    border.width: Theme.borderWidth
                    border.color: Theme.separator
                }

                Item {
                    id: hintWrap
                    anchors.centerIn: parent
                    anchors.horizontalCenterOffset: root.phase === "idle" ? root._thumbSize * 0.35 : 0
                    width: hintBase.implicitWidth
                    height: hintBase.implicitHeight
                    opacity: root.phase === "idle" ? Math.max(0.0, 1.0 - posSpring.value * 2.0) : 1.0

                    Text {
                        id: hintBase
                        text: root.phase === "done" ? root.doneText : (root.phase === "busy" ? root.busyText : root.text)
                        font: Theme.headline
                        color: root.phase !== "idle"
                            ? Theme.accentOn
                            : (root.onMedia ? Theme.heroPillFg : Theme.secondaryLabel)
                    }

                    Item {
                        id: shimmerWindow
                        visible: root.phase === "idle" && !Motion.reduceMotion && root._progress <= 0.01
                        width: Theme.space3xl + Theme.spaceMd
                        height: hintWrap.height
                        clip: true

                        NumberAnimation on x {
                            from: -shimmerWindow.width
                            to: hintWrap.width + Theme.spaceMd
                            duration: Motion.shimmerPeriod
                            loops: Animation.Infinite
                            running: shimmerWindow.visible && root.visible
                        }

                        Text {
                            x: -shimmerWindow.x
                            text: root.text
                            font: Theme.headline
                            color: root.onMedia ? Theme.heroPillFg : Theme.label
                        }
                    }
                }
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

        // 中性玻璃滑块（绝非红色实心球）
        Item {
            id: thumbHost
            x: root._pad + root._travel * Math.max(0.0, Math.min(1.0, posSpring.value))
            anchors.verticalCenter: parent.verticalCenter
            width: root._thumbSize
            height: root._thumbSize
            scale: 1.0 + Theme.slideConfirmLensScale * root._lensValue
            z: 3

            LGlass {
                anchors.fill: parent
                level: "thin"
                material: "clear"
                radius: Theme.radiusCapsule
                sourceItem: trackUnderlay
                lens: root._lensValue
                showShadow: true
                interactiveSpecular: false
                captureSyncValue: thumbHost.x + posSpring.value * 10
                visible: root._lensValue > 0.02
            }

            Rectangle {
                anchors.fill: parent
                anchors.topMargin: Theme.borderWidth
                anchors.bottomMargin: -Theme.borderWidth
                radius: Theme.radiusCapsule
                color: Theme.thumbShadow
                opacity: Math.max(0.0, 1.0 - root._lensValue * 1.1)
            }

            Rectangle {
                anchors.fill: parent
                radius: Theme.radiusCapsule
                color: Theme.thumbColor
                opacity: Math.max(0.0, 1.0 - root._lensValue * 1.15)
                border.width: Theme.borderWidth
                border.color: Theme.separator
            }

            LIcon {
                anchors.centerIn: parent
                visible: root.phase === "idle"
                name: "chevron-right"
                size: Theme.iconMd
                color: Theme.thumbIconColor
            }

            Rectangle {
                anchors.centerIn: parent
                visible: root.phase === "busy"
                width: Theme.iconMd + Theme.borderWidth * 2
                height: Theme.iconMd + Theme.borderWidth * 2
                radius: Theme.radiusCapsule
                color: Qt.rgba(0, 0, 0, 0)
                border.width: Theme.focusRingWidth
                border.color: Theme.accentOn

                Rectangle {
                    width: Theme.spaceXs + Theme.borderWidth * 2
                    height: Theme.spaceXs + Theme.borderWidth * 2
                    radius: Theme.radiusCapsule
                    color: root._fillColor
                    anchors.top: parent.top
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.topMargin: -Theme.borderWidth * 2
                }

                RotationAnimation on rotation {
                    from: 0
                    to: 360
                    duration: Motion.spinnerPeriod
                    loops: Animation.Infinite
                    running: root.phase === "busy" && !Motion.reduceMotion
                }
            }

            LIcon {
                anchors.centerIn: parent
                visible: root.phase === "done"
                name: "check"
                size: Theme.iconMd
                color: Theme.success
            }
        }

        MouseArea {
            anchors.fill: parent
            enabled: root.enabled && root.phase === "idle"
            cursorShape: Qt.PointingHandCursor
            onPressed: (m) => {
                root.forceActiveFocus()
                root._dragging = true
                root._progress = Math.max(0.0, Math.min(1.0, (m.x - root._thumbSize / 2 - root._pad) / root._travel))
            }
            onPositionChanged: (m) => {
                if (!root._dragging)
                    return
                root._progress = Math.max(0.0, Math.min(1.0, (m.x - root._thumbSize / 2 - root._pad) / root._travel))
            }
            onReleased: {
                root._dragging = false
                if (root._progress >= root.threshold)
                    root._triggerConfirm()
                else
                    root._progress = 0.0
            }
            onCanceled: {
                root._dragging = false
                root._progress = 0.0
            }
        }
    }
}
