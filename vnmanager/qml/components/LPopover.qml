import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 玻璃浮层 Popover：从锚点控件缩放展开，支持点击外部与 Esc 关闭及对称可打断退场
Popup {
    id: root

    property Item anchorItem: null
    property Item sourceItem: null
    property int popupWidth: Theme.space3xl * 8
    property int popupHeight: Theme.space3xl * 6
    // bottom | top
    property string preferredEdge: "bottom"
    default property alias bodyData: contentSlot.data

    property bool _active: false

    function _placeAtAnchor() {
        if (!anchorItem || !parent)
            return
        var pos = anchorItem.mapToItem(parent, 0, preferredEdge === "top" ? -popupHeight - Theme.spaceXs : anchorItem.height + Theme.spaceXs)
        x = Math.max(Theme.floatInset, Math.min(parent.width - popupWidth - Theme.floatInset, pos.x))
        y = Math.max(Theme.floatInset, Math.min(parent.height - popupHeight - Theme.floatInset, pos.y))
    }

    function openFromAnchor() {
        open()
    }

    width: popupWidth
    height: popupHeight
    padding: Theme.spaceMd
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    exit: Transition {
        PauseAnimation { duration: Motion.exitDurationQuick }
    }

    SpringValue {
        id: scaleSpring
        objectName: "popoverSpring"
        preset: Motion.reduceMotion ? Motion.fade : Motion.press
        value: 0.0
        target: root._active ? 1.0 : 0.0
    }

    onAboutToShow: {
        _placeAtAnchor()
        if (!visible)
            scaleSpring.jump(0.0)
        _active = true
    }

    onAboutToHide: _active = false
    onClosed: _active = false

    transformOrigin: preferredEdge === "top" ? Item.BottomLeft : Item.TopLeft
    scale: Motion.reduceMotion ? 1.0 : (0.90 + 0.10 * scaleSpring.value)
    opacity: Math.max(0.0, Math.min(1.0, scaleSpring.value))

    background: LGlass {
        level: "regular"
        material: "tinted"
        radius: Theme.radiusPanel
        sourceItem: root.sourceItem
        active: root._active
        showShadow: true
        captureSyncValue: scaleSpring.value
    }

    contentItem: Item {
        id: contentSlot
        visible: root.visible
        implicitWidth: Math.max(0, root.popupWidth - root.leftPadding - root.rightPadding)
        implicitHeight: Math.max(0, root.popupHeight - root.topPadding - root.bottomPadding)
    }
}
