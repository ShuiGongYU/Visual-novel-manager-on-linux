import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 游戏导入面板：允许微调名称/可执行文件/VNDB ID，展示只读配置摘要并在控制台队列导入
LSheet {
    id: root
    objectName: "importSheet"

    title: qsTr("Import Game")
    sheetWidth: Theme.space3xl * 20

    onClosed: {
        if (GameImport.opened)
            GameImport.close()
    }

    Component.onCompleted: {
        nameField.text = GameImport.name
        pathField.text = GameImport.path
        vndbField.text = GameImport.vndb
    }

    Connections {
        target: GameImport

        function onOpenedChanged() {
            nameField.text = GameImport.name
            pathField.text = GameImport.path
            vndbField.text = GameImport.vndb
            if (GameImport.opened && !root.opened)
                root.open()
            else if (!GameImport.opened && root.opened)
                root.close()
        }

        function onNameChanged() {
            if (nameField.text !== GameImport.name)
                nameField.text = GameImport.name
        }

        function onPathChanged() {
            if (pathField.text !== GameImport.path)
                pathField.text = GameImport.path
        }

        function onVndbChanged() {
            if (vndbField.text !== GameImport.vndb)
                vndbField.text = GameImport.vndb
        }
    }

    Flickable {
        id: scrollArea
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(Theme.space3xl * 14, formCol.implicitHeight)
        clip: true
        contentWidth: width
        contentHeight: formCol.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: LScrollBar {}

        ColumnLayout {
            id: formCol
            width: scrollArea.width
            spacing: Theme.spaceLg

            Rectangle {
                Layout.fillWidth: true
                visible: GameImport.errorText !== ""
                implicitHeight: errText.implicitHeight + Theme.spaceSm * 2
                radius: Theme.radiusControl
                color: Theme.dangerSubtle

                Text {
                    id: errText
                    objectName: "importErrorText"
                    anchors.fill: parent
                    anchors.margins: Theme.spaceSm
                    text: GameImport.errorText
                    font: Theme.callout
                    color: Theme.danger
                    wrapMode: Text.WordWrap
                }
            }

            LFormSection {
                Layout.fillWidth: true
                title: qsTr("Game Info")

                LFormRow {
                    label: qsTr("Name *")
                    LAutocompleteField {
                        id: nameField
                        objectName: "importNameField"
                        Layout.preferredWidth: Theme.space3xl * 10
                        sourceItem: scrollArea
                        model: GameImport.nameSuggestions.results
                        loading: GameImport.nameSuggestions.loading
                        placeholderText: qsTr("Name is required")
                        onTextEdited: function(txt) {
                            GameImport.name = txt
                            GameImport.nameSuggestions.textEdited(txt)
                        }
                        onAccepted: function(idx) {
                            GameImport.applySuggestion(idx)
                        }
                    }
                }

                LFormRow {
                    label: qsTr("Executable *")
                    LTextField {
                        id: pathField
                        objectName: "importPathField"
                        Layout.preferredWidth: Theme.space3xl * 8 + Theme.spaceSm
                        placeholderText: qsTr("Path to game .exe")
                        onTextEdited: GameImport.path = text
                    }
                    LButton {
                        variant: "bordered"
                        text: qsTr("Browse")
                        onClicked: exeFileDialog.open()
                    }
                }

                LFormRow {
                    label: qsTr("VNDB ID")
                    LTextField {
                        id: vndbField
                        objectName: "importVndbField"
                        Layout.preferredWidth: Theme.space3xl * 10
                        placeholderText: qsTr("e.g. v12345  (optional)")
                        onTextEdited: GameImport.vndb = text
                    }
                }
            }

            LFormSection {
                Layout.fillWidth: true
                title: qsTr("Game Settings")

                Repeater {
                    model: GameImport.gameRows

                    delegate: LFormRow {
                        required property var modelData
                        label: String(modelData.label || "")
                        Text {
                            text: String(modelData.value || "")
                            font: Theme.callout
                            color: Theme.secondaryLabel
                            wrapMode: Text.WordWrap
                        }
                    }
                }
            }

            LFormSection {
                Layout.fillWidth: true
                title: qsTr("Prefix Settings")

                Repeater {
                    model: GameImport.prefixRows

                    delegate: LFormRow {
                        required property var modelData
                        label: String(modelData.label || "")
                        Text {
                            text: String(modelData.value || "")
                            font: Theme.callout
                            color: Theme.secondaryLabel
                            wrapMode: Text.WordWrap
                        }
                    }
                }
            }
        }
    }

    footerData: [
        Item { Layout.fillWidth: true },
        LButton {
            objectName: "cancelImportButton"
            variant: "bordered"
            text: qsTr("Cancel")
            onClicked: GameImport.close()
        },
        LButton {
            objectName: "confirmImportButton"
            variant: "prominent"
            text: qsTr("Import")
            onClicked: GameImport.startImport()
        }
    ]

    FileDialog {
        id: exeFileDialog
        title: qsTr("Select Game Executable")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("All Files (*)"), qsTr("Executables (*.exe *.sh *.bin)")]
        onAccepted: GameImport.setPathFromUrl(selectedFile.toString())
    }
}
