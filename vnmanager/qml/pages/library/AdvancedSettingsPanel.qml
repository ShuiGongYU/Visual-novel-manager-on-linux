import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 检查器二级面板：游戏高级设置（与主检查器共享 600ms 自动保存）
ColumnLayout {
    id: root
    objectName: "advancedSettingsPanel"

    property Item backdropSource: null
    property Item overlayParent: null
    readonly property var adv: GameEditor.advanced

    spacing: Theme.spaceMd

    function _syncFields() {
        if (!adv)
            return
        if (umuStoreField.text !== adv.umuStore)
            umuStoreField.text = adv.umuStore
        if (umuIdField.text !== adv.umuGameId)
            umuIdField.text = adv.umuGameId
        if (preArgsField.text !== adv.preLaunchArgs)
            preArgsField.text = adv.preLaunchArgs
        if (argsField.text !== adv.arguments)
            argsField.text = adv.arguments
        if (preScriptField.text !== adv.preLaunchScript)
            preScriptField.text = adv.preLaunchScript
        if (exitScriptField.text !== adv.exitScript)
            exitScriptField.text = adv.exitScript
        if (registryPathField.text !== adv.registryPath)
            registryPathField.text = adv.registryPath
    }

    Component.onCompleted: _syncFields()

    Connections {
        target: root.adv

        function onUmuStoreChanged() {
            if (umuStoreField.text !== root.adv.umuStore)
                umuStoreField.text = root.adv.umuStore
        }
        function onUmuGameIdChanged() {
            if (umuIdField.text !== root.adv.umuGameId)
                umuIdField.text = root.adv.umuGameId
        }
        function onPreLaunchArgsChanged() {
            if (preArgsField.text !== root.adv.preLaunchArgs)
                preArgsField.text = root.adv.preLaunchArgs
        }
        function onArgumentsChanged() {
            if (argsField.text !== root.adv.arguments)
                argsField.text = root.adv.arguments
        }
        function onPreLaunchScriptChanged() {
            if (preScriptField.text !== root.adv.preLaunchScript)
                preScriptField.text = root.adv.preLaunchScript
        }
        function onExitScriptChanged() {
            if (exitScriptField.text !== root.adv.exitScript)
                exitScriptField.text = root.adv.exitScript
        }
        function onRegistryPathChanged() {
            if (registryPathField.text !== root.adv.registryPath)
                registryPathField.text = root.adv.registryPath
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.spaceXs

        LIconButton {
            objectName: "advancedBackButton"
            iconName: "chevron-left"
            tooltipText: qsTr("Back")
            onClicked: GameEditor.closeSubpage()
        }

        Text {
            Layout.fillWidth: true
            text: qsTr("Advanced Settings")
            font: Theme.title3
            color: Theme.label
            elide: Text.ElideRight
        }
    }

    Flickable {
        id: scrollArea
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentWidth: width
        contentHeight: formCol.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: LScrollBar {}

        ColumnLayout {
            id: formCol
            width: scrollArea.width
            spacing: Theme.spaceLg

            // UMU（仅 Proton 显示）
            LFormSection {
                Layout.fillWidth: true
                visible: root.adv.isProton
                title: "UMU"

                LFormRow {
                    label: qsTr("UMU Store:")
                    LTextField {
                        id: umuStoreField
                        objectName: "advUmuStoreField"
                        Layout.preferredWidth: Theme.space3xl * 6
                        onTextEdited: {
                            root.adv.umuStore = text
                            root.adv.textEdited()
                        }
                        onEditingFinished: root.adv.editingFinished()
                    }
                }

                LFormRow {
                    label: qsTr("UMU ID:")
                    LTextField {
                        id: umuIdField
                        objectName: "advUmuIdField"
                        Layout.preferredWidth: Theme.space3xl * 6
                        onTextEdited: {
                            root.adv.umuGameId = text
                            root.adv.textEdited()
                        }
                        onEditingFinished: root.adv.editingFinished()
                    }
                }
            }

            // PC-98 覆盖参数
            LFormSection {
                Layout.fillWidth: true
                visible: root.adv.isPc98
                title: qsTr("PC-98 compatibility overrides")

                Repeater {
                    model: root.adv.pc98Options

                    delegate: LFormRow {
                        required property var modelData
                        readonly property var optValues: modelData.values || []
                        label: String(modelData.label || "")

                        LComboBox {
                            sourceItem: root.backdropSource
                            Layout.preferredWidth: Theme.space3xl * 5 + Theme.spaceMd
                            model: [qsTr("Core default")].concat(optValues)
                            currentIndex: {
                                var cur = String((root.adv.pc98 || {})[modelData.field] || "")
                                if (cur === "")
                                    return 0
                                var idx = optValues.indexOf(cur)
                                return idx >= 0 ? (idx + 1) : 0
                            }
                            onActivated: function(idx) {
                                root.adv.setPc98Field(
                                    String(modelData.field),
                                    idx <= 0 ? "" : String(optValues[idx - 1])
                                )
                            }
                        }
                    }
                }
            }

            Text {
                Layout.fillWidth: true
                visible: root.adv.isPc98
                text: qsTr(
                    "Leave these at Core default unless a game needs a specific PC-98 model, " +
                    "clock, memory, sound board, or graphics controller."
                )
                font: Theme.footnote
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            // 启动命令与脚本
            LFormSection {
                Layout.fillWidth: true
                title: qsTr("Launch")

                LFormRow {
                    label: qsTr("Pre-Launch Command:")
                    LTextField {
                        id: preArgsField
                        objectName: "advPreLaunchArgsField"
                        Layout.preferredWidth: Theme.space3xl * 4
                        onTextEdited: {
                            root.adv.preLaunchArgs = text
                            root.adv.textEdited()
                        }
                        onEditingFinished: root.adv.editingFinished()
                    }
                }

                LFormRow {
                    label: qsTr("Game Arguments:")
                    LTextField {
                        id: argsField
                        objectName: "advArgumentsField"
                        Layout.preferredWidth: Theme.space3xl * 4
                        onTextEdited: {
                            root.adv.arguments = text
                            root.adv.textEdited()
                        }
                        onEditingFinished: root.adv.editingFinished()
                    }
                }

                LFormRow {
                    label: qsTr("Pre-Launch Script:")
                    LTextField {
                        id: preScriptField
                        objectName: "advPreScriptField"
                        Layout.preferredWidth: Theme.space3xl * 4 + Theme.spaceMd
                        onTextEdited: {
                            root.adv.preLaunchScript = text
                            root.adv.textEdited()
                        }
                        onEditingFinished: root.adv.editingFinished()
                    }
                    LIconButton {
                        iconName: "folder"
                        tooltipText: qsTr("Select Script File")
                        onClicked: {
                            preScriptDialog.currentFolder = GameEditor.folderUrlFor(root.adv.preLaunchScript || GameEditor.path)
                            preScriptDialog.open()
                        }
                    }
                }

                LFormRow {
                    label: qsTr("Wait for game")
                    description: qsTr("Wait for game to open before executing script")
                    LSwitch {
                        checked: root.adv.preLaunchScriptWait
                        onToggled: root.adv.preLaunchScriptWait = checked
                    }
                }

                LFormRow {
                    label: qsTr("Exit Script:")
                    LTextField {
                        id: exitScriptField
                        objectName: "advExitScriptField"
                        Layout.preferredWidth: Theme.space3xl * 4 + Theme.spaceMd
                        onTextEdited: {
                            root.adv.exitScript = text
                            root.adv.textEdited()
                        }
                        onEditingFinished: root.adv.editingFinished()
                    }
                    LIconButton {
                        iconName: "folder"
                        tooltipText: qsTr("Select Script File")
                        onClicked: {
                            exitScriptDialog.currentFolder = GameEditor.folderUrlFor(root.adv.exitScript || GameEditor.path)
                            exitScriptDialog.open()
                        }
                    }
                }
            }

            // 计时自动启动覆盖
            LFormSection {
                Layout.fillWidth: true
                visible: root.adv.timetrackingEnabled
                title: qsTr("Time Tracking Auto Start:")

                LFormRow {
                    label: qsTr("Use global setting")
                    LSwitch {
                        checked: root.adv.autostartUseGlobal
                        onToggled: root.adv.autostartUseGlobal = checked
                    }
                }

                LFormRow {
                    label: qsTr("Auto Start")
                    description: qsTr("Automatically start time tracking when this game launches")
                    LSwitch {
                        enabled: !root.adv.autostartUseGlobal
                        checked: root.adv.autostart
                        onToggled: root.adv.autostart = checked
                    }
                }
            }

            // 注册表键管理
            LFormSection {
                Layout.fillWidth: true
                visible: root.adv.registryVisible
                title: qsTr("Registry Path:")

                LFormRow {
                    label: qsTr("Key")
                    LTextField {
                        id: registryPathField
                        objectName: "advRegistryPathField"
                        Layout.preferredWidth: Theme.space3xl * 7 + Theme.spaceSm
                        placeholderText: "HKLM\\Software\\Key\\Rewrite_PLUS"
                        onTextEdited: {
                            root.adv.registryPath = text
                            root.adv.textEdited()
                        }
                        onEditingFinished: root.adv.editingFinished()
                    }
                }

                LFormRow {
                    label: qsTr("Actions")
                    LButton {
                        objectName: "advAutoDetectRegistryButton"
                        variant: "bordered"
                        text: qsTr("Auto-detect")
                        onClicked: root.adv.detectRegistry()
                    }
                    LButton {
                        objectName: "advCopyRegistryButton"
                        variant: "bordered"
                        text: qsTr("Copy to...")
                        onClicked: {
                            if (root.adv.registryPath.trim() === "" || root.adv.registryCopyTargets.length === 0) {
                                root.adv.copyRegistry("")
                            } else {
                                copyRegistryDialog.open()
                            }
                        }
                    }
                }

                LFormRow {
                    visible: (root.adv.registryAlternatives || []).length > 0
                    label: qsTr("Other possible keys:")
                    description: (root.adv.registryAlternatives || []).join("\n")
                }
            }

            // 网络隔离
            LFormSection {
                Layout.fillWidth: true
                visible: root.adv.networkVisible
                title: qsTr("Disable Network:")

                LFormRow {
                    label: qsTr("Disable Network:")
                    description: qsTr(
                        "Prevents this game from accessing the network. Requires the Flatpak " +
                        "build of VN Manager or Firejail installed on the system."
                    )
                    LSwitch {
                        objectName: "advDisableNetworkSwitch"
                        enabled: root.adv.networkAvailable
                        checked: root.adv.disableNetwork
                        onToggled: root.adv.disableNetwork = checked
                    }
                }
            }
        }
    }

    LDialog {
        id: copyRegistryDialog
        objectName: "copyRegistryDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Theme.space3xl * 12
        title: qsTr("Copy Registry Data to Prefix")

        ColumnLayout {
            width: copyRegistryDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                text: qsTr("Target prefix:")
                font: Theme.body
                color: Theme.label
            }

            LComboBox {
                id: targetPrefixCombo
                sourceItem: root.backdropSource
                Layout.fillWidth: true
                model: root.adv.registryCopyTargets
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm
                Item { Layout.fillWidth: true }
                LButton {
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: copyRegistryDialog.reject()
                }
                LButton {
                    variant: "prominent"
                    text: qsTr("OK")
                    enabled: targetPrefixCombo.currentText !== ""
                    onClicked: {
                        copyRegistryDialog.accept()
                        root.adv.copyRegistry(targetPrefixCombo.currentText)
                    }
                }
            }
        }
    }

    FileDialog {
        id: preScriptDialog
        title: qsTr("Select Script File")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("All Files (*)"), qsTr("Shell Scripts (*.sh)")]
        onAccepted: root.adv.setScriptFromUrl("preLaunchScript", selectedFile.toString())
    }

    FileDialog {
        id: exitScriptDialog
        title: qsTr("Select Script File")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("All Files (*)"), qsTr("Shell Scripts (*.sh)")]
        onAccepted: root.adv.setScriptFromUrl("exitScript", selectedFile.toString())
    }
}
