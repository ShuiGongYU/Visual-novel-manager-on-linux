import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "../../dialogs"

// 右侧浮动玻璃游戏检查器：编辑与新建双模式，600ms 自动保存
LDrawer {
    id: root
    objectName: "inspectorDrawer"

    property var selectedGame: ({})
    property Item dialogBackground: null
    property Item overlayParent: null

    signal exportRequested(string gameName)
    signal deleteRequested(string gameName)

    drawerWidth: GameEditor.subpage === "images" ? 640 : 380
    title: GameEditor.mode === "create" ? qsTr("New Game") : (GameEditor.name || "")

    readonly property var _statusKeys: ["not_started", "playing", "completed", "on_hold"]
    readonly property var _selectedTags: (root.selectedGame && root.selectedGame.tags) ? root.selectedGame.tags : []
    property bool _tagsExpanded: false
    readonly property var _selectedDevelopers: (root.selectedGame && root.selectedGame.developers) ? root.selectedGame.developers : []

    function _filteredTagSuggestions(query) {
        var q = (query || "").trim().toLowerCase()
        var all = LibraryViewModel.allTags || []
        var current = root._selectedTags
        var out = []
        for (var i = 0; i < all.length; ++i) {
            var tag = String(all[i])
            if (current.indexOf(tag) >= 0)
                continue
            if (q === "" || tag.toLowerCase().indexOf(q) >= 0)
                out.push(tag)
        }
        return out
    }

    function _commitTagText(rawText) {
        var clean = (rawText || "").trim()
        if (clean === "" || GameEditor.originalName === "")
            return
        if (root._selectedTags.indexOf(clean) < 0)
            LibraryViewModel.toggleGameTag(GameEditor.originalName, clean)
        tagAddField.text = ""
        tagAddField.closePopup()
    }

    function _syncTextFields() {
        if (nameField.text !== GameEditor.name)
            nameField.text = GameEditor.name
        if (pathField.text !== GameEditor.path)
            pathField.text = GameEditor.path
        if (metadataIdField.text !== GameEditor.metadataId)
            metadataIdField.text = GameEditor.metadataId
        if (gamescopeParamsField.text !== GameEditor.gamescopeParams)
            gamescopeParamsField.text = GameEditor.gamescopeParams
        if (upscalerParamsField.text !== GameEditor.upscalerParams)
            upscalerParamsField.text = GameEditor.upscalerParams
        _syncPrefixCombo()
    }

    function _syncPrefixCombo() {
        var idx = -1
        var list = GameEditor.prefixes || []
        for (var i = 0; i < list.length; i++) {
            if (String(list[i].name || "") === GameEditor.prefix) {
                idx = i
                break
            }
        }
        if (prefixCombo.currentIndex !== idx)
            prefixCombo.currentIndex = idx
    }

    function _initialDirForSavedata() {
        var p = String(GameEditor.path || "")
        var idx = p.lastIndexOf("/")
        return idx > 0 ? p.slice(0, idx) : ""
    }

    onClosed: {
        if (GameEditor.mode !== "")
            GameEditor.close()
    }

    Component.onCompleted: _syncTextFields()

    Connections {
        target: GameEditor

        function onOriginalNameChanged() {
            if (GameEditor.mode === "edit" && GameEditor.originalName !== "" && LibraryViewModel.selectedName !== GameEditor.originalName)
                LibraryViewModel.selectedName = GameEditor.originalName
            tagAddField.text = ""
            root._tagsExpanded = false
        }

        function onModeChanged() {
            if (GameEditor.mode === "edit" && GameEditor.originalName !== "" && LibraryViewModel.selectedName !== GameEditor.originalName)
                LibraryViewModel.selectedName = GameEditor.originalName
            tagAddField.text = ""
            root._syncTextFields()
            if (GameEditor.mode !== "" && !root.opened)
                root.open()
            else if (GameEditor.mode === "" && root.opened)
                root.close()
        }

        function onNameChanged() {
            if (nameField.text !== GameEditor.name)
                nameField.text = GameEditor.name
        }

        function onPathChanged() {
            if (pathField.text !== GameEditor.path)
                pathField.text = GameEditor.path
        }

        function onMetadataIdChanged() {
            if (metadataIdField.text !== GameEditor.metadataId)
                metadataIdField.text = GameEditor.metadataId
        }

        function onGamescopeParamsChanged() {
            if (gamescopeParamsField.text !== GameEditor.gamescopeParams)
                gamescopeParamsField.text = GameEditor.gamescopeParams
        }

        function onUpscalerParamsChanged() {
            if (upscalerParamsField.text !== GameEditor.upscalerParams)
                upscalerParamsField.text = GameEditor.upscalerParams
        }

        function onPrefixesChanged() {
            root._syncPrefixCombo()
        }

        function onPrefixChanged() {
            root._syncPrefixCombo()
        }

        function onManualTrackingRequested() {
            manualTrackingSheet.open()
        }
    }

    CrossFade {
        id: subpageFade
        anchors.fill: parent
        currentIndex: GameEditor.subpage === "advanced" ? 1 : (GameEditor.subpage === "images" ? 2 : 0)

        ColumnLayout {
            anchors.fill: parent
            spacing: Theme.spaceMd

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

                // 顶部媒体区与启停操作（仅编辑模式）
                ColumnLayout {
                    Layout.fillWidth: true
                    visible: GameEditor.mode === "edit"
                    spacing: Theme.spaceMd

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceMd

                        Rectangle {
                            width: Theme.space3xl * 3 + Theme.spaceLg
                            height: Math.round(width * 1.5)
                            radius: Theme.radiusCard
                            color: Theme.secondaryFill
                            clip: true

                            Text {
                                anchors.centerIn: parent
                                visible: coverImg.status !== Image.Ready
                                text: GameEditor.name
                                    ? String(GameEditor.name).charAt(0).toUpperCase()
                                    : "?"
                                font: Theme.largeTitle
                                color: Theme.secondaryLabel
                            }

                            Image {
                                id: coverImg
                                anchors.fill: parent
                                source: GameEditor.coverUrl || ""
                                fillMode: Image.PreserveAspectCrop
                                asynchronous: true
                                sourceSize: Qt.size(240, 360)
                                visible: status === Image.Ready
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignTop
                            spacing: Theme.spaceSm

                            RowLayout {
                                spacing: Theme.spaceXs
                                LBadge {
                                    text: GameEditor.prefix || ""
                                    variant: "accent"
                                    visible: GameEditor.prefix !== ""
                                }
                                LBadge {
                                    text: qsTr("Running")
                                    variant: "success"
                                    visible: GameEditor.isRunning
                                }
                            }

                            // 外部数据库链接（VNDB / EGS / SteamGridDB）
                            Flow {
                                Layout.fillWidth: true
                                visible: (GameEditor.links || []).length > 0
                                spacing: Theme.spaceSm

                                Repeater {
                                    model: GameEditor.links

                                    delegate: Item {
                                        required property var modelData
                                        implicitWidth: linkRow.implicitWidth
                                        implicitHeight: linkRow.implicitHeight

                                        Row {
                                            id: linkRow
                                            spacing: Theme.spaceXs / 2

                                            LIcon {
                                                anchors.verticalCenter: parent.verticalCenter
                                                name: "external-link"
                                                size: Theme.iconSm - 2
                                                color: Theme.accent
                                            }

                                            Text {
                                                anchors.verticalCenter: parent.verticalCenter
                                                text: String(modelData.title || "")
                                                font: Theme.callout
                                                color: Theme.accent
                                            }
                                        }

                                        MouseArea {
                                            anchors.fill: parent
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: Qt.openUrlExternally(String(modelData.url || ""))
                                        }
                                    }
                                }
                            }

                            Text {
                                Layout.fillWidth: true
                                visible: Boolean(root.selectedGame && root.selectedGame.playtimeText)
                                text: qsTr("Playtime: %1").arg(root.selectedGame ? (root.selectedGame.playtimeText || "") : "")
                                font: Theme.numeric
                                color: Theme.secondaryLabel
                            }

                            Text {
                                Layout.fillWidth: true
                                text: qsTr("Last Played: %1").arg(
                                    (root.selectedGame && root.selectedGame.lastPlayedText)
                                        ? root.selectedGame.lastPlayedText
                                        : qsTr("Never")
                                )
                                font: Theme.footnote
                                color: Theme.secondaryLabel
                                elide: Text.ElideRight
                            }

                            LButton {
                                objectName: "inspectorRunButton"
                                Layout.fillWidth: true
                                Layout.topMargin: Theme.spaceXs
                                variant: "prominent"
                                destructive: GameEditor.isRunning
                                iconName: GameEditor.isRunning ? "square" : "play"
                                text: GameEditor.isRunning ? qsTr("Stop Game") : qsTr("Start Game")
                                onClicked: GameEditor.toggleRun()
                            }
                        }
                    }
                }

                // 实时计时区（仅运行且启用计时时显示）
                LFormSection {
                    Layout.fillWidth: true
                    visible: GameEditor.mode === "edit" && Boolean(root.selectedGame && root.selectedGame.trackingActive)
                    title: qsTr("Time Tracking")

                    LFormRow {
                        label: qsTr("Session Length:")
                        Text {
                            text: (root.selectedGame && root.selectedGame.sessionLength) || "00:00:00"
                            font: Theme.numeric
                            color: Theme.label
                        }
                    }

                    LFormRow {
                        label: qsTr("Session Playtime:")
                        Text {
                            text: (root.selectedGame && root.selectedGame.sessionPlaytime) || "00:00:00"
                            font: Theme.numeric
                            color: Theme.label
                        }
                    }

                    LFormRow {
                        label: qsTr("Total Playtime:")
                        Text {
                            text: (root.selectedGame && root.selectedGame.sessionTotalPlaytime) || "00:00:00"
                            font: Theme.numeric
                            color: Theme.accent
                        }
                    }

                    LFormRow {
                        objectName: "manualTrackingRow"
                        label: qsTr("Manually Select Tracking Window")
                        navigable: true
                        onClicked: GameEditor.openManualTracking()
                    }
                }

                // 行内提示（如重名防护提示）
                Rectangle {
                    Layout.fillWidth: true
                    visible: GameEditor.statusText !== ""
                    implicitHeight: statusMsg.implicitHeight + Theme.spaceSm * 2
                    radius: Theme.radiusControl
                    color: Theme.dangerSubtle

                    Text {
                        id: statusMsg
                        objectName: "inspectorStatusText"
                        anchors.fill: parent
                        anchors.margins: Theme.spaceSm
                        text: GameEditor.statusText
                        font: Theme.callout
                        color: Theme.danger
                        wrapMode: Text.WordWrap
                    }
                }

                // 分类信息（游玩状态、标签、开发商）
                LFormSection {
                    id: classificationSection
                    objectName: "classificationSection"
                    Layout.fillWidth: true
                    visible: GameEditor.mode === "edit" && GameEditor.originalName !== ""
                    title: qsTr("Classification")

                    // 游玩状态分段选择
                    Item {
                        width: parent ? parent.width : Theme.space3xl * 10
                        implicitHeight: statusCol.implicitHeight + Theme.spaceMd * 2

                        ColumnLayout {
                            id: statusCol
                            anchors.fill: parent
                            anchors.margins: Theme.spaceMd
                            spacing: Theme.spaceSm

                            Text {
                                Layout.fillWidth: true
                                text: qsTr("Play Status:")
                                font: Theme.body
                                color: Theme.label
                            }

                            LSegmented {
                                id: statusSegmented
                                objectName: "inspectorStatusSegmented"
                                compact: true
                                model: [qsTr("Not Started"), qsTr("Playing"), qsTr("Completed"), qsTr("On Hold")]
                                currentIndex: Math.max(
                                    0,
                                    root._statusKeys.indexOf(String((root.selectedGame && root.selectedGame.status) || "not_started"))
                                )
                                onActivated: function(idx) {
                                    if (idx >= 0 && idx < root._statusKeys.length && GameEditor.originalName !== "")
                                        LibraryViewModel.setGameStatus(GameEditor.originalName, root._statusKeys[idx])
                                }
                            }
                        }
                    }

                    // 标签胶囊列表与自动补全添加栏
                    Item {
                        width: parent ? parent.width : Theme.space3xl * 10
                        implicitHeight: tagsCol.implicitHeight + Theme.spaceMd * 2

                        Rectangle {
                            anchors.top: parent.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.leftMargin: Theme.spaceMd
                            anchors.rightMargin: Theme.spaceMd
                            height: Theme.borderWidth
                            color: Theme.separator
                        }

                        ColumnLayout {
                            id: tagsCol
                            anchors.fill: parent
                            anchors.margins: Theme.spaceMd
                            spacing: Theme.spaceSm

                            Text {
                                Layout.fillWidth: true
                                text: qsTr("Tags:")
                                font: Theme.body
                                color: Theme.label
                            }

                            Item {
                                id: tagsClip
                                objectName: "inspectorTagsClip"
                                Layout.fillWidth: true
                                visible: root._selectedTags.length > 0
                                clip: true

                                readonly property real collapsedHeight: tagsRepeater.count > 0
                                    ? tagsRepeater.itemAt(0).height * 2 + Theme.spaceXs
                                    : 0
                                readonly property bool overflowing: tagsFlow.implicitHeight > collapsedHeight + 1

                                implicitHeight: (root._tagsExpanded || !overflowing) ? tagsFlow.implicitHeight : collapsedHeight

                                Flow {
                                    id: tagsFlow
                                    objectName: "inspectorTagsFlow"
                                    width: parent.width
                                    spacing: Theme.spaceXs

                                    Repeater {
                                        id: tagsRepeater
                                        model: root._selectedTags

                                        delegate: LBadge {
                                            objectName: "inspectorTagBadge"
                                            required property string modelData
                                            text: modelData
                                            variant: "accent"
                                            removable: true
                                            onRemoved: {
                                                if (GameEditor.originalName !== "")
                                                    LibraryViewModel.toggleGameTag(GameEditor.originalName, modelData)
                                            }
                                        }
                                    }
                                }
                            }

                            LButton {
                                objectName: "inspectorTagsToggleButton"
                                Layout.alignment: Qt.AlignLeft
                                variant: "plain"
                                leftPadding: 0
                                visible: tagsClip.overflowing
                                text: root._tagsExpanded
                                    ? qsTr("Collapse")
                                    : qsTr("Show all (%1)").arg(root._selectedTags.length)
                                onClicked: root._tagsExpanded = !root._tagsExpanded
                            }

                            LAutocompleteField {
                                id: tagAddField
                                objectName: "inspectorTagAddField"
                                Layout.fillWidth: true
                                compact: true
                                clearable: true
                                sourceItem: scrollArea
                                placeholderText: qsTr("Add tag...")
                                model: root._filteredTagSuggestions(text)
                                onAccepted: function(idx) {
                                    var list = model
                                    if (list && idx >= 0 && idx < list.length)
                                        root._commitTagText(list[idx])
                                }
                                onReturnPressed: root._commitTagText(text)

                                Connections {
                                    target: tagAddField.inputField
                                    function onActiveFocusChanged() {
                                        if (tagAddField.inputField.activeFocus && tagAddField.model.length > 0)
                                            tagAddField.openPopup()
                                    }
                                }
                            }
                        }
                    }

                    // 开发商只读展示与单游戏补全
                    LFormRow {
                        label: qsTr("Developers:")

                        RowLayout {
                            spacing: Theme.spaceXs

                            Text {
                                objectName: "inspectorDevelopersText"
                                Layout.maximumWidth: Theme.space3xl * 5
                                text: root._selectedDevelopers.length > 0
                                    ? root._selectedDevelopers.join(", ")
                                    : "—"
                                font: Theme.body
                                color: Theme.secondaryLabel
                                wrapMode: Text.WordWrap
                                horizontalAlignment: Text.AlignRight
                            }

                            LIconButton {
                                id: refreshDevelopersBtn
                                objectName: "inspectorRefreshDevelopersButton"
                                iconName: "refresh-cw"
                                tooltipText: qsTr("Fill developers from VNDB")
                                enabled: !LibraryViewModel.fillingDevelopers
                                    && GameEditor.metadataId.trim() !== ""
                                    && !GameEditor.metadataId.trim().toLowerCase().startsWith("sgdb")
                                onClicked: {
                                    if (GameEditor.originalName !== "")
                                        LibraryViewModel.fillGameDeveloper(GameEditor.originalName)
                                }
                            }
                        }
                    }
                }

                // 基本信息分组
                LFormSection {
                    Layout.fillWidth: true
                    title: qsTr("Game")

                    LFormRow {
                        label: qsTr("Name:")
                        LAutocompleteField {
                            id: nameField
                            objectName: "inspectorNameField"
                            Layout.preferredWidth: Theme.space3xl * 6 + Theme.spaceMd
                            sourceItem: scrollArea
                            autocompleteEnabled: GameEditor.nameSuggestions.source !== "none"
                            model: GameEditor.nameSuggestions.source === "none" ? [] : GameEditor.nameSuggestions.results
                            loading: GameEditor.nameSuggestions.loading
                            placeholderText: qsTr("Game Name")
                            onTextEdited: function(txt) {
                                GameEditor.name = txt
                                GameEditor.textEdited()
                                GameEditor.nameSuggestions.textEdited(txt)
                            }
                            onEditingFinished: GameEditor.editingFinished()
                            onAccepted: function(idx) {
                                GameEditor.applySuggestion(idx)
                            }
                        }
                    }

                    LFormRow {
                        label: qsTr("Path:")
                        LTextField {
                            id: pathField
                            objectName: "inspectorPathField"
                            Layout.preferredWidth: Theme.space3xl * 5 + Theme.spaceXs
                            placeholderText: qsTr("Select Game Executable")
                            onTextEdited: {
                                GameEditor.path = text
                                GameEditor.textEdited()
                            }
                            onEditingFinished: GameEditor.editingFinished()
                        }
                        LIconButton {
                            objectName: "inspectorBrowsePathButton"
                            iconName: "folder"
                            tooltipText: qsTr("Select Game Executable")
                            onClicked: browseExeDialog.open()
                        }
                    }

                    LFormRow {
                        visible: GameEditor.features.emulation
                        label: qsTr("Prefix:")
                        description: GameEditor.missingPrefix !== ""
                            ? qsTr("⚠ Warning: Prefix '%1' not found!").arg(GameEditor.missingPrefix)
                            : ""

                        LComboBox {
                            id: prefixCombo
                            objectName: "inspectorPrefixCombo"
                            sourceItem: scrollArea
                            Layout.preferredWidth: GameEditor.features.prefixes
                                ? (Theme.space3xl * 5 + Theme.spaceXs)
                                : (Theme.space3xl * 6 + Theme.spaceMd)
                            model: GameEditor.prefixes
                            textRole: "name"
                            valueRole: "name"
                            displayText: currentIndex >= 0 ? currentText : qsTr("Select Prefix")
                            onActivated: function(idx) {
                                var list = GameEditor.prefixes || []
                                if (idx >= 0 && idx < list.length)
                                    GameEditor.setPrefix(String(list[idx].name || ""))
                            }
                        }

                        LIconButton {
                            objectName: "inspectorAddPrefixButton"
                            visible: GameEditor.features.prefixes
                            iconName: "plus"
                            tooltipText: qsTr("Create Prefix")
                            onClicked: GameEditor.openCreatePrefix()
                        }
                    }

                    LFormRow {
                        label: qsTr("VNDB:")
                        RowLayout {
                            spacing: Theme.spaceXs

                            LTextField {
                                id: metadataIdField
                                objectName: "inspectorMetadataIdField"
                                Layout.preferredWidth: Theme.space3xl * 6 + Theme.spaceMd
                                placeholderText: "v11 or sgdb12345"
                                onTextEdited: {
                                    GameEditor.metadataId = text
                                    GameEditor.textEdited()
                                }
                                onEditingFinished: GameEditor.editingFinished()
                            }

                            LIconButton {
                                objectName: "inspectorRematchButton"
                                iconName: "search"
                                tooltipText: qsTr("Re-match from VNDB by title")
                                enabled: GameEditor.originalName !== ""
                                onClicked: LibraryViewModel.rematch(GameEditor.originalName)
                            }
                        }
                    }

                    LFormRow {
                        visible: GameEditor.savedataVisible
                        label: qsTr("Savedata:")
                        LTextField {
                            objectName: "inspectorSavedataField"
                            Layout.preferredWidth: Theme.space3xl * 4
                            readOnly: true
                            clearable: false
                            text: GameEditor.savedataSummary
                            placeholderText: qsTr("No savedata sources configured")
                        }
                        LIconButton {
                            objectName: "inspectorConfigSavedataButton"
                            iconName: "folder"
                            tooltipText: qsTr("Configure Savedata Sources")
                            onClicked: {
                                GameEditor.flush()
                                savedataConfigSheet.openWithConfig(
                                    GameEditor.savedataConfig(),
                                    root._initialDirForSavedata()
                                )
                            }
                        }
                        LIconButton {
                            objectName: "inspectorManageSavedataButton"
                            iconName: "hard-drive"
                            tooltipText: qsTr("Manage Savedata")
                            onClicked: GameEditor.openSavedataManagement()
                        }
                    }

                    LFormRow {
                        label: qsTr("Google Drive")
                        description: qsTr("Sync this game's savedata to Google Drive")
                        LSwitch {
                            objectName: "inspectorGdriveSwitch"
                            checked: GameEditor.gdrive
                            onToggled: GameEditor.gdrive = checked
                        }
                    }
                }

                // 新建模式必填提示
                Text {
                    Layout.fillWidth: true
                    visible: GameEditor.mode === "create"
                    text: qsTr("Name, path and prefix are required to add the game.")
                    font: Theme.footnote
                    color: Theme.secondaryLabel
                    wrapMode: Text.WordWrap
                }

                // Gamescope 分组
                LFormSection {
                    Layout.fillWidth: true
                    visible: GameEditor.features.gamescope
                    title: qsTr("Gamescope")

                    LFormRow {
                        label: qsTr("Enable Gamescope")
                        LSwitch {
                            objectName: "inspectorGamescopeSwitch"
                            checked: GameEditor.gamescopeEnabled
                            enabled: GameEditor.gamescopeAvailable
                            onToggled: GameEditor.gamescopeEnabled = checked
                        }
                    }

                    LFormRow {
                        label: qsTr("Params:")
                        LTextField {
                            id: gamescopeParamsField
                            objectName: "inspectorGamescopeParamsField"
                            Layout.preferredWidth: Theme.space3xl * 5 + Theme.spaceLg
                            enabled: GameEditor.gamescopeAvailable
                            onTextEdited: {
                                GameEditor.gamescopeParams = text
                                GameEditor.textEdited()
                            }
                            onEditingFinished: GameEditor.editingFinished()
                        }
                    }

                    LFormRow {
                        label: qsTr("Enable linux-rt-upscaler")
                        LSwitch {
                            objectName: "inspectorUpscalerSwitch"
                            checked: GameEditor.upscalerEnabled
                            enabled: GameEditor.upscalerAvailable
                            onToggled: GameEditor.upscalerEnabled = checked
                        }
                    }

                    LFormRow {
                        label: qsTr("Params:")
                        LTextField {
                            id: upscalerParamsField
                            objectName: "inspectorUpscalerParamsField"
                            Layout.preferredWidth: Theme.space3xl * 5 + Theme.spaceLg
                            enabled: GameEditor.upscalerAvailable
                            placeholderText: "--profile 1080p --crop-top 19"
                            onTextEdited: {
                                GameEditor.upscalerParams = text
                                GameEditor.textEdited()
                            }
                            onEditingFinished: GameEditor.editingFinished()
                        }
                    }
                }

                // 环境变量分组
                LFormSection {
                    Layout.fillWidth: true
                    visible: GameEditor.features.wineConfiguration
                    title: qsTr("Environment Variables")

                    Repeater {
                        model: GameEditor.envVars

                        delegate: LFormRow {
                            required property var modelData
                            label: String(modelData.label || "")
                            description: String(modelData.tooltip || "")

                            LCheckBox {
                                checked: Boolean(modelData.checked)
                                onToggled: GameEditor.setEnvVar(String(modelData.id || ""), checked)
                            }
                        }
                    }

                    LFormRow {
                        objectName: "manageEnvVarsRow"
                        label: qsTr("Manage Environment Variables")
                        navigable: true
                        onClicked: GameEditor.openEnvVarManager()
                    }
                }

                // 高级设置与图片管理过渡入口
                LFormSection {
                    Layout.fillWidth: true

                    LFormRow {
                        objectName: "advancedSettingsRow"
                        visible: GameEditor.features.advancedSettings
                        enabled: GameEditor.mode === "edit"
                        opacity: enabled ? 1.0 : Theme.disabledOpacity
                        label: qsTr("Advanced Settings")
                        navigable: true
                        onClicked: GameEditor.openAdvanced()
                    }

                    LFormRow {
                        objectName: "manageImagesRow"
                        enabled: GameEditor.mode === "edit"
                        opacity: enabled ? 1.0 : Theme.disabledOpacity
                        label: qsTr("Manage Images")
                        navigable: true
                        onClicked: GameEditor.openImages()
                    }
                }

            }
        }

        // 底部操作栏：编辑模式 Export / Delete；新建模式仅 Cancel
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceSm
            visible: GameEditor.mode === "edit"

            LButton {
                objectName: "inspectorExportButton"
                variant: "bordered"
                iconName: "upload"
                text: qsTr("Export...")
                onClicked: root.exportRequested(GameEditor.originalName)
            }

            Item { Layout.fillWidth: true }

            LButton {
                objectName: "inspectorDeleteButton"
                variant: "bordered"
                destructive: true
                iconName: "trash-2"
                text: qsTr("Delete")
                onClicked: root.deleteRequested(GameEditor.originalName)
            }
        }

        RowLayout {
            Layout.fillWidth: true
            visible: GameEditor.mode === "create"

            Item { Layout.fillWidth: true }

            LButton {
                objectName: "inspectorCancelCreateButton"
                variant: "bordered"
                text: qsTr("Cancel")
                onClicked: GameEditor.close()
            }
        }
    }

    AdvancedSettingsPanel {
        anchors.fill: parent
        backdropSource: root.sourceItem
        dialogBackground: root.dialogBackground
        overlayParent: root.overlayParent
    }

    ImageManagerPanel {
        anchors.fill: parent
        backdropSource: root.sourceItem
    }
    }

    FileDialog {
        id: browseExeDialog
        title: qsTr("Select Game Executable")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("All Files (*)")]
        onAccepted: GameEditor.setPathFromUrl(selectedFile.toString())
    }

    SavedataConfigSheet {
        id: savedataConfigSheet
        backend: GameEditor
        onAccepted: function(cfg) { GameEditor.applySavedataConfig(cfg) }
        parent: root.overlayParent ? root.overlayParent : root.parent
        sourceItem: root.sourceItem
    }

    ManualTrackingSheet {
        id: manualTrackingSheet
        parent: root.overlayParent ? root.overlayParent : root.parent
        sourceItem: root.sourceItem
    }
}
