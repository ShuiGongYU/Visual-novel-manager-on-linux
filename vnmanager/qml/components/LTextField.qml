import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 输入框：带前置图标时为胶囊搜索框，否则为 control 圆角输入框
TextField {
    id: root

    property string leadingIcon: ""
    property bool clearable: true

    readonly property int _radius: leadingIcon !== "" ? Theme.radiusCapsule : Theme.radiusControl

    implicitHeight: Theme.controlHeightMd
    implicitWidth: Theme.space3xl * 7
    font: Theme.body
    color: Theme.label
    placeholderTextColor: Theme.tertiaryLabel
    selectionColor: Theme.accentSubtle
    selectedTextColor: Theme.label
    verticalAlignment: TextInput.AlignVCenter
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    Component.onCompleted: cursorPosition = 0
    onTextChanged: if (!activeFocus) cursorPosition = 0
    onActiveFocusChanged: if (!activeFocus) cursorPosition = 0

    leftPadding: leadingIcon !== "" ? (Theme.spaceMd + Theme.iconSm + Theme.spaceSm) : Theme.spaceMd
    rightPadding: (clearable && text.length > 0) ? (Theme.spaceMd + Theme.iconSm + Theme.spaceSm) : Theme.spaceMd

    background: Rectangle {
        radius: root._radius
        color: root.activeFocus ? Theme.fill : (root.hovered ? Theme.hoverFill : Theme.secondaryFill)
        border.width: root.activeFocus ? Theme.focusRingWidth : Theme.borderWidth
        border.color: root.activeFocus ? Theme.focusRing : Theme.separator

        Behavior on color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
        }
        Behavior on border.color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: Theme.borderWidth
            radius: Math.max(2, root._radius - Theme.borderWidth)
            visible: !Theme.reduceTransparency
            gradient: Gradient {
                GradientStop { position: 0.0; color: Theme.dark ? Qt.rgba(1, 1, 1, 0.08) : Qt.rgba(1, 1, 1, 0.50) }
                GradientStop { position: 0.45; color: Qt.rgba(1, 1, 1, 0.0) }
            }
        }
    }

    LIcon {
        anchors.left: parent.left
        anchors.leftMargin: Theme.spaceMd
        anchors.verticalCenter: parent.verticalCenter
        visible: root.leadingIcon !== ""
        name: root.leadingIcon
        size: Theme.iconSm
        color: root.activeFocus ? Theme.label : Theme.secondaryLabel
    }

    Item {
        anchors.right: parent.right
        anchors.rightMargin: Theme.spaceSm
        anchors.verticalCenter: parent.verticalCenter
        width: Theme.spaceXl
        height: Theme.spaceXl
        visible: root.clearable && root.text.length > 0 && root.enabled

        LIcon {
            anchors.centerIn: parent
            name: "x"
            size: Theme.iconSm
            color: clearArea.containsMouse ? Theme.label : Theme.secondaryLabel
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
