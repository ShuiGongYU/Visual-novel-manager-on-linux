import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 菜单条目：高亮时采用 macOS 风格 accent 实色 + 白字，支持图标、快捷键、勾选与危险态
MenuItem {
    id: root

    property string iconName: ""
    property string shortcutText: ""
    property bool destructive: false
    property bool forceCheckSpace: false
    readonly property bool _reserveCheckSpace: root.checkable || root.forceCheckSpace

    readonly property bool _activeHighlight: root.highlighted && root.enabled
    readonly property color _fgColor: {
        if (_activeHighlight)
            return Theme.accentOn
        if (destructive)
            return Theme.danger
        return Theme.label
    }

    implicitWidth: Math.max(Theme.space3xl * 5, contentItem.implicitWidth + leftPadding + rightPadding)
    implicitHeight: Theme.controlHeightMd
    leftPadding: Theme.spaceSm
    rightPadding: Theme.spaceSm
    topPadding: 0
    bottomPadding: 0
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    background: Rectangle {
        radius: Theme.inner(Theme.radiusPanel, Theme.spaceXs)
        color: root._activeHighlight ? Theme.accent : Qt.rgba(0, 0, 0, 0)
    }

    arrow: LIcon {
        x: root.width - width - root.rightPadding
        y: (root.height - height) / 2
        visible: root.subMenu !== null
        name: "chevron-right"
        size: Theme.iconSm
        color: root._activeHighlight ? Theme.accentOn : Theme.secondaryLabel
    }

    contentItem: Row {
        spacing: Theme.spaceSm
        rightPadding: root.subMenu !== null ? (Theme.iconSm + Theme.spaceXs) : 0

        Item {
            objectName: "menuCheckColumn"
            width: Theme.iconSm
            height: Theme.iconSm
            anchors.verticalCenter: parent.verticalCenter
            visible: root._reserveCheckSpace

            SpringValue {
                id: checkSpring
                preset: Motion.quick
                value: (root.checkable && root.checked) ? 1 : 0
                target: (root.checkable && root.checked) ? 1 : 0
            }

            Connections {
                target: root
                function onCheckedChanged() {
                    if (Motion.reduceMotion)
                        checkSpring.jump((root.checkable && root.checked) ? 1 : 0)
                }
            }

            LIcon {
                anchors.centerIn: parent
                visible: opacity > 0.01
                opacity: checkSpring.value
                scale: Motion.reduceMotion ? 1.0 : (0.5 + 0.5 * checkSpring.value)
                name: "check"
                size: Theme.iconSm
                color: root._fgColor
            }
        }

        LIcon {
            anchors.verticalCenter: parent.verticalCenter
            visible: root.iconName !== ""
            name: root.iconName
            size: Theme.iconSm
            color: root._fgColor
        }

        Text {
            objectName: "menuItemLabel"
            anchors.verticalCenter: parent.verticalCenter
            text: root.text
            font: Theme.body
            color: root._fgColor
            elide: Text.ElideRight
        }

        Item {
            width: Math.max(Theme.spaceSm, root.width - leftPadding - rightPadding - x - shortcutLabel.implicitWidth - (root.subMenu !== null ? Theme.iconSm : 0))
            height: Theme.borderWidth
            visible: root.shortcutText !== ""
        }

        Text {
            id: shortcutLabel
            anchors.verticalCenter: parent.verticalCenter
            visible: root.shortcutText !== ""
            text: root.shortcutText
            font: Theme.callout
            color: root._activeHighlight ? Theme.accentOn : Theme.secondaryLabel
        }
    }
}
