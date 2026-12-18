import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 卡片容器：contentBackground 底色与 card 圆角，无描边，轻阴影区分
Control {
    id: root

    readonly property int innerRadius: Theme.inner(Theme.radiusCard, padding)
    default property alias contentData: bodyContainer.data

    padding: Theme.spaceLg
    implicitWidth: bodyContainer.implicitWidth + leftPadding + rightPadding
    implicitHeight: bodyContainer.implicitHeight + topPadding + bottomPadding

    background: Item {
        Rectangle {
            anchors.fill: parent
            anchors.margins: -Theme.borderWidth
            anchors.topMargin: Theme.borderWidth
            anchors.bottomMargin: -Theme.spaceXs / 2
            radius: Theme.radiusCard + Theme.borderWidth
            color: Theme.cardShadow
        }

        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusCard
            color: Theme.contentBackground
            border.width: Theme.borderWidth
            border.color: Theme.separator

            Rectangle {
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.leftMargin: Theme.radiusCard
                anchors.rightMargin: Theme.radiusCard
                height: Theme.borderWidth
                visible: !Theme.reduceTransparency
                color: Theme.dark ? Qt.rgba(1, 1, 1, 0.12) : Qt.rgba(1, 1, 1, 0.85)
            }
        }
    }

    contentItem: Item {
        id: bodyContainer
        implicitWidth: childrenRect.width
        implicitHeight: childrenRect.height
    }
}
