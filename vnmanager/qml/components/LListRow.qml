import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0

// 列表行：图标、标题、副标题与尾部附件区，选中态与 LNavRail 一致
Control {
    id: root

    property string iconName: ""
    property string title: ""
    property string subtitle: ""
    property bool selected: false
    default property alias trailingData: trailingSlot.data

    signal clicked()

    implicitWidth: Theme.space3xl * 8
    implicitHeight: Math.max(Theme.controlHeightLg + Theme.spaceXs, contentRow.implicitHeight + Theme.spaceSm * 2)
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    background: Rectangle {
        radius: Theme.radiusControl
        color: {
            if (root.selected)
                return Window.active ? Theme.accentSubtle : Theme.fill
            if (root.hovered && root.enabled)
                return Theme.hoverFill
            return Qt.rgba(0, 0, 0, 0)
        }

        Behavior on color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: -(Theme.focusRingWidth + Theme.borderWidth)
            radius: Theme.radiusControl + Theme.borderWidth
            color: Qt.rgba(0, 0, 0, 0)
            border.width: Theme.focusRingWidth
            border.color: Theme.focusRing
            visible: root.visualFocus
        }
    }

    contentItem: Item {
        MouseArea {
            anchors.fill: parent
            cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: root.clicked()
        }

        RowLayout {
            id: contentRow
            anchors.fill: parent
            anchors.leftMargin: Theme.spaceMd
            anchors.rightMargin: Theme.spaceMd
            spacing: Theme.spaceMd

            LIcon {
                visible: root.iconName !== ""
                name: root.iconName
                size: Theme.iconMd
                color: root.selected ? Theme.accent : Theme.secondaryLabel
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceXs / 2

                Text {
                    Layout.fillWidth: true
                    text: root.title
                    font: root.selected ? Theme.headline : Theme.body
                    color: Theme.label
                    elide: Text.ElideRight
                }

                Text {
                    Layout.fillWidth: true
                    visible: root.subtitle !== ""
                    text: root.subtitle
                    font: Theme.callout
                    color: Theme.secondaryLabel
                    elide: Text.ElideRight
                }
            }

            RowLayout {
                id: trailingSlot
                spacing: Theme.spaceSm
            }
        }
    }
}
