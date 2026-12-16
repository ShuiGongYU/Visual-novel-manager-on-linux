import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 右侧滑入抽屉：基于 Popup 保留焦点与 Esc 关闭，位移由 soft 弹簧驱动
Popup {
    id: root

    property string title: ""
    property int drawerWidth: Theme.space3xl * 12 + Theme.spaceLg
    default property alias drawerContent: slotContainer.data

    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    padding: Theme.spaceLg

    width: drawerWidth
    height: parent ? Math.max(Theme.space3xl * 4, parent.height - Theme.spaceMd * 2) : Theme.space3xl * 16
    x: parent ? (parent.width - width - Theme.spaceMd) : 0
    y: Theme.spaceMd

    SpringValue {
        id: slideSpring
        preset: Motion.soft
        value: root.drawerWidth + Theme.spaceXl
        target: root.opened ? 0 : (root.drawerWidth + Theme.spaceXl)
    }

    SpringValue {
        id: overlaySpring
        preset: Motion.fade
        value: 0
        target: root.opened ? 1 : 0
    }

    onAboutToShow: {
        slideSpring.value = root.drawerWidth + Theme.spaceXl
        slideSpring.velocity = 0
        overlaySpring.value = 0
        overlaySpring.velocity = 0
    }

    Overlay.modal: Rectangle {
        color: Theme.overlay
        opacity: overlaySpring.value
    }

    background: Item {
        transform: Translate {
            x: slideSpring.value
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: -Theme.spaceXs
            radius: Theme.radiusSheet + Theme.spaceXs
            color: Theme.shadowColor
            opacity: Theme.dark ? 0.5 : 0.2
        }

        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusSheet
            color: Theme.bgElevated
            border.width: Theme.borderWidth
            border.color: Theme.borderMedium
        }
    }

    contentItem: Item {
        transform: Translate {
            x: slideSpring.value
        }

        Row {
            id: headerRow
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: Theme.controlHeightMd
            spacing: Theme.spaceSm

            Text {
                width: parent.width - closeBtn.width - Theme.spaceSm
                anchors.verticalCenter: parent.verticalCenter
                text: root.title
                font: Theme.heading
                color: Theme.textPrimary
                elide: Text.ElideRight
            }

            LIconButton {
                id: closeBtn
                iconName: "x"
                circular: true
                tooltipText: "关闭"
                onClicked: root.close()
            }
        }

        Item {
            id: slotContainer
            anchors.top: headerRow.bottom
            anchors.topMargin: Theme.spaceMd
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
        }
    }
}
