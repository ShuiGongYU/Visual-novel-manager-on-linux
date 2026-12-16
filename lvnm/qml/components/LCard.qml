import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 卡片容器：bgCard 底色与 panel 圆角，可选悬停微抬升
Control {
    id: root

    property bool hoverLift: false
    readonly property int innerRadius: Theme.inner(Theme.radiusPanel, padding)
    default property alias contentData: bodyContainer.data

    padding: Theme.spaceLg
    implicitWidth: bodyContainer.implicitWidth + leftPadding + rightPadding
    implicitHeight: bodyContainer.implicitHeight + topPadding + bottomPadding

    SpringValue {
        id: liftSpring
        preset: Motion.soft
        target: (root.hoverLift && root.hovered && root.enabled) ? -Theme.spaceXs : 0
    }

    transform: Translate {
        y: liftSpring.value
    }

    background: Rectangle {
        radius: Theme.radiusPanel
        color: Theme.bgCard
        border.width: Theme.borderWidth
        border.color: (root.hoverLift && root.hovered) ? Theme.borderMedium : Theme.borderSubtle
    }

    contentItem: Item {
        id: bodyContainer
        implicitWidth: childrenRect.width
        implicitHeight: childrenRect.height
    }
}
