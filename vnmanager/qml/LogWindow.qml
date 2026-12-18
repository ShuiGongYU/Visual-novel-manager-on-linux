import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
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
    color: Theme.windowBackground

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

    Item {
        id: logBackdrop
        anchors.fill: parent

        LAmbientBackdrop {
            anchors.fill: parent
        }

        LTextArea {
            id: logArea
            objectName: "logTextArea"
            anchors.fill: parent
            anchors.topMargin: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
            anchors.leftMargin: Theme.spaceMd
            anchors.rightMargin: Theme.spaceMd
            anchors.bottomMargin: Theme.spaceMd
            mono: true
            readOnly: true
            wrapMode: TextEdit.NoWrap
        }
    }

    LGlass {
        level: "regular"
        radius: Theme.radiusPanel
        sourceItem: logBackdrop
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: Theme.floatInset
        height: Theme.controlHeightLg + Theme.spaceMd

        LWindowDragArea {
            anchors.fill: parent
            targetWindow: root
        }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Theme.spaceLg
            anchors.rightMargin: Theme.spaceMd
            spacing: Theme.spaceSm

            Text {
                Layout.fillWidth: true
                text: root.title
                font: Theme.title2
                color: Theme.label
                elide: Text.ElideRight
            }

            LWindowControls {
                targetWindow: root
                showDivider: false
            }
        }
    }
}
