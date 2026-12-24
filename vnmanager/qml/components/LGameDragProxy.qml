import QtQuick
import QtQuick.Effects
import theme 1.0

// 跨区域拖拽缩略封面代理（SpringValue 驱动拖起缩放与无效区弹回）
Item {
    id: proxyRoot
    z: 999
    width: Theme.space3xl * 2.5
    height: Math.round(width * Theme.dragProxyHeightRatio)
    visible: dragging || proxyOpacity.value > Theme.transitionEpsilon
    x: proxyX.value
    y: proxyY.value
    scale: proxyScale.value
    opacity: proxyOpacity.value

    property string gameName: ""
    property url coverUrl: ""
    property string initialChar: ""
    property bool dragging: false
    property bool _dropAccepted: false
    property real _originX: 0
    property real _originY: 0

    Drag.active: dragging
    Drag.keys: ["vnmanager/game"]
    Drag.hotSpot.x: width / 2
    Drag.hotSpot.y: height / 2

    SpringValue {
        id: proxyX
        epsilon: Motion.pixelEpsilon
        preset: Motion.momentum
        value: 0
        target: 0
    }

    SpringValue {
        id: proxyY
        epsilon: Motion.pixelEpsilon
        preset: Motion.momentum
        value: 0
        target: 0
    }

    SpringValue {
        id: proxyScale
        preset: Motion.quick
        value: 1.0
        target: 1.0
    }

    SpringValue {
        id: proxyOpacity
        preset: Motion.fade
        value: 0.0
        target: 0.0
    }

    function beginDrag(name, cover, startX, startY, originX, originY) {
        gameName = name
        coverUrl = cover
        initialChar = name.length > 0 ? name.charAt(0).toUpperCase() : "?"
        _originX = originX
        _originY = originY
        _dropAccepted = false
        dragging = true
        proxyX.jump(startX - width / 2)
        proxyY.jump(startY - height / 2)
        proxyScale.jump(1.0)
        proxyScale.target = Motion.reduceMotion ? 1.0 : Theme.dragProxyHoverScale
        proxyOpacity.jump(Theme.dragProxyStartOpacity)
        proxyOpacity.target = 1.0
    }

    function moveDrag(px, py) {
        proxyX.jump(px - width / 2)
        proxyY.jump(py - height / 2)
    }

    function acceptDropAt(centerX, centerY) {
        _dropAccepted = true
        dragging = false
        if (Motion.reduceMotion) {
            proxyOpacity.target = 0.0
        } else {
            proxyX.preset = Motion.quick
            proxyY.preset = Motion.quick
            proxyX.target = centerX - width / 2
            proxyY.target = centerY - height / 2
            proxyScale.target = Theme.dragProxyDropScale
            proxyOpacity.target = 0.0
        }
    }

    function endDrag() {
        if (!dragging)
            return
        Drag.drop()
        if (!_dropAccepted) {
            dragging = false
            if (Motion.reduceMotion) {
                proxyOpacity.target = 0.0
            } else {
                proxyX.preset = Motion.momentum
                proxyY.preset = Motion.momentum
                proxyX.target = _originX - width / 2
                proxyY.target = _originY - height / 2
                proxyScale.target = 1.0
                proxyOpacity.target = 0.0
            }
        }
    }

    Rectangle {
        id: proxyCardBg
        anchors.fill: parent
        radius: Theme.radiusCard
        color: Theme.contentBackground
        border.width: Theme.focusRingWidth
        border.color: Theme.accent
        clip: true

        Text {
            anchors.centerIn: parent
            visible: proxyCoverImg.status !== Image.Ready
            text: proxyRoot.initialChar
            font: Theme.largeTitle
            color: Theme.secondaryLabel
        }

        LRoundedImage {
            id: proxyCoverImg
            anchors.fill: parent
            source: proxyRoot.coverUrl
            radius: Theme.radiusCard
            fillMode: Image.PreserveAspectCrop
            asynchronous: true
        }
    }

    MultiEffect {
        source: proxyCardBg
        anchors.fill: proxyCardBg
        visible: !Theme.reduceTransparency
        shadowEnabled: true
        shadowColor: Theme.cardShadow
        shadowBlur: 0.4
        shadowVerticalOffset: Theme.spaceXs
    }
}
