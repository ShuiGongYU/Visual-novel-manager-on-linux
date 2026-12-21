import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "../../dialogs"

// 整页英雄游戏详情视图：从卡片处弹簧展开，浮在封面底图上，承载启停与全部编辑项
Item {
    id: root
    objectName: "gameDetailPage"

    property bool opened: false
    property var selectedGame: ({})
    property Item sourceItem: null
    property Item dialogBackground: null
    property Item overlayParent: null
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
    property int bottomContentInset: Theme.dockHeight + Theme.floatInset * 3
    property rect originRect: Qt.rect(0, 0, 0, 0)
    property rect originCoverRect: Qt.rect(0, 0, 0, 0)

    property bool _active: false
    property bool _closingFromSelf: false
    property bool _tagsExpanded: false
    property bool _previewFrozen: false
    property rect _heroTargetRect: Qt.rect(0, 0, Theme.heroCoverWidth, Math.round(Theme.heroCoverWidth * Theme.cardAspectRatio))

    signal exportRequested(string gameName)
    signal deleteRequested(string gameName)
    signal requestCloseOrigin(string gameName)

    readonly property real _p: Math.max(0.0, Math.min(1.0, expandSpring.value))
    readonly property bool _hasOriginRect: root.originRect.width > 0 && root.originRect.height > 0
    readonly property bool _hasCoverOrigin: root.originCoverRect.width > 0 && root.originCoverRect.height > 0
    readonly property bool _morphing: !Motion.reduceMotion && root._hasOriginRect
    readonly property real _contentOpacity: root._morphing
        ? Math.max(0.0, Math.min(1.0, (root._p - Theme.detailContentFadeStart) / Theme.detailContentFadeSpan))
        : Math.max(0.0, Math.min(1.0, root._p / Theme.detailFadeSpan))
    readonly property real _shellScaleX: root._morphing
        ? (root.originRect.width / Math.max(1, root.width)) * (1.0 - root._p) + root._p
        : 1.0
    readonly property real _shellScaleY: root._morphing
        ? (root.originRect.height / Math.max(1, root.height)) * (1.0 - root._p) + root._p
        : 1.0
    readonly property real _shellTranslateX: root._morphing ? root.originRect.x * (1.0 - root._p) : 0.0
    readonly property real _shellTranslateY: root._morphing ? root.originRect.y * (1.0 - root._p) : 0.0

    readonly property var _statusKeys: ["not_started", "playing", "completed", "on_hold"]
    readonly property var _selectedTags: (root.selectedGame && root.selectedGame.tags) ? root.selectedGame.tags : []
    readonly property var _selectedDevelopers: (root.selectedGame && root.selectedGame.developers) ? root.selectedGame.developers : []
    readonly property var _selectedFolders: (root.selectedGame && root.selectedGame.folders) ? root.selectedGame.folders : []
    readonly property bool _isLaunching: GameEditor.mode === "edit"
        && !GameEditor.isRunning
        && GameEditor.originalName !== ""
        && LibraryViewModel.launchingName === GameEditor.originalName
    readonly property int _runStateIndex: GameEditor.isRunning ? 2 : (root._isLaunching ? 1 : 0)
    readonly property string _playtimeValue: (root.selectedGame && root.selectedGame.playtimeText)
        ? root.selectedGame.playtimeText
        : qsTr("0m")
    readonly property string _lastPlayedValue: (root.selectedGame && root.selectedGame.lastPlayedText)
        ? root.selectedGame.lastPlayedText
        : qsTr("Never")
    readonly property string _folderValue: root._selectedFolders.length > 0
        ? root._selectedFolders.join(", ")
        : qsTr("Ungrouped")

    visible: root._active || expandSpring.value > Theme.transitionEpsilon

    SpringValue {
        id: expandSpring
        objectName: "detailExpandSpring"
        preset: Motion.sheet
        value: 0.0
        target: root._previewFrozen ? value : (root._active ? 1.0 : 0.0)
        onSettledChanged: {
            if (!root._previewFrozen && settled && !root._active && root._closingFromSelf) {
                root._closingFromSelf = false
                if (GameEditor.mode !== "")
                    GameEditor.close()
            }
        }
    }

    function _updateHeroTargetRect() {
        if (heroCoverBox.width <= 0 || heroCoverBox.height <= 0)
            return
        var pt = heroCoverBox.mapToItem(detailShell, 0, 0)
        root._heroTargetRect = Qt.rect(pt.x, pt.y, heroCoverBox.width, heroCoverBox.height)
    }

    function previewTransitionAt(progress) {
        root._previewFrozen = true
        root._closingFromSelf = false
        root.opened = true
        root._active = true
        root._updateHeroTargetRect()
        expandSpring.jump(Math.max(0.0, Math.min(1.0, progress)))
    }

    function clearPreviewTransition() {
        root._previewFrozen = false
    }

    function open() {
        root._previewFrozen = false
        root._closingFromSelf = false
        root.opened = true
        root._active = true
        Qt.callLater(root._updateHeroTargetRect)
        stopSlide.reset()
        deleteSlide.reset()
        if (Motion.reduceMotion)
            expandSpring.jump(1.0)
    }

    function openFromRects(cardRect, coverRect) {
        root.originRect = cardRect
        root.originCoverRect = coverRect
        root.open()
    }

    function close() {
        if (!root._active && !root.opened)
            return
        root._previewFrozen = false
        if (GameEditor.mode === "edit" && GameEditor.originalName !== "")
            root.requestCloseOrigin(GameEditor.originalName)
        root._updateHeroTargetRect()
        root._closingFromSelf = true
        root.opened = false
        root._active = false
        if (Motion.reduceMotion) {
            expandSpring.jump(0.0)
            root._closingFromSelf = false
            if (GameEditor.mode !== "")
                GameEditor.close()
        }
    }

    function finishDelete() {
        deleteSlide.finish()
    }

    function finishStop() {
        stopSlide.finish()
    }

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

    Component.onCompleted: _syncTextFields()
    onWidthChanged: Qt.callLater(root._updateHeroTargetRect)
    onHeightChanged: Qt.callLater(root._updateHeroTargetRect)

    Shortcut {
        sequence: "Escape"
        enabled: root._active
            && GameEditor.subpage === ""
            && !savedataConfigSheet.opened
            && !manualTrackingSheet.opened
        onActivated: root.close()
    }

    // 防止点击穿透到下层网格卡片
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        hoverEnabled: true
    }

    Connections {
        target: GameEditor

        function onOriginalNameChanged() {
            if (GameEditor.mode === "edit" && GameEditor.originalName !== "" && LibraryViewModel.selectedName !== GameEditor.originalName)
                LibraryViewModel.selectedName = GameEditor.originalName
            tagAddField.text = ""
            root._tagsExpanded = false
            stopSlide.reset()
            deleteSlide.reset()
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

        function onIsRunningChanged() {
            if (!GameEditor.isRunning && stopSlide.phase === "busy")
                stopSlide.finish()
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

    Connections {
        target: LibraryViewModel
        function onGameDeleted(deletedName) {
            if (deletedName === GameEditor.originalName && deleteSlide.phase === "busy")
                deleteSlide.finish()
        }
    }

    // 形变外壳：通过 Translate + Scale 将卡片矩形平滑展开到全页，不驱动布局尺寸
    Item {
        id: detailShell
        width: root.width
        height: root.height
        transform: [
            Scale {
                origin.x: 0
                origin.y: 0
                xScale: root._shellScaleX
                yScale: root._shellScaleY
            },
            Translate {
                x: root._shellTranslateX
                y: root._shellTranslateY
            }
        ]

        // 过渡期圆角容器表面：圆角与边框随进度平滑融入全页
        Rectangle {
            anchors.fill: parent
            visible: root._morphing && root._p < Theme.detailTransitionDone
            radius: Theme.radiusCard * (1.0 - root._p)
            color: Theme.detailTransitionSurface
            border.width: Theme.borderWidth
            border.color: Theme.glassBorder
            opacity: 1.0 - root._p
        }

        CrossFade {
            id: subpageFade
            anchors.fill: parent
            opacity: root._contentOpacity
            currentIndex: GameEditor.subpage === "advanced" ? 1 : (GameEditor.subpage === "images" ? 2 : 0)

        // 主视图：英雄区 + 统计卡 + 全部编辑分区
        Flickable {
            id: scrollArea
            anchors.fill: parent
            clip: true
            contentWidth: width
            contentHeight: contentHost.implicitHeight + root.topContentInset + root.bottomContentInset + Theme.space2xl
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: LScrollBar {}
            onOriginYChanged: if (atYBeginning) contentY = originY

            Item {
                id: contentHost
                x: Math.max(Theme.contentInset, Math.round((scrollArea.width - width) / 2))
                y: root.topContentInset
                width: Math.min(scrollArea.width - Theme.contentInset * 2, Theme.detailContentMaxWidth)
                implicitHeight: mainCol.implicitHeight

                ColumnLayout {
                    id: mainCol
                    width: parent.width
                    spacing: Theme.spaceXl

                    // 顶部返回按钮
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceSm

                        LButton {
                            objectName: "detailBackButton"
                            variant: "bordered"
                            iconName: "chevron-left"
                            text: qsTr("Back to Library")
                            sourceItem: root.sourceItem
                            onClicked: root.close()
                        }

                        Item { Layout.fillWidth: true }
                    }

                    // 英雄头部区
                    RowLayout {
                        Layout.fillWidth: true
                        visible: GameEditor.mode === "edit"
                        spacing: Theme.space2xl

                        Rectangle {
                            id: heroCoverBox
                            Layout.alignment: Qt.AlignTop
                            Layout.preferredWidth: Theme.heroCoverWidth
                            Layout.preferredHeight: Math.round(Theme.heroCoverWidth * Theme.cardAspectRatio)
                            radius: Theme.radiusPanel
                            color: Theme.secondaryFill
                            border.width: Theme.borderWidth
                            border.color: Theme.glassBorder
                            opacity: flyingCover.visible ? 0.0 : 1.0
                            onXChanged: Qt.callLater(root._updateHeroTargetRect)
                            onYChanged: Qt.callLater(root._updateHeroTargetRect)

                            Text {
                                anchors.centerIn: parent
                                visible: coverImg.status !== Image.Ready
                                text: GameEditor.name ? String(GameEditor.name).charAt(0).toUpperCase() : "?"
                                font: Theme.largeTitle
                                color: Theme.secondaryLabel
                            }

                            LRoundedImage {
                                id: coverImg
                                anchors.fill: parent
                                source: GameEditor.coverUrl || ""
                                radius: Theme.radiusPanel
                                fillMode: Image.PreserveAspectCrop
                                asynchronous: true
                                sourceSize: Qt.size(480, 720)
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignVCenter
                            spacing: Theme.spaceMd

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

                            Text {
                                Layout.fillWidth: true
                                text: GameEditor.name || ""
                                font: Theme.largeTitle
                                color: Theme.label
                                wrapMode: Text.WordWrap
                            }

                            Text {
                                Layout.fillWidth: true
                                text: root._selectedDevelopers.length > 0
                                    ? root._selectedDevelopers.join(", ")
                                    : qsTr("Unknown Developer")
                                font: Theme.callout
                                color: Theme.secondaryLabel
                                wrapMode: Text.WordWrap
                            }

                            Flow {
                                Layout.fillWidth: true
                                visible: (GameEditor.links || []).length > 0
                                spacing: Theme.spaceMd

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

                            // 主操作行：开始游戏（三态交叉淡化）与快捷按钮
                            RowLayout {
                                Layout.fillWidth: true
                                Layout.topMargin: Theme.spaceXs
                                spacing: Theme.spaceMd

                                CrossFade {
                                    id: runButtonFade
                                    objectName: "detailRunStateFade"
                                    Layout.preferredHeight: Theme.controlHeightLg
                                    Layout.preferredWidth: Math.max(
                                        startGameBtn.implicitWidth,
                                        launchingBadge.implicitWidth,
                                        runningBadge.implicitWidth
                                    )
                                    currentIndex: root._runStateIndex

                                    LButton {
                                        id: startGameBtn
                                        objectName: "inspectorRunButton"
                                        anchors.fill: parent
                                        variant: "prominent"
                                        iconName: "play"
                                        text: qsTr("Start Game")
                                        onClicked: LibraryViewModel.launch(GameEditor.originalName)
                                    }

                                    Rectangle {
                                        id: launchingBadge
                                        anchors.fill: parent
                                        implicitWidth: launchingRow.implicitWidth + Theme.spaceXl * 2
                                        radius: Theme.radiusCapsule
                                        color: Theme.accent

                                        Row {
                                            id: launchingRow
                                            anchors.centerIn: parent
                                            spacing: Theme.spaceSm

                                            Rectangle {
                                                anchors.verticalCenter: parent.verticalCenter
                                                width: Theme.iconSm
                                                height: Theme.iconSm
                                                radius: Theme.radiusCapsule
                                                color: "transparent"
                                                border.width: Theme.focusRingWidth
                                                border.color: Theme.spinnerTrackOnAccent

                                                Rectangle {
                                                    width: Theme.spaceXs
                                                    height: Theme.spaceXs
                                                    radius: Theme.radiusCapsule
                                                    color: Theme.accentOn
                                                    anchors.top: parent.top
                                                    anchors.horizontalCenter: parent.horizontalCenter
                                                    anchors.topMargin: -Theme.borderWidth
                                                }

                                                RotationAnimation on rotation {
                                                    from: 0
                                                    to: 360
                                                    duration: Motion.spinnerPeriod
                                                    loops: Animation.Infinite
                                                    running: root._runStateIndex === 1 && !Motion.reduceMotion
                                                }
                                            }

                                            Text {
                                                anchors.verticalCenter: parent.verticalCenter
                                                text: qsTr("Launching...")
                                                font: Theme.headline
                                                color: Theme.accentOn
                                            }
                                        }
                                    }

                                    Rectangle {
                                        id: runningBadge
                                        anchors.fill: parent
                                        implicitWidth: runningRow.implicitWidth + Theme.spaceXl * 2
                                        radius: Theme.radiusCapsule
                                        color: Theme.successBadgeBg
                                        border.width: Theme.borderWidth
                                        border.color: Theme.successBorder

                                        Row {
                                            id: runningRow
                                            anchors.centerIn: parent
                                            spacing: Theme.spaceSm

                                            Rectangle {
                                                anchors.verticalCenter: parent.verticalCenter
                                                width: Theme.spaceSm
                                                height: Theme.spaceSm
                                                radius: Theme.radiusCapsule
                                                color: Theme.successText
                                            }

                                            Text {
                                                anchors.verticalCenter: parent.verticalCenter
                                                text: qsTr("Running · %1").arg(
                                                    (root.selectedGame && root.selectedGame.sessionPlaytime)
                                                        ? root.selectedGame.sessionPlaytime
                                                        : "00:00:00"
                                                )
                                                font: Theme.numeric
                                                color: Theme.successText
                                            }
                                        }
                                    }
                                }

                                LButton {
                                    objectName: "detailLogsButton"
                                    Layout.preferredHeight: Theme.controlHeightLg
                                    variant: "bordered"
                                    iconName: "terminal"
                                    text: qsTr("Show Logs")
                                    sourceItem: root.sourceItem
                                    onClicked: LibraryViewModel.openLogs(GameEditor.originalName)
                                }

                                LButton {
                                    objectName: "detailBrowseFilesButton"
                                    Layout.preferredHeight: Theme.controlHeightLg
                                    variant: "bordered"
                                    iconName: "folder"
                                    text: qsTr("Browse Files")
                                    sourceItem: root.sourceItem
                                    onClicked: LibraryViewModel.browseFiles(GameEditor.originalName)
                                }

                                LButton {
                                    objectName: "inspectorExportButton"
                                    Layout.preferredHeight: Theme.controlHeightLg
                                    variant: "bordered"
                                    iconName: "upload"
                                    text: qsTr("Export...")
                                    sourceItem: root.sourceItem
                                    onClicked: root.exportRequested(GameEditor.originalName)
                                }

                                Item { Layout.fillWidth: true }
                            }

                            // 运行中：滑动确认停止游戏
                            LSlideToConfirm {
                                id: stopSlide
                                objectName: "detailStopSlideConfirm"
                                visible: GameEditor.isRunning
                                Layout.preferredWidth: Theme.slideConfirmWidth
                                text: qsTr("Slide to stop game")
                                busyText: qsTr("Stopping...")
                                doneText: qsTr("Stopped")
                                destructive: true
                                sourceItem: root.sourceItem
                                onConfirmed: GameEditor.toggleRun()
                            }
                        }
                    }

                    // 新建模式标题
                    Text {
                        Layout.fillWidth: true
                        visible: GameEditor.mode === "create"
                        text: qsTr("New Game")
                        font: Theme.largeTitle
                        color: Theme.label
                    }

                    // 4 列统计摘要卡（实色半透，不套重玻璃）
                    RowLayout {
                        Layout.fillWidth: true
                        visible: GameEditor.mode === "edit"
                        spacing: Theme.spaceMd

                        Repeater {
                            model: [
                                { icon: "clock", label: qsTr("Playtime"), value: root._playtimeValue },
                                { icon: "play", label: qsTr("Last Played"), value: root._lastPlayedValue },
                                { icon: "layers", label: qsTr("Prefix"), value: GameEditor.prefix || "—" },
                                { icon: "folder", label: qsTr("Folders"), value: root._folderValue }
                            ]

                            delegate: Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.preferredHeight: Theme.heroStatCardHeight
                                radius: Theme.radiusCard
                                color: Theme.detailStatCardBg
                                border.width: Theme.borderWidth
                                border.color: Theme.separator

                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: Theme.spaceLg
                                    anchors.rightMargin: Theme.spaceLg
                                    spacing: Theme.spaceMd

                                    LIcon {
                                        name: modelData.icon
                                        size: Theme.iconMd
                                        color: Theme.accent
                                    }

                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: Theme.spaceXs / 2

                                        Text {
                                            Layout.fillWidth: true
                                            text: modelData.label
                                            font: Theme.callout
                                            color: Theme.secondaryLabel
                                            elide: Text.ElideRight
                                        }

                                        Text {
                                            Layout.fillWidth: true
                                            text: modelData.value
                                            font: Theme.title3
                                            color: Theme.label
                                            elide: Text.ElideRight
                                        }
                                    }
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

                        LFormRow {
                            label: qsTr("Developers:")

                            RowLayout {
                                spacing: Theme.spaceXs

                                Text {
                                    objectName: "inspectorDevelopersText"
                                    Layout.maximumWidth: Theme.space3xl * 8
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
                                Layout.preferredWidth: Theme.space3xl * 10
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
                                Layout.preferredWidth: Theme.space3xl * 9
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
                                    ? Theme.space3xl * 9
                                    : Theme.space3xl * 10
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
                                    Layout.preferredWidth: Theme.space3xl * 9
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
                                Layout.preferredWidth: Theme.space3xl * 7 + Theme.spaceLg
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
                                Layout.preferredWidth: Theme.space3xl * 9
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
                                Layout.preferredWidth: Theme.space3xl * 9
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

                    // 高级设置与图片管理入口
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

                    // 危险操作区：滑动确认删除游戏
                    LFormSection {
                        Layout.fillWidth: true
                        visible: GameEditor.mode === "edit"
                        title: qsTr("Danger Zone")

                        LFormRow {
                            label: qsTr("Delete Game")
                            description: qsTr("Remove this game from your library. Save files on disk will not be deleted.")

                            LSlideToConfirm {
                                id: deleteSlide
                                objectName: "detailDeleteSlideConfirm"
                                Layout.preferredWidth: Theme.slideConfirmWidth
                                text: qsTr("Slide to delete game")
                                busyText: qsTr("Deleting...")
                                doneText: qsTr("Deleted")
                                destructive: true
                                sourceItem: root.sourceItem
                                onConfirmed: root.deleteRequested(GameEditor.originalName)
                            }
                        }
                    }

                    // 新建模式底部取消按钮
                    RowLayout {
                        Layout.fillWidth: true
                        visible: GameEditor.mode === "create"

                        Item { Layout.fillWidth: true }

                        LButton {
                            objectName: "inspectorCancelCreateButton"
                            variant: "bordered"
                            text: qsTr("Cancel")
                            sourceItem: root.sourceItem
                            onClicked: root.close()
                        }
                    }
                }
            }
        }

        // 高级设置二级面板
        Item {
            id: advWrap
            anchors.fill: parent
            Item {
                x: Math.max(Theme.contentInset, Math.round((advWrap.width - width) / 2))
                y: root.topContentInset
                width: Math.min(advWrap.width - Theme.contentInset * 2, Theme.detailContentMaxWidth)
                height: Math.max(0, advWrap.height - root.topContentInset - root.bottomContentInset)

                AdvancedSettingsPanel {
                    anchors.fill: parent
                    backdropSource: root.sourceItem
                    dialogBackground: root.dialogBackground
                    overlayParent: root.overlayParent
                }
            }
        }

        // 图片管理二级面板
        Item {
            id: imgWrap
            anchors.fill: parent
            Item {
                x: Math.max(Theme.contentInset, Math.round((imgWrap.width - width) / 2))
                y: root.topContentInset
                width: Math.min(imgWrap.width - Theme.contentInset * 2, Theme.detailContentMaxWidth)
                height: Math.max(0, imgWrap.height - root.topContentInset - root.bottomContentInset)

                ImageManagerPanel {
                    anchors.fill: parent
                    backdropSource: root.sourceItem
                }
            }
        }
    }
    }

    // 共享封面飞行层：独立覆盖层从卡片封面矩形飞至英雄区封面矩形
    Item {
        id: flyingCover
        objectName: "flyingHeroCover"
        z: 50
        visible: root._morphing
            && root._hasCoverOrigin
            && root._p > Theme.transitionEpsilon
            && root._p < Theme.detailTransitionDone
            && GameEditor.mode === "edit"
            && String(GameEditor.coverUrl || "") !== ""
        width: Math.max(1, root._heroTargetRect.width)
        height: Math.max(1, root._heroTargetRect.height)

        transform: [
            Scale {
                origin.x: 0
                origin.y: 0
                xScale: (root.originCoverRect.width / Math.max(1, root._heroTargetRect.width)) * (1.0 - root._p) + root._p
                yScale: (root.originCoverRect.height / Math.max(1, root._heroTargetRect.height)) * (1.0 - root._p) + root._p
            },
            Translate {
                x: root.originCoverRect.x * (1.0 - root._p) + root._heroTargetRect.x * root._p
                y: root.originCoverRect.y * (1.0 - root._p) + root._heroTargetRect.y * root._p
            }
        ]

        LRoundedImage {
            anchors.fill: parent
            source: GameEditor.coverUrl || ""
            radius: Theme.inner(Theme.radiusCard, Theme.spaceXs) * (1.0 - root._p) + Theme.radiusPanel * root._p
            fillMode: Image.PreserveAspectCrop
            asynchronous: false
            sourceSize: Qt.size(480, 720)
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
