import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 系统风格警告框：居中 thick 玻璃材质，scrim 遮罩并同步压暗玻璃采样结果
Dialog {
    id: root

    property Item sourceItem: null
    property bool _active: false

    modal: true
    focus: true
    anchors.centerIn: Overlay.overlay
    padding: Theme.spaceXl
    implicitWidth: Math.max(Theme.space3xl * 11, contentItem.implicitWidth + leftPadding + rightPadding)

    // 关闭时通过 PauseAnimation 保活，让 SpringValue 完整播放对称退场曲线
    exit: Transition {
        PauseAnimation { duration: Motion.exitDurationFade }
    }

    SpringValue {
        id: enterSpring
        preset: Motion.fade
        value: 0
        target: root._active ? 1 : 0
    }

    onAboutToShow: {
        if (!visible) {
            enterSpring.snap(0)
        }
        _active = true
    }

    onAboutToHide: {
        _active = false
    }

    onClosed: {
        _active = false
    }

    scale: Motion.reduceMotion ? 1.0 : (1.05 - 0.05 * enterSpring.value)
    opacity: enterSpring.value

    // 遮罩强度走颜色透明度：Popup 显隐时会直接改写 dimmer 的 opacity，绑定会被打断
    Overlay.modal: Rectangle {
        color: Qt.rgba(Theme.scrim.r, Theme.scrim.g, Theme.scrim.b, Theme.scrim.a * enterSpring.value)
    }

    background: LGlass {
        level: "thick"
        radius: Theme.radiusSheet
        sourceItem: root.sourceItem
        scrimColor: Theme.scrim
        scrimStrength: enterSpring.value
        captureSyncValue: enterSpring.value
        active: root._active
    }

    header: Item {
        visible: root.title !== ""
        implicitHeight: root.title !== "" ? (titleText.implicitHeight + Theme.spaceXl + Theme.spaceSm) : 0

        Text {
            id: titleText
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.leftMargin: root.leftPadding
            anchors.rightMargin: root.rightPadding
            anchors.topMargin: root.topPadding
            text: root.title
            font: Theme.title2
            color: Theme.label
            elide: Text.ElideRight
        }
    }
}
