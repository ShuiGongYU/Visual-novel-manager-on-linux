import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 玻璃面板便捷封装：默认 regular 档位与 panel 圆角
Control {
    id: root

    property Item sourceItem: null
    property string level: "regular"
    property bool showShadow: true
    readonly property int innerRadius: Theme.inner(Theme.radiusPanel, padding)
    default property alias contentData: bodyContainer.data

    padding: Theme.spaceLg
    implicitWidth: bodyContainer.implicitWidth + leftPadding + rightPadding
    implicitHeight: bodyContainer.implicitHeight + topPadding + bottomPadding

    background: LGlass {
        level: root.level
        showShadow: root.showShadow
        radius: Theme.radiusPanel
        sourceItem: root.sourceItem
    }

    contentItem: Item {
        id: bodyContainer
        implicitWidth: childrenRect.width
        implicitHeight: childrenRect.height
    }
}
