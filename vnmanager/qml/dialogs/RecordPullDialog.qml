import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 拉取线上个人记录覆盖提醒对话框：虚拟化 ListView 支持百余部游戏规模流畅滚动
LDialog {
    id: root
    objectName: "recordPullDialog"

    modal: true
    closePolicy: Popup.CloseOnEscape
    implicitWidth: Math.min(parent ? parent.width - Theme.space2xl * 2 : 580, 580)
    title: RecordPull.promptTitle

    onRejected: {
        if (RecordPull.promptVisible)
            RecordPull.cancelPrompt()
    }

    contentItem: ColumnLayout {
        spacing: Theme.spaceMd

        Text {
            objectName: "recordPullSummaryText"
            Layout.fillWidth: true
            text: RecordPull.promptSummary
            font: Theme.body
            color: Theme.secondaryLabel
            wrapMode: Text.WordWrap
        }

        ListView {
            id: diffListView
            // 避免隐形高亮项空转重绘
            highlightResizeDuration: 0
            objectName: "recordPullDiffListView"
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(
                parent && root.parent ? Math.max(160, root.parent.height - 260) : 340,
                Math.max(96, diffListView.contentHeight)
            )
            clip: true
            spacing: Theme.spaceSm
            boundsBehavior: Flickable.StopAtBounds
            model: RecordPull.promptItems
            ScrollBar.vertical: LScrollBar {}

            delegate: Rectangle {
                id: gameCard
                required property var modelData
                width: diffListView.width
                implicitHeight: cardCol.implicitHeight + Theme.spaceSm * 2
                radius: Theme.radiusControl
                color: Theme.secondaryFill
                border.width: Theme.borderWidth
                border.color: Theme.separator

                ColumnLayout {
                    id: cardCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: Theme.spaceSm
                    spacing: Theme.spaceXs

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceSm

                        Text {
                            Layout.fillWidth: true
                            text: String(gameCard.modelData.gameName || "")
                            textFormat: Text.PlainText
                            font: Theme.headline
                            color: Theme.label
                            elide: Text.ElideRight
                        }

                        LBadge {
                            text: String(gameCard.modelData.platform || "")
                            variant: "neutral"
                        }
                    }

                    Repeater {
                        model: gameCard.modelData.changes || []

                        delegate: RowLayout {
                            id: changeRow
                            required property var modelData
                            Layout.fillWidth: true
                            spacing: Theme.spaceXs

                            Text {
                                Layout.preferredWidth: Theme.space3xl * 1.4
                                text: String(changeRow.modelData.field || "")
                                font: Theme.footnote
                                color: Theme.secondaryLabel
                                elide: Text.ElideRight
                            }

                            Text {
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                text: String(changeRow.modelData.localText || "—")
                                textFormat: Text.PlainText
                                font: Theme.callout
                                color: Theme.secondaryLabel
                                wrapMode: Text.WordWrap
                            }

                            LIcon {
                                name: "chevron-right"
                                size: Theme.iconSm
                                color: Theme.tertiaryLabel
                            }

                            Text {
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                text: String(changeRow.modelData.remoteText || "—")
                                textFormat: Text.PlainText
                                font: Theme.callout
                                color: Theme.label
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceSm

            Item { Layout.fillWidth: true }

            LButton {
                objectName: "recordPullCancelButton"
                variant: "plain"
                text: qsTr("Cancel")
                onClicked: {
                    RecordPull.cancelPrompt()
                    root.close()
                }
            }

            LButton {
                objectName: "recordPullFillOnlyButton"
                variant: "bordered"
                text: qsTr("Fill Empty Only")
                onClicked: {
                    RecordPull.applyFillOnly()
                    root.close()
                }
            }

            LButton {
                objectName: "recordPullOverwriteButton"
                variant: "prominent"
                text: qsTr("Overwrite")
                onClicked: {
                    RecordPull.applyOverwrite()
                    root.close()
                }
            }
        }
    }
}
