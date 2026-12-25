import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 多行文本区域：内嵌 LScrollBar，支持只读与等宽字体切换
Control {
    id: root

    property alias text: area.text
    property alias textFormat: area.textFormat
    property alias textDocument: area.textDocument
    property alias selectedText: area.selectedText
    property alias readOnly: area.readOnly
    property alias placeholderText: area.placeholderText
    property alias wrapMode: area.wrapMode
    property alias cursorPosition: area.cursorPosition
    property bool mono: false
    // 铺满整页时首尾让出悬浮栏；TextArea 会按 padding 裁字，只能用外层 Flickable 的 margin
    property int topContentInset: 0
    property int bottomContentInset: 0
    property int _lastTopInset: 0

    function append(line) {
        area.append(line)
    }

    function appendWithTrim(text, trimChars) {
        var flick = scrollView.contentItem
        var wasAtBottom = isAtBottom()
        var savedX = flick.contentX
        var savedY = flick.contentY
        if (trimChars > 0) {
            var trimEnd = Math.min(trimChars, area.length)
            savedY -= area.positionToRectangle(trimEnd).y - area.positionToRectangle(0).y
            area.remove(0, trimEnd)
        }
        if (text.length > 0)
            area.append(text)
        // 文本变化时 TextArea 会滚回光标处，需还原到原来的位置
        flick.contentX = savedX
        flick.contentY = Math.max(-root.topContentInset, savedY)
        if (wasAtBottom)
            Qt.callLater(root.scrollToBottomKeepSelection)
    }

    function clear() {
        area.clear()
    }

    function isAtBottom() {
        var flick = scrollView.contentItem
        // 按一行高度判断，内容很长时比例阈值会覆盖好几屏
        var lineHeight = area.positionToRectangle(0).height
        return flick.contentY + flick.height >= flick.contentHeight + root.bottomContentInset - lineHeight
    }

    function scrollToBottom() {
        area.cursorPosition = area.length
        scrollToBottomKeepSelection()
    }

    function scrollToBottomKeepSelection() {
        var flick = scrollView.contentItem
        if (flick) {
            var endY = flick.contentHeight + root.bottomContentInset - flick.height
            flick.contentY = Math.max(-root.topContentInset, endY)
            return
        }
        var vb = scrollView.ScrollBar.vertical
        if (vb && vb.size < 1.0)
            vb.position = Math.max(0, 1.0 - vb.size)
    }

    function ensurePositionVisible(pos) {
        var flick = scrollView.contentItem
        if (!flick || pos < 0)
            return
        var rect = area.positionToRectangle(Math.min(pos, area.length))
        var viewTop = flick.contentY + root.topContentInset
        var viewBottom = flick.contentY + flick.height - root.bottomContentInset
        var targetTop = rect.y - Theme.spaceSm
        var targetBottom = rect.y + rect.height + Theme.spaceSm
        var minContentY = -root.topContentInset
        var maxContentY = Math.max(minContentY, flick.contentHeight + root.bottomContentInset - flick.height)
        if (targetTop < viewTop) {
            flick.contentY = Math.max(minContentY, Math.min(maxContentY, targetTop - root.topContentInset))
        } else if (targetBottom > viewBottom) {
            flick.contentY = Math.max(minContentY, Math.min(maxContentY, targetBottom - (flick.height - root.bottomContentInset)))
        }

        var viewLeft = flick.contentX
        var viewRight = flick.contentX + flick.width
        var targetLeft = rect.x - Theme.spaceSm
        var targetRight = rect.x + Math.max(rect.width, Theme.spaceXl) + Theme.spaceSm
        var maxContentX = Math.max(0, flick.contentWidth - flick.width)
        if (targetLeft < viewLeft) {
            flick.contentX = Math.max(0, Math.min(maxContentX, targetLeft))
        } else if (targetRight > viewRight) {
            flick.contentX = Math.max(0, Math.min(maxContentX, targetRight - flick.width))
        }
    }

    Component.onCompleted: _lastTopInset = root.topContentInset

    onTopContentInsetChanged: {
        var flick = scrollView.contentItem
        var prevInset = _lastTopInset
        _lastTopInset = root.topContentInset
        if (!flick)
            return
        var wasAtBottom = isAtBottom()
        var wasAtTop = flick.contentY <= (-prevInset + 2)
        if (wasAtBottom) {
            scrollToBottomKeepSelection()
        } else if (wasAtTop) {
            flick.contentY = -root.topContentInset
        }
    }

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
