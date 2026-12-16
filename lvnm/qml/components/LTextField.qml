import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 文本输入框：支持前置图标、占位文本与一键清除
TextField {
    id: root

    property string leadingIcon: ""
    property bool clearable: true

    implicitHeight: Theme.controlHeightMd
    implicitWidth: Theme.space3xl * 7
    font: Theme.body
    color: Theme.textPrimary
    placeholderTextColor: Theme.textMuted
    selectionColor: Theme.accentSubtle
    selectedTextColor: Theme.textPrimary
    verticalAlignment: TextInput.AlignVCenter
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    leftPadding: leadingIcon !== "" ? (Theme.spaceMd + Theme.iconSm + Theme.spaceSm) : Theme.spaceMd
    rightPadding: (clearable && text.length > 0) ? (Theme.spaceMd + Theme.iconSm + Theme.spaceSm) : Theme.spaceMd

    background: Rectangle {
        radius: Theme.radiusSm
        color: Theme.bgInput
        border.width: root.activeFocus ? Theme.focusRingWidth : Theme.borderWidth
        border.color: root.activeFocus
            ? Theme.focusRing
            : (root.hovered ? Theme.borderMedium : Theme.borderSubtle)
    }

    LIcon {
        anchors.left: parent.left
        anchors.leftMargin: Theme.spaceMd
        anchors.verticalCenter: parent.verticalCenter
        visible: root.leadingIcon !== ""
        name: root.leadingIcon
        size: Theme.iconSm
        color: root.activeFocus ? Theme.textPrimary : Theme.textMuted
    }

    Item {
        anchors.right: parent.right
        anchors.rightMargin: Theme.spaceSm
        anchors.verticalCenter: parent.verticalCenter
        width: Theme.space2xl
        height: Theme.space2xl
        visible: root.clearable && root.text.length > 0 && root.enabled

        LIcon {
            anchors.centerIn: parent
            name: "x"
            size: Theme.iconSm
            color: clearArea.containsMouse ? Theme.textPrimary : Theme.textMuted
        }

        MouseArea {
            id: clearArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: root.clear()
        }
    }
}
