import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 玻璃浮层 Popover：从锚点控件缩放展开，支持点击外部与 Esc 关闭及对称可打断退场
Popup {
    id: root

    property Item anchorItem: null
    property Item verticalAnchorItem: null
    property Item sourceItem: null
    property int anchorGap: Theme.spaceSm
    property int popupWidth: Theme.space3xl * 8
    property int popupHeight: Theme.space3xl * 6
    // bottom | top
    property string preferredEdge: "bottom"
    default property alias bodyData: contentSlot.data

    property bool _active: false
    property bool _awaitingAnchorPress: false
    property bool _suppressNextToggle: false

    function _placeAtAnchor() {
        if (!anchorItem || !parent)
            return
        var vAnchor = verticalAnchorItem ? verticalAnchorItem : anchorItem
        var posX = anchorItem.mapToItem(parent, 0, 0).x
        var posY = vAnchor.mapToItem(
            parent,
            0,
            preferredEdge === "top" ? -popupHeight - anchorGap : vAnchor.height + anchorGap
        ).y
        x = Math.max(Theme.floatInset, Math.min(parent.width - popupWidth - Theme.floatInset, posX))
        y = Math.max(Theme.floatInset, Math.min(parent.height - popupHeight - Theme.floatInset, posY))
    }

    function openFromAnchor() {
        _suppressNextToggle = false
        open()
    }

    // 双向开关：点击锚点打开，再次点击关闭（拦截 CloseOnPressOutside 在 press 阶段关掉后 release 立即重开）
    function toggleFromAnchor() {
        if (_suppressNextToggle) {
            _suppressNextToggle = false
            return
        }
        if (opened || _active)
            close()
        else
            openFromAnchor()
    }

    Connections {
        target: root.anchorItem
        ignoreUnknownSignals: true
        function onPressedChanged() {
            if (!root.anchorItem)
                return
            if (root.anchorItem.pressed && root._awaitingAnchorPress) {
                root._suppressNextToggle = true
                root._awaitingAnchorPress = false
            } else if (!root.anchorItem.pressed && root._suppressNextToggle) {
                Qt.callLater(function() {
                    root._suppressNextToggle = false
                })
            }
        }
    }

    width: popupWidth
    height: popupHeight
    padding: Theme.spaceMd
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    exit: Transition {
        PauseAnimation { duration: Motion.exitDurationDroplet }
    }

    LDropletMorph {
        id: droplet
        objectName: "popoverDropletMorph"
        active: root._active
        popupVisible: root.visible
        anchorItem: root.anchorItem
        glassItem: bgGlass
        hasNeck: root.anchorItem !== null
        fallbackRadius: Theme.radiusCapsule
    }

    onAboutToShow: {
        _placeAtAnchor()
        droplet.prepareOpen()
        _active = true
    }

    onOpened: {
        droplet.updateSourceRect()
        bgGlass.updateCaptureRect()
    }

    onAboutToHide: {
        _active = false
        if (anchorItem) {
            _awaitingAnchorPress = true
            Qt.callLater(function() {
                _awaitingAnchorPress = false
            })
        }
    }
    onClosed: _active = false

    background: LGlass {
        id: bgGlass
        level: "regular"
        material: "tinted"
        radius: Theme.radiusPanel
        sourceItem: root.sourceItem
        active: root._active
        showShadow: true
        morphEnabled: true
        morphHasNeck: droplet.neckActive
        morphSourceRect: droplet.sourceRect
        morphSourceRadius: droplet.sourceRadius
        morphProgress: droplet.progress
    }

    contentItem: Item {
        id: contentSlot
        visible: root.visible
        clip: true
        opacity: droplet.contentOpacity
        transform: [
            Translate {
                x: droplet.contentOffsetX
                y: droplet.contentOffsetY
            },
            Scale {
                origin.x: contentSlot.width * 0.5
                origin.y: contentSlot.height * 0.5
                xScale: droplet.contentScale
                yScale: droplet.contentScale
            }
        ]
        implicitWidth: Math.max(0, root.popupWidth - root.leftPadding - root.rightPadding)
        implicitHeight: Math.max(0, root.popupHeight - root.topPadding - root.bottomPadding)
    }
}
