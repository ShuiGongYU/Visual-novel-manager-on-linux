import QtQuick
import QtQuick.Controls.Basic
import theme 1.0
import vnmanager.app 1.0
import components 1.0

// 主窗口内执行日志子路由页：等宽不换行，停在底部时随轮询输出自动滚到底
Item {
    id: root
    objectName: "logPage"

    property string gameName: ""
    property Item backdropSource: null
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
    property int bottomContentInset: Theme.dockHeight + Theme.floatInset * 3

    property string _watchedGame: ""

    function _syncWatch() {
        var next = root.visible ? root.gameName : ""
        if (next === root._watchedGame)
            return
        if (root._watchedGame !== "")
            GameLogs.unwatch(root._watchedGame)
        root._watchedGame = next
        if (next !== "") {
            GameLogs.watch(next)
            _refreshText()
        } else {
            logArea.text = ""
        }
    }

    function _refreshText() {
        if (gameName === "")
            return
        var wasAtBottom = logArea.isAtBottom()
        var nextText = GameLogs.text(gameName)
        if (logArea.text !== nextText) {
            logArea.text = nextText
            if (wasAtBottom) {
                Qt.callLater(function() {
                    logArea.scrollToBottom()
                })
            }
        }
    }

    onGameNameChanged: _syncWatch()
    onVisibleChanged: _syncWatch()

    Component.onCompleted: _syncWatch()
    Component.onDestruction: {
        if (_watchedGame !== "") {
            GameLogs.unwatch(_watchedGame)
            _watchedGame = ""
        }
    }

    Connections {
        target: GameLogs

        function onLogUpdated(name) {
            if (root.visible && name === root.gameName)
                root._refreshText()
        }
    }

    Rectangle {
        anchors.fill: parent
        anchors.topMargin: root.topContentInset
        anchors.leftMargin: Theme.contentInset
        anchors.rightMargin: Theme.contentInset
        anchors.bottomMargin: root.bottomContentInset
        radius: Theme.radiusPanel
        color: Theme.detailSectionBg
        border.width: Theme.borderWidth
        border.color: Theme.separator
        clip: true

        LTextArea {
            id: logArea
            objectName: "logTextArea"
            anchors.fill: parent
            anchors.margins: Theme.spaceSm
            mono: true
            readOnly: true
            wrapMode: TextEdit.NoWrap
        }
    }
}
