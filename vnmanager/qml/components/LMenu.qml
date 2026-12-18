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

    SpringValue {
        id: openSpring
        preset: Motion.quick
        value: 0
        target: root.opened ? 1 : 0
    }

    onAboutToShow: {
        _syncMenuWidth()
        width = implicitWidth
        openSpring.value = 0
        openSpring.velocity = 0
    }

    Component.onCompleted: _syncMenuWidth()

    scale: 0.96 + 0.04 * openSpring.value
    opacity: openSpring.value

    delegate: LMenuItem {}

    background: LGlass {
        level: "regular"
        radius: Theme.radiusPanel
        sourceItem: root.sourceItem
        active: root.opened
    }
}
