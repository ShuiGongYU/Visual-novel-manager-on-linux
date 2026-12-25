import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "library"
import "../dialogs"

// 游戏库页面：继续游玩大卡、封面网格、悬停底图预览、英雄详情页与右键菜单
Item {
    id: root

    property var navModel: NavigationModel
    property Item backdropSource: null
    property Item overlayParent: null
    property real stageOpacity: 1.0
    property bool detailOpened: false
    property real detailProgress: 0.0
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
    property int bottomContentInset: Theme.dockHeight + Theme.floatInset * 3

    readonly property int _minCellWidth: Theme.cardMinWidth
    readonly property int _cardAspectH: Math.round((_minCellWidth - Theme.spaceMd) * Theme.cardAspectRatio)
    readonly property int _cellHeight: _cardAspectH + Theme.space3xl + Theme.spaceMd
    readonly property bool _showContinueSection: LibraryViewModel.filterKind === "all"
        && !LibraryViewModel.searchActive

    readonly property bool hasOpenPopup: (
        addGameMenu.visible
        || Boolean(gameContextMenu.item && gameContextMenu.item.hasOpenPopup)
        || runInPrefixSheet.visible
        || syncFailureDialog.visible
        || savedataConflictDialog.visible
        || pregameSyncProgressDialog.visible
        || runtimeSetupDialog.visible
        || preflightWarningDialog.visible
        || libraryErrorDialog.visible
        || prefixWarningDialog.visible
        || runExeFileDialog.visible
    )

    property string _pendingFailureId: ""
    property string _pendingFailureMessage: ""
    property string _pendingPreflightId: ""
    property string _pendingPreflightMessage: ""
    property string _syncStepText: ""
    property string _errorTitle: ""
    property string _errorMessage: ""
    property string _errorLogGameName: ""
    property string _prefixWarningTitle: ""
    property string _prefixWarningMessage: ""

    function openRunInPrefix() {
        runExePathField.text = ""
        runInPrefixSheet.open()
    }

    function _rectsForItem(cardItem, coverItem) {
        var target = root.overlayParent ? root.overlayParent : root
        if (!cardItem) {
            return {
                card: Qt.rect(0, 0, 0, 0),
                cover: Qt.rect(0, 0, 0, 0)
            }
        }
        var pt = cardItem.mapToItem(target, 0, 0)
        var cardRect = Qt.rect(pt.x, pt.y, cardItem.width, cardItem.height)
        var coverRect = cardRect
        if (coverItem && coverItem.width > 0 && coverItem.height > 0) {
            var cpt = coverItem.mapToItem(target, 0, 0)
            coverRect = Qt.rect(cpt.x, cpt.y, coverItem.width, coverItem.height)
        }
        return { card: cardRect, cover: coverRect }
    }

    function _isRectVisibleInViewport(rectItem) {
        var target = root.overlayParent ? root.overlayParent : root
        var topBound = root.topContentInset - Theme.controlHeightLg
        var bottomBound = target.height - root.bottomContentInset + Theme.dockHeight
        return rectItem.y + rectItem.height > topBound && rectItem.y < bottomBound
            && rectItem.x + rectItem.width > 0 && rectItem.x < target.width
    }

    function findCardRects(gameName) {
        var content = flatGridView.contentItem
        if (content && content.childItems) {
            var items = content.childItems
            for (var i = 0; i < items.length; ++i) {
                var child = items[i]
                if (child && child.name === gameName && child.cardVisual) {
                    var rects = root._rectsForItem(child.cardVisual, child.coverVisual)
                    if (root._isRectVisibleInViewport(rects.card))
                        return rects
                }
            }
        }
        return {
            card: Qt.rect(0, 0, 0, 0),
            cover: Qt.rect(0, 0, 0, 0)
        }
    }

    function openGameDetailFromCard(gameName, cardItem, coverItem) {
        LibraryViewModel.selectedName = gameName
        var rects = root._rectsForItem(cardItem, coverItem)
        var win = root.Window.window
        if (win && typeof win.openGameDetail === "function")
            win.openGameDetail(gameName, rects.card, rects.cover, "library")
        else
            GameEditor.load(gameName)
    }

    function openGameContextMenu(name, anchorItem, mx, my) {
        gameContextMenu.ensure().openForGame(name, anchorItem, mx, my)
    }

    // 顶部「继续游玩」横向大卡
    component ContinueCard: Item {
        id: featRoot

        required property string name
        required property url coverUrl
        required property string lastPlayed
        required property string playtimeText
        required property bool isRunning
        required property string displayName
        required property string subtitle

        readonly property bool selected: LibraryViewModel.selectedName === name
        readonly property string initialChar: displayName.length > 0 ? displayName.charAt(0).toUpperCase() : "?"
        readonly property Item cardVisual: featFrame
        readonly property Item coverVisual: featFrame

        height: Theme.featuredCardHeight

        SpringValue {
            id: featLift
            preset: Motion.hoverY
            value: 0.0
            target: (featMouse.containsMouse && !Motion.reduceMotion) ? 1.0 : 0.0
        }

        Rectangle {
            id: featFrame
            anchors.fill: parent
            y: -featLift.value * Theme.cardHoverLift
            radius: Theme.radiusCard
            color: Theme.secondaryFill
            border.width: featRoot.selected ? Theme.focusRingWidth : Theme.borderWidth
            border.color: featRoot.selected ? Theme.accent : Theme.glassBorder

            Text {
                anchors.centerIn: parent
                visible: featImg.status !== Image.Ready
                text: featRoot.initialChar
                font: Theme.largeTitle
                color: Theme.secondaryLabel
            }

            LRoundedImage {
                id: featImg
                anchors.fill: parent
                source: featRoot.coverUrl
                radius: Theme.radiusCard
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                sourceSize: Qt.size(640, 360)
            }

            Rectangle {
                anchors.fill: parent
                radius: Theme.radiusCard
                gradient: Gradient {
                    GradientStop { position: 0.0; color: Theme.mediaGradientTop }
                    GradientStop { position: 1.0; color: Theme.mediaGradientBottom }
                }
            }

            // 悬停镜面高光
            Rectangle {
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                height: Math.round(parent.height * Theme.cardSheenHeightRatio)
                radius: Theme.radiusCard
                opacity: Theme.cardSheenBaseOpacity + featLift.value * Theme.cardSheenHoverOpacity
                gradient: Gradient {
                    GradientStop { position: 0.0; color: Theme.textOnMedia }
                    GradientStop { position: 1.0; color: "transparent" }
                }
            }

            LBadge {
                anchors.top: parent.top
                anchors.right: parent.right
                anchors.margins: Theme.spaceSm
                visible: featRoot.isRunning
                text: qsTr("Running")
                variant: "success"
            }

            ColumnLayout {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: Theme.spaceMd
                spacing: Theme.spaceXs / 2

                Text {
                    Layout.fillWidth: true
                    text: featRoot.displayName
                    font: Theme.title3
                    color: Theme.textOnMedia
                    elide: Text.ElideRight
                }

                Text {
                    Layout.fillWidth: true
                    text: {
                        var left = featRoot.lastPlayed !== "" ? featRoot.lastPlayed : featRoot.subtitle
                        if (featRoot.playtimeText !== "")
                            return qsTr("%1  ·  %2").arg(left).arg(featRoot.playtimeText)
                        return left
                    }
                    font: Theme.callout
                    color: Theme.textOnMediaSecondary
                    elide: Text.ElideRight
                }
            }

            MouseArea {
                id: featMouse
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                cursorShape: Qt.PointingHandCursor
                onClicked: function(mouse) {
                    if (mouse.button === Qt.RightButton) {
                        LibraryViewModel.selectedName = featRoot.name
                        root.openGameContextMenu(featRoot.name, featFrame, mouse.x, mouse.y)
                    } else {
                        root.openGameDetailFromCard(featRoot.name, featFrame, featFrame)
                    }
                }
                onDoubleClicked: function(mouse) {
                    if (mouse.button === Qt.LeftButton)
                        LibraryViewModel.launch(featRoot.name)
                }
            }
        }
    }

    LReveal { id: emptyReveal; shown: LibraryViewModel.totalCount === 0 && !root.detailOpened }
    LReveal { id: gridReveal; shown: LibraryViewModel.filteredCount > 0 }
    LReveal { id: noMatchReveal; shown: LibraryViewModel.totalCount > 0 && LibraryViewModel.filteredCount === 0 && !root.detailOpened }

    // 切换筛选分类时网格重新淡入，输入搜索词不触发
    SpringValue {
        id: filterSwap
        preset: Motion.fade
        settleOnLoad: true
        target: 1.0
    }

    function openExport(name, fromInspector) {
        gameContextMenu.ensure().openExport(name, fromInspector)
    }

    Connections {
        target: LibraryViewModel
        function onFilterChanged() {
            filterSwap.snap(0.0)
        }
    }

    // 切换分类已有整体淡入，不叠加卡片重排
    LItemTransitions {
        id: gridTransitions
        enabled: filterSwap.settled
    }

    // 平铺封面网格（头部内嵌「继续游玩」大卡，整体从悬浮顶栏与 Dock 下方滚过）
    GridView {
        id: flatGridView
        objectName: "flatGridView"
        anchors.fill: parent
        anchors.leftMargin: Theme.contentInset
        anchors.rightMargin: Theme.contentInset
        readonly property real _detailFade: Math.max(0.0, 1.0 - root.detailProgress * Theme.gridFadeOutMultiplier)
        visible: gridReveal.present && _detailFade > Theme.transitionEpsilon
        opacity: _detailFade * filterSwap.value * gridReveal.value
        enabled: !root.detailOpened
        clip: true
        readonly property int columns: Math.max(1, Math.floor(width / root._minCellWidth))
        cellWidth: Math.floor(width / columns)
        cellHeight: root._cellHeight
        model: LibraryViewModel.model
        add: gridTransitions.add
        remove: gridTransitions.remove
        move: gridTransitions.displaced
        displaced: gridTransitions.displaced
        ScrollBar.vertical: LScrollBar {}
        // 头部展开时 originY 先变，需沿用变化前的贴顶状态
        property bool _pinnedToTop: true
        onContentYChanged: _pinnedToTop = contentY <= originY + 1
        onOriginYChanged: if (_pinnedToTop) contentY = originY

        header: Column {
            width: flatGridView.width
            bottomPadding: Theme.spaceSm

            Item {
                width: 1
                height: root.topContentInset
            }

            // 「继续游玩」横向大卡（仅在全部游戏且无搜索词时展示）
            LCollapsible {
                objectName: "continueSection"
                width: parent.width
                expanded: root._showContinueSection && continueRepeater.count > 0
                visible: contentActive
                opacity: progress

                Column {
                    width: parent.width
                    spacing: Theme.spaceSm
                    bottomPadding: Theme.spaceLg

                    Text {
                        text: qsTr("Continue Playing")
                        font: Theme.title2
                        color: Theme.label
                    }

                    Row {
                        id: continueRow
                        width: parent.width
                        spacing: Theme.spaceMd

                        Repeater {
                            id: continueRepeater
                            model: LibraryViewModel.continueModel

                            delegate: ContinueCard {
                                width: Math.floor(
                                    (continueRow.width - Math.max(0, continueRepeater.count - 1) * Theme.spaceMd)
                                    / Math.max(1, continueRepeater.count)
                                )
                            }
                        }
                    }
                }
            }

            Text {
                width: parent.width
                text: qsTr("All Games (%1)").arg(LibraryViewModel.filteredCount)
                font: Theme.title2
                color: Theme.label
            }
        }

        footer: Item {
            width: 1
            height: root.bottomContentInset
        }

        delegate: LGameCoverCard {
            width: flatGridView.cellWidth
            height: flatGridView.cellHeight
            selected: LibraryViewModel.selectedName === name
            draggable: true
            dragLayer: dragOverlayProxy.parent
            onClicked: function(cardItem, coverItem) {
                root.openGameDetailFromCard(name, cardItem, coverItem)
            }
            onDoubleClicked: LibraryViewModel.launch(name)
            onRightClicked: function(anchorItem, mx, my) {
                LibraryViewModel.selectedName = name
                root.openGameContextMenu(name, anchorItem, mx, my)
            }
            onDragStarted: function(px, py, originX, originY) {
                dragOverlayProxy.beginDrag(name, coverUrl, px, py, originX, originY)
            }
            onDragMoved: function(px, py) {
                dragOverlayProxy.moveDrag(px, py)
            }
            onDragEnded: dragOverlayProxy.endDrag()
        }
    }

    // 空状态：库中尚无游戏
    LCard {
        id: emptyLibraryCard
        objectName: "emptyLibraryCard"
        anchors.centerIn: parent
        anchors.verticalCenterOffset: root.topContentInset / 2
        visible: emptyReveal.present
        opacity: emptyReveal.value
        width: Math.min(parent.width - Theme.contentInset * 2, Theme.space3xl * 13)
        padding: Theme.space2xl

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceLg

            Rectangle {
                Layout.alignment: Qt.AlignHCenter
                width: Theme.space3xl * 2
                height: Theme.space3xl * 2
                radius: Theme.radiusPanel
                color: Theme.accentSubtle

                LIcon {
                    anchors.centerIn: parent
                    name: "gamepad-2"
                    size: Theme.iconLg + Theme.spaceSm
                    color: Theme.accent
                }
            }

            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                text: qsTr("No Games Yet")
                font: Theme.title2
                color: Theme.label
            }

            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                text: qsTr("Add your first game or import an existing configuration JSON.")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                spacing: Theme.spaceMd

                LButton {
                    objectName: "emptyLibraryImportButton"
                    variant: "bordered"
                    iconName: "download"
                    text: qsTr("Import")
                    onClicked: ImportCenter.openCenter("folder")
                }

                LButton {
                    id: emptyAddGameButton
                    objectName: "emptyLibraryAddGameButton"
                    variant: "prominent"
                    iconName: "plus"
                    text: qsTr("Add Game")
                    onClicked: addGameMenu.toggleAt(emptyAddGameButton, 0, emptyAddGameButton.height + Theme.spaceSm)
                }
            }
        }
    }

    // 空状态：搜索或标签筛选无结果
    LCard {
        id: noSearchResultsCard
        objectName: "noSearchResultsCard"
        anchors.centerIn: parent
        anchors.verticalCenterOffset: root.topContentInset / 2
        visible: noMatchReveal.present
        opacity: noMatchReveal.value
        width: Math.min(parent.width - Theme.contentInset * 2, Theme.space3xl * 12)
        padding: Theme.space2xl

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceMd

            LIcon {
                Layout.alignment: Qt.AlignHCenter
                name: "search"
                size: Theme.iconLg + Theme.spaceSm
                color: Theme.secondaryLabel
            }

            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                text: qsTr("No Matching Games")
                font: Theme.title2
                color: Theme.label
            }

            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                text: qsTr("Try a different search keyword or switch category.")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }
        }
    }

    LGameDragProxy {
        id: dragOverlayProxy
        objectName: "gameDragProxy"
        parent: root.overlayParent ? root.overlayParent : root
    }

    LAddGameMenu {
        id: addGameMenu
        sourceItem: root.backdropSource
    }

    LLazyPopup {
        id: gameContextMenu
        sourceComponent: LGameContextMenu {
            backdropSource: root.backdropSource
            overlayParent: root.overlayParent
            onEditRequested: function(gameName) {
                root.openGameDetailFromCard(gameName, null, null)
            }
            onAdvancedRequested: function(gameName) {
                LibraryViewModel.selectedName = gameName
                var win = root.Window.window
                if (win && typeof win.openGameDetailAdvanced === "function")
                    win.openGameDetailAdvanced(gameName, "library")
            }
            onImagesRequested: function(gameName) {
                LibraryViewModel.selectedName = gameName
                var win = root.Window.window
                if (win && typeof win.openGameDetailImages === "function")
                    win.openGameDetailImages(gameName, "library")
            }
        }
    }

    // 运行于 Prefix 面板
    LSheet {
        id: runInPrefixSheet
        objectName: "runInPrefixSheet"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        title: qsTr("Run in Prefix")

        LFormSection {
            Layout.fillWidth: true

            LFormRow {
                label: qsTr("Executable:")
                RowLayout {
                    spacing: Theme.spaceSm
                    LTextField {
                        id: runExePathField
                        Layout.preferredWidth: Theme.space3xl * 6
                        placeholderText: qsTr("Select Game Executable")
                    }
                    LButton {
                        variant: "bordered"
                        text: qsTr("Browse")
                        onClicked: runExeFileDialog.open()
                    }
                }
            }

            LFormRow {
                label: qsTr("Prefix:")
                LComboBox {
                    id: runPrefixCombo
                    sourceItem: root.backdropSource
                    model: LibraryViewModel.availablePrefixes
                }
            }
        }

        footerData: [
            Item { Layout.fillWidth: true },
            LButton {
                variant: "bordered"
                text: qsTr("Cancel")
                onClicked: runInPrefixSheet.close()
            },
            LButton {
                variant: "prominent"
                text: qsTr("Run")
                enabled: runExePathField.text.trim() !== "" && runPrefixCombo.currentText !== ""
                onClicked: {
                    LibraryViewModel.runInPrefix(runExePathField.text, runPrefixCombo.currentText)
                    runInPrefixSheet.close()
                }
            }
        ]
    }

    // 启动前云同步失败询问
    LDialog {
        id: syncFailureDialog
        objectName: "syncFailureDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        closePolicy: Popup.NoAutoClose
        implicitWidth: Math.max(Theme.space3xl * 13, failureBtns.implicitWidth + leftPadding + rightPadding)
        title: qsTr("Sync Failed")

        ColumnLayout {
            width: syncFailureDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr(
                    "Cloud sync failed:\n\n%1\n\nDo you want to launch the game anyway using local data?"
                ).arg(root._pendingFailureMessage)
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            RowLayout {
                id: failureBtns
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                Item { Layout.fillWidth: true }

                LButton {
                    variant: "bordered"
                    text: qsTr("No")
                    onClicked: {
                        syncFailureDialog.close()
                        LibraryViewModel.answerFailure(root._pendingFailureId, false)
                    }
                }

                LButton {
                    variant: "prominent"
                    text: qsTr("Yes")
                    onClicked: {
                        syncFailureDialog.close()
                        LibraryViewModel.answerFailure(root._pendingFailureId, true)
                    }
                }
            }
        }
    }

    SavedataConflictDialog {
        id: savedataConflictDialog
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        onAnswered: function(requestId, resolution) {
            LibraryViewModel.answerConflict(requestId, resolution)
        }
    }

    // 启动前云同步进度弹窗
    LDialog {
        id: pregameSyncProgressDialog
        objectName: "pregameSyncProgressDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        closePolicy: Popup.NoAutoClose
        implicitWidth: Theme.space3xl * 13
        title: qsTr("Cloud Sync")

        ColumnLayout {
            width: pregameSyncProgressDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: root._syncStepText
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LProgressBar {
                Layout.fillWidth: true
                indeterminate: true
            }
        }
    }

    // Steam Runtime 下载与准备弹窗
    LDialog {
        id: runtimeSetupDialog
        objectName: "runtimeSetupDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        closePolicy: Popup.NoAutoClose
        implicitWidth: Theme.space3xl * 13
        title: qsTr("Preparing game runtime")

        ColumnLayout {
            width: runtimeSetupDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Downloading and setting up Steam Runtime...")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LProgressBar {
                Layout.fillWidth: true
                indeterminate: true
            }
        }
    }

    // 启动前环境预检警告
    LDialog {
        id: preflightWarningDialog
        objectName: "preflightWarningDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        closePolicy: Popup.NoAutoClose
        implicitWidth: Math.max(Theme.space3xl * 13, preflightBtns.implicitWidth + leftPadding + rightPadding)
        title: qsTr("Launch Pre-check Warning")

        ColumnLayout {
            width: preflightWarningDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: root._pendingPreflightMessage
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            RowLayout {
                id: preflightBtns
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                Item { Layout.fillWidth: true }

                LButton {
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: {
                        preflightWarningDialog.close()
                        LibraryViewModel.answerPreflightWarning(root._pendingPreflightId, false)
                    }
                }

                LButton {
                    variant: "prominent"
                    text: qsTr("Launch Anyway")
                    onClicked: {
                        preflightWarningDialog.close()
                        LibraryViewModel.answerPreflightWarning(root._pendingPreflightId, true)
                    }
                }
            }
        }
    }

    // 通用错误提示框
    LDialog {
        id: libraryErrorDialog
        objectName: "libraryErrorDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Theme.space3xl * 13
        title: root._errorTitle

        ColumnLayout {
            width: libraryErrorDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: root._errorMessage
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                Item { Layout.fillWidth: true }

                LButton {
                    visible: root._errorLogGameName !== ""
                    variant: "bordered"
                    text: qsTr("View Logs")
                    onClicked: {
                        var targetGame = root._errorLogGameName
                        libraryErrorDialog.accept()
                        LibraryViewModel.openLogs(targetGame)
                    }
                }

                LButton {
                    variant: "prominent"
                    text: qsTr("OK")
                    onClicked: libraryErrorDialog.accept()
                }
            }
        }
    }

    LDialog {
        id: prefixWarningDialog
        objectName: "prefixWarningDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Theme.space3xl * 13
        title: root._prefixWarningTitle

        ColumnLayout {
            width: prefixWarningDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: root._prefixWarningMessage
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                LButton {
                    variant: "prominent"
                    text: qsTr("OK")
                    onClicked: prefixWarningDialog.accept()
                }
            }
        }
    }

    FileDialog {
        id: runExeFileDialog
        title: qsTr("Select Game Executable")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("All Files (*)")]
        onAccepted: runExePathField.text = selectedFile.toString()
    }

    Connections {
        target: LibraryViewModel

        function onErrorOccurred(title, message) {
            root._errorTitle = title
            root._errorMessage = message
            root._errorLogGameName = ""
            libraryErrorDialog.open()
        }

        function onLaunchCrashOccurred(gameName, title, message) {
            root._errorTitle = title
            root._errorMessage = message
            root._errorLogGameName = gameName
            libraryErrorDialog.open()
        }

        function onDesktopShortcutNeedsPath(name, defaultPath) {
            gameContextMenu.ensure().openShortcutSave(name, defaultPath)
        }

        function onFailurePrompt(requestId, message) {
            root._pendingFailureId = requestId
            root._pendingFailureMessage = message
            syncFailureDialog.open()
        }

        function onPreflightWarningPrompt(requestId, _gameName, message) {
            root._pendingPreflightId = requestId
            root._pendingPreflightMessage = message
            preflightWarningDialog.open()
        }

        function onConflictPrompt(requestId, gameName, conflicts) {
            savedataConflictDialog.ask(requestId, gameName, conflicts || [])
        }

        function onSyncProgress(_gameName, text) {
            root._syncStepText = text
            if (text !== "") {
                if (!pregameSyncProgressDialog.opened)
                    pregameSyncProgressDialog.open()
            } else if (pregameSyncProgressDialog.opened) {
                pregameSyncProgressDialog.close()
            }
        }

        function onRuntimeSetup(_gameName, running) {
            if (running) {
                if (!runtimeSetupDialog.opened)
                    runtimeSetupDialog.open()
            } else if (runtimeSetupDialog.opened) {
                runtimeSetupDialog.close()
            }
        }
    }

    Connections {
        target: GameEditor

        function onErrorOccurred(title, message) {
            root._errorTitle = title
            root._errorMessage = message
            libraryErrorDialog.open()
        }

        function onPrefixChangeWarning(title, message) {
            root._prefixWarningTitle = title
            root._prefixWarningMessage = message
            prefixWarningDialog.open()
        }

        function onInfoRequested(title, message) {
            root._prefixWarningTitle = title
            root._prefixWarningMessage = message
            prefixWarningDialog.open()
        }
    }
}
