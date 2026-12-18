import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 菜单分隔线
MenuSeparator {
    id: root

    padding: 0
    topPadding: Theme.spaceXs
    bottomPadding: Theme.spaceXs
    leftPadding: Theme.spaceSm
    rightPadding: Theme.spaceSm

    contentItem: Rectangle {
        implicitWidth: Theme.space3xl * 4
        implicitHeight: Theme.borderWidth
        color: Theme.separator
    }
}
