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

    // 仅统计前面可见且有高度的同级项，避免 Repeater 占位或隐藏行造成多余分隔线
    readonly property bool _hasTopSeparator: {
        if (!parent)
            return false
        var siblings = parent.children
        for (var i = 0; i < siblings.length; i++) {
            if (siblings[i] === root)
                return false
            if (siblings[i].visible && siblings[i].height > 0)
                return true
        }
        return false
    }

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
