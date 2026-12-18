import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0

// 存档冲突决策框：本机存档看起来比云端新但此设备从未同步过时询问保留哪一份
LDialog {
    id: root
    objectName: "savedataConflictDialog"

    property string requestId: ""
    property string body: ""

    signal answered(string requestId, string resolution)

    function _formatAge(mtimeSec) {
        var delta = (Date.now() / 1000.0) - Number(mtimeSec)
        if (delta < 60)
            return qsTr("just now")
        var minutes = delta / 60.0
        if (minutes < 60)
            return qsTr("%1 min ago").arg(Math.floor(minutes))
        var hours = minutes / 60.0
        if (hours < 24)
            return qsTr("%1 hr ago").arg(hours.toFixed(1))
        return qsTr("%1 days ago").arg((hours / 24.0).toFixed(1))
    }

    function _formatBody(gameName, conflicts) {
        var maxShown = 8
        var lines = []
        var limit = Math.min(conflicts.length, maxShown)
        for (var i = 0; i < limit; i++) {
            var c = conflicts[i]
            lines.push(
                qsTr("%1  (this device: %2, cloud: %3)")
                    .arg(String(c.rel_path || ""))
                    .arg(_formatAge(c.local_mtime || 0))
                    .arg(_formatAge(c.remote_mtime || 0))
            )
        }
        if (conflicts.length > maxShown)
            lines.push(qsTr("...and %1 more").arg(conflicts.length - maxShown))
        return qsTr(
            "'%1' has save file(s) that look newer than what's on Google Drive, " +
            "but this device has never synced them before:\n\n%2\n\n" +
            "This can mean real new progress on this device, or just a freshly-created save. " +
            "Which version do you want to keep?"
        ).arg(gameName).arg(lines.join("\n"))
    }

    function ask(id, gameName, conflicts) {
        requestId = id
        body = _formatBody(gameName, conflicts || [])
        open()
    }

    function _answer(resolution) {
        close()
        answered(requestId, resolution)
    }

    closePolicy: Popup.NoAutoClose
    implicitWidth: Math.max(Theme.space3xl * 16, conflictButtons.implicitWidth + leftPadding + rightPadding)
    title: qsTr("Save Conflict Detected")

    ColumnLayout {
        width: root.availableWidth
        spacing: Theme.spaceMd

        Text {
            Layout.fillWidth: true
            text: root.body
            font: Theme.body
            color: Theme.secondaryLabel
            wrapMode: Text.WordWrap
        }

        Flow {
            id: conflictButtons
            Layout.fillWidth: true
            spacing: Theme.spaceSm

            LButton {
                variant: "prominent"
                text: qsTr("Keep This Device's Save")
                onClicked: root._answer("prefer_local")
            }

            LButton {
                variant: "bordered"
                destructive: true
                text: qsTr("Keep Cloud Save")
                onClicked: root._answer("prefer_remote")
            }

            LButton {
                variant: "bordered"
                text: qsTr("Sync Without These")
                onClicked: root._answer("defer")
            }

            LButton {
                variant: "plain"
                text: qsTr("Cancel")
                onClicked: root._answer("cancel")
            }
        }
    }
}
