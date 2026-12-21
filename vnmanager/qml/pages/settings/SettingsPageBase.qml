import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 设置子页基座：可滚动内容列、设置值快照读取与窗口级提示入口
Item {
    id: root

    property var navModel: null
    property Item backdropSource: null
    property Item dialogBackground: null
    property Item overlayParent: null
    property int topContentInset: 0
    property int bottomContentInset: Theme.contentInset
    default property alias pageContent: contentColumn.data

    readonly property Item dialogParent: overlayParent ? overlayParent : root

    // 先读取 revision，写入设置后绑定会随之重新求值
    function v(path) {
        AppSettings.revision
        return AppSettings.value(path)
    }

    function urlToPath(urlValue) {
        var raw = decodeURIComponent(String(urlValue || ""))
        return raw.indexOf("file://") === 0 ? raw.slice(7) : raw
    }

    function notify(titleText, messageText) {
        var win = root.Window.window
        if (win && typeof win.notify === "function")
            win.notify(titleText, messageText)
    }

    ScrollView {
        id: scroll
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true
        ScrollBar.vertical: LScrollBar {}

        Item {
            width: scroll.availableWidth
            implicitHeight: contentColumn.implicitHeight

            Column {
                id: contentColumn
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.min(parent.width, Theme.formSectionMaxWidth)
                spacing: Theme.space2xl
                topPadding: root.topContentInset
                bottomPadding: root.bottomContentInset
            }
        }
    }
}
