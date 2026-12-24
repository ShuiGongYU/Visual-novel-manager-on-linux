import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 右键与下拉菜单：玻璃材质与水滴形变进出场（锚点弹出带液颈，右键从鼠标圆滴长大）
Menu {
    id: root

    property Item sourceItem: null
    property int _computedWidth: Theme.space3xl * 5
    property bool hasCheckableItems: false

    function _syncMenuWidth() {
        var w = Theme.space3xl * 5
        var hasCheckable = false
        var items = []
        for (var i = 0; i < root.count; ++i) {
            var it = root.itemAt(i)
            if (!it || it.visible === false)
                continue
            items.push(it)
            if (it.checkable === true)
                hasCheckable = true
        }
        hasCheckableItems = hasCheckable
        for (var k = 0; k < items.length; ++k) {
            var item = items[k]
            if (item.forceCheckSpace !== undefined)
                item.forceCheckSpace = hasCheckable
            if (item.implicitWidth !== undefined)
                w = Math.max(w, Math.ceil(item.implicitWidth) + leftPadding + rightPadding)
        }
        _computedWidth = w
    }

    padding: Theme.spaceXs
    implicitWidth: Math.max(_computedWidth, contentItem.implicitWidth + leftPadding + rightPadding)

    property bool _active: false
    property var _pendingOpen: null
    property Item _toggleAnchor: null
    property bool _awaitingAnchorPress: false
    property bool _suppressNextToggle: false
    property bool _openingViaToggle: false
    property bool _openingViaOpenAt: false

    // 若上一次退场过渡尚未结束，挂起本次弹出并在 onClosed 后立即重开，避免 QQuickPopup 吞掉重入请求
    function openAt(anchorItem, mx, my) {
        _toggleAnchor = null
        _suppressNextToggle = false
        _openingViaToggle = false
        _openingViaOpenAt = true
        droplet.resetPointMode(anchorItem, mx, my)
        if (visible && !opened) {
            _pendingOpen = { mode: "openAt", anchor: anchorItem, x: mx, y: my }
            return
        }
        _pendingOpen = null
        popup(anchorItem, mx, my)
    }

    // 双向开关：供工具栏/按钮下拉菜单使用，点击开、再点击关
    function toggleAt(anchorItem, mx, my) {
        if (_suppressNextToggle && _toggleAnchor === anchorItem) {
            _suppressNextToggle = false
            return
        }
        if (opened || _active) {
            close()
            return
        }
        _toggleAnchor = anchorItem
        _suppressNextToggle = false
        _openingViaToggle = true
        _openingViaOpenAt = false
        droplet.setAnchorMode(anchorItem)
        if (visible && !opened) {
            _pendingOpen = { mode: "toggle", anchor: anchorItem, x: mx, y: my }
            return
        }
        _pendingOpen = null
        popup(anchorItem, mx, my)
    }

    Connections {
        target: root._toggleAnchor
        ignoreUnknownSignals: true
        function onPressedChanged() {
            if (!root._toggleAnchor)
                return
            if (root._toggleAnchor.pressed && root._awaitingAnchorPress) {
                root._suppressNextToggle = true
                root._awaitingAnchorPress = false
            } else if (!root._toggleAnchor.pressed && root._suppressNextToggle) {
                Qt.callLater(function() {
                    root._suppressNextToggle = false
                })
            }
        }
    }

    exit: Transition {
        PauseAnimation { duration: Motion.exitDurationDroplet }
    }

    LDropletMorph {
        id: droplet
        objectName: "menuDropletMorph"
        active: root._active
        popupVisible: root.visible
        glassItem: bgGlass
        fallbackRadius: Theme.radiusCapsule
    }

    onAboutToShow: {
        _syncMenuWidth()
        width = implicitWidth
        // 直接调用 popup()（右键菜单）时清理可能残留的 toggleAt 锚点状态
        if (!_openingViaToggle && !_openingViaOpenAt) {
            _toggleAnchor = null
            droplet.clearAnchorState()
        }
        _openingViaToggle = false
        _openingViaOpenAt = false
        droplet.prepareOpen()
        _active = true
    }

    onOpened: {
        droplet.updateSourceRect()
        bgGlass.updateCaptureRect()
    }

    onAboutToHide: {
        _active = false
        if (_toggleAnchor) {
            _awaitingAnchorPress = true
            Qt.callLater(function() {
                _awaitingAnchorPress = false
            })
        }
    }

    onClosed: {
        _active = false
        if (_pendingOpen !== null) {
            var next = _pendingOpen
            _pendingOpen = null
            Qt.callLater(function() {
                if (!root || !next)
                    return
                if (next.mode === "toggle")
                    root.toggleAt(next.anchor, next.x, next.y)
                else
                    root.openAt(next.anchor, next.x, next.y)
            })
        } else {
            _toggleAnchor = null
            droplet.clearAnchorState()
        }
    }

    Component.onCompleted: {
        _syncMenuWidth()
        contentItem.transform = [contentShift]
    }

    // 内容跟随形变中的面板中心，避免文字越出边界
    Translate {
        id: contentShift
        x: droplet.contentOffsetX
        y: droplet.contentOffsetY
    }

    Binding {
        target: root.contentItem
        property: "opacity"
        value: droplet.contentOpacity
    }
    Binding {
        target: root.contentItem
        property: "scale"
        value: droplet.contentScale
    }
    Binding {
        target: root.contentItem
        property: "transformOrigin"
        value: Item.Center
    }
    Binding {
        target: root.contentItem
        property: "clip"
        value: true
    }

    delegate: LMenuItem {}

    background: LGlass {
        id: bgGlass
        level: "regular"
        material: "tinted"
        radius: Theme.radiusPanel
        sourceItem: root.sourceItem
        active: root._active
        morphEnabled: true
        morphHasNeck: droplet.neckActive
        morphSourceRect: droplet.sourceRect
        morphSourceRadius: droplet.sourceRadius
        morphProgress: droplet.progress
    }
}
