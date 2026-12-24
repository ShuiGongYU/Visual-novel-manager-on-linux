import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 多行文本区域：内嵌 LScrollBar，支持只读与等宽字体切换
Control {
    id: root

    property alias text: area.text
    property alias readOnly: area.readOnly
    property alias placeholderText: area.placeholderText
    property alias wrapMode: area.wrapMode
    property alias cursorPosition: area.cursorPosition
    property bool mono: false
    // 铺满整页时首尾让出悬浮栏；TextArea 会按 padding 裁字，只能用外层 Flickable 的 margin
    property int topContentInset: 0
    property int bottomContentInset: 0

    function append(line) {
        area.append(line)
    }

    function clear() {
        area.clear()
    }

    function isAtBottom() {
        var vb = scrollView.ScrollBar.vertical
        if (!vb || vb.size >= 1.0)
            return true
        return (vb.position + vb.size) >= 0.99
    }

    function scrollToBottom() {
        area.cursorPosition = area.length
        var vb = scrollView.ScrollBar.vertical
        if (vb && vb.size < 1.0)
            vb.position = Math.max(0, 1.0 - vb.size)
    }

    onTopContentInsetChanged: Qt.callLater(function() {
        scrollView.contentItem.contentY = -root.topContentInset
    })

    implicitWidth: Theme.space3xl * 10
    implicitHeight: Theme.space3xl * 5
    padding: Theme.borderWidth
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    background: LControlSurface {
        hovered: root.hovered
        editing: area.activeFocus
    }

    Binding {
        target: scrollView.contentItem
        property: "topMargin"
        value: root.topContentInset
    }

    Binding {
        target: scrollView.contentItem
        property: "bottomMargin"
        value: root.bottomContentInset
    }

    contentItem: ScrollView {
        id: scrollView
        clip: true
        ScrollBar.vertical: LScrollBar {
            topPadding: root.topContentInset
            bottomPadding: root.bottomContentInset
        }
        ScrollBar.horizontal: LScrollBar {
            parent: scrollView
            x: scrollView.leftPadding
            y: scrollView.height - height - root.bottomContentInset
            width: scrollView.availableWidth
        }

        TextArea {
            id: area
            font: root.mono ? Theme.mono : Theme.body
            color: Theme.label
            placeholderTextColor: Theme.tertiaryLabel
            selectionColor: Theme.accentSubtle
            selectedTextColor: Theme.label
            wrapMode: TextEdit.Wrap
            padding: Theme.spaceSm
            background: null
        }
    }
}
