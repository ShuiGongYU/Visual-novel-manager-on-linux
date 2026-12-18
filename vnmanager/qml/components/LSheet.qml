import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0

// 模态表单面板：居中 sheet 圆角，Motion.sheet 弹簧入场，颜色透明度遮罩
Popup {
    id: root

    property string title: ""
    property bool closeOnEscape: true
    property bool closable: true
    property Item sourceItem: null
    property Item backgroundItem: sourceItem
    property int sheetWidth: Theme.space3xl * 14
    default property alias bodyData: bodySlot.data
    property alias footerData: footerSlot.data

    modal: true
    focus: true
    anchors.centerIn: Overlay.overlay
    // 表单面板点外部不关闭，避免丢失未保存输入
    closePolicy: closeOnEscape ? Popup.CloseOnEscape : Popup.NoAutoClose
    padding: Theme.spaceXl
    implicitWidth: Math.max(sheetWidth, contentCol.implicitWidth + leftPadding + rightPadding)
    implicitHeight: contentCol.implicitHeight + topPadding + bottomPadding

    property bool _active: false

    // 关闭时通过 PauseAnimation 保活，让 SpringValue 完整播放对称退场曲线
    exit: Transition {
        PauseAnimation { duration: Motion.exitDurationSheet }
    }

    SpringValue {
        id: enterSpring
        preset: Motion.sheet
        value: 0
        target: root._active ? 1 : 0
        onValueChanged: {
            if (root.backgroundItem && !Motion.reduceMotion)
                root.backgroundItem.scale = 1.0 - 0.015 * value
        }
    }

    onAboutToShow: {
        if (!visible) {
            enterSpring.jump(0)
        }
        _active = true
    }

    onAboutToHide: {
        _active = false
    }

    onClosed: {
        _active = false
        if (root.backgroundItem)
            root.backgroundItem.scale = 1.0
    }

    scale: Motion.reduceMotion ? 1.0 : (0.97 + 0.03 * enterSpring.value)
    opacity: enterSpring.value

    // 与 LDialog 一致：通过颜色透明度驱动遮罩，避免 Popup 改写 dimmer.opacity
    Overlay.modal: Rectangle {
        color: Qt.rgba(Theme.scrim.r, Theme.scrim.g, Theme.scrim.b, Theme.scrim.a * enterSpring.value)
    }

    background: LGlass {
        level: "thick"
        radius: Theme.radiusSheet
        sourceItem: root.sourceItem
        active: root._active
    }

    contentItem: ColumnLayout {
        id: contentCol
        spacing: Theme.spaceLg

        RowLayout {
            Layout.fillWidth: true
            visible: root.title !== ""
            spacing: Theme.spaceSm

            Text {
                Layout.fillWidth: true
                text: root.title
                font: Theme.title2
                color: Theme.label
                elide: Text.ElideRight
            }

            LIconButton {
                iconName: "x"
                visible: root.closable
                enabled: root.closable
                tooltipText: qsTr("Close")
                onClicked: root.close()
            }
        }

        ColumnLayout {
            id: bodySlot
            Layout.fillWidth: true
            spacing: Theme.spaceMd
        }

        RowLayout {
            id: footerSlot
            Layout.fillWidth: true
            visible: children.length > 0
            spacing: Theme.spaceSm
        }
    }
}
