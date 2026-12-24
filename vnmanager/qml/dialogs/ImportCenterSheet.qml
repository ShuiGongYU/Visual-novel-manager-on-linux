import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 简化版游戏导入弹窗：扫描文件夹 / 手动添加 -> 勾选 -> 统一选择容器 -> 后台导入
LSheet {
    id: root
    objectName: "importCenterSheet"

    title: qsTr("Import Games")
    sheetWidth: Math.min(Theme.space3xl * 22, parent ? parent.width - Theme.space2xl * 2 : Theme.space3xl * 22)
    closeOnEscape: true
    closable: true

    function _findPrefixIndex(list, name) {
        if (!list || !name)
            return -1
        for (var i = 0; i < list.length; i++) {
            if (String(list[i].name) === String(name))
                return i
        }
        return -1
    }

    function openLibraryPicker() {
        addLibraryFolderDialog.open()
    }

    onClosed: {
        if (ImportCenter.opened)
            ImportCenter.close()
    }

    Connections {
        target: ImportCenter

        function onFolderPickerRequested() {
            adHocFolderDialog.open()
        }

        function onOpenedChanged() {
            if (ImportCenter.opened && !root.opened)
                root.open()
            else if (!ImportCenter.opened && root.opened)
                root.close()
        }
    }

    // 顶部操作条：扫描文件夹 + 全选
    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.spaceSm

        LButton {
            objectName: "scanAdHocFolderButton"
            variant: "bordered"
            iconName: "folder"
            enabled: !ImportCenter.scanning
            text: qsTr("Scan Folder...")
            onClicked: adHocFolderDialog.open()
        }

        LCheckBox {
            id: selectAllCheck
            objectName: "batchSelectAllCheckBox"
            enabled: ImportCenter.batchSelectableCount > 0
            text: qsTr("Select All")
            tristate: true
            checkState: {
                if (ImportCenter.batchSelectedCount === 0)
                    return Qt.Unchecked
                if (ImportCenter.batchSelectableCount > 0 && ImportCenter.batchSelectedCount === ImportCenter.batchSelectableCount)
                    return Qt.Checked
                return Qt.PartiallyChecked
            }
            onClicked: ImportCenter.selectAllBatch(ImportCenter.batchSelectedCount < ImportCenter.batchSelectableCount)
        }

        Item { Layout.fillWidth: true }

        Text {
            objectName: "batchSelectedCountText"
            text: qsTr("%1 selected").arg(ImportCenter.batchSelectedCount)
            font: Theme.footnote
            color: Theme.secondaryLabel
        }
    }

    Text {
        Layout.fillWidth: true
        visible: ImportCenter.batchFolderPath !== ""
        text: qsTr("Folder: %1").arg(ImportCenter.batchFolderPath)
        font: Theme.footnote
        color: Theme.secondaryLabel
        elide: Text.ElideMiddle
    }

    // 后台扫描进度
    ColumnLayout {
        id: adhocScanProgressPanel
        objectName: "adhocScanProgressPanel"
        Layout.fillWidth: true
        visible: ImportCenter.scanning || adhocScanOpacity.value > 0.01
        opacity: adhocScanOpacity.value
        spacing: Theme.spaceXs

        SpringValue {
            id: adhocScanOpacity
            preset: Motion.fade
            target: ImportCenter.scanning ? 1 : 0
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceSm

            LProgressBar {
                Layout.fillWidth: true
                indeterminate: true
            }

            Text {
                text: qsTr("Dirs: %1").arg(ImportCenter.scanVisitedDirs)
                font: Theme.numeric
                color: Theme.secondaryLabel
            }

            Text {
                text: qsTr("Found: %1").arg(ImportCenter.scanFoundCount)
                font: Theme.numeric
                color: Theme.secondaryLabel
            }

            Text {
                text: qsTr("%1s").arg(ImportCenter.scanElapsedSeconds)
                font: Theme.numeric
                color: Theme.secondaryLabel
            }

            LButton {
                objectName: "cancelAdHocScanButton"
                variant: "plain"
                destructive: true
                text: qsTr("Cancel")
                onClicked: ImportCenter.cancelAdHocScan()
            }
        }

        Text {
            Layout.fillWidth: true
            visible: ImportCenter.scanCurrentDir !== ""
            text: ImportCenter.scanCurrentDir
            font: Theme.footnote
            color: Theme.tertiaryLabel
            elide: Text.ElideMiddle
        }
    }

    // 错误提示横幅
    Rectangle {
        Layout.fillWidth: true
        visible: ImportCenter.errorText !== ""
        implicitHeight: errText.implicitHeight + Theme.spaceSm * 2
        radius: Theme.radiusControl
        color: Theme.dangerSubtle

        Text {
            id: errText
            objectName: "importCenterErrorText"
            anchors.fill: parent
            anchors.margins: Theme.spaceSm
            text: ImportCenter.errorText
            font: Theme.callout
            color: Theme.danger
            wrapMode: Text.WordWrap
        }
    }

    // 候选列表
    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.space3xl * 10
        radius: Theme.radiusCard
        color: Theme.detailSectionBg
        border.width: Theme.borderWidth
        border.color: Theme.separator
        clip: true

        ListView {
            id: candidateListView
            // 避免隐形高亮项空转重绘
            highlightResizeDuration: 0
            objectName: "batchCandidateList"
            anchors.fill: parent
            anchors.margins: Theme.spaceXs
            clip: true
            spacing: Theme.spaceXs
            model: ImportCenter.batchCandidates
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: LScrollBar {}

            delegate: Rectangle {
                required property int index
                required property bool selected
                required property string cleanName
                required property string rootDir
                required property string executablePath
                required property bool inLibrary

                width: candidateListView.width - Theme.spaceSm
                height: rowLayout.implicitHeight + Theme.spaceSm * 2
                radius: Theme.radiusControl
                color: selected && !inLibrary ? Theme.accentSubtle : "transparent"
                opacity: inLibrary ? 0.45 : 1.0

                RowLayout {
                    id: rowLayout
                    anchors.fill: parent
                    anchors.margins: Theme.spaceSm
                    spacing: Theme.spaceSm

                    LCheckBox {
                        objectName: "candidateCheckBox_" + index
                        checked: selected
                        enabled: !inLibrary
                        onClicked: ImportCenter.setBatchItemSelected(index, checked)
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceXs / 2

                        Text {
                            Layout.fillWidth: true
                            text: cleanName
                            font: Theme.headline
                            color: inLibrary ? Theme.tertiaryLabel : Theme.label
                            elide: Text.ElideRight
                        }

                        Text {
                            Layout.fillWidth: true
                            text: executablePath !== "" ? executablePath : rootDir
                            font: Theme.footnote
                            color: Theme.secondaryLabel
                            elide: Text.ElideMiddle
                        }
                    }
                }
            }
        }

        ColumnLayout {
            anchors.centerIn: parent
            visible: ImportCenter.batchCount === 0 && !ImportCenter.scanning
            spacing: Theme.spaceSm

            LIcon {
                Layout.alignment: Qt.AlignHCenter
                name: "folder"
                size: Theme.iconLg
                color: Theme.tertiaryLabel
            }

            Text {
                Layout.alignment: Qt.AlignHCenter
                text: qsTr("Scan a folder or use Manual Add below to choose games.")
                font: Theme.callout
                color: Theme.secondaryLabel
            }
        }
    }

    // 底部容器选择
    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.spaceSm

        Text {
            text: qsTr("Container")
            font: Theme.body
            color: Theme.label
        }

        LComboBox {
            id: containerCombo
            objectName: "batchDefaultPrefixCombo"
            Layout.fillWidth: true
            sourceItem: root.sourceItem
            model: ImportCenter.availablePrefixes
            textRole: "name"
            valueRole: "name"
            currentIndex: root._findPrefixIndex(ImportCenter.availablePrefixes, ImportCenter.batchDefaultPrefix)
            displayText: currentIndex >= 0 ? currentText : qsTr("Select container...")
            onActivated: {
                if (currentValue !== undefined)
                    ImportCenter.batchDefaultPrefix = String(currentValue)
            }
        }

        Text {
            objectName: "containerRequiredHint"
            visible: ImportCenter.batchDefaultPrefix === ""
            text: qsTr("Please select a container")
            font: Theme.footnote
            color: Theme.warning
        }
    }

    footerData: [
        LButton {
            id: manualAddButton
            objectName: "manualAddButton"
            variant: "plain"
            text: qsTr("Manual Add…")
            onClicked: manualAddMenu.toggleAt(manualAddButton, 0, -manualAddMenu.implicitHeight - Theme.spaceSm)
        },
        Item { Layout.fillWidth: true },
        LButton {
            objectName: "cancelImportCenterButton"
            text: qsTr("Cancel")
            onClicked: ImportCenter.close()
        },
        LButton {
            objectName: "startBatchImportButton"
            variant: "prominent"
            enabled: !ImportCenter.scanning && ImportCenter.batchSelectedCount > 0 && ImportCenter.batchDefaultPrefix !== "" && !ImportCenter.importing
            text: ImportCenter.batchSelectedCount > 0
                ? qsTr("Import Selected (%1)").arg(ImportCenter.batchSelectedCount)
                : qsTr("Import Selected")
            onClicked: ImportCenter.startBatchImport()
        }
    ]

    LMenu {
        id: manualAddMenu
        objectName: "manualAddMenu"
        sourceItem: root.sourceItem

        LMenuItem {
            objectName: "manualAddExeItem"
            iconName: "plus"
            text: qsTr("Select Executable…")
            onTriggered: singleExeDialog.open()
        }

        LMenuItem {
            objectName: "manualAddJsonItem"
            iconName: "settings"
            text: qsTr("Select Config (.json)…")
            onTriggered: bundleJsonDialog.open()
        }
    }

    FolderDialog {
        id: adHocFolderDialog
        title: qsTr("Select Game Library Folder")
        onAccepted: ImportCenter.scanAdHocFolder(selectedFolder.toString())
    }

    FolderDialog {
        id: addLibraryFolderDialog
        objectName: "addLibraryFolderDialog"
        // 面板未打开时查不到所属窗口，非原生选择框会弹不出来
        parentWindow: root.parent ? root.parent.Window.window : null
        title: qsTr("Select Game Library Folder")
        onAccepted: ImportCenter.addLibraryAndScan(selectedFolder.toString())
    }

    FileDialog {
        id: singleExeDialog
        title: qsTr("Select Game Executable")
        onAccepted: ImportCenter.addSingleExecutable(selectedFile.toString())
    }

    FileDialog {
        id: bundleJsonDialog
        title: qsTr("Select Game Config (.json)")
        nameFilters: [qsTr("JSON Config (*.json)"), qsTr("All files (*)")]
        onAccepted: ImportCenter.addBundleFile(selectedFile.toString())
    }
}
