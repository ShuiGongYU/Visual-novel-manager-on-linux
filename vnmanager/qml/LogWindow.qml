import QtQuick
import QtQuick.Controls.Basic
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 独立非模态执行日志窗口：等宽不换行，停在底部时随轮询输出自动滚到底
Window {
    id: root
    objectName: "logWindow"

    property string gameName: ""

    signal windowClosed(string name)

    width: 800
    height: 600
    minimumWidth: 520
    minimumHeight: 360
    visible: true
    title: qsTr("Execution Logs: %1").arg(gameName)
    color: Theme.contentBackground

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

    onGameNameChanged: {
        if (gameName !== "") {
            GameLogs.watch(gameName)
            _refreshText()
        }
    }

    onClosing: function(close) {
        if (gameName !== "")
            GameLogs.unwatch(gameName)
        root.windowClosed(gameName)
        close.accepted = true
    }

    Component.onCompleted: {
        if (gameName !== "") {
            GameLogs.watch(gameName)
            _refreshText()
        }
    }

    Connections {
        target: GameLogs

        function onLogUpdated(name) {
            if (name === root.gameName)
                root._refreshText()
        }
    }

    LTextArea {
        id: logArea
        objectName: "logTextArea"
        anchors.fill: parent
        anchors.margins: Theme.spaceMd
        mono: true
        readOnly: true
        wrapMode: TextEdit.NoWrap
    }
}
