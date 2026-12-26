import QtQuick
import QtQuick.Layouts
import theme 1.0

// 画面增强共用面板：工具二选一、预设反推与切换、高级图形控件与原始参数框
Column {
    id: root

    property var displayParams: null
    property bool gamescopeSupported: true
    property bool upscalerSupported: true
    property bool gamescopeAvailable: false
    property bool upscalerAvailable: false
    property bool gamescopeEnabled: false
    property bool upscalerEnabled: false
    property string gamescopeParams: ""
    property string upscalerParams: ""
    property string gamescopeDownloadUrl: ""
    property string upscalerDownloadUrl: ""
    property bool showOpenUpscalerGui: false
    property Item backdropSource: null
    property string objectNamePrefix: ""
    // 变化时清掉未安装提示态，如切换游戏
    property string contextKey: ""
    // 前面还有同组表单行时补上分隔线
    property bool continuesSection: false

    signal toolSelected(string tool)
    signal paramsChangedByControl(string tool, string params)
    signal paramsEdited(string tool, string params)
    signal paramsEditingFinished(string tool, string params)
    signal downloadRequested(string url)
    signal openUpscalerGuiRequested()

    // 选中未安装工具时仅停留在提示态，不写入后端启用状态
    property string _pendingMissingTool: ""
    property bool _advancedExpanded: false

    readonly property string _enabledTool: {
        if (root.gamescopeSupported && root.gamescopeEnabled && root.gamescopeAvailable)
            return "gamescope"
        if (root.upscalerSupported && root.upscalerEnabled && root.upscalerAvailable)
            return "upscaler"
        return "off"
    }

    readonly property string currentTool: root._pendingMissingTool !== "" ? root._pendingMissingTool : root._enabledTool
    readonly property bool currentToolAvailable: {
        if (root.currentTool === "gamescope")
            return root.gamescopeAvailable
        if (root.currentTool === "upscaler")
            return root.upscalerAvailable
        return true
    }
    readonly property bool showToolOptions: root.currentTool !== "off" && root.currentToolAvailable
    readonly property string currentParams: {
        if (root.currentTool === "gamescope")
            return root.gamescopeParams
        if (root.currentTool === "upscaler")
            return root.upscalerParams
        return ""
    }
    readonly property string currentDownloadUrl: {
        if (root.currentTool === "gamescope")
            return root.gamescopeDownloadUrl
        if (root.currentTool === "upscaler")
            return root.upscalerDownloadUrl
        return ""
    }

    readonly property var _toolModel: {
        var list = [{ key: "off", text: qsTr("Off") }]
        if (root.gamescopeSupported)
            list.push({ key: "gamescope", text: qsTr("Gamescope") })
        if (root.upscalerSupported)
            list.push({ key: "upscaler", text: qsTr("linux-rt-upscaler") })
        return list
    }

    readonly property int _toolIndex: {
        for (var i = 0; i < root._toolModel.length; ++i) {
            if (root._toolModel[i].key === root.currentTool)
                return i
        }
        return 0
    }

    readonly property var parsed: {
        if (!root.displayParams || !root.showToolOptions)
            return { valid: true, preset: "custom" }
        return root.displayParams.parseParams(root.currentTool, root.currentParams)
    }
    readonly property bool paramsValid: root.parsed.valid !== false

    readonly property var _presetModel: {
        if (root.currentTool === "gamescope") {
            return [
                { key: "sharp_fullscreen", text: qsTr("Sharp Fullscreen") },
                { key: "pixel", text: qsTr("Pixel Crisp") },
                { key: "custom", text: qsTr("Custom") }
            ]
        }
        if (root.currentTool === "upscaler") {
            return [
                { key: "sharp_fullscreen", text: qsTr("Sharp Fullscreen") },
                { key: "custom", text: qsTr("Custom") }
            ]
        }
        return []
    }

    readonly property int _presetIndex: {
        var preset = String(root.parsed.preset || "custom")
        for (var i = 0; i < root._presetModel.length; ++i) {
            if (root._presetModel[i].key === preset)
                return i
        }
        return Math.max(0, root._presetModel.length - 1)
    }

    readonly property string _toolDescription: {
        if (root.currentTool === "gamescope") {
            return root.gamescopeAvailable
                ? qsTr("Runs the game in its own virtual screen. Helps with small windows, stretched images and fullscreen problems.")
                : qsTr("Not detected. Install gamescope and restart the app to use it.")
        }
        if (root.currentTool === "upscaler") {
            return root.upscalerAvailable
                ? qsTr("Upscales the game window in real time for a sharper picture. May display incompletely on some desktops; prefer Gamescope.")
                : qsTr("Not detected. Install linux-rt-upscaler and restart the app to use it.")
        }
        return qsTr("Use the game's original window without display scaling.")
    }

    readonly property var _scalerOptions: [
        { value: "auto", text: qsTr("Auto") },
        { value: "integer", text: qsTr("Integer") },
        { value: "fit", text: qsTr("Fit") },
        { value: "fill", text: qsTr("Fill") },
        { value: "stretch", text: qsTr("Stretch") }
    ]

    readonly property var _filterOptions: [
        { value: "linear", text: qsTr("Linear") },
        { value: "nearest", text: qsTr("Nearest") },
        { value: "pixel", text: qsTr("Pixel") },
        { value: "fsr", text: qsTr("FSR") },
        { value: "nis", text: qsTr("NIS") }
    ]

    readonly property var _modelOptions: [
        { value: "none", text: qsTr("None") },
        { value: "veryfast", text: qsTr("Very Fast") },
        { value: "faster", text: qsTr("Faster") },
        { value: "fast", text: qsTr("Fast") },
        { value: "3x12", text: "3x12" },
        { value: "4x12", text: "4x12" },
        { value: "4x16", text: "4x16" },
        { value: "4x24", text: "4x24" },
        { value: "4x32", text: "4x32" },
        { value: "8x32", text: "8x32" }
    ]

    readonly property var _upsamplerOptions: [
        { value: "lanczos", text: "Lanczos" },
        { value: "fsr", text: "FSR" },
        { value: "nis", text: "NIS" },
        { value: "crt", text: "CRT" }
    ]

    function _indexForValue(options, val) {
        for (var i = 0; i < options.length; ++i) {
            if (options[i].value === val)
                return i
        }
        return -1
    }

    function _applyControlChanges(changes) {
        if (!root.displayParams || !root.showToolOptions || !root.paramsValid)
            return
        var nextParams = root.displayParams.updateParams(root.currentTool, paramsField.text, changes)
        if (nextParams !== root.currentParams)
            root.paramsChangedByControl(root.currentTool, nextParams)
    }

    function _syncParamsText() {
        if (paramsField.text !== root.currentParams)
            paramsField.text = root.currentParams
    }

    width: parent ? parent.width : implicitWidth
    visible: root.gamescopeSupported || root.upscalerSupported

    on_EnabledToolChanged: root._pendingMissingTool = ""
    onContextKeyChanged: root._pendingMissingTool = ""
    onCurrentParamsChanged: _syncParamsText()
    onCurrentToolChanged: _syncParamsText()
    Component.onCompleted: _syncParamsText()

    // LFormRow 依据前面有高度的同级项决定是否画分隔线
    Item {
        visible: root.continuesSection
        width: parent.width
        height: Theme.borderWidth
    }

    LFormRow {
        label: qsTr("Upscaling tool")
        description: root._toolDescription

        LButton {
            objectName: root.objectNamePrefix + "DisplayDownloadButton"
            visible: root.currentTool !== "off" && !root.currentToolAvailable && root.currentDownloadUrl !== ""
            variant: "plain"
            iconName: "external-link"
            text: qsTr("Download")
            onClicked: root.downloadRequested(root.currentDownloadUrl)
        }

        LButton {
            objectName: root.objectNamePrefix + "OpenUpscalerGuiButton"
            variant: "bordered"
            visible: root.showOpenUpscalerGui && root.currentTool === "upscaler" && root.upscalerAvailable
            text: qsTr("Open GUI")
            onClicked: root.openUpscalerGuiRequested()

            LToolTip {
                visible: parent.hovered
                sourceItem: root.backdropSource
                text: qsTr("Open the linux-rt-upscaler configuration interface")
            }
        }

        LSegmented {
            id: toolSegmented
            objectName: root.objectNamePrefix + "DisplayToolSegmented"
            compact: true
            model: root._toolModel
            currentIndex: root._toolIndex
            onActivated: function(index) {
                var item = root._toolModel[index]
                if (!item)
                    return
                var key = String(item.key || "off")
                var available = (key === "gamescope") ? root.gamescopeAvailable
                    : (key === "upscaler") ? root.upscalerAvailable
                    : true
                if (!available) {
                    root._pendingMissingTool = key
                    return
                }
                root._pendingMissingTool = ""
                root.toolSelected(key)
            }
        }
    }

    LFormRow {
        visible: root.showToolOptions
        label: qsTr("Preset")

        LSegmented {
            id: presetSegmented
            objectName: root.objectNamePrefix + "DisplayPresetSegmented"
            compact: true
            model: root._presetModel
            currentIndex: root._presetIndex
            onActivated: function(index) {
                var item = root._presetModel[index]
                if (!item)
                    return
                var key = String(item.key || "")
                if (key === "custom") {
                    root._advancedExpanded = true
                    return
                }
                if (!root.displayParams)
                    return
                var presetParams = root.displayParams.presetParams(root.currentTool, key)
                if (presetParams !== "")
                    root.paramsChangedByControl(root.currentTool, presetParams)
            }
        }
    }

    LFormRow {
        visible: root.showToolOptions
        label: qsTr("Advanced")
        description: root._advancedExpanded
            ? qsTr("Fine-tune options or edit launch parameters directly.")
            : qsTr("Show detailed options and launch parameters.")

        LButton {
            objectName: root.objectNamePrefix + "DisplayAdvancedToggle"
            variant: "plain"
            iconName: root._advancedExpanded ? "chevron-down" : "chevron-right"
            text: root._advancedExpanded ? qsTr("Hide") : qsTr("Show")
            onClicked: root._advancedExpanded = !root._advancedExpanded
        }
    }

    LCollapsible {
        id: advancedCollapsible
        width: parent.width
        visible: root.showToolOptions
        expanded: root.showToolOptions && root._advancedExpanded

        Column {
            width: advancedCollapsible.width

            Text {
                objectName: root.objectNamePrefix + "DisplayParseWarning"
                width: parent.width
                leftPadding: Theme.spaceMd
                rightPadding: Theme.spaceMd
                topPadding: Theme.spaceSm
                bottomPadding: Theme.spaceSm
                visible: !root.paramsValid
                text: qsTr("Parameters could not be parsed (check for unclosed quotes). Controls are disabled; edit launch parameters directly below.")
                font: Theme.footnote
                color: Theme.warning
                wrapMode: Text.WordWrap
            }

            Column {
                objectName: root.objectNamePrefix + "DisplayControlsColumn"
                width: parent.width
                enabled: root.paramsValid

                // Gamescope 高级控件
                LFormRow {
                    visible: root.currentTool === "gamescope"
                    label: qsTr("Output resolution")
                    description: qsTr("Set to 0 to omit from launch parameters.")

                    LSpinBox {
                        id: gsOutW
                        from: 0
                        to: 16384
                        stepSize: 10
                        editable: true
                        value: Number(root.parsed.outputWidth || 0)
                        onValueModified: root._applyControlChanges({ outputWidth: value })
                    }
                    Text {
                        text: "×"
                        font: Theme.body
                        color: Theme.secondaryLabel
                    }
                    LSpinBox {
                        id: gsOutH
                        from: 0
                        to: 16384
                        stepSize: 10
                        editable: true
                        value: Number(root.parsed.outputHeight || 0)
                        onValueModified: root._applyControlChanges({ outputHeight: value })
                    }
                }

                LFormRow {
                    visible: root.currentTool === "gamescope"
                    label: qsTr("Game resolution")
                    description: qsTr("Leave at 0 for automatic.")

                    LSpinBox {
                        id: gsGameW
                        from: 0
                        to: 16384
                        stepSize: 10
                        editable: true
                        value: Number(root.parsed.nestedWidth || 0)
                        onValueModified: root._applyControlChanges({ nestedWidth: value })
                    }
                    Text {
                        text: "×"
                        font: Theme.body
                        color: Theme.secondaryLabel
                    }
                    LSpinBox {
                        id: gsGameH
                        from: 0
                        to: 16384
                        stepSize: 10
                        editable: true
                        value: Number(root.parsed.nestedHeight || 0)
                        onValueModified: root._applyControlChanges({ nestedHeight: value })
                    }
                }

                LFormRow {
                    visible: root.currentTool === "gamescope"
                    label: qsTr("Fullscreen")

                    LSwitch {
                        id: gsFullscreenSwitch
                        objectName: root.objectNamePrefix + "DisplayFullscreenSwitch"
                        checked: Boolean(root.parsed.fullscreen)
                        onToggled: root._applyControlChanges({ fullscreen: checked })
                    }
                }

                LFormRow {
                    visible: root.currentTool === "gamescope"
                    label: qsTr("Scaler")

                    LComboBox {
                        id: gsScalerCombo
                        objectName: root.objectNamePrefix + "DisplayScalerCombo"
                        sourceItem: root.backdropSource
                        model: root._scalerOptions
                        textRole: "text"
                        currentIndex: root._indexForValue(root._scalerOptions, root.parsed.scaler || "auto")
                        onActivated: function(index) {
                            var opt = root._scalerOptions[index]
                            if (opt)
                                root._applyControlChanges({ scaler: opt.value })
                        }
                    }
                }

                LFormRow {
                    visible: root.currentTool === "gamescope"
                    label: qsTr("Filter")

                    LComboBox {
                        id: gsFilterCombo
                        objectName: root.objectNamePrefix + "DisplayFilterCombo"
                        sourceItem: root.backdropSource
                        model: root._filterOptions
                        textRole: "text"
                        currentIndex: root._indexForValue(root._filterOptions, root.parsed.filter || "linear")
                        onActivated: function(index) {
                            var opt = root._filterOptions[index]
                            if (opt)
                                root._applyControlChanges({ filter: opt.value })
                        }
                    }
                }

                LFormRow {
                    visible: root.currentTool === "gamescope" && (root.parsed.filter === "fsr" || root.parsed.filter === "nis")
                    label: qsTr("Sharpness")
                    description: qsTr("Higher is sharper (0–20).")

                    LSlider {
                        id: gsSharpnessSlider
                        objectName: root.objectNamePrefix + "DisplaySharpnessSlider"
                        from: 0
                        to: 20
                        stepSize: 1

                        readonly property bool explicitValue: root.parsed.sharpness !== undefined && Number(root.parsed.sharpness) >= 0
                        readonly property int savedValue: explicitValue ? Math.round(Number(root.parsed.sharpness)) : 18

                        Binding {
                            target: gsSharpnessSlider
                            property: "value"
                            value: gsSharpnessSlider.savedValue
                            when: !gsSharpnessSlider.pressed
                            restoreMode: Binding.RestoreNone
                        }

                        function commitValue() {
                            var next = Math.round(value)
                            if (next !== savedValue)
                                root._applyControlChanges({ sharpness: next })
                        }

                        onPressedChanged: {
                            if (!pressed)
                                commitValue()
                        }
                        onMoved: {
                            // 键盘调节不经过 pressed 状态切换
                            if (!pressed)
                                commitValue()
                        }
                    }
                    Text {
                        objectName: root.objectNamePrefix + "DisplaySharpnessValue"
                        Layout.preferredWidth: Theme.spaceXl + Theme.spaceSm
                        horizontalAlignment: Text.AlignRight
                        text: (gsSharpnessSlider.explicitValue || Math.round(gsSharpnessSlider.value) !== gsSharpnessSlider.savedValue)
                            ? String(Math.round(gsSharpnessSlider.value))
                            : qsTr("Auto")
                        font: Theme.numeric
                        color: Theme.secondaryLabel
                    }
                }

                // linux-rt-upscaler 高级控件
                LFormRow {
                    visible: root.currentTool === "upscaler"
                    label: qsTr("Quality model")
                    description: qsTr("Ordered from fastest to highest quality.")

                    LComboBox {
                        id: upModelCombo
                        objectName: root.objectNamePrefix + "DisplayModelCombo"
                        sourceItem: root.backdropSource
                        model: root._modelOptions
                        textRole: "text"
                        currentIndex: root._indexForValue(root._modelOptions, root.parsed.model || "fast")
                        onActivated: function(index) {
                            var opt = root._modelOptions[index]
                            if (opt)
                                root._applyControlChanges({ model: opt.value })
                        }
                    }
                }

                LFormRow {
                    visible: root.currentTool === "upscaler"
                    label: qsTr("Upsampler")

                    LComboBox {
                        id: upUpsamplerCombo
                        objectName: root.objectNamePrefix + "DisplayUpsamplerCombo"
                        sourceItem: root.backdropSource
                        model: root._upsamplerOptions
                        textRole: "text"
                        currentIndex: root._indexForValue(root._upsamplerOptions, root.parsed.upsampler || "lanczos")
                        onActivated: function(index) {
                            var opt = root._upsamplerOptions[index]
                            if (opt)
                                root._applyControlChanges({ upsampler: opt.value })
                        }
                    }
                }

                LFormRow {
                    visible: root.currentTool === "upscaler"
                    label: qsTr("Crop edges (px)")
                    description: qsTr("Top, bottom, left, right.")

                    GridLayout {
                        columns: 2
                        rowSpacing: Theme.spaceXs
                        columnSpacing: Theme.spaceSm

                        LSpinBox {
                            implicitWidth: Theme.space3xl * 3
                            from: 0
                            to: 4096
                            editable: true
                            suffix: "px"
                            value: Number(root.parsed.cropTop || 0)
                            onValueModified: root._applyControlChanges({ cropTop: value })
                        }
                        LSpinBox {
                            implicitWidth: Theme.space3xl * 3
                            from: 0
                            to: 4096
                            editable: true
                            suffix: "px"
                            value: Number(root.parsed.cropBottom || 0)
                            onValueModified: root._applyControlChanges({ cropBottom: value })
                        }
                        LSpinBox {
                            implicitWidth: Theme.space3xl * 3
                            from: 0
                            to: 4096
                            editable: true
                            suffix: "px"
                            value: Number(root.parsed.cropLeft || 0)
                            onValueModified: root._applyControlChanges({ cropLeft: value })
                        }
                        LSpinBox {
                            implicitWidth: Theme.space3xl * 3
                            from: 0
                            to: 4096
                            editable: true
                            suffix: "px"
                            value: Number(root.parsed.cropRight || 0)
                            onValueModified: root._applyControlChanges({ cropRight: value })
                        }
                    }
                }
            }

            LFormRow {
                label: qsTr("Launch parameters")

                LTextField {
                    id: paramsField
                    objectName: root.objectNamePrefix + "DisplayParamsField"
                    Layout.fillWidth: true
                    Layout.preferredWidth: Theme.space3xl * 8
                    placeholderText: root.currentTool === "gamescope"
                        ? "-W 1920 -H 1080 -f -F fsr"
                        : "-m fast -U lanczos"
                    onTextEdited: root.paramsEdited(root.currentTool, text)
                    onEditingFinished: root.paramsEditingFinished(root.currentTool, text)
                }
            }
        }
    }
}
