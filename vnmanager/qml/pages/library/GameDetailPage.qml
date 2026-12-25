import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "../../dialogs"

// 整页游戏详情视图（方案 A）：沉浸横幅 + 五分页（概览 / 角色 / 制作人员 / 截图 / 设置）
Item {
    id: root
    objectName: "gameDetailPage"

    // 轻量卡片容器，避免 LCard childrenRect 与 Layout 组合产生 polish 循环
    component DetailCard: Rectangle {
        property int pad: Theme.spaceMd
        default property alias body: innerBox.data
        radius: Theme.radiusCard
        color: Theme.detailSectionBg
        border.width: Theme.borderWidth
        border.color: Theme.separator
        implicitHeight: innerBox.implicitHeight + pad * 2

        ColumnLayout {
            id: innerBox
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: parent.pad
            spacing: Theme.spaceSm
        }
    }

    // 横幅上高对比浅色操作按钮，复用 Theme 令牌
    component HeroPillButton: LButton {
        id: pillRoot
        height: Theme.controlHeightMd
        variant: "bordered"
        background: Rectangle {
            radius: Theme.radiusCapsule
            color: pillRoot.down ? Theme.heroPillPressedBg : Theme.heroPillBg
            border.width: Theme.borderWidth
            border.color: Theme.heroPillBorder
        }
        contentItem: Item {
            implicitWidth: pillRow.implicitWidth
            implicitHeight: pillRow.implicitHeight
            Row {
                id: pillRow
                spacing: Theme.spaceXs
                anchors.centerIn: parent
                LIcon {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: pillRoot.iconName !== ""
                    name: pillRoot.iconName
                    size: Theme.iconSm
                    color: Theme.heroPillFg
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: pillRoot.text !== ""
                    text: pillRoot.text
                    font: Theme.headline
                    color: Theme.heroPillFg
                }
            }
        }
    }

    property bool opened: false
    property var selectedGame: ({})
    property Item sourceItem: null
    property Item overlayParent: null
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
    property int bottomContentInset: Theme.dockHeight + Theme.floatInset * 3
    property rect originRect: Qt.rect(0, 0, 0, 0)
    property rect originCoverRect: Qt.rect(0, 0, 0, 0)

    property bool _active: false
    property bool _closingFromSelf: false
    property bool _tagsExpanded: false
    property bool _descExpanded: false
    property bool _previewFrozen: false
    property int currentTab: 0
    // 分页首次进入后才建模
    property bool _charactersShown: false
    property bool _staffShown: false
    property bool _screenshotsShown: false
    onCurrentTabChanged: {
        if (currentTab === 1)
            _charactersShown = true
        else if (currentTab === 2)
            _staffShown = true
        else if (currentTab === 3)
            _screenshotsShown = true
    }
    property rect _heroTargetRect: Qt.rect(0, 0, 112, 154)

    // 短评内存草稿（本次运行内按游戏名保留，不自动保存成短评）
    property var _noteDrafts: ({})
    property string _draftGameName: ""
    property string _editingNoteId: ""
    property string _editingNoteText: ""
    property string _confirmAction: ""
    property string _pendingDeleteId: ""
    property string _pendingNoteText: ""
    property string _lastReviewSourceKey: ""

    signal exportRequested(string gameName)
    signal deleteRequested(string gameName)
    signal requestCloseOrigin(string gameName)
    signal toastRequested(string message, string kind)
    signal accountSettingsRequested()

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
    readonly property var _statusLabels: [
        qsTr("Not Started"),
        qsTr("Playing"),
        qsTr("Completed"),
        qsTr("On Hold")
    ]
    readonly property var _selectedTags: (root.selectedGame && root.selectedGame.tags) ? root.selectedGame.tags : []
    readonly property var _selectedDevelopers: (GameDetail.developers && GameDetail.developers.length > 0)
        ? GameDetail.developers
        : ((root.selectedGame && root.selectedGame.developers) ? root.selectedGame.developers : [])
    readonly property int _statusIndex: Math.max(
        0,
        root._statusKeys.indexOf(String((root.selectedGame && root.selectedGame.status) || "not_started"))
    )
    // 新建或切换游戏时 GameDetail 可能仍是上一个游戏
    readonly property string _titleText: String(
        (GameEditor.mode === "edit" && GameDetail.gameName === GameEditor.originalName && GameDetail.displayName)
        || GameEditor.name || "")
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
    readonly property bool _hasPublicNote: {
        var list = GameDetail.notes || []
        for (var i = 0; i < list.length; ++i) {
            if (list[i] && list[i].isPublic)
                return true
        }
        return false
    }
    readonly property bool _isWide: contentHost.width >= 680

    property real stageOpacity: 1.0
    opacity: stageOpacity
    visible: (root._active || expandSpring.value > Theme.transitionEpsilon)
        && stageOpacity > Theme.transitionEpsilon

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

    LReveal { id: stopReveal; shown: GameEditor.isRunning }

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
        expandSpring.snap(Math.max(0.0, Math.min(1.0, progress)))
    }

    function clearPreviewTransition() {
        root._previewFrozen = false
    }

    function _saveNoteDraft(name) {
        var key = String(name || "")
        if (key === "")
            return
        var next = Object.assign({}, root._noteDrafts)
        var textVal = String(noteInputArea.text || "")
        var pubVal = Boolean(notePublicCheck.checked)
        if (textVal !== "" || pubVal)
            next[key] = { text: textVal, isPublic: pubVal }
        else
            delete next[key]
        root._noteDrafts = next
    }

    function _restoreNoteDraft(name) {
        var key = String(name || "")
        root._draftGameName = key
        var draft = (key !== "" && root._noteDrafts[key]) ? root._noteDrafts[key] : null
        noteInputArea.text = draft ? String(draft.text || "") : ""
        notePublicCheck.checked = draft ? Boolean(draft.isPublic) : false
        root._editingNoteId = ""
        root._editingNoteText = ""
    }

    function _reviewSourceKey() {
        var ids = GameDetail.sourceIds || ({})
        return String(GameEditor.originalName || "") + "|" + String(ids.bangumi || "") + "|" + String(ids.vndb || "")
    }

    function _openOverviewServices(name, forceRefreshReviews) {
        if (!name)
            return
        GameDetail.requestScreenshots()
        var nextKey = root._reviewSourceKey()
        if (forceRefreshReviews || nextKey !== root._lastReviewSourceKey) {
            root._lastReviewSourceKey = nextKey
            if (forceRefreshReviews)
                GameReviews.close()
            GameReviews.open(name)
        }
        GameScreenshots.open(name)
    }

    function _syncReviewModel() {
        var items = GameReviews.items || []
        if (items.length === 0) {
            if (reviewModel.count > 0)
                reviewModel.clear()
            return
        }
        // 增量同步：仅更新变动字段与追加新项，避免头像异步就绪时重建整个列表
        var indexById = {}
        for (var i = 0; i < reviewModel.count; ++i)
            indexById[reviewModel.get(i).reviewId] = i

        var incomingIds = {}
        for (var j = 0; j < items.length; ++j) {
            var entry = items[j]
            var rid = String(entry.id || ("idx_" + j))
            incomingIds[rid] = true
            var avatar = String(entry.avatar || "")
            var nickname = String(entry.nickname || "")
            var rate = Number(entry.rate || 0)
            var text = String(entry.text || "")
            var updatedAt = String(entry.updatedAt || "")

            if (rid in indexById) {
                var pos = indexById[rid]
                var cur = reviewModel.get(pos)
                if (cur.avatar !== avatar)
                    reviewModel.setProperty(pos, "avatar", avatar)
                if (cur.nickname !== nickname)
                    reviewModel.setProperty(pos, "nickname", nickname)
                if (cur.rate !== rate)
                    reviewModel.setProperty(pos, "rate", rate)
                if (cur.text !== text)
                    reviewModel.setProperty(pos, "text", text)
                if (cur.updatedAt !== updatedAt)
                    reviewModel.setProperty(pos, "updatedAt", updatedAt)
            } else {
                reviewModel.append({
                    reviewId: rid,
                    avatar: avatar,
                    nickname: nickname,
                    rate: rate,
                    text: text,
                    updatedAt: updatedAt
                })
            }
        }

        for (var k = reviewModel.count - 1; k >= 0; --k) {
            if (!(reviewModel.get(k).reviewId in incomingIds))
                reviewModel.remove(k)
        }
    }

    function open() {
        root._previewFrozen = false
        root._closingFromSelf = false
        root.opened = true
        root._active = true
        if (GameEditor.mode === "create") {
            root.currentTab = 4
            root._restoreNoteDraft("")
        } else if (GameEditor.mode === "edit") {
            root.currentTab = 0
            if (GameEditor.originalName !== "") {
                GameDetail.load(GameEditor.originalName)
                root._restoreNoteDraft(GameEditor.originalName)
                root._openOverviewServices(GameEditor.originalName, false)
            }
        }
        Qt.callLater(root._updateHeroTargetRect)
        stopSlide.reset()
        deleteSlide.reset()
        if (Motion.reduceMotion)
            expandSpring.snap(1.0)
    }

    function openFromRects(cardRect, coverRect) {
        root.originRect = cardRect
        root.originCoverRect = coverRect
        root.open()
    }

    property bool _closingInPlace: false
    property real _lastStageOpacity: 1.0

    function closeInPlace() {
        root._closingInPlace = true
        root._finishCloseInPlace()
    }

    function _finishCloseInPlace() {
        if (!root._closingInPlace || root.stageOpacity > Theme.transitionEpsilon)
            return
        root._closingInPlace = false
        root._closingFromSelf = false
        root.opened = false
        root._active = false
        expandSpring.snap(0.0)
        CommentPublish.cancelPrompt()
        if (commentPublishDialog.visible)
            commentPublishDialog.close()
        root._saveNoteDraft(root._draftGameName)
        root._lastReviewSourceKey = ""
        GameReviews.close()
        GameScreenshots.close()
        if (GameEditor.mode !== "")
            GameEditor.close()
    }

    onStageOpacityChanged: {
        if (root.stageOpacity > root._lastStageOpacity)
            root._closingInPlace = false
        root._lastStageOpacity = root.stageOpacity
        root._finishCloseInPlace()
    }

    function close() {
        if (!root._active && !root.opened)
            return
        root._previewFrozen = false
        CommentPublish.cancelPrompt()
        if (commentPublishDialog.visible)
            commentPublishDialog.close()
        root._saveNoteDraft(root._draftGameName)
        root._lastReviewSourceKey = ""
        GameReviews.close()
        GameScreenshots.close()
        if (GameEditor.mode === "edit" && GameEditor.originalName !== "")
            root.requestCloseOrigin(GameEditor.originalName)
        root._updateHeroTargetRect()
        root._closingFromSelf = true
        root.opened = false
        root._active = false
        if (Motion.reduceMotion) {
            expandSpring.snap(0.0)
            root._closingFromSelf = false
            if (GameEditor.mode !== "")
                GameEditor.close()
        }
    }

    function setTab(idx) {
        var next = Math.max(0, Math.min(4, idx))
        if (next === root.currentTab)
            return
        root.currentTab = next
        if (next === 0) {
            GameDetail.requestScreenshots()
        } else if (next === 1) {
            GameDetail.requestCharacterImages()
        } else if (next === 3 && GameEditor.originalName !== "") {
            GameScreenshots.open(GameEditor.originalName)
        }
    }

    function openMatchSheet() {
        matchSheet.ensure().openSheet()
    }

    function startSync(platform, direction) {
        if (!GameEditor.originalName)
            return
        CollectionSync.preview(GameEditor.originalName, platform, direction)
        syncDialog.ensure().open()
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

    function _rebuildMoreLinks() {
        while (moreLinksSubMenu.count > 0) {
            var oldItem = moreLinksSubMenu.takeItem(0)
            if (oldItem)
                oldItem.destroy()
        }
        var links = GameDetail.externalLinks || []
        for (var i = 0; i < links.length; ++i) {
            var item = extLinkItemFactory.createObject(null, {
                text: String(links[i].title || ""),
                targetUrl: String(links[i].url || "")
            })
            moreLinksSubMenu.insertItem(i, item)
        }
        var menuItem = moreLinksSubMenu.menuItem
        if (menuItem) {
            menuItem.visible = links.length > 0
            menuItem.height = links.length > 0 ? menuItem.implicitHeight : 0
        }
    }

    function _buildStatCards() {
        var list = []
        if (GameDetail.hasDetail) {
            var ratings = GameDetail.ratings || []
            for (var i = 0; i < ratings.length; ++i) {
                list.push({
                    label: String(ratings[i].label || ""),
                    value: String(ratings[i].value || ""),
                    isAccent: true
                })
            }
            if (GameDetail.releaseDate !== "")
                list.push({ label: qsTr("Release"), value: GameDetail.releaseDate, isAccent: false })
            if (GameDetail.estimatedLength !== "")
                list.push({ label: qsTr("Length"), value: GameDetail.estimatedLength, isAccent: false })
            if (GameDetail.engine !== "")
                list.push({ label: qsTr("Engine"), value: GameDetail.engine, isAccent: false })
        }
        list.push({ label: qsTr("Playtime"), value: root._playtimeValue, isAccent: false })
        list.push({ label: qsTr("Last Played"), value: root._lastPlayedValue, isAccent: false })
        return list
    }

    Component.onCompleted: {
        _syncTextFields()
        _syncReviewModel()
    }
    onWidthChanged: Qt.callLater(root._updateHeroTargetRect)
    onHeightChanged: Qt.callLater(root._updateHeroTargetRect)

    Shortcut {
        sequence: "Escape"
        enabled: root._active
            && root.visible
            && GameEditor.subpage === ""
            && !savedataConfigSheet.opened
            && !manualTrackingSheet.opened
            && !matchSheet.opened
            && !syncDialog.opened
            && !commentPublishDialog.visible
            && !characterSheet.opened
            && !screenshotViewer.opened
            && !confirmDialog.opened
        onActivated: root.close()
    }

    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        hoverEnabled: true
    }

    Connections {
        target: GameEditor

        function onOriginalNameChanged() {
            CommentPublish.cancelPrompt()
            if (commentPublishDialog.visible)
                commentPublishDialog.close()
            if (confirmDialog.opened && (root._confirmAction === "delete_public_note" || root._confirmAction === "keep_local_note" || root._confirmAction === "delete_note")) {
                confirmDialog.close()
                root._confirmAction = ""
                root._pendingDeleteId = ""
                root._pendingNoteText = ""
                confirmDialog.alternateText = ""
            }
            if (root._draftGameName !== "" && root._draftGameName !== GameEditor.originalName)
                root._saveNoteDraft(root._draftGameName)
            if (GameEditor.mode === "edit" && GameEditor.originalName !== "") {
                if (LibraryViewModel.selectedName !== GameEditor.originalName)
                    LibraryViewModel.selectedName = GameEditor.originalName
                GameDetail.load(GameEditor.originalName)
                root._restoreNoteDraft(GameEditor.originalName)
                if (root.opened)
                    root._openOverviewServices(GameEditor.originalName, false)
            } else {
                root._restoreNoteDraft("")
            }
            tagAddField.text = ""
            root._tagsExpanded = false
            root._descExpanded = false
            stopSlide.reset()
            deleteSlide.reset()
        }

        function onModeChanged() {
            if (GameEditor.mode === "edit" && GameEditor.originalName !== "") {
                if (LibraryViewModel.selectedName !== GameEditor.originalName)
                    LibraryViewModel.selectedName = GameEditor.originalName
                root.currentTab = 0
                GameDetail.load(GameEditor.originalName)
                root._restoreNoteDraft(GameEditor.originalName)
                if (root.opened)
                    root._openOverviewServices(GameEditor.originalName, false)
            } else if (GameEditor.mode === "create") {
                root.currentTab = 4
                root._restoreNoteDraft("")
            }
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

        function onPrefixesChanged() { root._syncPrefixCombo() }
        function onPrefixChanged() { root._syncPrefixCombo() }
        function onManualTrackingRequested() { manualTrackingSheet.ensure().open() }
    }

    Connections {
        target: CommentPublish
        function onChanged() {
            if (CommentPublish.promptVisible) {
                if (root.opened && CommentPublish.promptGameName === GameEditor.originalName) {
                    if (!commentPublishDialog.opened)
                        commentPublishDialog.open()
                } else {
                    CommentPublish.cancelPrompt()
                }
            } else if (commentPublishDialog.visible) {
                commentPublishDialog.close()
            }
        }
    }

    Connections {
        target: GameDetail
        function onDetailChanged() {
            if (root.currentTab === 0)
                GameDetail.requestScreenshots()
            else if (root.currentTab === 1)
                GameDetail.requestCharacterImages()
            if (root.opened && GameEditor.mode === "edit" && GameEditor.originalName !== "") {
                var nextKey = root._reviewSourceKey()
                if (nextKey !== root._lastReviewSourceKey) {
                    root._lastReviewSourceKey = nextKey
                    GameReviews.close()
                    GameReviews.open(GameEditor.originalName)
                }
            }
        }
    }

    Connections {
        target: GameReviews
        function onStateChanged() { root._syncReviewModel() }
    }

    Connections {
        target: GameScreenshots
        function onCaptured(path) { root.toastRequested(qsTr("Screenshot saved."), "success") }
        function onCaptureFailed(message) { root.toastRequested(message, "error") }
        function onNotice(message) { root.toastRequested(message, "info") }
    }

    ListModel {
        id: reviewModel
    }

    Connections {
        target: LibraryViewModel
        function onGameDeleted(deletedName) {
            if (deletedName === GameEditor.originalName && deleteSlide.phase === "busy")
                deleteSlide.finish()
        }
    }

    Component {
        id: extLinkItemFactory
        LMenuItem {
            property string targetUrl: ""
            iconName: "external-link"
            onTriggered: Qt.openUrlExternally(targetUrl)
        }
    }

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

            // 主页面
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
                        spacing: Theme.spaceLg

                        // ==================== 横幅区（仅编辑模式） ====================
                        Rectangle {
                            id: heroBanner
                            objectName: "detailHeroBanner"
                            Layout.fillWidth: true
                            Layout.preferredHeight: root._isWide ? 248 : 272
                            visible: GameEditor.mode === "edit"
                            radius: Theme.radiusPanel
                            color: Theme.secondaryFill
                            clip: true
                            border.width: Theme.borderWidth
                            border.color: Theme.glassBorder

                            LRoundedImage {
                                id: bannerBgImg
                                anchors.fill: parent
                                blurred: GameDetail.bannerIsFallbackCover
                                source: GameDetail.bannerUrl
                                radius: Theme.radiusPanel
                                fillMode: Image.PreserveAspectCrop
                                asynchronous: true
                            }

                            Rectangle {
                                anchors.fill: parent
                                radius: Theme.radiusPanel
                                gradient: Gradient {
                                    GradientStop { position: 0.0; color: Qt.rgba(0, 0, 0, 0.08) }
                                    GradientStop { position: 0.35; color: Qt.rgba(0, 0, 0, 0.25) }
                                    GradientStop { position: 1.0; color: Qt.rgba(0, 0, 0, 0.80) }
                                }
                            }

                            RowLayout {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.bottom: parent.bottom
                                anchors.margins: Theme.spaceLg
                                spacing: Theme.spaceLg

                                Rectangle {
                                    id: heroCoverBox
                                    Layout.alignment: Qt.AlignBottom
                                    Layout.preferredWidth: root._isWide ? 112 : 84
                                    Layout.preferredHeight: Math.round((root._isWide ? 112 : 84) * Theme.cardAspectRatio)
                                    radius: Theme.radiusCard
                                    color: Theme.contentBackground
                                    border.width: Theme.borderWidth
                                    border.color: Qt.rgba(1, 1, 1, 0.28)
                                    opacity: flyingCover.visible ? 0.0 : 1.0
                                    onXChanged: Qt.callLater(root._updateHeroTargetRect)
                                    onYChanged: Qt.callLater(root._updateHeroTargetRect)

                                    Text {
                                        anchors.centerIn: parent
                                        visible: coverImg.status !== Image.Ready
                                        text: root._titleText ? root._titleText.charAt(0).toUpperCase() : "?"
                                        font: Theme.largeTitle
                                        color: Theme.secondaryLabel
                                    }

                                    LRoundedImage {
                                        id: coverImg
                                        anchors.fill: parent
                                        source: GameEditor.coverUrl || ""
                                        radius: Theme.radiusCard
                                        fillMode: Image.PreserveAspectCrop
                                        asynchronous: true
                                        sourceSize: Qt.size(320, 460)
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.alignment: Qt.AlignBottom
                                    spacing: Theme.spaceXs

                                    Text {
                                        Layout.fillWidth: true
                                        text: root._titleText
                                        textFormat: Text.PlainText
                                        font: root._isWide ? Theme.largeTitle : Theme.title1
                                        color: Theme.textOnMedia
                                        wrapMode: Text.WordWrap
                                        maximumLineCount: 2
                                        elide: Text.ElideRight
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        visible: GameDetail.originalTitle !== "" && GameDetail.originalTitle !== root._titleText
                                        text: GameDetail.originalTitle
                                        textFormat: Text.PlainText
                                        font: Theme.callout
                                        color: Theme.textOnMediaSecondary
                                        elide: Text.ElideRight
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        text: root._selectedDevelopers.length > 0
                                            ? root._selectedDevelopers.join(", ")
                                            : qsTr("Unknown Developer")
                                        textFormat: Text.PlainText
                                        font: Theme.callout
                                        color: Theme.textOnMediaSecondary
                                        elide: Text.ElideRight
                                    }

                                    Flow {
                                        Layout.fillWidth: true
                                        Layout.topMargin: Theme.spaceXs
                                        spacing: Theme.spaceSm

                                        CrossFade {
                                            id: runButtonFade
                                            objectName: "detailRunStateFade"
                                            width: Math.max(
                                                startGameBtn.implicitWidth,
                                                launchingBadge.implicitWidth,
                                                runningBadge.implicitWidth
                                            )
                                            height: Theme.controlHeightMd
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
                                                implicitWidth: launchingRow.implicitWidth + Theme.spaceLg * 2
                                                radius: Theme.radiusCapsule
                                                color: Theme.accent

                                                Row {
                                                    id: launchingRow
                                                    anchors.centerIn: parent
                                                    spacing: Theme.spaceXs
                                                    Text {
                                                        text: qsTr("Launching...")
                                                        font: Theme.headline
                                                        color: Theme.accentOn
                                                    }
                                                }
                                            }

                                            Rectangle {
                                                id: runningBadge
                                                anchors.fill: parent
                                                implicitWidth: runningRow.implicitWidth + Theme.spaceLg * 2
                                                radius: Theme.radiusCapsule
                                                color: Theme.successBadgeBg
                                                border.width: Theme.borderWidth
                                                border.color: Theme.successBorder

                                                Row {
                                                    id: runningRow
                                                    anchors.centerIn: parent
                                                    spacing: Theme.spaceXs
                                                    Rectangle {
                                                        anchors.verticalCenter: parent.verticalCenter
                                                        width: Theme.spaceSm
                                                        height: Theme.spaceSm
                                                        radius: Theme.radiusCapsule
                                                        color: Theme.successText
                                                    }
                                                    Text {
                                                        anchors.verticalCenter: parent.verticalCenter
                                                        text: root.selectedGame && root.selectedGame.sessionTracked
                                                            ? qsTr("Running · %1").arg(root.selectedGame.sessionPlaytime)
                                                            : qsTr("Running")
                                                        font: Theme.numeric
                                                        color: Theme.successText
                                                    }
                                                }
                                            }
                                        }

                                        HeroPillButton {
                                            id: statusMenuBtn
                                            objectName: "detailStatusMenuButton"
                                            iconName: "chevron-down"
                                            text: root._statusLabels[root._statusIndex]
                                            onClicked: statusMenu.toggleAt(statusMenuBtn, 0, statusMenuBtn.height + Theme.spaceXs)
                                        }

                                        HeroPillButton {
                                            id: syncMenuBtn
                                            objectName: "detailSyncMenuButton"
                                            iconName: "refresh-cw"
                                            text: qsTr("Sync")
                                            onClicked: syncMenu.toggleAt(syncMenuBtn, 0, syncMenuBtn.height + Theme.spaceXs)
                                        }

                                        HeroPillButton {
                                            id: moreMenuBtn
                                            objectName: "detailMoreMenuButton"
                                            width: Theme.controlHeightMd
                                            leftPadding: 0
                                            rightPadding: 0
                                            iconName: "ellipsis"
                                            onClicked: {
                                                root._rebuildMoreLinks()
                                                moreMenu.toggleAt(moreMenuBtn, 0, moreMenuBtn.height + Theme.spaceXs)
                                            }
                                        }
                                    }

                                    LSlideToConfirm {
                                        id: stopSlide
                                        objectName: "detailStopSlideConfirm"
                                        visible: GameEditor.isRunning
                                        opacity: stopReveal.value
                                        Layout.preferredWidth: Math.min(Theme.slideConfirmWidth, 280)
                                        onMedia: true
                                        text: qsTr("Slide to stop game")
                                        busyText: qsTr("Stopping...")
                                        doneText: qsTr("Stopped")
                                        destructive: true
                                        sourceItem: root.sourceItem
                                        onConfirmed: GameEditor.toggleRun()
                                    }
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

                        // ==================== 分页切换栏 ====================
                        LSegmented {
                            id: detailTabs
                            objectName: "detailTabSegmented"
                            visible: GameEditor.mode === "edit"
                            Layout.alignment: Qt.AlignLeft
                            compact: true
                            model: [
                                qsTr("Overview"),
                                qsTr("Characters"),
                                qsTr("Staff"),
                                qsTr("Screenshots"),
                                qsTr("Settings")
                            ]
                            currentIndex: root.currentTab
                            onActivated: function(idx) { root.setTab(idx) }
                        }

                        // ==================== 抓取中 / 失败提示条 ====================
                        Rectangle {
                            objectName: "detailFetchingBanner"
                            Layout.fillWidth: true
                            visible: GameEditor.mode === "edit" && GameDetail.fetching
                            implicitHeight: fetchRow.implicitHeight + Theme.spaceSm * 2
                            radius: Theme.radiusControl
                            color: Theme.accentSubtle

                            ColumnLayout {
                                id: fetchRow
                                anchors.fill: parent
                                anchors.margins: Theme.spaceSm
                                spacing: Theme.spaceXs

                                Text {
                                    text: qsTr("Fetching game metadata...")
                                    font: Theme.callout
                                    color: Theme.accent
                                }

                                LProgressBar {
                                    Layout.fillWidth: true
                                    indeterminate: true
                                }
                            }
                        }

                        Rectangle {
                            objectName: "detailErrorBanner"
                            Layout.fillWidth: true
                            visible: GameEditor.mode === "edit" && !GameDetail.fetching && GameDetail.errorText !== ""
                            implicitHeight: errBannerRow.implicitHeight + Theme.spaceSm * 2
                            radius: Theme.radiusControl
                            color: Theme.dangerSubtle

                            RowLayout {
                                id: errBannerRow
                                anchors.fill: parent
                                anchors.margins: Theme.spaceSm
                                spacing: Theme.spaceSm

                                Text {
                                    Layout.fillWidth: true
                                    text: GameDetail.errorText
                                    textFormat: Text.PlainText
                                    font: Theme.callout
                                    color: Theme.danger
                                    wrapMode: Text.WordWrap
                                }

                                LButton {
                                    variant: "bordered"
                                    text: qsTr("Match Metadata")
                                    onClicked: root.openMatchSheet()
                                }
                            }
                        }

                        Rectangle {
                            objectName: "detailUnmatchedBanner"
                            Layout.fillWidth: true
                            visible: GameEditor.mode === "edit" && !GameDetail.fetching && GameDetail.unmatchedWarningText !== ""
                            implicitHeight: unmatchedRow.implicitHeight + Theme.spaceSm * 2
                            radius: Theme.radiusControl
                            color: Theme.warningSubtle

                            RowLayout {
                                id: unmatchedRow
                                anchors.fill: parent
                                anchors.margins: Theme.spaceSm
                                spacing: Theme.spaceSm

                                Text {
                                    Layout.fillWidth: true
                                    text: GameDetail.unmatchedWarningText
                                    textFormat: Text.PlainText
                                    font: Theme.callout
                                    color: Theme.warning
                                    wrapMode: Text.WordWrap
                                }

                                LButton {
                                    objectName: "unmatchedMatchButton"
                                    variant: "bordered"
                                    text: qsTr("Match Metadata")
                                    onClicked: root.openMatchSheet()
                                }
                            }
                        }

                        // ==================== 分页 0：概览 ====================
                        ColumnLayout {
                            id: overviewTab
                            objectName: "detailOverviewTab"
                            Layout.fillWidth: true
                            visible: GameEditor.mode === "edit" && root.currentTab === 0
                            spacing: Theme.spaceMd

                            // 空状态
                            DetailCard {
                                objectName: "detailEmptyStateCard"
                                Layout.fillWidth: true
                                visible: !GameDetail.hasDetail && !GameDetail.fetching
                                pad: Theme.spaceLg

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Theme.spaceMd

                                    LIcon {
                                        name: "search"
                                        size: Theme.iconLg
                                        color: Theme.secondaryLabel
                                    }

                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 2

                                        Text {
                                            Layout.fillWidth: true
                                            text: qsTr("No Metadata Yet")
                                            font: Theme.headline
                                            color: Theme.label
                                        }

                                        Text {
                                            Layout.fillWidth: true
                                            text: qsTr("Match this game with VNDB, Bangumi, or Ymgal to load synopsis, characters, staff, and screenshots.")
                                            font: Theme.callout
                                            color: Theme.secondaryLabel
                                            wrapMode: Text.WordWrap
                                        }
                                    }

                                    LButton {
                                        objectName: "emptyMatchButton"
                                        variant: "prominent"
                                        text: qsTr("Match Metadata")
                                        onClicked: root.openMatchSheet()
                                    }
                                }
                            }

                            // 资料图片横向列表（无图片时整块隐藏）
                            DetailCard {
                                id: overviewGalleryCard
                                objectName: "overviewGalleryCard"
                                Layout.fillWidth: true
                                pad: Theme.spaceMd
                                visible: (GameDetail.screenshots || []).length > 0

                                RowLayout {
                                    Layout.fillWidth: true
                                    Text {
                                        text: qsTr("Official Images")
                                        font: Theme.headline
                                        color: Theme.label
                                    }
                                    Item { Layout.fillWidth: true }
                                    Text {
                                        text: String((GameDetail.screenshots || []).length)
                                        font: Theme.footnote
                                        color: Theme.secondaryLabel
                                    }
                                }

                                Item {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 148

                                    // 鼠标滚轮横移，到头后交还外层纵向滚动（WheelHandler 无法按次放行）；触控板横滑由列表自身处理
                                    MouseArea {
                                        anchors.fill: parent
                                        acceptedButtons: Qt.NoButton
                                        onWheel: function(event) {
                                            var isMouse = event.pixelDelta.x === 0 && event.pixelDelta.y === 0
                                            event.accepted = isMouse && event.angleDelta.y !== 0
                                                && overviewGalleryList.wheelBy(-event.angleDelta.y / 120 * 256)
                                        }
                                    }

                                    ListView {
                                        id: overviewGalleryList
                                        // 避免隐形高亮项空转重绘
                                        highlightResizeDuration: 0
                                        objectName: "overviewGalleryList"
                                        anchors.fill: parent
                                        orientation: ListView.Horizontal
                                        spacing: Theme.spaceSm
                                        clip: true
                                        boundsBehavior: Flickable.StopAtBounds
                                        ScrollBar.horizontal: LScrollBar { orientation: Qt.Horizontal }
                                        model: GameDetail.screenshots

                                        readonly property real _maxX: Math.max(0, contentWidth - width)

                                        function wheelBy(step) {
                                            var from = galleryScroll.running ? galleryScroll.to : contentX
                                            var to = Math.max(0, Math.min(_maxX, from + step))
                                            if (Math.abs(to - from) < 0.5)
                                                return false
                                            galleryScroll.stop()
                                            if (Motion.reduceMotion) {
                                                contentX = to
                                            } else {
                                                galleryScroll.to = to
                                                galleryScroll.start()
                                            }
                                            return true
                                        }

                                        onDragStarted: galleryScroll.stop()

                                        NumberAnimation {
                                            id: galleryScroll
                                            target: overviewGalleryList
                                            property: "contentX"
                                            duration: Motion.exitDurationFade
                                            easing.type: Easing.OutCubic
                                        }

                                        delegate: Item {
                                            id: overviewShotItem
                                            required property var modelData
                                            required property int index
                                            readonly property var imgState: {
                                                var _rev = GameDetail.assetRevision
                                                return GameDetail.imageState(
                                                    String(modelData.url || ""),
                                                    String(modelData.localImagePath || ""),
                                                    Boolean(modelData.sensitive),
                                                    "screenshots"
                                                )
                                            }
                                            width: 248
                                            height: 140

                                            Rectangle {
                                                anchors.fill: parent
                                                radius: Theme.radiusCard
                                                color: Theme.secondaryFill
                                                border.width: Theme.borderWidth
                                                border.color: Theme.separator

                                                LIcon {
                                                    anchors.centerIn: parent
                                                    visible: ovShotImg.status !== Image.Ready
                                                    name: Boolean(overviewShotItem.imgState && overviewShotItem.imgState.failed) ? "triangle-alert" : "image"
                                                    size: Theme.iconLg
                                                    color: Theme.tertiaryLabel
                                                }

                                                LRoundedImage {
                                                    id: ovShotImg
                                                    anchors.fill: parent
                                                    blurred: Boolean(overviewShotItem.imgState && overviewShotItem.imgState.blurred)
                                                    source: String((overviewShotItem.imgState && overviewShotItem.imgState.localUrl) || "")
                                                    radius: Theme.radiusCard
                                                    fillMode: Image.PreserveAspectCrop
                                                    asynchronous: true
                                                }

                                                Rectangle {
                                                    anchors.fill: parent
                                                    radius: Theme.radiusCard
                                                    visible: Boolean(overviewShotItem.imgState && overviewShotItem.imgState.blurred) && ovShotImg.status === Image.Ready
                                                    color: Qt.rgba(0, 0, 0, 0.38)

                                                    Text {
                                                        anchors.centerIn: parent
                                                        text: qsTr("Click to reveal")
                                                        font: Theme.callout
                                                        color: Theme.textOnMedia
                                                    }
                                                }

                                                MouseArea {
                                                    anchors.fill: parent
                                                    cursorShape: Qt.PointingHandCursor
                                                    onClicked: {
                                                        if (Boolean(overviewShotItem.imgState && overviewShotItem.imgState.blurred))
                                                            GameDetail.revealImage(String(overviewShotItem.modelData.url || ""))
                                                        else
                                                            screenshotViewer.ensure().openWithShots(GameDetail.screenshots, overviewShotItem.index, false)
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }

                            // 统计卡片（有值的各源评分各一张 + 游玩数据）
                            GridLayout {
                                id: statGrid
                                objectName: "overviewStatGrid"
                                Layout.fillWidth: true
                                readonly property var statItems: root._buildStatCards()
                                columns: contentHost.width >= 900
                                    ? (statItems.length > 6 ? Math.ceil(statItems.length / 2) : statItems.length)
                                    : (contentHost.width >= 560 ? Math.min(statItems.length, 4) : Math.min(statItems.length, 2))
                                rowSpacing: Theme.spaceSm
                                columnSpacing: Theme.spaceSm

                                Repeater {
                                    model: statGrid.statItems

                                    delegate: Rectangle {
                                        required property var modelData
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: Theme.heroStatCardHeight - Theme.spaceMd
                                        radius: Theme.radiusCard
                                        color: Theme.detailStatCardBg
                                        border.width: Theme.borderWidth
                                        border.color: Theme.separator

                                        ColumnLayout {
                                            anchors.fill: parent
                                            anchors.margins: Theme.spaceSm
                                            spacing: Theme.spaceXs / 2

                                            Text {
                                                Layout.fillWidth: true
                                                text: modelData.label
                                                font: Theme.footnote
                                                color: Theme.secondaryLabel
                                                elide: Text.ElideRight
                                            }

                                            Text {
                                                Layout.fillWidth: true
                                                text: modelData.value
                                                textFormat: Text.PlainText
                                                font: Theme.headline
                                                color: modelData.isAccent ? Theme.accent : Theme.label
                                                elide: Text.ElideRight
                                            }
                                        }
                                    }
                                }
                            }

                            // 我的评分选择器（0-10，可清除）
                            DetailCard {
                                Layout.fillWidth: true
                                pad: Theme.spaceMd

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Theme.spaceSm

                                    Text {
                                        text: qsTr("My Rating")
                                        font: Theme.headline
                                        color: Theme.label
                                    }

                                    Flow {
                                        Layout.fillWidth: true
                                        spacing: 4

                                        Repeater {
                                            model: 10
                                            delegate: LButton {
                                                id: rateBtn
                                                required property int index
                                                objectName: "myRatingBtn_" + (index + 1)
                                                width: 34
                                                height: 26
                                                leftPadding: 0
                                                rightPadding: 0
                                                variant: GameDetail.myRating === (index + 1) ? "prominent" : "bordered"
                                                text: String(index + 1)
                                                contentItem: Text {
                                                    text: rateBtn.text
                                                    font: Theme.callout
                                                    color: rateBtn.variant === "prominent" ? Theme.accentOn : Theme.label
                                                    horizontalAlignment: Text.AlignHCenter
                                                    verticalAlignment: Text.AlignVCenter
                                                }
                                                onClicked: GameDetail.setMyRating(index + 1)
                                            }
                                        }

                                        LButton {
                                            objectName: "myRatingClearBtn"
                                            implicitHeight: Theme.controlHeightSm
                                            variant: "plain"
                                            visible: GameDetail.myRating > 0
                                            text: qsTr("Clear")
                                            onClicked: GameDetail.setMyRating(0)
                                        }
                                    }
                                }
                            }

                            // 简介 + 标签 双栏（窄屏自动上下堆叠）
                            GridLayout {
                                Layout.fillWidth: true
                                columns: root._isWide ? 2 : 1
                                rowSpacing: Theme.spaceMd
                                columnSpacing: Theme.spaceMd

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.alignment: Qt.AlignTop
                                    spacing: Theme.spaceMd

                                    // 简介卡片
                                    DetailCard {
                                        Layout.fillWidth: true
                                        pad: Theme.spaceMd
                                        visible: GameDetail.descriptionText !== "" || GameDetail.descriptionHasSpoiler

                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            spacing: Theme.spaceSm

                                            RowLayout {
                                                Layout.fillWidth: true
                                                Text {
                                                    text: qsTr("Synopsis")
                                                    font: Theme.headline
                                                    color: Theme.label
                                                }
                                                Item { Layout.fillWidth: true }
                                                LButton {
                                                    visible: GameDetail.descriptionHasSpoiler
                                                    variant: "plain"
                                                    leftPadding: Theme.spaceSm
                                                    rightPadding: Theme.spaceSm
                                                    Layout.rightMargin: -Theme.spaceSm
                                                    text: GameDetail.showSpoilerDesc
                                                        ? qsTr("Hide Spoilers")
                                                        : qsTr("Show Spoilers")
                                                    onClicked: GameDetail.setShowSpoilerDesc(!GameDetail.showSpoilerDesc)
                                                }
                                            }

                                            // 量出收起高度，兼作是否超长的判断
                                            Text {
                                                id: synopsisProbe
                                                visible: false
                                                width: synopsisClip.width
                                                text: synopsisText.text
                                                textFormat: Text.PlainText
                                                font: synopsisText.font
                                                wrapMode: Text.WordWrap
                                                maximumLineCount: 7
                                                elide: Text.ElideRight
                                            }

                                            LCollapsible {
                                                id: synopsisClip
                                                objectName: "detailSynopsisClip"
                                                Layout.fillWidth: true
                                                collapsedHeight: synopsisProbe.implicitHeight
                                                expanded: root._descExpanded

                                                Text {
                                                    id: synopsisText
                                                    objectName: "detailSynopsisText"
                                                    width: parent.width
                                                    text: GameDetail.descriptionText !== ""
                                                        ? GameDetail.descriptionText
                                                        : qsTr("Synopsis is hidden because it contains spoilers.")
                                                    textFormat: Text.PlainText
                                                    font: Theme.body
                                                    color: Theme.label
                                                    wrapMode: Text.WordWrap
                                                    // 收起动画走完再截断，避免文字先消失
                                                    maximumLineCount: root._descExpanded || synopsisClip.implicitHeight > synopsisProbe.implicitHeight + 1 ? 100000 : 7
                                                    elide: Text.ElideRight
                                                }
                                            }

                                            LButton {
                                                objectName: "detailSynopsisToggle"
                                                visible: synopsisProbe.truncated
                                                variant: "plain"
                                                leftPadding: Theme.spaceSm
                                                rightPadding: Theme.spaceSm
                                                Layout.leftMargin: -Theme.spaceSm
                                                text: root._descExpanded ? qsTr("Show Less") : qsTr("Read More")
                                                onClicked: root._descExpanded = !root._descExpanded
                                            }
                                        }
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.alignment: Qt.AlignTop
                                    spacing: Theme.spaceMd

                                    // 我的标签卡片
                                    DetailCard {
                                        Layout.fillWidth: true
                                        pad: Theme.spaceMd

                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            spacing: Theme.spaceSm

                                            Text {
                                                text: qsTr("My Tags")
                                                font: Theme.headline
                                                color: Theme.label
                                            }

                                            LCollapsible {
                                                id: tagsClip
                                                objectName: "inspectorTagsClip"
                                                Layout.fillWidth: true
                                                visible: root._selectedTags.length > 0
                                                collapsedHeight: tagsRepeater.count > 0 && tagsRepeater.itemAt(0)
                                                    ? tagsRepeater.itemAt(0).height * 2 + Theme.spaceXs
                                                    : 0
                                                readonly property bool overflowing: tagsFlow.implicitHeight > collapsedHeight + 1
                                                expanded: root._tagsExpanded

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
                                                leftPadding: Theme.spaceSm
                                                rightPadding: Theme.spaceSm
                                                Layout.leftMargin: -Theme.spaceSm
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
                                            }
                                        }
                                    }

                                    // 资料标签卡片
                                    DetailCard {
                                        Layout.fillWidth: true
                                        pad: Theme.spaceMd
                                        visible: (GameDetail.detailTags || []).length > 0

                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            spacing: Theme.spaceSm

                                            RowLayout {
                                                Layout.fillWidth: true
                                                Text {
                                                    text: qsTr("Metadata Tags")
                                                    font: Theme.headline
                                                    color: Theme.label
                                                }
                                                Item { Layout.fillWidth: true }
                                                LButton {
                                                    objectName: "detailSpoilerTagsToggle"
                                                    visible: GameDetail.hiddenTagCount > 0
                                                    variant: "plain"
                                                    leftPadding: Theme.spaceSm
                                                    rightPadding: Theme.spaceSm
                                                    Layout.rightMargin: -Theme.spaceSm
                                                    text: GameDetail.showSpoilerTags
                                                        ? qsTr("Hide spoiler tags")
                                                        : qsTr("Show spoiler tags (%1)").arg(GameDetail.hiddenTagCount)
                                                    onClicked: GameDetail.setShowSpoilerTags(!GameDetail.showSpoilerTags)
                                                }
                                            }

                                            LCollapsible {
                                                objectName: "detailMetaTagsClip"
                                                Layout.fillWidth: true
                                                collapsedHeight: {
                                                    var lastVisible = metaTagsRepeater.count > 0
                                                        ? metaTagsRepeater.itemAt(metaTagsRepeater.count - GameDetail.hiddenTagCount - 1)
                                                        : null
                                                    return lastVisible ? lastVisible.y + lastVisible.height : 0
                                                }
                                                expanded: GameDetail.showSpoilerTags

                                                Flow {
                                                    width: parent.width
                                                    spacing: Theme.spaceXs

                                                    Repeater {
                                                        id: metaTagsRepeater
                                                        model: GameDetail.detailTags
                                                        delegate: LBadge {
                                                            required property var modelData
                                                            text: String(modelData.label || modelData.name || "")
                                                            variant: modelData.hidden ? "warning" : "neutral"
                                                            // 与末行可见标签同排的剧透标签裁剪不到，靠透明度隐藏
                                                            opacity: modelData.hidden && !GameDetail.showSpoilerTags ? 0 : 1
                                                            Behavior on opacity {
                                                                enabled: !Motion.reduceMotion
                                                                NumberAnimation { duration: Motion.fadeDuration }
                                                            }
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }

                            // 我的短评卡片（多条管理 + 内存草稿）
                            DetailCard {
                                id: notesCard
                                objectName: "detailNotesCard"
                                Layout.fillWidth: true
                                pad: Theme.spaceMd

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Theme.spaceSm

                                    Text {
                                        text: qsTr("My Comments")
                                        font: Theme.headline
                                        color: Theme.label
                                    }

                                    Item { Layout.fillWidth: true }

                                    RowLayout {
                                        visible: root._hasPublicNote
                                        spacing: Theme.spaceXs

                                        LSwitch {
                                            id: privateCommentSwitch
                                            objectName: "detailPrivateCommentSwitch"
                                            checked: GameDetail.privateComment
                                            onToggled: GameDetail.setPrivateComment(checked)
                                        }

                                        Text {
                                            text: qsTr("Private on Bangumi")
                                            font: Theme.footnote
                                            color: Theme.secondaryLabel
                                        }
                                    }
                                }

                                LTextArea {
                                    id: noteInputArea
                                    objectName: "detailNoteInputArea"
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 84
                                    placeholderText: qsTr("Write a personal note or short review...")
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Theme.spaceSm

                                    LCheckBox {
                                        id: notePublicCheck
                                        objectName: "detailNotePublicCheck"
                                        text: qsTr("Upload to Bangumi")
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        text: qsTr("Only one comment per game can be uploaded to Bangumi.")
                                        font: Theme.footnote
                                        color: Theme.tertiaryLabel
                                        elide: Text.ElideRight
                                    }

                                    LButton {
                                        id: addNoteBtn
                                        objectName: "detailAddNoteButton"
                                        variant: "prominent"
                                        enabled: String(noteInputArea.text || "").trim() !== ""
                                        text: qsTr("Add")
                                        onClicked: {
                                            var noteText = String(noteInputArea.text || "").trim()
                                            var wantUpload = notePublicCheck.checked
                                            var gameName = GameEditor.originalName
                                            if (GameDetail.addNote(noteInputArea.text, wantUpload)) {
                                                noteInputArea.text = ""
                                                notePublicCheck.checked = false
                                                root._saveNoteDraft(root._draftGameName)
                                                if (wantUpload && gameName !== "")
                                                    CommentPublish.publishComment(gameName, noteText, "")
                                            }
                                        }
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: Theme.spaceSm
                                    visible: (GameDetail.notes || []).length > 0

                                    Repeater {
                                        id: notesRepeater
                                        objectName: "detailNotesRepeater"
                                        // 按数量建模，资料刷新时不重建正在编辑的条目
                                        model: (GameDetail.notes || []).length

                                        delegate: Rectangle {
                                            id: noteRowCard
                                            required property int index
                                            readonly property var modelData: (GameDetail.notes || [])[index] || ({})
                                            readonly property string noteId: String(modelData.id || "")
                                            readonly property bool isEditing: root._editingNoteId === noteId
                                            readonly property bool isPublic: Boolean(modelData.isPublic)
                                            objectName: "detailNoteItem_" + noteId
                                            Layout.fillWidth: true
                                            implicitHeight: noteRowCol.implicitHeight + Theme.spaceSm * 2
                                            radius: Theme.radiusControl
                                            color: Theme.secondaryFill
                                            border.width: Theme.borderWidth
                                            border.color: isPublic ? Theme.accent : Theme.separator

                                            ColumnLayout {
                                                id: noteRowCol
                                                anchors.fill: parent
                                                anchors.margins: Theme.spaceSm
                                                spacing: Theme.spaceXs

                                                RowLayout {
                                                    Layout.fillWidth: true
                                                    spacing: Theme.spaceXs

                                                    LBadge {
                                                        visible: noteRowCard.isPublic
                                                        text: qsTr("Upload to Bangumi")
                                                        variant: "accent"
                                                    }

                                                    Text {
                                                        text: String(noteRowCard.modelData.createdAt || "")
                                                        textFormat: Text.PlainText
                                                        font: Theme.footnote
                                                        color: Theme.secondaryLabel
                                                    }

                                                    Item { Layout.fillWidth: true }

                                                    LButton {
                                                        objectName: "detailNoteToggleUploadButton_" + noteRowCard.noteId
                                                        variant: "plain"
                                                        leftPadding: Theme.spaceXs
                                                        rightPadding: Theme.spaceXs
                                                        text: noteRowCard.isPublic ? qsTr("Keep Local Only") : qsTr("Upload to Bangumi")
                                                        onClicked: {
                                                            var gameName = GameEditor.originalName
                                                            var noteText = String(noteRowCard.modelData.text || "")
                                                            if (noteRowCard.isPublic) {
                                                                root._confirmAction = "keep_local_note"
                                                                root._pendingDeleteId = noteRowCard.noteId
                                                                root._pendingNoteText = noteText
                                                                confirmDialog.confirmText = qsTr("Also Clear Online")
                                                                confirmDialog.alternateText = qsTr("Local Only")
                                                                confirmDialog.destructive = true
                                                                confirmDialog.ask(
                                                                    qsTr("Keep Comment Local Only"),
                                                                    qsTr("Do you also want to clear this comment on Bangumi? It will only be cleared if the online comment still matches.")
                                                                )
                                                            } else if (GameDetail.setNotePublic(noteRowCard.noteId, true)) {
                                                                if (gameName !== "")
                                                                    CommentPublish.publishComment(gameName, noteText, "")
                                                            }
                                                        }
                                                    }

                                                    LButton {
                                                        visible: !noteRowCard.isEditing
                                                        variant: "plain"
                                                        leftPadding: Theme.spaceXs
                                                        rightPadding: Theme.spaceXs
                                                        text: qsTr("Edit")
                                                        onClicked: {
                                                            root._editingNoteId = noteRowCard.noteId
                                                            root._editingNoteText = String(noteRowCard.modelData.text || "")
                                                        }
                                                    }

                                                    LButton {
                                                        objectName: "detailNoteDeleteButton_" + noteRowCard.noteId
                                                        variant: "plain"
                                                        leftPadding: Theme.spaceXs
                                                        rightPadding: Theme.spaceXs
                                                        text: qsTr("Delete")
                                                        onClicked: {
                                                            if (noteRowCard.isPublic) {
                                                                root._confirmAction = "delete_public_note"
                                                                root._pendingDeleteId = noteRowCard.noteId
                                                                root._pendingNoteText = String(noteRowCard.modelData.text || "")
                                                                confirmDialog.confirmText = qsTr("Also Clear Online")
                                                                confirmDialog.alternateText = qsTr("Local Only")
                                                                confirmDialog.destructive = true
                                                                confirmDialog.ask(
                                                                    qsTr("Delete Uploaded Comment"),
                                                                    qsTr("Do you also want to clear this comment on Bangumi? It will only be cleared if the online comment still matches.")
                                                                )
                                                            } else {
                                                                root._confirmAction = "delete_note"
                                                                root._pendingDeleteId = noteRowCard.noteId
                                                                root._pendingNoteText = ""
                                                                confirmDialog.confirmText = qsTr("Delete")
                                                                confirmDialog.alternateText = ""
                                                                confirmDialog.destructive = true
                                                                confirmDialog.ask(
                                                                    qsTr("Delete Comment"),
                                                                    qsTr("Are you sure you want to delete this comment?")
                                                                )
                                                            }
                                                        }
                                                    }
                                                }

                                                Text {
                                                    visible: !noteRowCard.isEditing
                                                    Layout.fillWidth: true
                                                    text: String(noteRowCard.modelData.text || "")
                                                    textFormat: Text.PlainText
                                                    font: Theme.body
                                                    color: Theme.label
                                                    wrapMode: Text.WordWrap
                                                }

                                                ColumnLayout {
                                                    visible: noteRowCard.isEditing
                                                    Layout.fillWidth: true
                                                    spacing: Theme.spaceXs

                                                    LTextArea {
                                                        id: editNoteArea
                                                        Layout.fillWidth: true
                                                        Layout.preferredHeight: 72
                                                        text: noteRowCard.isEditing ? root._editingNoteText : ""
                                                        onTextChanged: {
                                                            if (noteRowCard.isEditing && text !== root._editingNoteText)
                                                                root._editingNoteText = text
                                                        }
                                                    }

                                                    RowLayout {
                                                        Layout.fillWidth: true
                                                        Item { Layout.fillWidth: true }

                                                        LButton {
                                                            variant: "bordered"
                                                            text: qsTr("Cancel")
                                                            onClicked: {
                                                                root._editingNoteId = ""
                                                                root._editingNoteText = ""
                                                            }
                                                        }

                                                        LButton {
                                                            variant: "prominent"
                                                            enabled: String(root._editingNoteText || "").trim() !== ""
                                                            text: qsTr("Save")
                                                            onClicked: {
                                                                var gameName = GameEditor.originalName
                                                                var wasPublic = noteRowCard.isPublic
                                                                var oldText = String(noteRowCard.modelData.text || "")
                                                                var newText = String(root._editingNoteText || "").trim()
                                                                if (GameDetail.updateNote(noteRowCard.noteId, root._editingNoteText)) {
                                                                    root._editingNoteId = ""
                                                                    root._editingNoteText = ""
                                                                    if (wasPublic && gameName !== "")
                                                                        CommentPublish.publishComment(gameName, newText, oldText)
                                                                }
                                                            }
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }

                            // 网友评论卡片（位于我的短评下方）
                            DetailCard {
                                id: reviewsCard
                                objectName: "detailReviewsCard"
                                Layout.fillWidth: true
                                pad: Theme.spaceMd

                                Flow {
                                    Layout.fillWidth: true
                                    spacing: Theme.spaceSm

                                    Text {
                                        height: Theme.controlHeightMd
                                        verticalAlignment: Text.AlignVCenter
                                        text: GameReviews.total > 0
                                            ? qsTr("Community Reviews (%1)").arg(GameReviews.total)
                                            : qsTr("Community Reviews")
                                        font: Theme.headline
                                        color: Theme.label
                                    }

                                    LButton {
                                        objectName: "reviewsBangumiLinkButton"
                                        visible: GameReviews.bangumiUrl !== ""
                                        variant: "plain"
                                        leftPadding: Theme.spaceXs
                                        rightPadding: Theme.spaceXs
                                        iconName: "external-link"
                                        text: qsTr("View on Bangumi")
                                        onClicked: Qt.openUrlExternally(GameReviews.bangumiUrl)
                                    }

                                    LButton {
                                        objectName: "reviewsVndbLinkButton"
                                        visible: GameReviews.vndbUrl !== ""
                                        variant: "plain"
                                        leftPadding: Theme.spaceXs
                                        rightPadding: Theme.spaceXs
                                        iconName: "external-link"
                                        text: qsTr("View Reviews on VNDB")
                                        onClicked: Qt.openUrlExternally(GameReviews.vndbUrl)
                                    }
                                }

                                // loading 状态
                                RowLayout {
                                    objectName: "reviewsLoadingState"
                                    Layout.fillWidth: true
                                    visible: GameReviews.status === "loading"
                                    spacing: Theme.spaceSm

                                    LProgressBar {
                                        Layout.fillWidth: true
                                        indeterminate: true
                                    }

                                    Text {
                                        text: qsTr("Loading reviews...")
                                        font: Theme.callout
                                        color: Theme.secondaryLabel
                                    }
                                }

                                // empty 状态
                                Text {
                                    objectName: "reviewsEmptyState"
                                    Layout.fillWidth: true
                                    visible: GameReviews.status === "empty"
                                    text: qsTr("No community reviews yet.")
                                    font: Theme.callout
                                    color: Theme.secondaryLabel
                                }

                                // error 状态
                                RowLayout {
                                    objectName: "reviewsErrorState"
                                    Layout.fillWidth: true
                                    visible: GameReviews.status === "error"
                                    spacing: Theme.spaceSm

                                    Text {
                                        Layout.fillWidth: true
                                        text: qsTr("Failed to load community reviews.")
                                        font: Theme.callout
                                        color: Theme.danger
                                        wrapMode: Text.WordWrap
                                    }

                                    LButton {
                                        objectName: "reviewsRetryButton"
                                        variant: "bordered"
                                        text: qsTr("Retry")
                                        onClicked: GameReviews.retry()
                                    }
                                }

                                // unmatched 状态
                                RowLayout {
                                    objectName: "reviewsUnmatchedState"
                                    Layout.fillWidth: true
                                    visible: GameReviews.status === "unmatched"
                                    spacing: Theme.spaceSm

                                    Text {
                                        Layout.fillWidth: true
                                        text: qsTr("Link this game to Bangumi to view community reviews.")
                                        font: Theme.callout
                                        color: Theme.secondaryLabel
                                        wrapMode: Text.WordWrap
                                    }

                                    LButton {
                                        objectName: "reviewsMatchButton"
                                        variant: "bordered"
                                        text: qsTr("Match Metadata")
                                        onClicked: root.openMatchSheet()
                                    }
                                }

                                // login_required 状态
                                RowLayout {
                                    objectName: "reviewsLoginState"
                                    Layout.fillWidth: true
                                    visible: GameReviews.status === "login_required"
                                    spacing: Theme.spaceSm

                                    Text {
                                        Layout.fillWidth: true
                                        text: qsTr("Sign in to Bangumi to view community reviews.")
                                        font: Theme.callout
                                        color: Theme.secondaryLabel
                                        wrapMode: Text.WordWrap
                                    }

                                    LButton {
                                        objectName: "reviewsAccountSettingsButton"
                                        variant: "bordered"
                                        text: qsTr("Account Settings")
                                        onClicked: root.accountSettingsRequested()
                                    }
                                }

                                // 评论列表（使用 ListModel 增量更新，防止闪烁和丢滚动）
                                ColumnLayout {
                                    objectName: "reviewsListContainer"
                                    Layout.fillWidth: true
                                    visible: GameReviews.status === "ready" && reviewModel.count > 0
                                    spacing: Theme.spaceSm

                                    Repeater {
                                        id: reviewsRepeater
                                        model: reviewModel

                                        delegate: Rectangle {
                                            id: reviewDelegate
                                            required property string reviewId
                                            required property string avatar
                                            required property string nickname
                                            required property int rate
                                            required property string text
                                            required property string updatedAt

                                            Layout.fillWidth: true
                                            implicitHeight: reviewItemCol.implicitHeight + Theme.spaceSm * 2
                                            radius: Theme.radiusControl
                                            color: Theme.secondaryFill
                                            border.width: Theme.borderWidth
                                            border.color: Theme.separator

                                            ColumnLayout {
                                                id: reviewItemCol
                                                anchors.fill: parent
                                                anchors.margins: Theme.spaceSm
                                                spacing: Theme.spaceXs

                                                RowLayout {
                                                    Layout.fillWidth: true
                                                    spacing: Theme.spaceSm

                                                    Rectangle {
                                                        width: 28
                                                        height: 28
                                                        radius: Theme.radiusCapsule
                                                        color: Theme.controlFill

                                                        Text {
                                                            anchors.centerIn: parent
                                                            visible: reviewAvatarImg.status !== Image.Ready
                                                            text: (nickname !== "" ? nickname : "?").charAt(0).toUpperCase()
                                                            font: Theme.footnote
                                                            color: Theme.secondaryLabel
                                                        }

                                                        LRoundedImage {
                                                            id: reviewAvatarImg
                                                            anchors.fill: parent
                                                            source: avatar
                                                            radius: Theme.radiusCapsule
                                                            fillMode: Image.PreserveAspectCrop
                                                            asynchronous: true
                                                        }
                                                    }

                                                    Text {
                                                        text: nickname !== "" ? nickname : qsTr("Anonymous")
                                                        textFormat: Text.PlainText
                                                        font: Theme.headline
                                                        color: Theme.label
                                                        elide: Text.ElideRight
                                                    }

                                                    LBadge {
                                                        visible: rate > 0
                                                        text: String(rate) + " / 10"
                                                        variant: "accent"
                                                    }

                                                    Item { Layout.fillWidth: true }

                                                    Text {
                                                        visible: updatedAt !== ""
                                                        text: updatedAt
                                                        textFormat: Text.PlainText
                                                        font: Theme.footnote
                                                        color: Theme.secondaryLabel
                                                    }
                                                }

                                                Text {
                                                    Layout.fillWidth: true
                                                    text: reviewDelegate.text
                                                    textFormat: Text.PlainText
                                                    font: Theme.body
                                                    color: Theme.label
                                                    wrapMode: Text.WordWrap
                                                }
                                            }
                                        }
                                    }

                                    LButton {
                                        objectName: "reviewsLoadMoreButton"
                                        Layout.alignment: Qt.AlignHCenter
                                        visible: GameReviews.hasMore
                                        enabled: !GameReviews.loadingMore
                                        variant: "bordered"
                                        text: GameReviews.loadingMore ? qsTr("Loading...") : qsTr("Load More")
                                        onClicked: GameReviews.loadMore()
                                    }
                                }
                            }

                            // 实时计时区（仅运行且启用计时时显示）
                            LFormSection {
                                Layout.fillWidth: true
                                visible: Boolean(root.selectedGame && root.selectedGame.trackingActive)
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
                        }

                        // ==================== 分页 1：角色（可回收 GridView） ====================
                        ColumnLayout {
                            id: charactersTab
                            objectName: "detailCharactersTab"
                            Layout.fillWidth: true
                            visible: GameEditor.mode === "edit" && root.currentTab === 1
                            spacing: Theme.spaceMd

                            Text {
                                visible: (GameDetail.characters || []).length === 0
                                text: qsTr("No character data available.")
                                font: Theme.body
                                color: Theme.secondaryLabel
                            }

                            GridView {
                                id: charGrid
                                objectName: "detailCharactersGrid"
                                Layout.fillWidth: true
                                readonly property int cols: Math.max(2, Math.floor(width / 150))
                                cellWidth: Math.floor(width / cols)
                                cellHeight: 224
                                Layout.preferredHeight: Math.ceil(count / cols) * cellHeight
                                interactive: false
                                visible: count > 0
                                model: root._charactersShown ? GameDetail.characters : []

                                delegate: Item {
                                    id: charDelegate
                                    required property var modelData
                                    readonly property var imgState: {
                                        var _rev = GameDetail.assetRevision
                                        return GameDetail.imageState(
                                            String(modelData.imageUrl || ""),
                                            String(modelData.localImagePath || ""),
                                            Boolean(modelData.sensitive),
                                            "characters"
                                        )
                                    }
                                    width: charGrid.cellWidth
                                    height: charGrid.cellHeight

                                    Rectangle {
                                        anchors.fill: parent
                                        anchors.margins: Theme.spaceXs
                                        radius: Theme.radiusCard
                                        color: charMouse.containsMouse ? Theme.hoverFill : Theme.detailStatCardBg
                                        border.width: Theme.borderWidth
                                        border.color: Theme.separator

                                        ColumnLayout {
                                            anchors.fill: parent
                                            anchors.margins: Theme.spaceSm
                                            spacing: Theme.spaceXs

                                            Rectangle {
                                                Layout.fillWidth: true
                                                Layout.fillHeight: true
                                                radius: Theme.radiusSmall
                                                color: Theme.secondaryFill

                                                LIcon {
                                                    anchors.centerIn: parent
                                                    visible: charAvatar.status !== Image.Ready
                                                    name: Boolean(charDelegate.imgState && charDelegate.imgState.failed) ? "triangle-alert" : "image"
                                                    size: Theme.iconLg
                                                    color: Theme.tertiaryLabel
                                                }

                                                LRoundedImage {
                                                    id: charAvatar
                                                    anchors.fill: parent
                                                    blurred: Boolean(charDelegate.imgState && charDelegate.imgState.blurred)
                                                    source: String((charDelegate.imgState && charDelegate.imgState.localUrl) || "")
                                                    radius: Theme.radiusSmall
                                                    fillMode: Image.PreserveAspectCrop
                                                    // 立绘多为全身竖图，裁切时保留头部
                                                    verticalAlignment: Image.AlignTop
                                                    asynchronous: true
                                                }

                                                Rectangle {
                                                    anchors.fill: parent
                                                    radius: Theme.radiusSmall
                                                    visible: Boolean(charDelegate.imgState && charDelegate.imgState.blurred) && charAvatar.status === Image.Ready
                                                    color: Qt.rgba(0, 0, 0, 0.35)
                                                    Text {
                                                        anchors.centerIn: parent
                                                        width: parent.width - Theme.spaceSm
                                                        text: qsTr("Click to reveal")
                                                        font: Theme.footnote
                                                        color: Theme.textOnMedia
                                                        horizontalAlignment: Text.AlignHCenter
                                                        wrapMode: Text.WordWrap
                                                    }
                                                }
                                            }

                                            Text {
                                                Layout.fillWidth: true
                                                text: String(modelData.name || "")
                                                textFormat: Text.PlainText
                                                font: Theme.headline
                                                color: Theme.label
                                                elide: Text.ElideRight
                                            }

                                            Text {
                                                Layout.fillWidth: true
                                                text: String(modelData.role || " ")
                                                textFormat: Text.PlainText
                                                font: Theme.footnote
                                                color: Theme.accent
                                                elide: Text.ElideRight
                                            }

                                            Text {
                                                Layout.fillWidth: true
                                                text: String(modelData.voiceActorsText || " ")
                                                textFormat: Text.PlainText
                                                font: Theme.footnote
                                                color: Theme.secondaryLabel
                                                elide: Text.ElideRight
                                            }
                                        }

                                        MouseArea {
                                            id: charMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: {
                                                if (Boolean(charDelegate.imgState && charDelegate.imgState.blurred)) {
                                                    GameDetail.revealImage(String(modelData.imageUrl || ""))
                                                } else {
                                                    characterSheet.ensure().openCharacter(modelData)
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        // ==================== 分页 2：制作人员 ====================
                        ColumnLayout {
                            id: staffTab
                            objectName: "detailStaffTab"
                            Layout.fillWidth: true
                            visible: GameEditor.mode === "edit" && root.currentTab === 2
                            spacing: Theme.spaceMd

                            Text {
                                visible: (GameDetail.staffGroups || []).length === 0
                                text: qsTr("No staff data available.")
                                font: Theme.body
                                color: Theme.secondaryLabel
                            }

                            Repeater {
                                model: root._staffShown ? GameDetail.staffGroups : []

                                delegate: DetailCard {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    pad: Theme.spaceMd

                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: Theme.spaceSm

                                        Text {
                                            text: String(modelData.role || "")
                                            textFormat: Text.PlainText
                                            font: Theme.headline
                                            color: Theme.label
                                        }

                                        Flow {
                                            Layout.fillWidth: true
                                            spacing: Theme.spaceSm

                                            Repeater {
                                                model: modelData.members || []
                                                delegate: Rectangle {
                                                    required property var modelData
                                                    implicitWidth: staffItemCol.implicitWidth + Theme.spaceMd * 2
                                                    implicitHeight: staffItemCol.implicitHeight + Theme.spaceSm * 2
                                                    radius: Theme.radiusControl
                                                    color: Theme.secondaryFill
                                                    border.width: Theme.borderWidth
                                                    border.color: Theme.separator

                                                    Column {
                                                        id: staffItemCol
                                                        anchors.centerIn: parent
                                                        spacing: 2
                                                        Text {
                                                            text: String(modelData.name || "")
                                                            textFormat: Text.PlainText
                                                            font: Theme.callout
                                                            color: Theme.label
                                                        }
                                                        Text {
                                                            visible: String(modelData.note || "") !== ""
                                                            text: String(modelData.note || "")
                                                            textFormat: Text.PlainText
                                                            font: Theme.footnote
                                                            color: Theme.secondaryLabel
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        // ==================== 分页 3：截图（本地游戏截图） ====================
                        ColumnLayout {
                            id: screenshotsTab
                            objectName: "detailScreenshotsTab"
                            Layout.fillWidth: true
                            visible: GameEditor.mode === "edit" && root.currentTab === 3
                            spacing: Theme.spaceMd

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spaceSm

                                LButton {
                                    id: captureShotBtn
                                    objectName: "captureScreenshotButton"
                                    variant: "prominent"
                                    iconName: "image"
                                    enabled: GameScreenshots.canCapture && !GameScreenshots.capturing
                                    text: GameScreenshots.capturing
                                        ? qsTr("Capturing...")
                                        : qsTr("Take Screenshot")
                                    onClicked: GameScreenshots.capture()

                                    LToolTip {
                                        visible: captureShotBtn.hovered && !GameScreenshots.canCapture && !GameScreenshots.capturing
                                        sourceItem: root.sourceItem
                                        text: qsTr("Start the game before taking a screenshot.")
                                    }
                                }

                                LButton {
                                    objectName: "openScreenshotsFolderButton"
                                    variant: "bordered"
                                    iconName: "folder"
                                    text: qsTr("Open Folder")
                                    onClicked: GameScreenshots.openFolder()
                                }

                                Item { Layout.fillWidth: true }

                                Text {
                                    visible: (GameScreenshots.items || []).length > 0
                                    text: qsTr("%1 screenshots").arg((GameScreenshots.items || []).length)
                                    font: Theme.footnote
                                    color: Theme.secondaryLabel
                                }
                            }

                            DetailCard {
                                objectName: "screenshotsEmptyCard"
                                Layout.fillWidth: true
                                visible: (GameScreenshots.items || []).length === 0
                                pad: Theme.spaceLg

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Theme.spaceMd

                                    LIcon {
                                        name: "image"
                                        size: Theme.iconLg
                                        color: Theme.secondaryLabel
                                    }

                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 2

                                        Text {
                                            Layout.fillWidth: true
                                            text: qsTr("No Screenshots Yet")
                                            font: Theme.headline
                                            color: Theme.label
                                        }

                                        Text {
                                            Layout.fillWidth: true
                                            text: qsTr("Launch the game and click Take Screenshot to capture moments here.")
                                            font: Theme.callout
                                            color: Theme.secondaryLabel
                                            wrapMode: Text.WordWrap
                                        }
                                    }
                                }
                            }

                            GridView {
                                id: shotGrid
                                objectName: "detailScreenshotsGrid"
                                Layout.fillWidth: true
                                readonly property int cols: Math.max(1, Math.floor(width / 240))
                                cellWidth: Math.floor(width / cols)
                                cellHeight: Math.round(cellWidth * 9 / 16) + Theme.spaceLg
                                Layout.preferredHeight: Math.ceil(count / cols) * cellHeight
                                interactive: false
                                visible: count > 0
                                model: root._screenshotsShown ? GameScreenshots.items : []

                                delegate: Item {
                                    id: shotDelegate
                                    required property var modelData
                                    required property int index
                                    width: shotGrid.cellWidth
                                    height: shotGrid.cellHeight

                                    ColumnLayout {
                                        anchors.fill: parent
                                        anchors.margins: Theme.spaceXs
                                        spacing: Theme.spaceXs

                                        Rectangle {
                                            Layout.fillWidth: true
                                            Layout.fillHeight: true
                                            radius: Theme.radiusCard
                                            color: Theme.secondaryFill
                                            border.width: Theme.borderWidth
                                            border.color: Theme.separator

                                            LIcon {
                                                anchors.centerIn: parent
                                                visible: shotImg.status !== Image.Ready
                                                name: "image"
                                                size: Theme.iconLg
                                                color: Theme.tertiaryLabel
                                            }

                                            LRoundedImage {
                                                id: shotImg
                                                anchors.fill: parent
                                                source: String(shotDelegate.modelData.url || "")
                                                radius: Theme.radiusCard
                                                fillMode: Image.PreserveAspectCrop
                                                asynchronous: true
                                            }

                                            MouseArea {
                                                anchors.fill: parent
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: screenshotViewer.ensure().openWithShots(GameScreenshots.items, shotDelegate.index, true)
                                            }

                                            Rectangle {
                                                anchors.fill: deleteShotBtn
                                                radius: Theme.radiusCapsule
                                                color: Theme.windowBackground
                                                opacity: 0.8
                                            }

                                            LIconButton {
                                                id: deleteShotBtn
                                                objectName: "deleteScreenshotBtn_" + shotDelegate.index
                                                anchors.top: parent.top
                                                anchors.right: parent.right
                                                anchors.margins: Theme.spaceXs
                                                iconName: "trash-2"
                                                tooltipText: qsTr("Move to Trash")
                                                onClicked: {
                                                    root._confirmAction = "delete_screenshot"
                                                    root._pendingDeleteId = String(shotDelegate.modelData.path || "")
                                                    confirmDialog.confirmText = qsTr("Move to Trash")
                                                    confirmDialog.destructive = true
                                                    confirmDialog.ask(
                                                        qsTr("Delete Screenshot"),
                                                        qsTr("Move this screenshot to the Trash?")
                                                    )
                                                }
                                            }
                                        }

                                        Text {
                                            Layout.fillWidth: true
                                            text: String(shotDelegate.modelData.takenAt || shotDelegate.modelData.name || "")
                                            textFormat: Text.PlainText
                                            font: Theme.footnote
                                            color: Theme.secondaryLabel
                                            elide: Text.ElideRight
                                        }
                                    }
                                }
                            }
                        }

                        // ==================== 分页 4：设置（完整保留原有功能） ====================
                        ColumnLayout {
                            id: settingsTab
                            objectName: "detailSettingsTab"
                            Layout.fillWidth: true
                            visible: GameEditor.mode === "create" || root.currentTab === 4
                            spacing: Theme.spaceLg

                            // 快捷操作行（保留原有 objectName）
                            Flow {
                                Layout.fillWidth: true
                                visible: GameEditor.mode === "edit"
                                spacing: Theme.spaceSm

                                LButton {
                                    objectName: "detailLogsButton"
                                    variant: "bordered"
                                    iconName: "terminal"
                                    text: qsTr("Show Logs")
                                    onClicked: LibraryViewModel.openLogs(GameEditor.originalName)
                                }

                                LButton {
                                    objectName: "detailBrowseFilesButton"
                                    variant: "bordered"
                                    iconName: "folder"
                                    text: qsTr("Browse Files")
                                    onClicked: LibraryViewModel.browseFiles(GameEditor.originalName)
                                }

                                LButton {
                                    objectName: "inspectorExportButton"
                                    variant: "bordered"
                                    iconName: "upload"
                                    text: qsTr("Export...")
                                    onClicked: root.exportRequested(GameEditor.originalName)
                                }
                            }

                            // 行内提示（如重名防护）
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

                            // 分类信息（游玩状态、开发商）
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
                                            model: root._statusLabels
                                            currentIndex: root._statusIndex
                                            onActivated: function(idx) {
                                                if (idx >= 0 && idx < root._statusKeys.length && GameEditor.originalName !== "")
                                                    LibraryViewModel.setGameStatus(GameEditor.originalName, root._statusKeys[idx])
                                            }
                                        }
                                    }
                                }

                                LFormRow {
                                    label: qsTr("Developers:")

                                    Text {
                                        objectName: "inspectorDevelopersText"
                                        Layout.maximumWidth: Theme.space3xl * 8
                                        text: root._selectedDevelopers.length > 0
                                            ? root._selectedDevelopers.join(", ")
                                            : "—"
                                        textFormat: Text.PlainText
                                        font: Theme.body
                                        color: Theme.secondaryLabel
                                        wrapMode: Text.WordWrap
                                        horizontalAlignment: Text.AlignRight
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
                                        Layout.preferredWidth: Math.min(Theme.space3xl * 10, contentHost.width - 180)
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
                                        Layout.preferredWidth: Math.min(Theme.space3xl * 9, contentHost.width - 210)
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
                                        onClicked: {
                                            browseExeDialog.currentFolder = GameEditor.folderUrlFor(GameEditor.path)
                                            browseExeDialog.open()
                                        }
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
                                        Layout.preferredWidth: Math.min(Theme.space3xl * 9, contentHost.width - 210)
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
                                            Layout.preferredWidth: Math.min(Theme.space3xl * 9, contentHost.width - 210)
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
                                        Layout.preferredWidth: Math.min(Theme.space3xl * 7 + Theme.spaceLg, contentHost.width - 240)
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
                                            savedataConfigSheet.ensure().openWithConfig(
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
                                        Layout.preferredWidth: Math.min(Theme.space3xl * 9, contentHost.width - 180)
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
                                        Layout.preferredWidth: Math.min(Theme.space3xl * 9, contentHost.width - 180)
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
                                            checked: Boolean(GameEditor.envVarStates[String(modelData.id || "")])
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

                            // 危险操作区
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
                                        Layout.preferredWidth: Math.min(Theme.slideConfirmWidth, contentHost.width - 180)
                                        text: qsTr("Slide to delete game")
                                        busyText: qsTr("Deleting...")
                                        doneText: qsTr("Deleted")
                                        destructive: true
                                        sourceItem: root.sourceItem
                                        onConfirmed: root.deleteRequested(GameEditor.originalName)
                                    }
                                }
                            }

                            // 新建模式取消按钮
                            RowLayout {
                                Layout.fillWidth: true
                                visible: GameEditor.mode === "create"
                                Item { Layout.fillWidth: true }
                                LButton {
                                    objectName: "inspectorCancelCreateButton"
                                    variant: "bordered"
                                    text: qsTr("Cancel")
                                    onClicked: root.close()
                                }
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

                    Loader {
                        anchors.fill: parent
                        active: GameEditor.subpage === "advanced" || item !== null
                        sourceComponent: AdvancedSettingsPanel {
                            backdropSource: root.sourceItem
                            overlayParent: root.overlayParent
                        }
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

                    Loader {
                        anchors.fill: parent
                        active: GameEditor.subpage === "images" || item !== null
                        sourceComponent: ImageManagerPanel {
                            backdropSource: root.sourceItem
                        }
                    }
                }
            }
        }
    }

    // 共享封面飞行层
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
            radius: Theme.inner(Theme.radiusCard, Theme.spaceXs) * (1.0 - root._p) + Theme.radiusCard * root._p
            fillMode: Image.PreserveAspectCrop
            asynchronous: false
            sourceSize: Qt.size(320, 460)
        }
    }

    // 游玩状态菜单
    LMenu {
        id: statusMenu
        sourceItem: root.sourceItem
        Repeater {
            model: root._statusKeys
            delegate: LMenuItem {
                required property string modelData
                required property int index
                text: root._statusLabels[index]
                checkable: true
                checked: root._statusIndex === index
                onTriggered: {
                    if (GameEditor.originalName !== "")
                        LibraryViewModel.setGameStatus(GameEditor.originalName, modelData)
                }
            }
        }
    }

    // 同步菜单
    LMenu {
        id: syncMenu
        objectName: "detailSyncMenu"
        sourceItem: root.sourceItem
        LMenuItem {
            text: qsTr("Upload to VNDB")
            iconName: "upload"
            onTriggered: root.startSync("vndb", "upload")
        }
        LMenuItem {
            text: qsTr("Pull from VNDB")
            iconName: "download"
            onTriggered: root.startSync("vndb", "download")
        }
        LMenuSeparator {}
        LMenuItem {
            text: qsTr("Upload to Bangumi")
            iconName: "upload"
            onTriggered: root.startSync("bangumi", "upload")
        }
        LMenuItem {
            text: qsTr("Pull from Bangumi")
            iconName: "download"
            onTriggered: root.startSync("bangumi", "download")
        }
    }

    // 更多菜单
    LMenu {
        id: moreMenu
        objectName: "detailMoreMenu"
        sourceItem: root.sourceItem
        LMenuItem {
            text: qsTr("Match Metadata...")
            iconName: "search"
            onTriggered: root.openMatchSheet()
        }
        LMenuItem {
            text: qsTr("Show Logs")
            iconName: "terminal"
            onTriggered: LibraryViewModel.openLogs(GameEditor.originalName)
        }
        LMenuItem {
            text: qsTr("Browse Files")
            iconName: "folder"
            onTriggered: LibraryViewModel.browseFiles(GameEditor.originalName)
        }
        LMenuItem {
            text: qsTr("Export...")
            iconName: "upload"
            onTriggered: root.exportRequested(GameEditor.originalName)
        }
        LMenuSeparator {}
        LMenu {
            id: moreLinksSubMenu
            title: qsTr("External Links")
            sourceItem: root.sourceItem
        }
    }

    LLazyPopup {
        id: matchSheet
        sourceComponent: GameMatchSheet {
            parent: root.overlayParent ? root.overlayParent : root.parent
            sourceItem: root.sourceItem
        }
    }

    LLazyPopup {
        id: syncDialog
        sourceComponent: CollectionSyncDialog {
            parent: root.overlayParent ? root.overlayParent : root.parent
            sourceItem: root.sourceItem
            onMatchRequested: root.openMatchSheet()
        }
    }

    CommentPublishDialog {
        id: commentPublishDialog
        parent: root.overlayParent ? root.overlayParent : root.parent
        sourceItem: root.sourceItem
    }

    LLazyPopup {
        id: characterSheet
        sourceComponent: CharacterDetailSheet {
            parent: root.overlayParent ? root.overlayParent : root.parent
            sourceItem: root.sourceItem
        }
    }

    LLazyPopup {
        id: screenshotViewer
        sourceComponent: ScreenshotViewerDialog {
            parent: root.overlayParent ? root.overlayParent : root.parent
            sourceItem: root.sourceItem
        }
    }

    ConfirmDialog {
        id: confirmDialog
        objectName: "detailConfirmDialog"
        parent: root.overlayParent ? root.overlayParent : root.parent
        sourceItem: root.sourceItem
        onConfirmed: {
            var gameName = GameEditor.originalName
            var noteId = root._pendingDeleteId
            var oldText = root._pendingNoteText
            if (root._confirmAction === "delete_note") {
                GameDetail.deleteNote(noteId)
            } else if (root._confirmAction === "delete_public_note") {
                if (GameDetail.deleteNote(noteId) && gameName !== "")
                    CommentPublish.clearComment(gameName, oldText)
            } else if (root._confirmAction === "keep_local_note") {
                if (GameDetail.setNotePublic(noteId, false) && gameName !== "")
                    CommentPublish.clearComment(gameName, oldText)
            } else if (root._confirmAction === "delete_screenshot") {
                if (GameScreenshots.remove(noteId))
                    root.toastRequested(qsTr("Screenshot moved to Trash."), "info")
                else
                    root.toastRequested(qsTr("Failed to delete screenshot."), "error")
            }
            root._confirmAction = ""
            root._pendingDeleteId = ""
            root._pendingNoteText = ""
            confirmDialog.alternateText = ""
        }
        onAlternated: {
            var noteId = root._pendingDeleteId
            if (root._confirmAction === "delete_public_note")
                GameDetail.deleteNote(noteId)
            else if (root._confirmAction === "keep_local_note")
                GameDetail.setNotePublic(noteId, false)
            root._confirmAction = ""
            root._pendingDeleteId = ""
            root._pendingNoteText = ""
            confirmDialog.alternateText = ""
        }
        onRejected: {
            root._confirmAction = ""
            root._pendingDeleteId = ""
            root._pendingNoteText = ""
            confirmDialog.alternateText = ""
        }
    }

    FileDialog {
        id: browseExeDialog
        title: qsTr("Select Game Executable")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("All Files (*)")]
        onAccepted: GameEditor.setPathFromUrl(selectedFile.toString())
    }

    LLazyPopup {
        id: savedataConfigSheet
        sourceComponent: SavedataConfigSheet {
            backend: GameEditor
            onAccepted: function(cfg) { GameEditor.applySavedataConfig(cfg) }
            parent: root.overlayParent ? root.overlayParent : root.parent
            sourceItem: root.sourceItem
        }
    }

    LLazyPopup {
        id: manualTrackingSheet
        sourceComponent: ManualTrackingSheet {
            parent: root.overlayParent ? root.overlayParent : root.parent
            sourceItem: root.sourceItem
        }
    }
}
