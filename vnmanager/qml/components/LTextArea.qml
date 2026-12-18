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

    implicitWidth: Theme.space3xl * 10
    implicitHeight: Theme.space3xl * 5
    padding: Theme.borderWidth
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    background: Rectangle {
        radius: Theme.radiusControl
        color: Theme.secondaryFill
        border.width: area.activeFocus ? Theme.focusRingWidth : Theme.borderWidth
        border.color: area.activeFocus ? Theme.focusRing : Theme.separator
    }

    contentItem: ScrollView {
        id: scrollView
        clip: true
        ScrollBar.vertical: LScrollBar {}
        ScrollBar.horizontal: LScrollBar {}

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
