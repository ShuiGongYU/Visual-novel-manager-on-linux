import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 模拟器设置：各平台启动路径与参数，以及 PC-98（NP2kai）专属选项
SettingsPageBase {
    id: root
    objectName: "emulationSettingsPage"

    readonly property string _group: "emulation_management."
    readonly property bool _useBundled: AppSettings.isFlatpak && Boolean(root.v(_group + "pc98_use_bundled"))
    property string _browseKey: ""

    function _set(key, value) {
        AppSettings.setValue(_group + key, value)
    }

    function _browseFile(key, title, filters) {
        _browseKey = key
        fileDialog.title = title
        fileDialog.nameFilters = filters
        fileDialog.open()
    }

    component EmulatorSection: LFormSection {
        id: section

        property string pathKey: ""
        property string configKey: ""
        property string pathPlaceholder: ""

        LFormRow {
            label: qsTr("Path or Command")
            PathField {
                fieldObjectName: section.pathKey + "Field"
                text: String(root.v(root._group + section.pathKey))
                placeholderText: section.pathPlaceholder
                onCommitted: function(value) { root._set(section.pathKey, value) }
                onBrowseRequested: root._browseFile(
                    section.pathKey, qsTr("Select Emulator Executable"),
                    [qsTr("Executables (*.AppImage)"), qsTr("All Files (*)")]
                )
            }
        }

        LFormRow {
            label: qsTr("Config")
            LTextField {
                objectName: section.configKey + "Field"
                Layout.preferredWidth: Theme.space3xl * 13 + Theme.spaceSm
                text: String(root.v(root._group + section.configKey))
                placeholderText: qsTr("-fullscreen -batch")
                onEditingFinished: {
                    if (text !== String(root.v(root._group + section.configKey)))
                        root._set(section.configKey, text)
                }
            }
        }
    }

    Text {
        width: parent.width
        leftPadding: Theme.spaceMd
        rightPadding: Theme.spaceMd
        text: qsTr("Once an emulator is enabled a new virtual prefix with the platform name will be added to the sidebar.")
        font: Theme.footnote
        color: Theme.secondaryLabel
        wrapMode: Text.WordWrap
    }

    EmulatorSection {
        width: parent.width
        title: qsTr("PSX")
        pathKey: "psx_path"
        configKey: "psx_config"
        pathPlaceholder: qsTr("/path/to/duckstation.AppImage or duckstation-qt")
    }

    EmulatorSection {
        width: parent.width
        title: qsTr("PS2")
        pathKey: "ps2_path"
        configKey: "ps2_config"
        pathPlaceholder: qsTr("/path/to/pcsx2.AppImage or pcsx2-qt")
    }

    EmulatorSection {
        width: parent.width
        title: qsTr("PS3")
        pathKey: "ps3_path"
        configKey: "ps3_config"
        pathPlaceholder: qsTr("/path/to/rpcs3.AppImage or rpcs3")
    }

    EmulatorSection {
        width: parent.width
        title: qsTr("PSP")
        pathKey: "psp_path"
        configKey: "psp_config"
        pathPlaceholder: qsTr("/path/to/emulator.AppImage or process")
    }

    EmulatorSection {
        width: parent.width
        title: qsTr("Switch")
        pathKey: "switch_path"
        configKey: "switch_config"
        pathPlaceholder: qsTr("/path/to/emulator.AppImage or process")
    }

    Column {
        width: parent.width
        spacing: Theme.spaceSm

        LFormSection {
            width: parent.width
            title: qsTr("PC-98 (NP2kai)")

            LFormRow {
                label: qsTr("Use the flatpak bundled RetroArch and NP2kai core")
                enabled: AppSettings.isFlatpak
                LSwitch {
                    objectName: "pc98BundledSwitch"
                    checked: root._useBundled
                    onToggled: root._set("pc98_use_bundled", checked)
                }
            }

            LFormRow {
                label: qsTr("Custom RetroArch")
                enabled: !root._useBundled
                PathField {
                    fieldObjectName: "pc98PathField"
                    text: String(root.v(root._group + "pc98_path"))
                    placeholderText: qsTr("/path/to/retroarch or retroarch")
                    onCommitted: function(value) { root._set("pc98_path", value) }
                    onBrowseRequested: root._browseFile(
                        "pc98_path", qsTr("Select Emulator Executable"),
                        [qsTr("Executables (*.AppImage)"), qsTr("All Files (*)")]
                    )
                }
            }

            LFormRow {
                label: qsTr("Custom NP2kai core")
                enabled: !root._useBundled
                PathField {
                    fieldObjectName: "pc98CoreField"
                    text: String(root.v(root._group + "pc98_core_path"))
                    placeholderText: qsTr("/path/to/np2kai_libretro.so")
                    onCommitted: function(value) { root._set("pc98_core_path", value) }
                    onBrowseRequested: root._browseFile(
                        "pc98_core_path", qsTr("Select NP2kai Core"),
                        [qsTr("Libretro cores (*.so)"), qsTr("All Files (*)")]
                    )
                }
            }

            LFormRow {
                label: qsTr("BIOS/font system folder")
                PathField {
                    fieldObjectName: "pc98SystemField"
                    text: String(root.v(root._group + "pc98_system_path"))
                    placeholderText: qsTr("Select the folder containing NP2kai BIOS/font files")
                    onCommitted: function(value) { root._set("pc98_system_path", value) }
                    onBrowseRequested: {
                        root._browseKey = "pc98_system_path"
                        folderDialog.currentFolder = "file://" + String(root.v(root._group + "pc98_system_path"))
                        folderDialog.open()
                    }
                }
            }

            LFormRow {
                label: qsTr("Extra arguments")
                LTextField {
                    objectName: "pc98ConfigField"
                    Layout.preferredWidth: Theme.space3xl * 13 + Theme.spaceSm
                    text: String(root.v(root._group + "pc98_config"))
                    placeholderText: qsTr("Optional extra RetroArch arguments")
                    onEditingFinished: {
                        if (text !== String(root.v(root._group + "pc98_config")))
                            root._set("pc98_config", text)
                    }
                }
            }
        }

        Text {
            width: parent.width
            leftPadding: Theme.spaceMd
            rightPadding: Theme.spaceMd
            text: qsTr("The flatpak build includes a small RetroArch frontend, NP2kai core, and a freely distributable japanese font. For the better compatatibility include your own bios and font files in the configured folder below. Multi disk games can use an UTF-8 .m3u playlist. Press F12 for NP2kai's menu. Press F1 for retroarch menu.")
            font: Theme.footnote
            color: Theme.secondaryLabel
            wrapMode: Text.WordWrap
        }
    }

    FileDialog {
        id: fileDialog
        fileMode: FileDialog.OpenFile
        onAccepted: root._set(root._browseKey, root.urlToPath(selectedFile))
    }

    FolderDialog {
        id: folderDialog
        title: qsTr("Select PC-98 BIOS/font Folder")
        onAccepted: root._set(root._browseKey, root.urlToPath(selectedFolder))
    }
}
