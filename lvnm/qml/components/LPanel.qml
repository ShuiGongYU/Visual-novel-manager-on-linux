import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 浮层面板容器：bgElevated 底色、sheet 圆角与柔和阴影
Control {
    id: root

    readonly property int innerRadius: Theme.inner(Theme.radiusSheet, padding)
    default property alias contentData: bodyContainer.data

    padding: Theme.spaceLg
    implicitWidth: bodyContainer.implicitWidth + leftPadding + rightPadding
    implicitHeight: bodyContainer.implicitHeight + topPadding + bottomPadding

    background: Item {
        Rectangle {
            anchors.fill: parent
            anchors.margins: -Theme.spaceXs
            anchors.topMargin: 0
            radius: Theme.radiusSheet + Theme.spaceXs
            color: Theme.shadowColor
            opacity: Theme.dark ? 0.45 : 0.18
        }

        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusSheet
            color: Theme.bgElevated
            border.width: Theme.borderWidth
            border.color: Theme.borderMedium
        }
    }

    contentItem: Item {
        id: bodyContainer
        implicitWidth: childrenRect.width
        implicitHeight: childrenRect.height
    }
}
