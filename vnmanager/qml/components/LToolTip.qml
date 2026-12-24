import QtQuick
import QtQuick.Controls.Basic
import theme 1.0
import "ToolTipHost.js" as ToolTipHost

// 小号玻璃提示框：支持 above（默认）与 right 定位，快速切换时旧提示立即让位
ToolTip {
    id: root

    property Item sourceItem: null
    // "above" 保持按钮上方提示；"right" 贴在控件右侧且不越过同行下一项
    property string placement: "above"
    property bool _active: false
    property bool _skipExit: false
    property int _origin: Item.Bottom

    padding: Theme.spaceSm

    function dismissImmediately() {
        _skipExit = true
        _active = false
        fadeSpring.snap(0)
        close()
    }

    function _updatePlacement() {
        var overlay = Overlay.overlay
        if (placement !== "right" || !parent || !overlay)
            return
        var gap = Theme.spaceSm
        var margin = Theme.navInset
        var pos = parent.mapToItem(overlay, 0, 0)
        var rightLimit = overlay.width - margin
        var firstInRow = true
        var siblings = parent.parent ? parent.parent.children : []
        for (var i = 0; i < siblings.length; ++i) {
            var item = siblings[i]
            if (item === parent || !item.visible || item.width <= 0
                    || item.y >= parent.y + parent.height || item.y + item.height <= parent.y)
                continue
            if (item.x > parent.x)
                rightLimit = Math.min(rightLimit, pos.x + item.x - parent.x - gap)
            else
                firstInRow = false
        }

        var beside = (parent.height - implicitHeight) / 2
        if (pos.x + parent.width + gap + implicitWidth <= rightLimit) {
            x = parent.width + gap
            y = beside
            _origin = Item.Left
        } else if (firstInRow && pos.x - gap - implicitWidth >= margin) {
            x = -implicitWidth - gap
            y = beside
            _origin = Item.Right
        } else {
            // 两侧都放不下时回退到上方，顶部空间不足则放下方
            var above = pos.y - gap - implicitHeight >= margin
            x = Math.max(margin, Math.min(overlay.width - margin - implicitWidth,
                pos.x + (parent.width - implicitWidth) / 2)) - pos.x
            y = above ? -implicitHeight - gap : parent.height + gap
            _origin = above ? Item.Bottom : Item.Top
        }
    }

    exit: Transition {
        PauseAnimation { duration: root._skipExit ? 0 : Motion.exitDurationFade }
    }

    SpringValue {
        id: fadeSpring
        preset: Motion.fade
        value: 0
        target: root._active ? 1 : 0
    }

    onAboutToShow: {
        ToolTipHost.claim(root)
        _skipExit = false
        _updatePlacement()
        if (!visible) {
            fadeSpring.snap(0)
        }
        _active = true
    }

    onImplicitWidthChanged: if (visible || _active) _updatePlacement()
    onImplicitHeightChanged: if (visible || _active) _updatePlacement()

    onAboutToHide: {
        _active = false
        ToolTipHost.release(root)
    }

    onClosed: {
        _active = false
        _skipExit = false
        ToolTipHost.release(root)
    }

    Component.onDestruction: ToolTipHost.release(root)

    transformOrigin: root._origin
    scale: Motion.reduceMotion ? 1.0 : (0.97 + 0.03 * fadeSpring.value)
    opacity: fadeSpring.value

    background: LGlass {
        level: "thin"
        material: "tinted"
        radius: Theme.radiusSmall
        sourceItem: root.sourceItem
        active: root._active
        captureSyncValue: fadeSpring.value
    }

    contentItem: Text {
        text: root.text
        font: Theme.footnote
        color: Theme.label
    }
}
