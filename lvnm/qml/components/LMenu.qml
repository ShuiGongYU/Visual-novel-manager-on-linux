import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 右键与下拉菜单：玻璃材质与 Motion.quick 缩放淡入
Menu {
    id: root

    property Item sourceItem: null

    padding: Theme.spaceXs
    implicitWidth: Math.max(Theme.space3xl * 5, contentItem.implicitWidth + leftPadding + rightPadding)

    SpringValue {
        id: openSpring
        preset: Motion.quick
        value: 0
        target: root.opened ? 1 : 0
    }

    onAboutToShow: {
        openSpring.value = 0
        openSpring.velocity = 0
    }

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
