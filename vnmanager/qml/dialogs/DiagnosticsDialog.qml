import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 共用诊断包确认对话框与保存对话框
Item {
    id: root

    property Item sourceItem: null
    property Item dialogParent: null

    Connections {
        target: Diagnostics

        function onDialogChanged() {
            if (Diagnostics.dialogOpen) {
                if (!dialog.opened)
                    dialog.open()
            } else if (dialog.opened) {
                dialog.close()
            }
        }

        function onSaveDialogRequested(defaultUrl) {
            saveDialog.selectedFile = defaultUrl
            saveDialog.open()
        }
    }

    LDialog {
        id: dialog
        objectName: "diagnosticsDialog"
        parent: root.dialogParent
        sourceItem: root.sourceItem
        title: qsTr("Export Diagnostics Package")
        implicitWidth: Math.max(Theme.space3xl * 14, 460)
        onRejected: Diagnostics.closeDialog()

        ColumnLayout {
            width: dialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: Diagnostics.gameName !== ""
                    ? qsTr("The package for \"%1\" will include:").arg(Diagnostics.gameName)
                    : qsTr("The package will include:")
                font: Theme.body
                color: Theme.label
                wrapMode: Text.WordWrap
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceXs

                Repeater {
                    model: Diagnostics.items

                    RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: Theme.spaceSm

                        LIcon {
                            name: "check"
                            size: Theme.iconSm
                            color: Theme.accent
                        }

                        Text {
                            Layout.fillWidth: true
                            text: String(modelData.label || "")
                            font: Theme.callout
                            color: Theme.secondaryLabel
                            wrapMode: Text.WordWrap
                        }
                    }
                }
            }

            Text {
                Layout.fillWidth: true
                text: qsTr("Tokens and usernames are automatically hidden, but logs may still contain game names. Please review before sharing.")
                font: Theme.footnote
                color: Theme.warning
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                Item { Layout.fillWidth: true }

                LButton {
                    objectName: "diagnosticsCancelButton"
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: Diagnostics.closeDialog()
                }

                LButton {
                    objectName: "diagnosticsConfirmButton"
                    variant: "prominent"
                    enabled: !Diagnostics.busy
                    text: Diagnostics.busy ? qsTr("Exporting...") : qsTr("Choose Save Location")
                    onClicked: Diagnostics.confirmExport()
                }
            }
        }
    }

    FileDialog {
        id: saveDialog
        title: qsTr("Save Diagnostics Package")
        fileMode: FileDialog.SaveFile
        defaultSuffix: "zip"
        nameFilters: [qsTr("ZIP Archives (*.zip)"), qsTr("All Files (*)")]
        onAccepted: Diagnostics.exportTo(selectedFile.toString())
    }
}
