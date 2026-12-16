import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 模态对话框：基于 Dialog，scale 0.96→1 与透明度由 fade 弹簧驱动
Dialog {
    id: root

    modal: true
    focus: true
    anchors.centerIn: Overlay.overlay
    padding: Theme.spaceXl
    implicitWidth: Math.max(Theme.space3xl * 11, contentItem.implicitWidth + leftPadding + rightPadding)

    SpringValue {
        id: enterSpring
        preset: Motion.fade
        value: 0
        target: root.opened ? 1 : 0
    }

    onAboutToShow: {
        enterSpring.value = 0
        enterSpring.velocity = 0
    }

    scale: 0.96 + 0.04 * enterSpring.value
    opacity: enterSpring.value

    Overlay.modal: Rectangle {
        color: Theme.overlay
        opacity: enterSpring.value
    }

    background: Item {
        Rectangle {
            anchors.fill: parent
            anchors.margins: -Theme.spaceXs
            radius: Theme.radiusSheet + Theme.spaceXs
            color: Theme.shadowColor
            opacity: Theme.dark ? 0.5 : 0.22
        }

        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusSheet
            color: Theme.bgElevated
            border.width: Theme.borderWidth
            border.color: Theme.borderMedium
        }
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
            font: Theme.heading
            color: Theme.textPrimary
            elide: Text.ElideRight
        }
    }
}
