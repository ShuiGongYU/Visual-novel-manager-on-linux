import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "../../dialogs"

// 游戏库目录设置：管理常驻导入源、移动硬盘挂载状态、扫描规则、排除路径与扫描报告
SettingsPageBase {
    id: root
    objectName: "librarySourcesSettingsPage"

    property string _pendingRemoveId: ""
    property string _pendingRemoveName: ""

    property string _editSourceId: ""
    property string _editName: ""
    property string _editPath: ""
    property string _editDefaultPrefix: ""
    property bool _editScanSubfolders: true
    property bool _editAutoScanOnStart: false
    property bool _editSaveLocalMeta: true
    property bool _editRemovable: false
    property string _editShouldContain: ""
    property string _editMustContain: ""
    property var _editDontScanPaths: []

    function _findPrefixIndex(list, name) {
        if (!list || !name)
            return -1
        for (var i = 0; i < list.length; i++) {
            if (String(list[i].name) === String(name))
                return i
        }
        return -1
    }

    function _openEditSheet(src) {
        _editSourceId = src.sourceId
        _editName = src.name
        _editPath = src.path
        _editDefaultPrefix = src.defaultPrefix
        _editScanSubfolders = src.scanSubfolders
        _editAutoScanOnStart = src.autoScanOnStart
        _editSaveLocalMeta = src.saveLocalMeta
        _editRemovable = src.removable
        _editShouldContain = (src.shouldContain || []).join(", ")
        _editMustContain = (src.mustContain || []).join(", ")
        _editDontScanPaths = src.dontScanPaths || []

        editNameField.text = _editName
        editShouldField.text = _editShouldContain
        editMustField.text = _editMustContain
        editSourceSheet.open()
    }

    Component.onCompleted: LibrarySources.refresh()

    Connections {
        target: LibrarySources

        function onSourcesChanged() {
            if (editSourceSheet.opened && root._editSourceId !== "")
                root._editDontScanPaths = LibrarySources.dontScanPathsFor(root._editSourceId)
        }
    }

    // 顶部操作区
    LCard {
        width: parent.width

        RowLayout {
            width: parent.width
            spacing: Theme.spaceMd

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceXs

                Text {
                    Layout.fillWidth: true
                    text: qsTr("Persistent Library Folders")
                    font: Theme.headline
                    color: Theme.label
                }

                Text {
                    Layout.fillWidth: true
                    text: qsTr("Add folders containing your visual novels. Supports removable drives, excluded subfolders, and automatic startup scanning.")
                    font: Theme.footnote
                    color: Theme.secondaryLabel
                    wrapMode: Text.WordWrap
                }
            }

            LButton {
                objectName: "addLibrarySourceButton"
                variant: "prominent"
                iconName: "plus"
                text: qsTr("Add Folder")
                onClicked: addSourceDialog.open()
            }

            LButton {
                objectName: "scanStartupSourcesButton"
                variant: "bordered"
                iconName: "refresh-cw"
                enabled: !LibrarySources.scanning && LibrarySources.count > 0
                text: qsTr("Startup Scan")
                onClicked: LibrarySources.scanStartupSources()
            }

            LButton {
                objectName: "openLatestReportButton"
                variant: "bordered"
                text: qsTr("Last Report")
                onClicked: ScanResult.openLatest()
            }
        }
    }

    // 扫描进度提示条
    LCard {
        objectName: "sourceScanProgressCard"
        width: parent.width
        visible: LibrarySources.scanning

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceSm

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                Text {
                    Layout.fillWidth: true
                    text: LibrarySources.scanProgressText !== ""
                        ? qsTr("Scanning: %1").arg(LibrarySources.scanProgressText)
                        : qsTr("Scanning library sources...")
                    font: Theme.callout
                    color: Theme.label
                    elide: Text.ElideMiddle
                }

                Text {
                    visible: LibrarySources.scanProgressTotal > 0
                    text: qsTr("%1 / %2").arg(LibrarySources.scanProgressCurrent).arg(LibrarySources.scanProgressTotal)
                    font: Theme.numeric
                    color: Theme.secondaryLabel
                }

                LButton {
                    objectName: "cancelSourceScanButton"
                    variant: "bordered"
                    destructive: true
                    text: qsTr("Cancel")
                    onClicked: LibrarySources.cancelScan()
                }
            }

            LProgressBar {
                Layout.fillWidth: true
                indeterminate: LibrarySources.scanProgressTotal <= 0
                from: 0
                to: Math.max(1, LibrarySources.scanProgressTotal)
                value: LibrarySources.scanProgressCurrent
            }
        }
    }

    // 空态卡片
    LCard {
        objectName: "emptySourcesCard"
        width: parent.width
        visible: LibrarySources.count === 0

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceMd

            LIcon {
                Layout.alignment: Qt.AlignHCenter
                name: "folder"
                size: Theme.iconLg + Theme.spaceSm
                color: Theme.tertiaryLabel
            }

            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                text: qsTr("No Library Sources Added")
                font: Theme.title3
                color: Theme.label
            }

            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                text: qsTr("Add a folder or external drive to scan for games automatically or on demand.")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }
        }
    }

    // 常驻目录列表
    Column {
        width: parent.width
        visible: LibrarySources.count > 0
        spacing: Theme.spaceMd

        Repeater {
            id: sourcesRepeater
            model: LibrarySources.sources

            delegate: LCard {
                id: sourceCard
                required property string sourceId
                required property string name
                required property string path
                required property bool scanSubfolders
                required property var mustContain
                required property var shouldContain
                required property var dontScanPaths
                required property string defaultPrefix
                required property bool autoScanOnStart
                required property bool saveLocalMeta
                required property bool removable
                required property string lastScanned
                required property bool mounted

                width: parent ? parent.width : 0

                ColumnLayout {
                    width: parent.width
                    spacing: Theme.spaceSm

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceSm

                        LIcon {
                            name: sourceCard.removable ? "hard-drive" : "folder"
                            size: Theme.iconMd
                            color: sourceCard.mounted ? Theme.accent : Theme.secondaryLabel
                        }

                        Text {
                            Layout.fillWidth: true
                            text: sourceCard.name
                            font: Theme.headline
                            color: Theme.label
                            elide: Text.ElideRight
                        }

                        LBadge {
                            objectName: "sourceMountBadge"
                            text: sourceCard.mounted ? qsTr("Mounted") : qsTr("Unmounted")
                            variant: sourceCard.mounted ? "success" : "warning"
                        }

                        LBadge {
                            visible: sourceCard.removable
                            text: qsTr("Removable")
                            variant: "neutral"
                        }

                        LBadge {
                            visible: sourceCard.autoScanOnStart
                            text: qsTr("Auto-scan")
                            variant: "accent"
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: sourceCard.path
                        font: Theme.callout
                        color: Theme.secondaryLabel
                        wrapMode: Text.WrapAnywhere
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceLg

                        Text {
                            text: qsTr("Default Prefix: %1").arg(
                                sourceCard.defaultPrefix !== "" ? sourceCard.defaultPrefix : qsTr("None")
                            )
                            font: Theme.footnote
                            color: Theme.secondaryLabel
                        }

                        Text {
                            text: qsTr("Last Scanned: %1").arg(
                                sourceCard.lastScanned !== "" ? sourceCard.lastScanned : qsTr("Never")
                            )
                            font: Theme.footnote
                            color: Theme.secondaryLabel
                        }

                        Text {
                            visible: sourceCard.dontScanPaths && sourceCard.dontScanPaths.length > 0
                            text: qsTr("Excluded: %1").arg(sourceCard.dontScanPaths ? sourceCard.dontScanPaths.length : 0)
                            font: Theme.footnote
                            color: Theme.secondaryLabel
                        }

                        Item { Layout.fillWidth: true }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceSm

                        LButton {
                            objectName: "previewScanSourceButton"
                            variant: "bordered"
                            enabled: sourceCard.mounted && !LibrarySources.scanning
                            text: qsTr("Preview Scan")
                            onClicked: LibrarySources.scanSource(sourceCard.sourceId, false)
                        }

                        LButton {
                            objectName: "quickScanSourceButton"
                            variant: "bordered"
                            enabled: sourceCard.mounted && !LibrarySources.scanning
                            text: qsTr("Quick Scan")
                            onClicked: LibrarySources.scanSource(sourceCard.sourceId, true)
                        }

                        LButton {
                            objectName: "sourceReportButton"
                            variant: "plain"
                            text: qsTr("Scan Report")
                            onClicked: ScanResult.openForSource(sourceCard.sourceId)
                        }

                        Item { Layout.fillWidth: true }

                        LIconButton {
                            objectName: "editSourceButton"
                            iconName: "pencil"
                            tooltipText: qsTr("Edit Source")
                            onClicked: root._openEditSheet(sourceCard)
                        }

                        LIconButton {
                            objectName: "removeSourceButton"
                            iconName: "trash-2"
                            tooltipText: qsTr("Remove Source")
                            onClicked: {
                                root._pendingRemoveId = sourceCard.sourceId
                                root._pendingRemoveName = sourceCard.name
                                removeSourceDialog.ask(
                                    qsTr("Remove Library Source"),
                                    qsTr("Remove '%1' from library sources? Imported games will remain in your library.").arg(sourceCard.name)
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    // 编辑导入源面板
    LSheet {
        id: editSourceSheet
        objectName: "editSourceSheet"
        parent: root.dialogParent
        sourceItem: root.backdropSource
        title: qsTr("Edit Library Source")
        sheetWidth: Math.min(
            Theme.space3xl * 20,
            root.dialogParent ? root.dialogParent.width - Theme.space2xl * 2 : Theme.space3xl * 20
        )

        Flickable {
            id: editScroll
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(Theme.space3xl * 12, editFormCol.implicitHeight)
            clip: true
            contentWidth: width
            contentHeight: editFormCol.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: LScrollBar {}

            ColumnLayout {
                id: editFormCol
                width: editScroll.width
                spacing: Theme.spaceLg

                LFormSection {
                    Layout.fillWidth: true
                    title: qsTr("Source Settings")

                    LFormRow {
                        label: qsTr("Name")
                        LTextField {
                            id: editNameField
                            objectName: "editSourceNameField"
                            Layout.preferredWidth: Theme.space3xl * 10
                            onTextEdited: root._editName = text
                        }
                    }

                    LFormRow {
                        label: qsTr("Folder")
                        Text {
                            Layout.fillWidth: true
                            Layout.maximumWidth: Theme.space3xl * 10
                            text: root._editPath
                            font: Theme.footnote
                            color: Theme.secondaryLabel
                            wrapMode: Text.WrapAnywhere
                            horizontalAlignment: Text.AlignRight
                        }
                    }

                    LFormRow {
                        label: qsTr("Default Prefix")
                        LComboBox {
                            id: editPrefixCombo
                            objectName: "editSourcePrefixCombo"
                            Layout.preferredWidth: Theme.space3xl * 7 + Theme.spaceSm
                            sourceItem: root.backdropSource
                            model: LibrarySources.availablePrefixes
                            textRole: "name"
                            valueRole: "name"
                            currentIndex: root._findPrefixIndex(LibrarySources.availablePrefixes, root._editDefaultPrefix)
                            displayText: currentIndex >= 0 ? currentText : qsTr("None")
                            onActivated: root._editDefaultPrefix = String(currentValue)
                        }
                        LIconButton {
                            visible: root._editDefaultPrefix !== ""
                            iconName: "x"
                            tooltipText: qsTr("Clear default Prefix")
                            onClicked: root._editDefaultPrefix = ""
                        }
                    }

                    LFormRow {
                        label: qsTr("Scan subfolders recursively")
                        LSwitch {
                            checked: root._editScanSubfolders
                            onToggled: root._editScanSubfolders = checked
                        }
                    }

                    LFormRow {
                        label: qsTr("Auto-scan on startup")
                        LSwitch {
                            checked: root._editAutoScanOnStart
                            onToggled: root._editAutoScanOnStart = checked
                        }
                    }

                    LFormRow {
                        label: qsTr("Save .vnmanager/meta.json")
                        LSwitch {
                            checked: root._editSaveLocalMeta
                            onToggled: root._editSaveLocalMeta = checked
                        }
                    }

                    LFormRow {
                        label: qsTr("Removable drive")
                        LSwitch {
                            checked: root._editRemovable
                            onToggled: root._editRemovable = checked
                        }
                    }
                }

                LFormSection {
                    Layout.fillWidth: true
                    title: qsTr("Detection Rules")

                    LFormRow {
                        label: qsTr("Should contain")
                        description: qsTr("Any matching extension or filename (comma-separated)")
                        LTextField {
                            id: editShouldField
                            Layout.preferredWidth: Theme.space3xl * 8
                            placeholderText: ".exe, .sh, .appimage"
                            onTextEdited: root._editShouldContain = text
                        }
                    }

                    LFormRow {
                        label: qsTr("Must contain")
                        description: qsTr("All patterns must be present (comma-separated)")
                        LTextField {
                            id: editMustField
                            Layout.preferredWidth: Theme.space3xl * 8
                            placeholderText: qsTr("Optional")
                            onTextEdited: root._editMustContain = text
                        }
                    }
                }

                LFormSection {
                    Layout.fillWidth: true
                    title: qsTr("Excluded Paths")

                    LFormRow {
                        label: qsTr("Ignore subfolders during scan")
                        LButton {
                            objectName: "addExcludedPathButton"
                            variant: "bordered"
                            iconName: "plus"
                            text: qsTr("Add Excluded Folder")
                            onClicked: {
                                if (root._editPath !== "")
                                    addExcludeDialog.currentFolder = "file://" + root._editPath
                                addExcludeDialog.open()
                            }
                        }
                    }

                    Repeater {
                        model: root._editDontScanPaths

                        delegate: LFormRow {
                            required property string modelData
                            label: modelData
                            LIconButton {
                                iconName: "trash-2"
                                tooltipText: qsTr("Remove excluded path")
                                onClicked: LibrarySources.removeDontScanPath(root._editSourceId, modelData)
                            }
                        }
                    }
                }
            }
        }

        footerData: [
            Item { Layout.fillWidth: true },
            LButton {
                variant: "bordered"
                text: qsTr("Cancel")
                onClicked: editSourceSheet.close()
            },
            LButton {
                objectName: "saveSourceEditButton"
                variant: "prominent"
                text: qsTr("Save")
                onClicked: {
                    if (LibrarySources.updateSource(
                        root._editSourceId,
                        editNameField.text,
                        root._editDefaultPrefix,
                        root._editScanSubfolders,
                        root._editAutoScanOnStart,
                        root._editSaveLocalMeta,
                        root._editRemovable,
                        editShouldField.text,
                        editMustField.text
                    )) {
                        editSourceSheet.close()
                    }
                }
            }
        ]
    }

    FolderDialog {
        id: addSourceDialog
        title: qsTr("Select Library Folder")
        onAccepted: LibrarySources.addSource(selectedFolder.toString())
    }

    FolderDialog {
        id: addExcludeDialog
        title: qsTr("Select Folder to Exclude")
        onAccepted: LibrarySources.addDontScanPath(root._editSourceId, root.urlToPath(selectedFolder))
    }

    ConfirmDialog {
        id: removeSourceDialog
        objectName: "removeSourceConfirmDialog"
        parent: root.dialogParent
        backgroundItem: root.dialogBackground
        sourceItem: root.backdropSource
        confirmText: qsTr("Remove")
        destructive: true
        onConfirmed: LibrarySources.removeSource(root._pendingRemoveId)
    }
}
