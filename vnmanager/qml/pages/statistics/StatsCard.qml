import QtQuick
import QtQuick.Layouts
import theme 1.0

// 统计页分区卡片：半透明底与细描边，内容纵向排列
Rectangle {
    id: root

    property int padding: Theme.spaceLg
    property int horizontalPadding: padding
    default property alias contentData: body.data

    radius: Theme.radiusPanel
    color: Theme.detailSectionBg
    border.width: Theme.borderWidth
    border.color: Theme.separator
    implicitHeight: body.implicitHeight + padding * 2

    ColumnLayout {
        id: body
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.topMargin: root.padding
        anchors.leftMargin: root.horizontalPadding
        anchors.rightMargin: root.horizontalPadding
        spacing: Theme.spaceXs
    }
}
