import QtQuick

// 窗口原生拖动与双击最大化热区：置于工具栏底层，空白区拖动调用 startSystemMove()
Item {
    id: root

    property Window targetWindow: Window.window
    property bool allowMaximize: true

    DragHandler {
        target: null
        grabPermissions: PointerHandler.ApprovesTakeOverByAnything
        onActiveChanged: {
            if (active && root.targetWindow)
                root.targetWindow.startSystemMove()
        }
    }

    TapHandler {
        enabled: root.allowMaximize
        onDoubleTapped: {
            if (!root.targetWindow)
                return
            var isMax = root.targetWindow.visibility === Window.Maximized
                || root.targetWindow.visibility === Window.FullScreen
            root.targetWindow.visibility = isMax ? Window.Windowed : Window.Maximized
        }
    }
}
