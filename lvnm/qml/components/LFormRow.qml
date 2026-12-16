import QtQuick
import QtQuick.Layouts
import theme 1.0

// macOS 系统设置风格表单行：左标签右控件，支持说明小字与导航箭头
Item {
    id: root

    property string label: ""
    property string description: ""
    property bool navigable: false
    default property alias controlData: rightSlot.data

    signal clicked()

    readonly property bool _hasTopSeparator: parent && parent.children.length > 1 && parent.children[0] !== root

    width: parent ? parent.width : Theme.space3xl * 10
    implicitHeight: Math.max(Theme.controlHeightLg, contentRow.implicitHeight + Theme.spaceMd * 2)

    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusCard
        color: Theme.hoverFill
        visible: root.navigable && navArea.containsMouse
    }

    Rectangle {
        visible: root._hasTopSeparator
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: Theme.spaceMd
        anchors.rightMargin: Theme.spaceMd
        height: Theme.borderWidth
        color: Theme.separator
    }

    MouseArea {
        id: navArea
        anchors.fill: parent
        enabled: root.navigable
        hoverEnabled: root.navigable
        cursorShape: root.navigable ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: root.clicked()
    }

    RowLayout {
        id: contentRow
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceMd
        anchors.rightMargin: Theme.spaceMd
        spacing: Theme.spaceMd

        ColumnLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceXs / 2

            Text {
                Layout.fillWidth: true
                text: root.label
                font: Theme.body
                color: Theme.label
                elide: Text.ElideRight
            }

            Text {
                Layout.fillWidth: true
                visible: root.description !== ""
                text: root.description
                font: Theme.footnote
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }
        }

        RowLayout {
            id: rightSlot
            spacing: Theme.spaceSm
        }

        LIcon {
            visible: root.navigable
            name: "chevron-right"
            size: Theme.iconSm
            color: Theme.tertiaryLabel
        }
    }
}
