import QtQuick
import QtQuick.Layouts
import theme 1.0

// 窗口控制按钮组（最小化 / 最大化还原 / 关闭），嵌入浮动玻璃工具栏右侧
RowLayout {
    id: root

    property Window targetWindow: Window.window
    property bool showDivider: true
    property bool showMinimize: true
    property bool showMaximize: true
    property bool showClose: true
    property bool closeEnabled: true

    readonly property bool _isMaximized: targetWindow !== null
        && (targetWindow.visibility === Window.Maximized || targetWindow.visibility === Window.FullScreen)

    spacing: Theme.spaceXs

    Rectangle {
        visible: root.showDivider && (root.showMinimize || root.showMaximize || root.showClose)
        Layout.preferredWidth: Theme.borderWidth
        Layout.preferredHeight: Theme.spaceLg
        Layout.leftMargin: Theme.spaceXs
        Layout.rightMargin: Theme.spaceXs
        Layout.alignment: Qt.AlignVCenter
        color: Theme.separator
    }

    LIconButton {
        objectName: "windowMinimizeButton"
        visible: root.showMinimize
        iconName: "minus"
        iconSize: Theme.iconSm
        tooltipText: qsTr("Minimize")
        onClicked: {
            if (root.targetWindow)
                root.targetWindow.visibility = Window.Minimized
        }
    }

    LIconButton {
        objectName: "windowMaximizeButton"
        visible: root.showMaximize
        iconName: root._isMaximized ? "copy" : "square"
        iconSize: Theme.iconSm - 2
        tooltipText: root._isMaximized ? qsTr("Restore") : qsTr("Maximize")
        onClicked: {
            if (!root.targetWindow)
                return
            root.targetWindow.visibility = root._isMaximized ? Window.Windowed : Window.Maximized
        }
    }

    LIconButton {
        objectName: "windowCloseButton"
        visible: root.showClose
        enabled: root.closeEnabled
        iconName: "x"
        iconSize: Theme.iconSm
        tooltipText: qsTr("Close")
        onClicked: {
            if (root.targetWindow)
                root.targetWindow.close()
        }
    }
}
