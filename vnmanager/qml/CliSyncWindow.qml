import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "dialogs"

// CLI 启动前云同步窗口：进度条、失败继续询问及存档冲突决策
ApplicationWindow {
    id: root
    objectName: "cliSyncWindow"

    readonly property bool _dialogOpen: failureDialog.opened || conflictDialog.opened
    property string _pendingFailureId: ""

    width: _dialogOpen ? Theme.space3xl * 20 : Theme.space3xl * 14
    height: conflictDialog.opened
        ? Theme.space3xl * 13
        : (failureDialog.opened ? Theme.space3xl * 10 : Theme.space3xl * 4 + Theme.spaceMd)
    minimumWidth: Theme.space3xl * 14
    minimumHeight: Theme.space3xl * 4
    visible: false
    title: qsTr("Cloud Sync")
    color: Theme.windowBackground

    onClosing: function(close) {
        if (CliSync.active)
            close.accepted = false
    }

    Component.onCompleted: {
        if (CliSync.active)
            root.show()
    }

    Item {
        id: contentHost
        anchors.fill: parent

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Theme.contentInset
            spacing: Theme.spaceMd
            visible: !root._dialogOpen

            Text {
                id: statusTextItem
                objectName: "cliSyncStatusText"
                Layout.fillWidth: true
                text: CliSync.statusText
                font: Theme.body
                color: Theme.label
                wrapMode: Text.WordWrap
            }

            LProgressBar {
                id: progressBar
                objectName: "cliSyncProgressBar"
                Layout.fillWidth: true
                indeterminate: true
            }
        }
    }

    ConfirmDialog {
        id: failureDialog
        objectName: "cliSyncFailureDialog"
        parent: contentHost
        backgroundItem: contentHost
        closePolicy: Popup.NoAutoClose
        confirmText: qsTr("Yes")
        onConfirmed: {
            var rid = root._pendingFailureId
            root._pendingFailureId = ""
            if (rid !== "")
                CliSync.answerFailure(rid, true)
        }
        onRejected: {
            var rid = root._pendingFailureId
            root._pendingFailureId = ""
            if (rid !== "")
                CliSync.answerFailure(rid, false)
        }
    }

    SavedataConflictDialog {
        id: conflictDialog
        parent: contentHost
        backgroundItem: contentHost
        onAnswered: function(requestId, resolution) {
            CliSync.answerConflict(requestId, resolution)
        }
    }

    Connections {
        target: CliSync

        function onActiveChanged() {
            if (CliSync.active) {
                root.show()
                root.raise()
                root.requestActivate()
            } else {
                root._pendingFailureId = ""
                if (failureDialog.opened)
                    failureDialog.close()
                if (conflictDialog.opened)
                    conflictDialog.close()
                root.hide()
            }
        }

        function onFailurePrompt(requestId, message) {
            root._pendingFailureId = requestId
            failureDialog.ask(
                qsTr("Sync Failed"),
                qsTr(
                    "Cloud sync failed:\n\n%1\n\nDo you want to launch the game anyway using local data?"
                ).arg(message)
            )
        }

        function onConflictPrompt(requestId, gameName, conflicts) {
            conflictDialog.ask(requestId, gameName, conflicts || [])
        }
    }
}
