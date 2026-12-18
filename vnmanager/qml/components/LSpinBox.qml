import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 数值步进输入框：右侧上下步进按钮，支持可选单位后缀与 tnum 数字字体
SpinBox {
    id: root

    property string suffix: ""

    readonly property int _stepBtnWidth: Theme.spaceXl + Theme.spaceXs

    implicitWidth: Theme.space3xl * 4
    implicitHeight: Theme.controlHeightMd
    leftPadding: Theme.spaceMd
    rightPadding: _stepBtnWidth + Theme.spaceXs
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    textFromValue: function(value, locale) {
        return root.suffix !== "" ? (String(value) + " " + root.suffix) : String(value)
    }

    valueFromText: function(text, locale) {
        var cleaned = root.suffix !== "" ? text.replace(root.suffix, "").trim() : text.trim()
        var parsed = parseInt(cleaned, 10)
        return isNaN(parsed) ? root.value : parsed
    }

    background: Rectangle {
        radius: Theme.radiusControl
        color: Theme.secondaryFill
        border.width: root.activeFocus ? Theme.focusRingWidth : Theme.borderWidth
        border.color: root.activeFocus ? Theme.focusRing : Theme.separator
    }

    contentItem: TextInput {
        text: root.displayText
        font: Theme.numeric
        color: Theme.label
        selectionColor: Theme.accentSubtle
        selectedTextColor: Theme.label
        horizontalAlignment: Qt.AlignLeft
        verticalAlignment: Qt.AlignVCenter
        readOnly: !root.editable
        validator: root.validator
        inputMethodHints: Qt.ImhFormattedNumbersOnly
    }

    up.indicator: Rectangle {
        x: root.width - width
        y: 0
        width: root._stepBtnWidth
        height: root.height / 2
        radius: Theme.radiusControl
        color: root.up.pressed ? Theme.pressedFill : (root.up.hovered ? Theme.hoverFill : Theme.fill)

        LIcon {
            anchors.centerIn: parent
            name: "chevron-down"
            rotation: 180
            size: Theme.iconSm - Theme.borderWidth * 2
            color: root.value < root.to ? Theme.label : Theme.tertiaryLabel
        }
    }

    down.indicator: Rectangle {
        x: root.width - width
        y: root.height / 2
        width: root._stepBtnWidth
        height: root.height / 2
        radius: Theme.radiusControl
        color: root.down.pressed ? Theme.pressedFill : (root.down.hovered ? Theme.hoverFill : Theme.fill)

        LIcon {
            anchors.centerIn: parent
            name: "chevron-down"
            size: Theme.iconSm - Theme.borderWidth * 2
            color: root.value > root.from ? Theme.label : Theme.tertiaryLabel
        }
    }
}
