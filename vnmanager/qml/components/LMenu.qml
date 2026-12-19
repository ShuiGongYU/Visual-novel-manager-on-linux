import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 右键与下拉菜单：玻璃材质与 Motion.quick 缩放淡入
Menu {
    id: root

    property Item sourceItem: null
    property int _computedWidth: Theme.space3xl * 5

    function _syncMenuWidth() {
        var w = Theme.space3xl * 5
        if (contentItem && contentItem.contentItem) {
            var children = contentItem.contentItem.children
            for (var i = 0; i < children.length; ++i) {
                var c = children[i]
                if (c && c.visible !== false && c.implicitWidth !== undefined)
                    w = Math.max(w, Math.ceil(c.implicitWidth) + leftPadding + rightPadding)
            }
        }
        for (var j = 0; j < contentData.length; ++j) {
            var d = contentData[j]
            if (d && d.visible !== false && d.implicitWidth !== undefined)
                w = Math.max(w, Math.ceil(d.implicitWidth) + leftPadding + rightPadding)
        }
        _computedWidth = w
    }

    padding: Theme.spaceXs
    implicitWidth: Math.max(_computedWidth, contentItem.implicitWidth + leftPadding + rightPadding)

    property bool _active: false
    property var _pendingOpen: null

    // 若上一次退场过渡尚未结束，挂起本次弹出并在 onClosed 后立即重开，避免 QQuickPopup 吞掉重入请求
    function openAt(anchorItem, mx, my) {
        if (visible && !opened) {
            _pendingOpen = { anchor: anchorItem, x: mx, y: my }
            return
        }
        _pendingOpen = null
        popup(anchorItem, mx, my)
    }

    exit: Transition {
        PauseAnimation { duration: Motion.exitDurationQuick }
    }

    SpringValue {
        id: openSpring
        preset: Motion.quick
        value: 0
        target: root._active ? 1 : 0
    }

    onAboutToShow: {
        _syncMenuWidth()
        width = implicitWidth
        if (!visible) {
            openSpring.jump(0)
        }
        _active = true
    }

    onAboutToHide: {
        _active = false
    }

    onClosed: {
        _active = false
        if (_pendingOpen !== null) {
            var next = _pendingOpen
            _pendingOpen = null
            Qt.callLater(function() {
                if (root && next)
                    root.popup(next.anchor, next.x, next.y)
            })
        }
    }

    Component.onCompleted: _syncMenuWidth()

    scale: Motion.reduceMotion ? 1.0 : (0.96 + 0.04 * openSpring.value)
    opacity: openSpring.value

    delegate: LMenuItem {}

    background: LGlass {
        level: "regular"
        radius: Theme.radiusPanel
        sourceItem: root.sourceItem
        active: root._active
    }
}
