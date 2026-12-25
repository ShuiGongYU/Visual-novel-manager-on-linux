import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "../../dialogs"

// 通用设置：工具集成、外观、目录与 Texthooker
SettingsPageBase {
    id: root
    objectName: "generalSettingsPage"

    readonly property var _features: AppSettings.features
    readonly property var _nameSources: ["vndb", "bangumi", "ymgal", "sgdb", "none"]
    readonly property var _logLevels: ["DEBUG", "INFO", "WARNING", "ERROR"]
    readonly property var _themeModes: ["system", "light", "dark"]
    readonly property var _accentKeys: ["blue", "purple", "pink", "red", "orange", "yellow", "green", "graphite"]
    readonly property bool _foldersLocked: AppSettings.gameRunning

    property bool _envExpanded: false
    property string _pendingDirKey: ""
    property string _pendingDirPath: ""
    property string _browseTarget: ""

    function _languageIndex() {
        var code = String(v("language"))
        var langs = Language.languages
        for (var i = 0; i < langs.length; i++) {
            if (langs[i].code === code)
                return i
        }
        return 0
    }

    function _zoomIndex() {
        var idx = AppSettings.zoomSteps.indexOf(Number(v("ui_zoom")))
        return idx >= 0 ? idx : AppSettings.zoomSteps.indexOf(1.0)
    }

    function _askMove(key, newPath) {
        if (newPath === "" || newPath === String(v(key)))
            return
        _pendingDirKey = key
        _pendingDirPath = newPath
        moveDialog.ask(
            qsTr("Move files?"),
            qsTr("Do you want to move your data from:\n%1\n\nto:\n%2\n\nNot moving the data will reset all the data for the new folder.")
                .arg(String(v(key))).arg(newPath)
        )
    }

    function _applyDirectory(moveFiles) {
        var error = AppSettings.moveDirectory(_pendingDirKey, _pendingDirPath, moveFiles)
        if (error !== "")
            notify(qsTr("Error"), error)
    }

    function _browseDirectory(key) {
        _browseTarget = key
        folderDialog.currentFolder = "file://" + String(v(key))
        folderDialog.open()
    }

    component DirRow: LFormRow {
        id: dirRow

        property string dirKey: ""
        property alias deletable: deleteButton.visible

        PathField {
            enabled: !root._foldersLocked
            text: String(root.v(dirRow.dirKey))
            placeholderText: qsTr("Select folder...")
            onCommitted: function(value) { root._askMove(dirRow.dirKey, value) }
            onBrowseRequested: root._browseDirectory(dirRow.dirKey)
        }

        // 固定占位列，保证各目录行的输入框右缘对齐
        Item {
            implicitWidth: Theme.controlHeightMd
            implicitHeight: Theme.controlHeightMd

            LIconButton {
                id: deleteButton
                anchors.fill: parent
                visible: false
                enabled: !root._foldersLocked
                iconName: "trash-2"
                tooltipText: qsTr("Delete all covers in this folder")
                onClicked: deleteCoversDialog.ask(
                    qsTr("Delete Covers"),
                    qsTr("This will permanently delete all .jpg and .png files in:\n%1\n\nThis action cannot be undone. Continue?")
                        .arg(String(root.v("covers_dir")))
                )
            }
        }
    }

    component AccentSwatch: AbstractButton {
        id: swatch

        property string accentKey: ""

        checkable: true
        checked: ThemeController.accent === accentKey
        implicitWidth: Theme.iconLg + Theme.spaceSm
        implicitHeight: Theme.iconLg + Theme.spaceSm
        onClicked: ThemeController.accent = accentKey

        background: Rectangle {
            radius: Theme.radiusCapsule
            color: Qt.rgba(0, 0, 0, 0)
            border.width: swatch.checked || swatch.visualFocus ? Theme.focusRingWidth : 0
            border.color: swatch.checked ? Theme.accentColorFor(swatch.accentKey) : Theme.focusRing
        }

        contentItem: Item {
            Rectangle {
                anchors.centerIn: parent
                width: Theme.iconLg - Theme.spaceXs
                height: width
                radius: Theme.radiusCapsule
                color: Theme.accentColorFor(swatch.accentKey)
            }
        }

        LToolTip {
            visible: swatch.hovered
            sourceItem: root.backdropSource
            text: swatch.accentKey
        }
    }

    LFormSection {
        width: parent.width
        title: qsTr("Settings")

        LFormRow {
            visible: root._features.wine
            label: qsTr("Font Folder")
            PathField {
                fieldObjectName: "fontFolderField"
                text: String(root.v("font_folder"))
                placeholderText: qsTr("Select folder to symlink fonts...")
                onCommitted: function(value) { AppSettings.setValue("font_folder", value) }
                onBrowseRequested: root._browseDirectory("font_folder")
            }
        }

        LFormRow {
            visible: root._features.gamescope
            label: qsTr("Gamescope")
            LSwitch {
                objectName: "gamescopeSwitch"
                enabled: AppSettings.gamescopeInstalled
                checked: AppSettings.gamescopeInstalled && root.v("gamescope_enabled")
                onToggled: AppSettings.setValue("gamescope_enabled", checked)
            }
            LTextField {
                objectName: "gamescopeParamsField"
                Layout.preferredWidth: Theme.space3xl * 10
                enabled: AppSettings.gamescopeInstalled
                text: String(root.v("gamescope_params"))
                placeholderText: qsTr("Parameters (e.g., -W 1920 -H 1080)")
                onEditingFinished: {
                    if (text !== String(root.v("gamescope_params")))
                        AppSettings.setValue("gamescope_params", text)
                }
            }
        }

        LFormRow {
            visible: root._features.upscaler
            label: qsTr("linux-rt-upscaler")
            LSwitch {
                objectName: "upscalerSwitch"
                enabled: AppSettings.upscalerInstalled
                checked: AppSettings.upscalerInstalled && root.v("rt_upscaler_enabled")
                onToggled: AppSettings.setValue("rt_upscaler_enabled", checked)
            }
            LTextField {
                objectName: "upscalerParamsField"
                Layout.preferredWidth: Theme.space3xl * 8
                enabled: AppSettings.upscalerInstalled
                text: String(root.v("rt_upscaler_params"))
                placeholderText: qsTr("Parameters (e.g., --profile 1080p --crop-top 19)")
                onEditingFinished: {
                    if (text !== String(root.v("rt_upscaler_params")))
                        AppSettings.setValue("rt_upscaler_params", text)
                }
            }
            LButton {
                objectName: "openUpscalerGuiButton"
                variant: "bordered"
                enabled: AppSettings.upscalerInstalled
                text: qsTr("Open GUI")
                onClicked: AppSettings.openUpscalerGui()

                LToolTip {
                    visible: parent.hovered
                    sourceItem: root.backdropSource
                    text: qsTr("Open the linux-rt-upscaler configuration interface")
                }
            }
        }

        LFormRow {
            visible: root._features.wine
            label: qsTr("Environment variables")

            ColumnLayout {
                spacing: Theme.spaceSm

                LCollapsible {
                    id: envCollapsible
                    objectName: "envCollapsible"
                    Layout.fillWidth: true
                    implicitWidth: envGrid.implicitWidth
                    expanded: root._envExpanded
                    // itemAt 不触发重算，借 count 建立依赖
                    collapsedHeight: envRepeater.count > 0 && envRepeater.itemAt(0)
                        ? envRepeater.itemAt(0).height : 0

                    GridLayout {
                        id: envGrid
                        columns: 2
                        columnSpacing: Theme.space2xl
                        rowSpacing: Theme.spaceXs

                        Repeater {
                            id: envRepeater
                            model: AppSettings.globalEnvVars

                            LCheckBox {
                                id: envCheckBox
                                objectName: "envCheckBox_" + modelData.id
                                required property int index
                                required property var modelData

                                readonly property bool _isExtra: index >= 2
                                readonly property int _extraRow: Math.max(0, Math.floor(index / 2) - 1)
                                readonly property real _fadeStart: Math.min(0.55, _extraRow * 0.12)
                                readonly property real _fadeSpan: 0.45

                                Layout.alignment: Qt.AlignLeft | Qt.AlignVCenter
                                // 保持参与布局避免两列跳变，收起时禁焦点与点击并随高度依次淡出
                                enabled: !_isExtra || root._envExpanded
                                focusPolicy: (!_isExtra || root._envExpanded) ? Qt.StrongFocus : Qt.NoFocus
                                opacity: !_isExtra ? 1.0 : Math.max(
                                    0.0,
                                    Math.min(1.0, (envCollapsible.progress - _fadeStart) / _fadeSpan)
                                )
                                text: modelData.name
                                checked: Boolean(AppSettings.globalEnvStates[modelData.id])
                                onToggled: AppSettings.setGlobalEnv(modelData.id, checked)

                                LToolTip {
                                    objectName: "envToolTip_" + envCheckBox.modelData.id
                                    visible: envCheckBox.hovered && envCheckBox.enabled
                                    sourceItem: root.backdropSource
                                    placement: "right"
                                    text: envCheckBox.modelData.text
                                }
                            }
                        }
                    }
                }

                RowLayout {
                    spacing: Theme.spaceSm

                    LButton {
                        objectName: "envShowMoreButton"
                        visible: AppSettings.globalEnvVars.length > 2
                        variant: "plain"
                        text: root._envExpanded ? qsTr("Show less") : qsTr("Show more...")
                        onClicked: root._envExpanded = !root._envExpanded
                    }

                    LButton {
                        objectName: "manageEnvVarsButton"
                        variant: "bordered"
                        text: qsTr("Manage Environment Variables")
                        onClicked: AppSettings.openEnvManager()
                    }
                }
            }
        }

        LFormRow {
            visible: root._features.wine
            label: qsTr("Winetools Auto DPI")
            description: qsTr("Launching Wine Utilities tools will automatically increase prefix's DPI in high resolution monitors for better visibility")
            LSwitch {
                objectName: "autoDpiSwitch"
                checked: root.v("auto_dpi_utilities")
                onToggled: AppSettings.setValue("auto_dpi_utilities", checked)
            }
        }

        LFormRow {
            label: qsTr("SteamGridDB API Key")
            SecretField {
                fieldObjectName: "sgdbKeyField"
                text: String(root.v("sgdb_api_key"))
                placeholderText: qsTr("Enter your API key...")
                onCommitted: function(value) { AppSettings.setValue("sgdb_api_key", value) }
            }
            LButton {
                variant: "plain"
                iconName: "external-link"
                text: qsTr("Get Key")
                onClicked: AppSettings.openUrl("https://www.steamgriddb.com/profile/preferences/api")

                LToolTip {
                    visible: parent.hovered
                    sourceItem: root.backdropSource
                    text: qsTr("Open SteamGridDB API settings in browser")
                }
            }
        }

        LFormRow {
            label: qsTr("Name autocomplete")
            LSegmented {
                objectName: "nameAutocompleteSegmented"
                model: [qsTr("VNDB"), qsTr("Bangumi"), qsTr("Ymgal"), qsTr("SteamGridDB"), qsTr("None")]
                currentIndex: Math.max(0, root._nameSources.indexOf(String(root.v("name_autocomplete"))))
                onActivated: function(idx) { AppSettings.setValue("name_autocomplete", root._nameSources[idx]) }
            }
        }

        LFormRow {
            label: qsTr("Log Level")
            LComboBox {
                objectName: "logLevelCombo"
                sourceItem: root.backdropSource
                model: root._logLevels
                currentIndex: Math.max(0, root._logLevels.indexOf(String(root.v("log_level"))))
                onActivated: function(idx) { AppSettings.setLogLevel(root._logLevels[idx]) }
            }
        }

        LFormRow {
            label: qsTr("Write logging to file")
            description: qsTr("Enabled by default and takes effect immediately. Logs are saved in %1 (keeps the last 5 runs per game).").arg(AppSettings.logsDirectory)
            LButton {
                objectName: "openLogsFolderButton"
                variant: "bordered"
                iconName: "folder"
                text: qsTr("Open Logs Folder")
                onClicked: AppSettings.openLogsFolder()
            }
            LSwitch {
                objectName: "logToFileSwitch"
                checked: root.v("log_to_file")
                onToggled: AppSettings.setValue("log_to_file", checked)
            }
        }

        LFormRow {
            label: qsTr("Show game logs in terminal")
            description: qsTr("Only affects terminal output, not the saved game logs.")
            LSwitch {
                objectName: "logWineSwitch"
                checked: root.v("log_wine")
                onToggled: AppSettings.setValue("log_wine", checked)
            }
        }

        LFormRow {
            label: qsTr("Diagnostics package")
            description: qsTr("Collects system info and recent logs to help report problems.")
            LButton {
                objectName: "exportDiagnosticsButton"
                variant: "bordered"
                iconName: "download"
                enabled: !Diagnostics.busy
                text: Diagnostics.busy ? qsTr("Exporting...") : qsTr("Export...")
                onClicked: Diagnostics.openForApp()
            }
        }
    }

    LFormSection {
        width: parent.width
        title: qsTr("Appearance")

        LFormRow {
            label: qsTr("Language")
            LComboBox {
                objectName: "languageCombo"
                sourceItem: root.backdropSource
                model: Language.languages.map(function(lang) { return lang.name })
                currentIndex: root._languageIndex()
                onActivated: function(idx) {
                    AppSettings.setLanguage(Language.languages[idx].code)
                }
            }
        }

        LFormRow {
            label: qsTr("Theme")
            LSegmented {
                objectName: "themeModeSegmented"
                model: [qsTr("System"), qsTr("Light"), qsTr("Dark")]
                currentIndex: Math.max(0, root._themeModes.indexOf(ThemeController.mode))
                onActivated: function(idx) { ThemeController.mode = root._themeModes[idx] }
            }
        }

        LFormRow {
            label: qsTr("Accent color")
            Row {
                spacing: Theme.spaceXs

                Repeater {
                    model: root._accentKeys

                    AccentSwatch {
                        required property string modelData

                        objectName: "accentSwatch_" + modelData
                        accentKey: modelData
                    }
                }
            }
        }

        LFormRow {
            label: qsTr("Reduce motion")
            LSwitch {
                objectName: "reduceMotionSwitch"
                checked: ThemeController.reduceMotion
                onToggled: ThemeController.reduceMotion = checked
            }
        }

        LFormRow {
            label: qsTr("Reduce transparency")
            LSwitch {
                objectName: "reduceTransparencySwitch"
                checked: ThemeController.reduceTransparency
                onToggled: ThemeController.reduceTransparency = checked
            }
        }

        LFormRow {
            label: qsTr("Dynamic glass optics")
            LSwitch {
                objectName: "liquidOpticsSwitch"
                enabled: !ThemeController.reduceTransparency && !ThemeController.reduceMotion
                checked: ThemeController.liquidOptics
                onToggled: ThemeController.liquidOptics = checked
            }
        }

        LFormRow {
            label: qsTr("Performance mode")
            LSwitch {
                objectName: "performanceModeSwitch"
                enabled: !ThemeController.reduceTransparency
                checked: ThemeController.performanceMode
                onToggled: ThemeController.performanceMode = checked
            }
        }

        LFormRow {
            label: qsTr("UI Zoom")
            LComboBox {
                objectName: "uiZoomCombo"
                sourceItem: root.backdropSource
                model: AppSettings.zoomSteps.map(function(step) { return Math.round(step * 100) + "%" })
                currentIndex: root._zoomIndex()
                onActivated: function(idx) {
                    if (AppSettings.setUiZoom(AppSettings.zoomSteps[idx]))
                        root.notify(
                            qsTr("UI Zoom Changed"),
                            qsTr("The UI zoom change will take effect after restarting the application.")
                        )
                }
            }
        }
    }

    Column {
        width: parent.width
        spacing: Theme.spaceSm

        LFormSection {
            width: parent.width
            title: qsTr("Directories")

            DirRow {
                visible: root._features.prefixes
                label: qsTr("Prefixes Dir")
                dirKey: "prefixes_dir"
            }
            DirRow {
                visible: root._features.runners
                label: qsTr("Wine Runners Dir")
                dirKey: "wine_runners_dir"
            }
            DirRow {
                visible: root._features.runners
                label: qsTr("Proton Runners Dir")
                dirKey: "proton_runners_dir"
            }
            DirRow {
                label: qsTr("Covers Dir")
                dirKey: "covers_dir"
                deletable: true
            }
            DirRow {
                label: qsTr("Timetrack Logs Dir")
                dirKey: "logs_dir"
            }
            LFormRow {
                label: qsTr("Game Screenshot Location")
                description: qsTr("Existing screenshots will not be moved when switching.")
                LSegmented {
                    objectName: "screenshotLocationSegmented"
                    compact: true
                    model: [qsTr("App Folder"), qsTr("Game Folder")]
                    currentIndex: AppSettings.screenshotLocation === "game" ? 1 : 0
                    onActivated: function(idx) {
                        AppSettings.screenshotLocation = idx === 1 ? "game" : "app"
                    }
                }
            }
        }

        Text {
            objectName: "directoriesNote"
            width: parent.width
            leftPadding: Theme.spaceMd
            rightPadding: Theme.spaceMd
            text: root._foldersLocked
                ? qsTr("Folder configuration is locked while a game is running.")
                : qsTr("Folder configuration paths. Changing the folder will move all current files in the folder to the new selected folder.\nUse an empty folder if modifying them. Restart the application after changing any of them.")
            font: Theme.footnote
            color: Theme.secondaryLabel
            wrapMode: Text.WordWrap
        }
    }

    LFormSection {
        width: parent.width
        visible: root._features.wine
        title: qsTr("Texthooker")

        LFormRow {
            label: qsTr("Enable texthooking")
            LSwitch {
                objectName: "texthookerSwitch"
                checked: root.v("texthooker.enabled")
                onToggled: AppSettings.setValue("texthooker.enabled", checked)
            }
        }

        LFormRow {
            label: qsTr("Texthooker Path")
            PathField {
                fieldObjectName: "texthookerPathField"
                text: String(root.v("texthooker.path"))
                placeholderText: qsTr("Select texthooker executable (e.g., Textractor.exe)...")
                onCommitted: function(value) { AppSettings.setValue("texthooker.path", value) }
                onBrowseRequested: texthookerDialog.open()
            }
        }
    }

    FolderDialog {
        id: folderDialog
        title: qsTr("Select Folder")
        onAccepted: {
            var path = root.urlToPath(selectedFolder)
            if (root._browseTarget === "font_folder")
                AppSettings.setValue("font_folder", path)
            else
                root._askMove(root._browseTarget, path)
        }
    }

    FileDialog {
        id: texthookerDialog
        title: qsTr("Select Texthooker Executable")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("Executables (*.exe)"), qsTr("All Files (*)")]
        onAccepted: AppSettings.setValue("texthooker.path", root.urlToPath(selectedFile))
    }

    ConfirmDialog {
        id: moveDialog
        objectName: "moveDirectoryDialog"
        parent: root.dialogParent
        sourceItem: root.backdropSource
        confirmText: qsTr("Move")
        alternateText: qsTr("Don't Move")
        onConfirmed: root._applyDirectory(true)
        onAlternated: root._applyDirectory(false)
        onRejected: AppSettings.revert(root._pendingDirKey)
    }

    LDialog {
        id: deleteCoversDialog
        objectName: "deleteCoversDialog"
        parent: root.dialogParent
        sourceItem: root.backdropSource
        implicitWidth: Math.max(Theme.space3xl * 12, Theme.slideConfirmWidth + leftPadding + rightPadding)

        property string message: ""

        function ask(titleText, messageText) {
            title = titleText
            message = messageText
            deleteCoversSlide.reset()
            open()
        }

        ColumnLayout {
            width: deleteCoversDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: deleteCoversDialog.message
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LSlideToConfirm {
                id: deleteCoversSlide
                objectName: "confirmDeleteCoversButton"
                Layout.fillWidth: true
                text: qsTr("Slide to delete covers")
                busyText: qsTr("Deleting...")
                doneText: qsTr("Deleted")
                destructive: true
                sourceItem: root.backdropSource
                onConfirmed: {
                    var error = AppSettings.deleteCovers()
                    deleteCoversSlide.finish()
                    deleteCoversDialog.accept()
                    if (error !== "")
                        root.notify(qsTr("Error"), error)
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                LButton {
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: deleteCoversDialog.reject()
                }
            }
        }
    }
}
