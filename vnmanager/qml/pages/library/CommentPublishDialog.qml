import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 公开短评上传 Bangumi 时的交互决策弹窗：未收藏选状态 / 覆盖线上已有短评
LDialog {
    id: root
    objectName: "commentPublishDialog"

    readonly property bool isStatusPrompt: CommentPublish.promptState === "needs_status"
    readonly property bool isOverwritePrompt: CommentPublish.promptState === "needs_overwrite"
    readonly property var _statusKeys: ["playing", "completed", "on_hold"]

    modal: true
    closePolicy: Popup.CloseOnEscape
    implicitWidth: Math.min(parent ? parent.width - Theme.space2xl * 2 : 520, 520)
    title: isStatusPrompt
        ? qsTr("Add to Bangumi Collection")
        : qsTr("Overwrite Bangumi Comment?")

    onRejected: {
        if (CommentPublish.promptVisible)
            CommentPublish.cancelPrompt()
    }

    onAboutToShow: statusSegmented.currentIndex = 0

    contentItem: ColumnLayout {
        spacing: Theme.spaceMd

        // 未收藏且本地状态为 not_started 时选择收藏状态
        ColumnLayout {
            Layout.fillWidth: true
            visible: root.isStatusPrompt
            spacing: Theme.spaceSm

            Text {
                objectName: "commentPublishStatusHint"
                Layout.fillWidth: true
                text: qsTr("This game is not in your Bangumi collection yet. Choose a collection status to add it along with your comment. Your local status will be updated after upload succeeds.")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LSegmented {
                id: statusSegmented
                objectName: "commentPublishStatusSegmented"
                Layout.fillWidth: true
                model: [qsTr("Playing"), qsTr("Completed"), qsTr("On Hold")]
                onActivated: function(idx) { currentIndex = idx }
            }
        }

        // 线上已有非空且内容不同的短评时对比展示
        ColumnLayout {
            Layout.fillWidth: true
            visible: root.isOverwritePrompt
            spacing: Theme.spaceSm

            Text {
                objectName: "commentPublishOverwriteHint"
                Layout.fillWidth: true
                text: CommentPublish.promptReasked
                    ? qsTr("The online comment changed again while waiting. Review the latest text before overwriting.")
                    : qsTr("Bangumi already has a different comment for this game. Overwrite it with your new comment?")
                font: Theme.body
                color: CommentPublish.promptReasked ? Theme.warning : Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: remoteBox.implicitHeight + Theme.spaceSm * 2
                radius: Theme.radiusControl
                color: Theme.secondaryFill
                border.width: Theme.borderWidth
                border.color: Theme.separator

                ColumnLayout {
                    id: remoteBox
                    anchors.fill: parent
                    anchors.margins: Theme.spaceSm
                    spacing: 2

                    Text {
                        text: qsTr("Online comment")
                        font: Theme.footnote
                        color: Theme.secondaryLabel
                    }

                    Text {
                        objectName: "commentPublishRemoteText"
                        Layout.fillWidth: true
                        text: CommentPublish.promptRemoteComment
                        textFormat: Text.PlainText
                        font: Theme.callout
                        color: Theme.label
                        wrapMode: Text.WordWrap
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: localBox.implicitHeight + Theme.spaceSm * 2
                radius: Theme.radiusControl
                color: Theme.secondaryFill
                border.width: Theme.borderWidth
                border.color: Theme.accent

                ColumnLayout {
                    id: localBox
                    anchors.fill: parent
                    anchors.margins: Theme.spaceSm
                    spacing: 2

                    Text {
                        text: qsTr("New comment")
                        font: Theme.footnote
                        color: Theme.secondaryLabel
                    }

                    Text {
                        objectName: "commentPublishNewText"
                        Layout.fillWidth: true
                        text: CommentPublish.promptNewComment
                        textFormat: Text.PlainText
                        font: Theme.callout
                        color: Theme.label
                        wrapMode: Text.WordWrap
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceSm

            Item { Layout.fillWidth: true }

            LButton {
                objectName: "commentPublishCancelButton"
                variant: "plain"
                text: qsTr("Cancel")
                onClicked: {
                    CommentPublish.cancelPrompt()
                    root.close()
                }
            }

            LButton {
                objectName: "commentPublishConfirmButton"
                variant: "prominent"
                text: root.isStatusPrompt
                    ? qsTr("Add & Upload")
                    : qsTr("Overwrite")
                onClicked: {
                    if (root.isStatusPrompt) {
                        CommentPublish.confirmStatus(root._statusKeys[statusSegmented.currentIndex])
                    } else if (root.isOverwritePrompt) {
                        CommentPublish.confirmOverwrite()
                    }
                    root.close()
                }
            }
        }
    }
}
