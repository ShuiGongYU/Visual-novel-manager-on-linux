import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 统一游戏导入中心面板：目录批量扫描、单游戏回填与配置包/模板导入
LSheet {
    id: root
    objectName: "importCenterSheet"

    readonly property var _tabs: ["folder", "single", "bundle"]

    title: qsTr("Import Games")
    sheetWidth: Math.min(Theme.space3xl * 25, parent ? parent.width - Theme.space2xl * 2 : Theme.space3xl * 25)
    closeOnEscape: !ImportCenter.busy
    closable: !ImportCenter.busy

    function _findPrefixIndex(list, name) {
        if (!list || !name)
            return -1
        for (var i = 0; i < list.length; i++) {
            if (String(list[i].name) === String(name))
                return i
        }
        return -1
    }

    function _findTemplateIndex(list, tplId) {
        if (!list || !tplId)
            return -1
        for (var i = 0; i < list.length; i++) {
            if (String(list[i].id) === String(tplId))
                return i
        }
        return -1
    }

    function _syncFormInputs() {
        if (singleNameField.text !== ImportCenter.name)
            singleNameField.text = ImportCenter.name
        if (singlePathField.text !== ImportCenter.path)
            singlePathField.text = ImportCenter.path
        if (singleVndbField.text !== ImportCenter.vndb)
            singleVndbField.text = ImportCenter.vndb
        if (bundleNameField.text !== ImportCenter.name)
            bundleNameField.text = ImportCenter.name
        if (bundlePathField.text !== ImportCenter.path)
            bundlePathField.text = ImportCenter.path
        if (bundleVndbField.text !== ImportCenter.vndb)
            bundleVndbField.text = ImportCenter.vndb
    }

    onClosed: {
        if (ImportCenter.opened)
            ImportCenter.close()
    }

    Component.onCompleted: _syncFormInputs()

    Connections {
        target: ImportCenter

        function onOpenedChanged() {
            root._syncFormInputs()
            if (ImportCenter.opened && !root.opened)
                root.open()
            else if (!ImportCenter.opened && root.opened)
                root.close()
        }

        function onFormChanged() {
            root._syncFormInputs()
        }
    }

    // 顶部分段模式切换
    LSegmented {
        id: modeSegmented
        objectName: "importModeSegmented"
        Layout.alignment: Qt.AlignHCenter
        enabled: !ImportCenter.busy && !ImportCenter.scanning
        model: [qsTr("Folder Scan"), qsTr("Single Game"), qsTr("Template / JSON")]
        currentIndex: Math.max(0, root._tabs.indexOf(ImportCenter.activeTab))
        onActivated: function(idx) {
            ImportCenter.activeTab = root._tabs[idx]
        }
    }

    // 表单错误横幅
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

    Flickable {
        id: scrollArea
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(Theme.space3xl * 16, contentStack.implicitHeight)
        clip: true
        contentWidth: width
        contentHeight: contentStack.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: LScrollBar {}

        ColumnLayout {
            id: contentStack
            width: scrollArea.width
            spacing: Theme.spaceLg

            // ── 模式 1：目录批量扫描 ──────────────────────────────────
            ColumnLayout {
                id: folderTabCol
                objectName: "folderTabPanel"
                Layout.fillWidth: true
                visible: ImportCenter.activeTab === "folder"
                spacing: Theme.spaceMd

                // 顶部扫描操作条
                LCard {
                    Layout.fillWidth: true

                    ColumnLayout {
                        width: parent.width
                        spacing: Theme.spaceSm

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.spaceSm

                            LButton {
                                objectName: "scanAdHocFolderButton"
                                variant: "bordered"
                                iconName: "folder"
                                enabled: !ImportCenter.busy && !ImportCenter.scanning
                                text: qsTr("Scan Folder...")
                                onClicked: adHocFolderDialog.open()
                            }

                            LComboBox {
                                id: savedSourceCombo
                                objectName: "savedSourceCombo"
                                Layout.fillWidth: true
                                sourceItem: root.sourceItem
                                enabled: LibrarySources.count > 0 && !LibrarySources.scanning && !ImportCenter.busy && !ImportCenter.scanning
                                model: LibrarySources.sources
                                textRole: "name"
                                valueRole: "sourceId"
                                displayText: LibrarySources.count === 0
                                    ? qsTr("No saved library sources")
                                    : (currentIndex >= 0 ? currentText : qsTr("Select saved source..."))
                            }

                            LButton {
                                objectName: "scanSavedSourceButton"
                                variant: "bordered"
                                iconName: "refresh-cw"
                                enabled: LibrarySources.count > 0 && savedSourceCombo.currentIndex >= 0 && !LibrarySources.scanning && !ImportCenter.busy && !ImportCenter.scanning
                                text: qsTr("Scan Source")
                                onClicked: LibrarySources.scanSource(String(savedSourceCombo.currentValue), false)
                            }

                            LButton {
                                objectName: "viewLatestScanReportButton"
                                variant: "plain"
                                text: qsTr("Last Scan Report")
                                onClicked: ScanResult.openLatest()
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

                        RowLayout {
                            Layout.fillWidth: true
                            visible: LibrarySources.scanning
                            spacing: Theme.spaceSm

                            LProgressBar {
                                Layout.fillWidth: true
                                indeterminate: LibrarySources.scanProgressTotal <= 0
                                from: 0
                                to: Math.max(1, LibrarySources.scanProgressTotal)
                                value: LibrarySources.scanProgressCurrent
                            }

                            Text {
                                text: LibrarySources.scanProgressTotal > 0
                                    ? qsTr("%1 / %2").arg(LibrarySources.scanProgressCurrent).arg(LibrarySources.scanProgressTotal)
                                    : qsTr("Scanning...")
                                font: Theme.numeric
                                color: Theme.secondaryLabel
                            }

                            LButton {
                                variant: "plain"
                                destructive: true
                                text: qsTr("Cancel")
                                onClicked: LibrarySources.cancelScan()
                            }
                        }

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
                    }
                }

                // 批量默认 Prefix 与全选控制条
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceSm

                    LCheckBox {
                        id: selectAllCheck
                        objectName: "batchSelectAllCheckBox"
                        enabled: ImportCenter.batchCount > 0 && !ImportCenter.busy
                        text: qsTr("Select All")
                        tristate: true
                        checkState: {
                            if (ImportCenter.batchSelectedCount === 0)
                                return Qt.Unchecked
                            if (ImportCenter.batchCount > 0 && ImportCenter.batchSelectedCount === ImportCenter.batchCount)
                                return Qt.Checked
                            return Qt.PartiallyChecked
                        }
                        onClicked: ImportCenter.selectAllBatch(ImportCenter.batchSelectedCount < ImportCenter.batchCount)
                    }

                    Item { Layout.fillWidth: true }

                    Text {
                        text: qsTr("Default Prefix:")
                        font: Theme.callout
                        color: Theme.secondaryLabel
                    }

                    LComboBox {
                        id: batchDefaultPrefixCombo
                        objectName: "batchDefaultPrefixCombo"
                        Layout.preferredWidth: Theme.space3xl * 6
                        sourceItem: root.sourceItem
                        enabled: !ImportCenter.busy
                        model: ImportCenter.availablePrefixes
                        textRole: "name"
                        valueRole: "name"
                        currentIndex: root._findPrefixIndex(ImportCenter.availablePrefixes, ImportCenter.batchDefaultPrefix)
                        displayText: currentIndex >= 0 ? currentText : qsTr("Select Prefix...")
                        onActivated: ImportCenter.batchDefaultPrefix = String(currentValue)
                    }

                    LButton {
                        objectName: "applyDefaultPrefixButton"
                        variant: "bordered"
                        enabled: ImportCenter.batchCount > 0 && batchDefaultPrefixCombo.currentIndex >= 0 && !ImportCenter.busy
                        text: qsTr("Apply to All")
                        onClicked: ImportCenter.applyBatchDefaultPrefix(String(batchDefaultPrefixCombo.currentValue))
                    }
                }

                // 空态提示
                Rectangle {
                    Layout.fillWidth: true
                    visible: ImportCenter.batchCount === 0 && !ImportCenter.scanning
                    implicitHeight: emptyBatchCol.implicitHeight + Theme.space2xl * 2
                    radius: Theme.radiusCard
                    color: Theme.secondaryFill
                    border.width: Theme.borderWidth
                    border.color: Theme.separator

                    ColumnLayout {
                        id: emptyBatchCol
                        anchors.centerIn: parent
                        width: Math.min(parent.width - Theme.space2xl * 2, Theme.space3xl * 13)
                        spacing: Theme.spaceSm

                        LIcon {
                            Layout.alignment: Qt.AlignHCenter
                            name: "folder"
                            size: Theme.iconLg
                            color: Theme.tertiaryLabel
                        }

                        Text {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: qsTr("No Scan Candidates")
                            font: Theme.headline
                            color: Theme.label
                        }

                        Text {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: qsTr("Choose a folder to scan, run a preview scan from a saved source, or drag and drop game folders directly onto the main window.")
                            font: Theme.callout
                            color: Theme.secondaryLabel
                            wrapMode: Text.WordWrap
                        }
                    }
                }

                // 候选列表
                Rectangle {
                    Layout.fillWidth: true
                    visible: ImportCenter.batchCount > 0
                    implicitHeight: Math.min(Theme.space3xl * 9, Math.max(Theme.space3xl * 4, batchListView.contentHeight + Theme.spaceSm * 2))
                    radius: Theme.radiusCard
                    color: Theme.secondaryFill
                    border.width: Theme.borderWidth
                    border.color: Theme.separator

                    ListView {
                        id: batchListView
                        objectName: "batchCandidatesListView"
                        anchors.fill: parent
                        anchors.margins: Theme.spaceSm
                        clip: true
                        spacing: Theme.spaceSm
                        model: ImportCenter.batchCandidates
                        ScrollBar.vertical: LScrollBar {}

                        delegate: Rectangle {
                            id: candRow
                            required property int index
                            required property bool selected
                            required property string cleanName
                            required property string rootDir
                            required property string executablePath
                            required property var candidateExecutables
                            required property string vndbId
                            required property string prefixName
                            required property bool localMetaLoaded
                            required property string conflictKind
                            required property string conflictGame
                            required property string statusText

                            width: ListView.view ? ListView.view.width : 0
                            implicitHeight: candCol.implicitHeight + Theme.spaceMd * 2
                            radius: Theme.inner(Theme.radiusCard, Theme.spaceXs)
                            color: Theme.contentBackground
                            border.width: Theme.borderWidth
                            border.color: candRow.selected ? Theme.accent : Theme.separator

                            ColumnLayout {
                                id: candCol
                                anchors.fill: parent
                                anchors.margins: Theme.spaceMd
                                spacing: Theme.spaceSm

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Theme.spaceSm

                                    LCheckBox {
                                        checked: candRow.selected
                                        enabled: !ImportCenter.busy
                                        onToggled: ImportCenter.setBatchItemSelected(candRow.index, checked)
                                    }

                                    LTextField {
                                        id: candNameField
                                        Layout.fillWidth: true
                                        enabled: !ImportCenter.busy
                                        text: candRow.cleanName
                                        placeholderText: qsTr("Game name")
                                        onEditingFinished: {
                                            if (text !== candRow.cleanName)
                                                ImportCenter.setBatchItemName(candRow.index, text)
                                        }
                                    }

                                    LBadge {
                                        visible: candRow.localMetaLoaded
                                        text: qsTr(".vnmanager meta")
                                        variant: "accent"
                                    }

                                    LBadge {
                                        text: candRow.statusText
                                        variant: {
                                            if (candRow.conflictKind === "name_only" || candRow.conflictKind === "vndb_exists")
                                                return "warning"
                                            if (candRow.conflictKind === "already_exists")
                                                return "neutral"
                                            return candRow.prefixName !== "" ? "success" : "warning"
                                        }
                                    }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Theme.spaceSm

                                    Text {
                                        Layout.fillWidth: true
                                        visible: !candRow.candidateExecutables || candRow.candidateExecutables.length <= 1
                                        text: candRow.executablePath !== "" ? candRow.executablePath : candRow.rootDir
                                        font: Theme.footnote
                                        color: Theme.secondaryLabel
                                        elide: Text.ElideMiddle
                                    }

                                    LComboBox {
                                        Layout.fillWidth: true
                                        visible: candRow.candidateExecutables && candRow.candidateExecutables.length > 1
                                        sourceItem: root.sourceItem
                                        enabled: !ImportCenter.busy
                                        model: candRow.candidateExecutables
                                        currentIndex: candRow.candidateExecutables
                                            ? Math.max(0, candRow.candidateExecutables.indexOf(candRow.executablePath))
                                            : -1
                                        onActivated: ImportCenter.setBatchItemExecutable(candRow.index, currentText)
                                    }

                                    LComboBox {
                                        Layout.preferredWidth: Theme.space3xl * 6
                                        sourceItem: root.sourceItem
                                        enabled: !ImportCenter.busy
                                        model: ImportCenter.availablePrefixes
                                        textRole: "name"
                                        valueRole: "name"
                                        currentIndex: root._findPrefixIndex(ImportCenter.availablePrefixes, candRow.prefixName)
                                        displayText: currentIndex >= 0 ? currentText : qsTr("Select Prefix...")
                                        onActivated: ImportCenter.setBatchItemPrefix(candRow.index, String(currentValue))
                                    }
                                }
                            }
                        }
                    }
                }

                LFormSection {
                    Layout.fillWidth: true
                    title: qsTr("Import Options")

                    LFormRow {
                        label: qsTr("Auto-fetch metadata & cover")
                        LSwitch {
                            enabled: !ImportCenter.busy
                            checked: ImportCenter.autoFetchMetadata
                            onToggled: ImportCenter.autoFetchMetadata = checked
                        }
                    }

                    LFormRow {
                        label: qsTr("Write .vnmanager/meta.json into game folder")
                        LSwitch {
                            enabled: !ImportCenter.busy
                            checked: ImportCenter.saveLocalMeta
                            onToggled: ImportCenter.saveLocalMeta = checked
                        }
                    }
                }
            }

            // ── 模式 2：单游戏导入 ──────────────────────────────────
            ColumnLayout {
                id: singleTabCol
                objectName: "singleTabPanel"
                Layout.fillWidth: true
                visible: ImportCenter.activeTab === "single"
                spacing: Theme.spaceLg

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceSm

                    LButton {
                        objectName: "pickSingleFolderButton"
                        variant: "bordered"
                        iconName: "folder"
                        enabled: !ImportCenter.busy
                        text: qsTr("Select Game Folder...")
                        onClicked: singleFolderDialog.open()
                    }

                    LButton {
                        objectName: "pickSingleExeButton"
                        variant: "bordered"
                        iconName: "gamepad-2"
                        enabled: !ImportCenter.busy
                        text: qsTr("Select Executable...")
                        onClicked: singlePickExeDialog.open()
                    }

                    Item { Layout.fillWidth: true }

                    LBadge {
                        objectName: "singleLocalMetaBadge"
                        visible: ImportCenter.localMetaLoaded
                        text: qsTr("Loaded .vnmanager/meta.json")
                        variant: "accent"
                    }
                }

                LFormSection {
                    Layout.fillWidth: true
                    title: qsTr("Game Info")

                    LFormRow {
                        label: qsTr("Name *")
                        LAutocompleteField {
                            id: singleNameField
                            objectName: "singleNameField"
                            Layout.preferredWidth: Theme.space3xl * 10
                            sourceItem: scrollArea
                            enabled: !ImportCenter.busy
                            model: ImportCenter.nameSuggestions.results
                            loading: ImportCenter.nameSuggestions.loading
                            placeholderText: qsTr("Name is required")
                            onTextEdited: function(txt) {
                                ImportCenter.name = txt
                                ImportCenter.nameSuggestions.textEdited(txt)
                            }
                            onAccepted: function(idx) {
                                ImportCenter.applySuggestion(idx)
                            }
                        }
                    }

                    LFormRow {
                        label: qsTr("Executable *")
                        LTextField {
                            id: singlePathField
                            objectName: "singlePathField"
                            Layout.preferredWidth: Theme.space3xl * 7 + Theme.spaceSm
                            enabled: !ImportCenter.busy
                            placeholderText: qsTr("Path to game executable")
                            onTextEdited: ImportCenter.path = text
                        }
                        LButton {
                            variant: "bordered"
                            enabled: !ImportCenter.busy
                            text: qsTr("Browse")
                            onClicked: singleBrowseExeDialog.open()
                        }
                    }

                    LFormRow {
                        label: qsTr("VNDB ID")
                        LTextField {
                            id: singleVndbField
                            objectName: "singleVndbField"
                            Layout.preferredWidth: Theme.space3xl * 10
                            enabled: !ImportCenter.busy
                            placeholderText: qsTr("e.g. v12345  (optional)")
                            onTextEdited: ImportCenter.vndb = text
                        }
                    }

                    LFormRow {
                        label: qsTr("Prefix *")
                        LComboBox {
                            id: singlePrefixCombo
                            objectName: "singlePrefixCombo"
                            Layout.preferredWidth: Theme.space3xl * 10
                            sourceItem: root.sourceItem
                            enabled: !ImportCenter.busy
                            model: ImportCenter.availablePrefixes
                            textRole: "name"
                            valueRole: "name"
                            currentIndex: root._findPrefixIndex(ImportCenter.availablePrefixes, ImportCenter.selectedPrefix)
                            displayText: currentIndex >= 0 ? currentText : qsTr("Select Prefix...")
                            onActivated: ImportCenter.selectedPrefix = String(currentValue)
                        }
                    }
                }

                LFormSection {
                    Layout.fillWidth: true
                    title: qsTr("Options")

                    LFormRow {
                        label: qsTr("Auto-fetch metadata & cover")
                        LSwitch {
                            objectName: "singleAutoMetadataSwitch"
                            enabled: !ImportCenter.busy
                            checked: ImportCenter.autoFetchMetadata
                            onToggled: ImportCenter.autoFetchMetadata = checked
                        }
                    }

                    LFormRow {
                        label: qsTr("Save .vnmanager/meta.json after import")
                        LSwitch {
                            objectName: "singleSaveMetaSwitch"
                            enabled: !ImportCenter.busy
                            checked: ImportCenter.saveLocalMeta
                            onToggled: ImportCenter.saveLocalMeta = checked
                        }
                    }
                }

                // 若本地 meta.json 中包含高风险脚本字段，提示用户确认
                Rectangle {
                    Layout.fillWidth: true
                    visible: ImportCenter.riskWarnings.length > 0
                    implicitHeight: singleRiskCol.implicitHeight + Theme.spaceMd * 2
                    radius: Theme.radiusCard
                    color: Theme.dangerSubtle

                    ColumnLayout {
                        id: singleRiskCol
                        anchors.fill: parent
                        anchors.margins: Theme.spaceMd
                        spacing: Theme.spaceSm

                        RowLayout {
                            spacing: Theme.spaceSm
                            LIcon {
                                name: "triangle-alert"
                                size: Theme.iconMd
                                color: Theme.danger
                            }
                            Text {
                                text: qsTr("High-Risk Script / Registry Fields Detected")
                                font: Theme.headline
                                color: Theme.danger
                            }
                        }

                        Repeater {
                            model: ImportCenter.riskWarnings
                            delegate: Text {
                                required property string modelData
                                Layout.fillWidth: true
                                text: modelData
                                font: Theme.callout
                                color: Theme.label
                                wrapMode: Text.WordWrap
                            }
                        }

                        LCheckBox {
                            enabled: !ImportCenter.busy
                            text: qsTr("I understand the risks and allow these fields")
                            checked: ImportCenter.allowRiskyFields
                            onToggled: ImportCenter.allowRiskyFields = checked
                        }
                    }
                }
            }

            // ── 模式 3：模板 / JSON 配置包导入 ────────────────────────
            ColumnLayout {
                id: bundleTabCol
                objectName: "bundleTabPanel"
                Layout.fillWidth: true
                visible: ImportCenter.activeTab === "bundle"
                spacing: Theme.spaceLg

                LFormSection {
                    Layout.fillWidth: true
                    title: qsTr("Template or Config File")

                    LFormRow {
                        label: qsTr("Built-in Template")
                        LComboBox {
                            id: templateCombo
                            objectName: "builtinTemplateCombo"
                            Layout.preferredWidth: Theme.space3xl * 7 + Theme.spaceSm
                            sourceItem: root.sourceItem
                            enabled: !ImportCenter.busy
                            model: ImportCenter.builtinTemplates
                            textRole: "name"
                            valueRole: "id"
                            currentIndex: root._findTemplateIndex(ImportCenter.builtinTemplates, ImportCenter.selectedTemplateId)
                            displayText: currentIndex >= 0 ? currentText : qsTr("Choose template...")
                            onActivated: ImportCenter.selectBuiltinTemplate(String(currentValue))
                        }
                        LButton {
                            objectName: "openBundleJsonButton"
                            variant: "bordered"
                            iconName: "upload"
                            enabled: !ImportCenter.busy
                            text: qsTr("Open JSON...")
                            onClicked: bundleJsonDialog.open()
                        }
                    }

                    LFormRow {
                        visible: ImportCenter.bundlePath !== ""
                        label: qsTr("Loaded File")
                        Text {
                            Layout.fillWidth: true
                            Layout.maximumWidth: Theme.space3xl * 11
                            text: ImportCenter.bundlePath
                            font: Theme.footnote
                            color: Theme.secondaryLabel
                            wrapMode: Text.WrapAnywhere
                            horizontalAlignment: Text.AlignRight
                        }
                    }
                }

                LFormSection {
                    Layout.fillWidth: true
                    title: qsTr("Game Info")

                    LFormRow {
                        label: qsTr("Name *")
                        LAutocompleteField {
                            id: bundleNameField
                            objectName: "bundleNameField"
                            Layout.preferredWidth: Theme.space3xl * 10
                            sourceItem: scrollArea
                            enabled: !ImportCenter.busy
                            model: ImportCenter.nameSuggestions.results
                            loading: ImportCenter.nameSuggestions.loading
                            placeholderText: qsTr("Name is required")
                            onTextEdited: function(txt) {
                                ImportCenter.name = txt
                                ImportCenter.nameSuggestions.textEdited(txt)
                            }
                            onAccepted: function(idx) {
                                ImportCenter.applySuggestion(idx)
                            }
                        }
                    }

                    LFormRow {
                        label: qsTr("Executable *")
                        LTextField {
                            id: bundlePathField
                            objectName: "bundlePathField"
                            Layout.preferredWidth: Theme.space3xl * 7 + Theme.spaceSm
                            enabled: !ImportCenter.busy
                            placeholderText: qsTr("Path to game executable")
                            onTextEdited: ImportCenter.path = text
                        }
                        LButton {
                            variant: "bordered"
                            enabled: !ImportCenter.busy
                            text: qsTr("Browse")
                            onClicked: bundleBrowseExeDialog.open()
                        }
                    }

                    LFormRow {
                        label: qsTr("VNDB ID")
                        LTextField {
                            id: bundleVndbField
                            objectName: "bundleVndbField"
                            Layout.preferredWidth: Theme.space3xl * 10
                            enabled: !ImportCenter.busy
                            placeholderText: qsTr("e.g. v12345  (optional)")
                            onTextEdited: ImportCenter.vndb = text
                        }
                    }
                }

                LFormSection {
                    Layout.fillWidth: true
                    title: qsTr("Environment")

                    LFormRow {
                        visible: ImportCenter.hasBundlePrefix
                        label: qsTr("Prefix Mode")
                        LSegmented {
                            id: bundleEnvSegmented
                            objectName: "bundleEnvModeSegmented"
                            enabled: !ImportCenter.busy
                            model: [
                                qsTr("Bundle Prefix (%1)").arg(ImportCenter.bundlePrefixName),
                                qsTr("Existing / Virtual Prefix")
                            ]
                            currentIndex: ImportCenter.selectedPrefix === "__bundle__" ? 0 : 1
                            onActivated: function(idx) {
                                if (idx === 0) {
                                    ImportCenter.selectedPrefix = "__bundle__"
                                } else if (ImportCenter.selectedPrefix === "__bundle__") {
                                    var list = ImportCenter.availablePrefixes || []
                                    var pIdx = root._findPrefixIndex(list, ImportCenter.bundlePrefixName)
                                    if (pIdx >= 0)
                                        ImportCenter.selectedPrefix = String(list[pIdx].name)
                                    else if (list.length > 0)
                                        ImportCenter.selectedPrefix = String(list[0].name)
                                    else
                                        ImportCenter.selectedPrefix = ""
                                }
                            }
                        }
                    }

                    LFormRow {
                        visible: !ImportCenter.hasBundlePrefix || ImportCenter.selectedPrefix !== "__bundle__"
                        label: qsTr("Target Prefix")
                        LComboBox {
                            id: bundleManualPrefixCombo
                            objectName: "bundleManualPrefixCombo"
                            Layout.preferredWidth: Theme.space3xl * 10
                            sourceItem: root.sourceItem
                            enabled: !ImportCenter.busy
                            model: ImportCenter.availablePrefixes
                            textRole: "name"
                            valueRole: "name"
                            currentIndex: root._findPrefixIndex(ImportCenter.availablePrefixes, ImportCenter.selectedPrefix)
                            displayText: currentIndex >= 0 ? currentText : qsTr("Select Prefix...")
                            onActivated: ImportCenter.selectedPrefix = String(currentValue)
                        }
                    }

                    LFormRow {
                        visible: ImportCenter.effectivePrefixName !== ""
                        label: qsTr("Runner Preflight")
                        RowLayout {
                            spacing: Theme.spaceSm
                            Text {
                                visible: ImportCenter.effectiveRunnerName !== ""
                                text: ImportCenter.effectiveRunnerName
                                font: Theme.callout
                                color: Theme.secondaryLabel
                            }
                            LBadge {
                                objectName: "bundleRunnerStatusBadge"
                                text: {
                                    if (ImportCenter.runnerInstalled)
                                        return qsTr("Ready / Installed")
                                    if (ImportCenter.runnerNeedsDownload)
                                        return qsTr("Will Download & Install")
                                    return qsTr("Not Installed")
                                }
                                variant: {
                                    if (ImportCenter.runnerInstalled)
                                        return "success"
                                    if (ImportCenter.runnerNeedsDownload)
                                        return "warning"
                                    return "danger"
                                }
                            }
                        }
                    }
                }

                // 本地同名 Prefix 冲突提示区
                Rectangle {
                    id: conflictBox
                    objectName: "bundleConflictBox"
                    Layout.fillWidth: true
                    visible: ImportCenter.conflictDetails.length > 0
                    implicitHeight: conflictCol.implicitHeight + Theme.spaceMd * 2
                    radius: Theme.radiusCard
                    color: Theme.warningSubtle

                    ColumnLayout {
                        id: conflictCol
                        anchors.fill: parent
                        anchors.margins: Theme.spaceMd
                        spacing: Theme.spaceXs

                        RowLayout {
                            spacing: Theme.spaceSm
                            LIcon {
                                name: "triangle-alert"
                                size: Theme.iconMd
                                color: Theme.warning
                            }
                            Text {
                                text: qsTr("Existing Prefix Configuration Differences")
                                font: Theme.headline
                                color: Theme.warning
                            }
                        }

                        Repeater {
                            model: ImportCenter.conflictDetails
                            delegate: Text {
                                required property string modelData
                                Layout.fillWidth: true
                                text: modelData
                                font: Theme.callout
                                color: Theme.label
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }

                // 高风险脚本/注册表告警与显式确认框
                Rectangle {
                    id: riskBox
                    objectName: "bundleRiskBox"
                    Layout.fillWidth: true
                    visible: ImportCenter.riskWarnings.length > 0
                    implicitHeight: riskCol.implicitHeight + Theme.spaceMd * 2
                    radius: Theme.radiusCard
                    color: Theme.dangerSubtle

                    ColumnLayout {
                        id: riskCol
                        anchors.fill: parent
                        anchors.margins: Theme.spaceMd
                        spacing: Theme.spaceSm

                        RowLayout {
                            spacing: Theme.spaceSm
                            LIcon {
                                name: "triangle-alert"
                                size: Theme.iconMd
                                color: Theme.danger
                            }
                            Text {
                                text: qsTr("High-Risk Script / Registry Fields Detected")
                                font: Theme.headline
                                color: Theme.danger
                            }
                        }

                        Repeater {
                            model: ImportCenter.riskWarnings
                            delegate: Text {
                                required property string modelData
                                Layout.fillWidth: true
                                text: modelData
                                font: Theme.callout
                                color: Theme.label
                                wrapMode: Text.WordWrap
                            }
                        }

                        LCheckBox {
                            objectName: "allowRiskyFieldsCheckBox"
                            enabled: !ImportCenter.busy
                            text: qsTr("I understand the risks and allow importing these fields")
                            checked: ImportCenter.allowRiskyFields
                            onToggled: ImportCenter.allowRiskyFields = checked
                        }
                    }
                }

                LFormSection {
                    Layout.fillWidth: true
                    visible: ImportCenter.gameRows.length > 0
                    title: qsTr("Game Settings")

                    Repeater {
                        model: ImportCenter.gameRows
                        delegate: LFormRow {
                            required property var modelData
                            label: String(modelData.label || "")
                            Text {
                                Layout.fillWidth: true
                                Layout.maximumWidth: Theme.space3xl * 11
                                text: String(modelData.value || "")
                                font: Theme.callout
                                color: Theme.secondaryLabel
                                wrapMode: Text.WordWrap
                                horizontalAlignment: Text.AlignRight
                            }
                        }
                    }
                }

                LFormSection {
                    Layout.fillWidth: true
                    visible: ImportCenter.prefixRows.length > 0
                    title: qsTr("Prefix Settings")

                    Repeater {
                        model: ImportCenter.prefixRows
                        delegate: LFormRow {
                            required property var modelData
                            label: String(modelData.label || "")
                            Text {
                                Layout.fillWidth: true
                                Layout.maximumWidth: Theme.space3xl * 11
                                text: String(modelData.value || "")
                                font: Theme.callout
                                color: Theme.secondaryLabel
                                wrapMode: Text.WordWrap
                                horizontalAlignment: Text.AlignRight
                            }
                        }
                    }
                }
            }
        }
    }

    footerData: [
        Item { Layout.fillWidth: true },
        LButton {
            objectName: "cancelImportCenterButton"
            variant: "bordered"
            enabled: !ImportCenter.busy
            text: qsTr("Cancel")
            onClicked: ImportCenter.close()
        },
        LButton {
            objectName: "startBatchImportButton"
            variant: "prominent"
            visible: ImportCenter.activeTab === "folder"
            enabled: !ImportCenter.busy && !ImportCenter.scanning && ImportCenter.batchSelectedCount > 0
            text: qsTr("Import Selected (%1)").arg(ImportCenter.batchSelectedCount)
            onClicked: ImportCenter.startBatchImport()
        },
        LButton {
            objectName: "startSingleBundleImportButton"
            variant: "prominent"
            visible: ImportCenter.activeTab !== "folder"
            enabled: !ImportCenter.busy
            text: qsTr("Import")
            onClicked: ImportCenter.startSingleOrBundleImport()
        }
    ]

    FolderDialog {
        id: adHocFolderDialog
        title: qsTr("Select Game Library Folder")
        onAccepted: ImportCenter.scanAdHocFolder(selectedFolder.toString())
    }

    FolderDialog {
        id: singleFolderDialog
        title: qsTr("Select Game Folder")
        onAccepted: ImportCenter.openSinglePath(selectedFolder.toString())
    }

    FileDialog {
        id: singlePickExeDialog
        title: qsTr("Select Game Executable")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("All Files (*)"), qsTr("Executables (*.exe *.sh *.bin *.appimage)")]
        onAccepted: ImportCenter.openSinglePath(selectedFile.toString())
    }

    FileDialog {
        id: singleBrowseExeDialog
        title: qsTr("Select Game Executable")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("All Files (*)"), qsTr("Executables (*.exe *.sh *.bin *.appimage)")]
        onAccepted: ImportCenter.setPathFromUrl(selectedFile.toString())
    }

    FileDialog {
        id: bundleJsonDialog
        title: qsTr("Open Import Config JSON")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("JSON Files (*.json)")]
        onAccepted: ImportCenter.openBundleFile(selectedFile.toString())
    }

    FileDialog {
        id: bundleBrowseExeDialog
        title: qsTr("Select Game Executable")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("All Files (*)"), qsTr("Executables (*.exe *.sh *.bin *.appimage)")]
        onAccepted: ImportCenter.setPathFromUrl(selectedFile.toString())
    }
}
