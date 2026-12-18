import QtQuick
import theme 1.0

// macOS 系统设置风格分组表单容器
Column {
    id: root

    property string title: ""
    default property alias contentData: rowsCol.data

    spacing: Theme.spaceSm

    Text {
        visible: root.title !== ""
        leftPadding: Theme.spaceMd
        text: root.title
        font: Theme.footnote
        color: Theme.secondaryLabel
    }

    Rectangle {
        width: root.width
        implicitHeight: rowsCol.implicitHeight
        radius: Theme.radiusCard
        color: Theme.secondaryFill

        Column {
            id: rowsCol
            width: parent.width
        }
    }
}
