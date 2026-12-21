import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 下拉选择框：bordered 样式，弹出列表复用 LMenu 玻璃视觉与高亮规则
ComboBox {
    id: root

    property Item sourceItem: null
    property bool capsule: false

    readonly property int _radius: capsule ? Theme.radiusCapsule : Theme.radiusControl

    implicitWidth: Math.max(Theme.space3xl * 5, contentItem.implicitWidth + leftPadding + rightPadding + indicator.implicitWidth)
    implicitHeight: Theme.controlHeightMd
    leftPadding: Theme.spaceMd
    rightPadding: Theme.spaceXl + Theme.spaceSm
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    background: Rectangle {
        radius: root._radius
        color: root.down ? Theme.pressedFill : (root.hovered ? Theme.hoverFill : Theme.fill)
        border.width: Theme.borderWidth
        border.color: Theme.separator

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
                GradientStop { position: 0.0; color: Theme.dark ? Qt.rgba(1, 1, 1, 0.14) : Qt.rgba(1, 1, 1, 0.65) }
                GradientStop { position: 0.48; color: Qt.rgba(1, 1, 1, 0.0) }
            }
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: -(Theme.focusRingWidth + Theme.borderWidth)
            radius: root._radius
            color: Qt.rgba(0, 0, 0, 0)
            border.width: Theme.focusRingWidth
            border.color: Theme.focusRing
            visible: root.visualFocus
        }
    }

    indicator: LIcon {
        x: root.width - width - Theme.spaceSm
        y: (root.height - height) / 2
        name: "chevron-down"
        size: Theme.iconSm
        color: Theme.secondaryLabel
    }

    contentItem: Text {
        text: root.displayText
        font: Theme.body
        color: Theme.label
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    delegate: ItemDelegate {
        id: comboItem
        required property var modelData
        required property int index

        readonly property bool _hl: comboItem.highlighted

        width: ListView.view ? ListView.view.width : root.width
        height: Theme.controlHeightMd
        leftPadding: Theme.spaceSm
        rightPadding: Theme.spaceSm

        highlighted: root.highlightedIndex === index

        background: Rectangle {
            radius: Theme.inner(Theme.radiusPanel, Theme.spaceXs)
            color: comboItem._hl ? Theme.accent : Qt.rgba(0, 0, 0, 0)
        }

        contentItem: Row {
            spacing: Theme.spaceSm

            Item {
                width: Theme.iconSm
                height: Theme.iconSm
                anchors.verticalCenter: parent.verticalCenter

                LIcon {
                    anchors.centerIn: parent
                    visible: root.currentIndex === comboItem.index
                    name: "check"
                    size: Theme.iconSm
                    color: comboItem._hl ? Theme.accentOn : Theme.accent
                }
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: root.textRole
                    ? (comboItem.modelData[root.textRole] !== undefined ? String(comboItem.modelData[root.textRole]) : "")
                    : String(comboItem.modelData)
                font: Theme.body
                color: comboItem._hl ? Theme.accentOn : Theme.label
                elide: Text.ElideRight
            }
        }
    }

    popup: Popup {
        id: comboPopup
        y: root.height + Theme.spaceXs
        width: Math.max(root.width, Theme.space3xl * 4)
        implicitHeight: Math.min(Theme.space3xl * 8, contentItem.implicitHeight + topPadding + bottomPadding)
        padding: Theme.spaceXs

        property bool _active: false

        exit: Transition {
            PauseAnimation { duration: Motion.exitDurationQuick }
        }

        SpringValue {
            id: popupSpring
            preset: Motion.quick
            value: 0
            target: comboPopup._active ? 1 : 0
        }

        onAboutToShow: {
            if (!visible) {
                popupSpring.jump(0)
            }
            _active = true
        }

        onAboutToHide: {
            _active = false
        }

        onClosed: {
            _active = false
        }

        transformOrigin: Item.Top
        scale: Motion.reduceMotion ? 1.0 : (0.96 + 0.04 * popupSpring.value)
        opacity: popupSpring.value

        background: LGlass {
            level: "regular"
            material: "tinted"
            radius: Theme.radiusPanel
            sourceItem: root.sourceItem
            active: comboPopup._active
            captureSyncValue: popupSpring.value
        }

        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: comboPopup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
            ScrollBar.vertical: LScrollBar {}
        }
    }
}
