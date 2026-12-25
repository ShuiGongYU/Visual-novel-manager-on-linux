import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "dialogs"
import "pages/library"

// VN Manager 主窗口外壳：统一实色底、各自悬浮的玻璃顶栏组件与底部 Dock、注册表保活切页栈
ApplicationWindow {
    id: root

    minimumWidth: 960
    minimumHeight: 600
    width: 1200
    height: 800
    visible: true
    title: "VN Manager"
    color: Theme.windowBackground

    readonly property int _toolbarHeight: Theme.controlHeightLg
    readonly property int _topContentInset: _toolbarHeight + Theme.navInset * 2
    readonly property int _bottomContentInset: Theme.dockHeight + Theme.navInset * 2
    readonly property alias toast: globalToast

    property int _normalWidth: 1200
    property int _normalHeight: 800
    property int _prevPageIndex: -1
    property var _pageSlots: []
    property bool _detailRetained: false
    property var _detailNoteDrafts: ({})
    readonly property Item _detailPage: detailLoader.item
    readonly property real _detailProgress: _detailPage ? _detailPage._p : 0.0

    // 页面卸载后通知归还空闲内存
    signal pagesReleased()

    // 子路由（非 Dock 项）："" | "savedata" | "logs"
    property string _subRoute: ""
    property string _logGameName: ""
    property string _detailOwnerPage: ""

    property string _shellErrorTitle: ""
    property string _shellErrorMessage: ""
    property string _completeLibrarySource: ""
    property bool _syncingSearch: false

    readonly property string _currentEnvTab: {
        var hasPrefixes = Boolean(AppSettings.features.prefixes)
        var hasRunners = Boolean(AppSettings.features.runners)
        if (hasPrefixes && !hasRunners)
            return "prefixes"
        if (!hasPrefixes && hasRunners)
            return "runners"
        return WindowController.environmentTab === "runners" ? "runners" : "prefixes"
    }

    readonly property bool _inEnvPrefixes: (
        root._subRoute === ""
        && NavigationModel.currentPageId === "environment"
        && root._currentEnvTab === "prefixes"
    )

    readonly property bool _inEnvRunners: (
        root._subRoute === ""
        && NavigationModel.currentPageId === "environment"
        && root._currentEnvTab === "runners"
    )

    readonly property string _effectiveDetailOwner: root._detailOwnerPage !== "" ? root._detailOwnerPage : NavigationModel.currentPageId

    readonly property bool _inGameDetail: (
        root._subRoute === ""
        && GameEditor.mode !== ""
        && NavigationModel.currentPageId === root._effectiveDetailOwner
    )

    readonly property bool _inCollectionsWallDetail: (
        root._subRoute === ""
        && NavigationModel.currentPageId === "collections"
        && Collections.viewMode === "wall"
        && Collections.currentId !== ""
        && !root._collectionsClosing
        && !root._inGameDetail
    )
    readonly property bool _inStatsGameDetail: (
        root._subRoute === ""
        && NavigationModel.currentPageId === "statistics"
        && Stats.gameOpened
        && !root._inGameDetail
    )
    readonly property bool _hasLibraryReturn: (
        root._subRoute === ""
        && NavigationModel.currentPageId === "library"
        && LibraryViewModel.returnSource !== ""
    )
    readonly property bool _hasOpenLibraryOverlay: {
        if (filterPopover.visible
            || addGameMenu.visible
            || sortMenu.visible
            || envVarManagerSheet.opened
            || importCenterSheet.opened
            || scanResultSheet.opened
            || prefixEditorSheet.opened
            || consoleSheet.opened
            || completeLibraryDialog.visible
            || recordPullDialog.opened
            || Diagnostics.dialogOpen
            || shellErrorDialog.visible
            || syncConfirmDialog.visible
            || syncWaitDialog.visible)
            return true
        var libPage = root._pageItemById("library")
        return Boolean(libPage && libPage.hasOpenPopup)
    }
    readonly property bool _collectionsClosing: {
        var page = root._pageItemById("collections")
        return page ? page.closingDetail : false
    }

    SpringValue {
        id: libraryToolbarFade
        preset: Motion.fade
        value: 1.0
        target: root._inGameDetail ? 0.0 : 1.0
    }

    // 主页面与子路由（存档、日志）之间的推进与返回
    SpringValue {
        id: pageStackFade
        objectName: "pageStackFade"
        preset: Motion.fade
        settleOnLoad: true
        target: root._subRoute === "" ? 1.0 : 0.0
    }

    // 切换页面或子路由后，顶栏组件随新内容淡入
    SpringValue {
        id: toolbarSwap
        objectName: "toolbarSwap"
        preset: Motion.fade
        settleOnLoad: true
        target: 1.0
        readonly property string routeKey: root._subRoute + "/" + NavigationModel.currentPageId
        onRouteKeyChanged: snap(0.0)
    }

    component SubRoute: Item {
        id: subRoute
        property bool current: false
        property url source: ""
        readonly property alias item: subLoader.item
        signal pageLoaded(Item page)

        anchors.fill: parent
        visible: subReveal.present
        opacity: subReveal.value
        enabled: current
        transform: Translate {
            x: Motion.reduceMotion ? 0.0 : (1.0 - subReveal.value) * Motion.pageSlideOffset
        }

        LReveal { id: subReveal; shown: subRoute.current }

        Loader {
            id: subLoader
            anchors.fill: parent
            active: subReveal.present
            source: subRoute.source
            onLoaded: subRoute.pageLoaded(item)
        }
    }

    function _filterDisplayTitle() {
        var kind = LibraryViewModel.filterKind
        var val = LibraryViewModel.filterValue
        if (kind === "ungrouped")
            return qsTr("Ungrouped")
        var groupId = ""
        if (kind === "status")
            groupId = "status"
        else if (kind === "source")
            groupId = "sources"
        if (groupId !== "") {
            var groups = LibraryViewModel.sidebarGroups || []
            for (var g = 0; g < groups.length; ++g) {
                if (groups[g].id !== groupId)
                    continue
                var items = groups[g].items || []
                for (var i = 0; i < items.length; ++i) {
                    if (items[i].filterValue === val)
                        return items[i].text
                }
            }
        }
        return val
    }

    function _syncToolbarSearch() {
        _syncingSearch = true
        var target = ""
        if (root._subRoute === "savedata") {
            target = SavedataManagement.filterText
        } else if (root._subRoute === "logs") {
            target = GameLogs.searchText
        } else {
            var page = NavigationModel.currentPageId
            if (page === "library")
                target = LibraryViewModel.searchText
            else if (page === "collections")
                target = Collections.searchText
            else if (root._inEnvPrefixes)
                target = Prefixes.searchText
            else if (root._inEnvRunners)
                target = Runners.searchText
        }
        if (searchField.text !== target)
            searchField.text = target
        _syncingSearch = false
    }

    function _handleSearchReturn(event) {
        if (root._subRoute === "logs") {
            if (event.modifiers & Qt.ShiftModifier)
                GameLogs.prevMatch()
            else
                GameLogs.nextMatch()
            event.accepted = true
        } else {
            event.accepted = false
        }
    }

    function _showSearchBar() {
        if (root._inGameDetail && libraryToolbarFade.value <= Theme.transitionEpsilon)
            return false
        if (root._subRoute === "savedata" || root._subRoute === "logs")
            return true
        if (root._subRoute !== "")
            return false
        var page = NavigationModel.currentPageId
        return page === "library" || page === "collections" || page === "environment"
    }

    function showToast(text, kind, duration) {
        globalToast.show(text, kind, duration)
    }

    function _currentPageItem() {
        var idx = NavigationModel.currentIndex
        var slot = (idx >= 0 && idx < root._pageSlots.length) ? root._pageSlots[idx] : null
        return slot ? slot.loadedItem : null
    }

    function notify(titleText, messageText) {
        var cur = root._currentPageItem()
        if (cur && typeof cur.notify === "function") {
            cur.notify(titleText, messageText)
            return
        }
        root._shellErrorTitle = titleText
        root._shellErrorMessage = messageText
        shellErrorDialog.open()
    }

    function openSettings() {
        root._subRoute = ""
        root._logGameName = ""
        NavigationModel.activate("settings")
    }

    function openSavedataPage() {
        root._logGameName = ""
        root._subRoute = "savedata"
        _syncToolbarSearch()
    }

    function openLogPage(name) {
        if (!name)
            return
        root._logGameName = name
        root._subRoute = "logs"
        _syncToolbarSearch()
    }

    function _pageSlotById(pageId) {
        for (var i = 0; i < root._pageSlots.length; ++i) {
            var slot = root._pageSlots[i]
            if (slot && slot.pageId === pageId)
                return slot
        }
        return null
    }

    function _pageItemById(pageId) {
        var slot = root._pageSlotById(pageId)
        return slot ? slot.loadedItem : null
    }

    function openGameDetail(gameName, cardRect, coverRect, ownerPage) {
        root._detailOwnerPage = ownerPage || NavigationModel.currentPageId
        LibraryViewModel.selectedName = gameName
        GameEditor.load(gameName)
        root.ensureDetailPage().openFromRects(cardRect, coverRect)
    }

    function openGameDetailAdvanced(gameName, ownerPage) {
        root._detailOwnerPage = ownerPage || NavigationModel.currentPageId
        LibraryViewModel.selectedName = gameName
        GameEditor.load(gameName)
        GameEditor.openAdvanced()
        root.ensureDetailPage().open()
    }

    function openGameDetailImages(gameName, ownerPage) {
        root._detailOwnerPage = ownerPage || NavigationModel.currentPageId
        LibraryViewModel.selectedName = gameName
        GameEditor.load(gameName)
        GameEditor.openImages()
        root.ensureDetailPage().open()
    }

    function closeCurrentDetail() {
        if (root._detailPage)
            root._detailPage.close()
    }

    function ensureDetailPage() {
        root._detailRetained = true
        return root._detailPage
    }

    function _releaseDetailPage() {
        if (!root._detailPage || GameEditor.mode !== "")
            return
        root._detailNoteDrafts = root._detailPage._noteDrafts
        root._detailRetained = false
        root.pagesReleased()
    }

    function openSettingsPage(pageId) {
        if (pageId)
            SettingsNavigationModel.set_current_page_id(pageId)
        NavigationModel.activate("settings")
    }

    function goBack() {
        root._subRoute = ""
        root._logGameName = ""
        _syncToolbarSearch()
    }

    function returnFromLibraryFilter() {
        var source = LibraryViewModel.restoreReturnFilter()
        if (source === "profile") {
            if (Stats.gameOpened)
                Stats.closeGame()
            Stats.setViewMode("profile")
            NavigationModel.activate("statistics")
        }
    }

    // 详情页随来源页一起淡出，动画结束后再清空编辑器
    function _leaveGameDetail() {
        if (GameEditor.mode === "")
            return
        if (root._detailPage)
            root._detailPage.closeInPlace()
    }

    function openRunInPrefix() {
        var cur = root._currentPageItem()
        if (cur && typeof cur.openRunInPrefix === "function")
            cur.openRunInPrefix()
    }

    function _configureLoadedPage(item, pageId) {
        if (!item)
            return
        if ("backdropSource" in item)
            item.backdropSource = backdropHost
        if ("overlayParent" in item)
            item.overlayParent = mainCanvas
        if ("topContentInset" in item)
            item.topContentInset = root._topContentInset
        if ("bottomContentInset" in item)
            item.bottomContentInset = root._bottomContentInset
        if ("detailOpened" in item)
            item.detailOpened = Qt.binding(function() {
                return Boolean(root._detailPage && root._detailPage.opened) && root._effectiveDetailOwner === pageId
            })
        if ("detailProgress" in item)
            item.detailProgress = Qt.binding(function() {
                return root._effectiveDetailOwner === pageId ? root._detailProgress : 0.0
            })
    }

    function _ensurePageSlots() {
        var items = NavigationModel.dockItems || []
        if (root._pageSlots.length === items.length && root._pageSlots.length > 0)
            return
        for (var oldIdx = 0; oldIdx < root._pageSlots.length; ++oldIdx) {
            if (root._pageSlots[oldIdx])
                root._pageSlots[oldIdx].destroy()
        }
        var created = []
        for (var i = 0; i < items.length; ++i) {
            var spec = items[i]
            // 使用 createObject(pageStack) 保证 QObject parent 归属视觉树，兼容 findChild 遍历
            var slot = pageSlotComponent.createObject(pageStack, {
                index: i,
                pageId: spec.id,
                source: spec.source
            })
            if (slot)
                created.push(slot)
        }
        root._pageSlots = created
    }

    function _syncPage() {
        root._ensurePageSlots()
        var nextIdx = NavigationModel.currentIndex
        if (nextIdx < 0)
            return
        var prevIdx = root._prevPageIndex
        if (prevIdx < 0) {
            root._prevPageIndex = nextIdx
            var initSlot = root._pageSlots[nextIdx]
            if (initSlot)
                initSlot.activateImmediate()
            return
        }
        if (prevIdx === nextIdx)
            return
        var dir = nextIdx > prevIdx ? 1 : -1
        for (var i = 0; i < root._pageSlots.length; ++i) {
            var slot = root._pageSlots[i]
            if (!slot)
                continue
            if (i === nextIdx)
                slot.prepareEnter(dir)
            else if (i === prevIdx && pageStackFade.value > Theme.transitionEpsilon)
                slot.prepareExit(dir)
            else
                slot.resetHidden()
        }
        root._prevPageIndex = nextIdx
    }

    onWidthChanged: {
        if (visibility === Window.Windowed && width >= minimumWidth)
            _normalWidth = width
    }

    onHeightChanged: {
        if (visibility === Window.Windowed && height >= minimumHeight)
            _normalHeight = height
    }

    onClosing: function(close) {
        GameEditor.flush()
        if (WindowController.forceClose) {
            close.accepted = true
            return
        }

        WindowController.saveGeometry(
            root._normalWidth,
            root._normalHeight,
            root.visibility === Window.Maximized
        )

        if (WindowController.hasRunningCritical()) {
            close.accepted = false
            syncConfirmDialog.open()
            return
        }

        close.accepted = true
    }

    onVisibleChanged: {
        if (!visible) {
            GameEditor.flush()
        }
    }

    Shortcut {
        sequence: "Ctrl+F"
        onActivated: if (searchField.visible) searchField.forceActiveFocus()
    }

    Shortcut {
        sequence: "Ctrl+,"
        onActivated: root.openSettings()
    }

    Shortcut {
        sequence: "Escape"
        enabled: root._hasLibraryReturn && !root._inGameDetail && !root._hasOpenLibraryOverlay
        onActivated: root.returnFromLibraryFilter()
    }

    Connections {
        target: NavigationModel
        function onCurrentPageIdChanged() {
            if (root._subRoute !== "") {
                root._subRoute = ""
                root._logGameName = ""
            }
            if (NavigationModel.currentPageId !== "library") {
                LibraryViewModel.clearReturnSource()
            }
            if (NavigationModel.currentPageId !== root._effectiveDetailOwner) {
                root._leaveGameDetail()
            }
            if (filterPopover.opened)
                filterPopover.close()
            root._syncPage()
            root._syncToolbarSearch()
        }
    }

    Connections {
        target: LibraryViewModel
        function onSearchTextChanged() {
            if (root._subRoute === "" && NavigationModel.currentPageId === "library" && searchField.text !== LibraryViewModel.searchText) {
                root._syncingSearch = true
                searchField.text = LibraryViewModel.searchText
                root._syncingSearch = false
            }
        }
        function onToastRequested(text, kind) {
            root.showToast(text, kind)
        }
        function onLogsRequested(name) {
            root.openLogPage(name)
        }
    }

    Connections {
        target: CommentPublish
        function onToastRequested(text, kind) {
            root.showToast(text, kind)
        }
    }

    Connections {
        target: RecordPull
        function onToastRequested(text, kind) {
            root.showToast(text, kind)
        }
        function onChanged() {
            if (RecordPull.promptVisible) {
                var dialog = recordPullDialog.ensure()
                if (!dialog.opened)
                    dialog.open()
            } else if (recordPullDialog.item && recordPullDialog.item.visible) {
                recordPullDialog.item.close()
            }
        }
    }

    Connections {
        target: Prefixes
        function onSearchTextChanged() {
            if (root._inEnvPrefixes && searchField.text !== Prefixes.searchText) {
                root._syncingSearch = true
                searchField.text = Prefixes.searchText
                root._syncingSearch = false
            }
        }
        function onToastRequested(text, kind) {
            root.showToast(text, kind)
        }
    }

    Connections {
        target: Runners
        function onSearchTextChanged() {
            if (root._inEnvRunners && searchField.text !== Runners.searchText) {
                root._syncingSearch = true
                searchField.text = Runners.searchText
                root._syncingSearch = false
            }
        }
    }

    Connections {
        target: SavedataManagement
        function onWindowRequested() {
            root.openSavedataPage()
        }
        function onFilterTextChanged() {
            if (root._subRoute === "savedata" && searchField.text !== SavedataManagement.filterText) {
                root._syncingSearch = true
                searchField.text = SavedataManagement.filterText
                root._syncingSearch = false
            }
        }
    }

    Connections {
        target: GameLogs
        function onSearchTextChanged() {
            if (root._subRoute === "logs" && searchField.text !== GameLogs.searchText) {
                root._syncingSearch = true
                searchField.text = GameLogs.searchText
                root._syncingSearch = false
            }
        }
        function onToastRequested(text, kind) {
            root.showToast(text, kind)
        }
    }

    Connections {
        target: Diagnostics
        function onToastRequested(text, kind) {
            root.showToast(text, kind)
        }
    }

    Connections {
        target: Collections
        function onSearchTextChanged() {
            if (root._subRoute === "" && NavigationModel.currentPageId === "collections" && searchField.text !== Collections.searchText) {
                root._syncingSearch = true
                searchField.text = Collections.searchText
                root._syncingSearch = false
            }
        }
        function onCurrentCollectionChanged() {
            if (root._subRoute === "" && NavigationModel.currentPageId === "collections")
                root._syncToolbarSearch()
        }
    }

    Connections {
        target: GameEditor
        function onToastRequested(text, kind) {
            root.showToast(text, kind)
        }
        function onModeChanged() {
            if (GameEditor.mode === "") {
                root._detailOwnerPage = ""
                Collections.clearPendingNewGameCollection()
            } else if (root._detailOwnerPage === "") {
                root._detailOwnerPage = NavigationModel.currentPageId
            }
        }
    }

    // 对应页面未装载时由主窗口代为提示
    component PageErrorFallback: Connections {
        property string pageId: ""
        enabled: root._pageItemById(pageId) === null
        function onErrorOccurred(title, message) {
            root._shellErrorTitle = title
            root._shellErrorMessage = message
            shellErrorDialog.open()
        }
    }

    PageErrorFallback { target: Collections; pageId: "collections" }
    PageErrorFallback { target: Prefixes; pageId: "environment" }
    PageErrorFallback { target: Runners; pageId: "environment" }
    PageErrorFallback { target: TrackingEntries; pageId: "statistics" }
    PageErrorFallback { target: AppSettings; pageId: "settings" }
    PageErrorFallback { target: GdriveAuth; pageId: "settings" }

    Connections {
        target: PrefixEditor
        function onErrorOccurred(title, message) {
            root._shellErrorTitle = title
            root._shellErrorMessage = message
            shellErrorDialog.open()
        }
    }

    Connections {
        target: ImportCenter
        // 添加游戏库不打开面板，面板可能尚未创建
        function onLibraryPickerRequested() {
            importCenterSheet.ensure().openLibraryPicker()
        }
        function onErrorOccurred(title, message) {
            root._shellErrorTitle = title
            root._shellErrorMessage = message
            shellErrorDialog.open()
        }
        function onToastRequested(text, kind) {
            root.showToast(text, kind)
        }
    }

    Connections {
        target: LibrarySources
        function onErrorOccurred(title, message) {
            root._shellErrorTitle = title
            root._shellErrorMessage = message
            shellErrorDialog.open()
        }
    }

    Connections {
        target: ScanResult
        function onErrorOccurred(title, message) {
            root._shellErrorTitle = title
            root._shellErrorMessage = message
            shellErrorDialog.open()
        }
    }

    Connections {
        target: WindowController
        function onEnvironmentTabChanged() {
            if (NavigationModel.currentPageId === "environment")
                root._syncToolbarSearch()
        }
        function onCriticalThreadsFinished() {
            if (syncWaitDialog.opened)
                syncWaitDialog.close()
            WindowController.forceClose = true
            root.close()
        }
    }

    Item {
        id: mainCanvas
        anchors.fill: parent

        // 统一实色底与铺满整个窗口的内容区（供顶栏、Dock 与浮层实时玻璃磨砂）
        Item {
            id: backdropHost
            anchors.fill: parent
            // 窗口与各处玻璃共用这一次绘制，免得每块玻璃重绘整个场景
            layer.enabled: !Theme.reduceTransparency
            layer.mipmap: true
            layer.smooth: true
            // 默认图层节点在分数缩放下会偏移不足一像素，整页发虚
            layer.effect: ShaderEffect { blending: false }

            Rectangle {
                anchors.fill: parent
                color: Theme.windowBackground
            }

            Item {
                id: pageHost
                anchors.fill: parent

                Item {
                    id: pageStack
                    objectName: "pageStack"
                    anchors.fill: parent
                    visible: root._subRoute === "" || pageStackFade.value > Theme.transitionEpsilon
                    opacity: pageStackFade.value
                    transform: Translate {
                        x: Motion.reduceMotion ? 0.0 : (pageStackFade.value - 1.0) * Motion.pageSlideOffset
                    }

                    Component.onCompleted: root._syncPage()

                    Component {
                        id: pageSlotComponent

                        Item {
                            id: pageSlot
                            objectName: "pageSlot_" + pageId
                            property int index: -1
                            property string pageId: ""
                            property url source: ""

                            property bool _activated: index === NavigationModel.currentIndex
                            readonly property bool isCurrent: index === NavigationModel.currentIndex
                            readonly property alias loadedItem: pageLoader.item
                            readonly property bool loading: pageLoader.status === Loader.Loading

                            function activateImmediate() {
                                _activated = true
                                slideSpring.jump(0.0)
                                opacitySpring.jump(1.0)
                            }

                            function preload() {
                                _activated = true
                            }

                            // 切走一段时间后卸载；默认页常驻
                            Timer {
                                objectName: "pageReleaseTimer"
                                interval: Motion.idleReleaseInterval
                                running: pageSlot._activated && !pageSlot.isCurrent && pageSlot.pageId !== "library"
                                onTriggered: {
                                    pageSlot._activated = false
                                    root.pagesReleased()
                                }
                            }

                            function prepareEnter(dir) {
                                _activated = true
                                // 从当前值和速度继续，避免快速连点时生硬跳变
                                if (!Motion.reduceMotion && opacitySpring.value < Theme.transitionEpsilon)
                                    slideSpring.jump(dir * Motion.pageSlideOffset)
                                slideSpring.target = 0.0
                                opacitySpring.target = 1.0
                            }

                            function prepareExit(dir) {
                                if (!Motion.reduceMotion)
                                    slideSpring.target = -dir * Motion.pageSlideOffset
                                else
                                    slideSpring.jump(0.0)
                                opacitySpring.target = 0.0
                            }

                            function resetHidden() {
                                slideSpring.jump(0.0)
                                opacitySpring.jump(0.0)
                            }

                            SpringValue {
                                id: slideSpring
                                epsilon: Motion.pixelEpsilon
                                preset: Motion.standard
                                value: 0.0
                                target: 0.0
                            }

                            SpringValue {
                                id: opacitySpring
                                preset: Motion.fade
                                value: 0.0
                                target: 0.0
                            }

                            anchors.fill: parent
                            visible: isCurrent || opacitySpring.value > Theme.transitionEpsilon
                            opacity: opacitySpring.value
                            z: isCurrent ? 2 : 1
                            transform: Translate {
                                x: Motion.reduceMotion ? 0.0 : slideSpring.value
                            }

                            Loader {
                                id: pageLoader
                                anchors.fill: parent
                                active: pageSlot._activated
                                // 后台预建走异步；中途被点开时转同步，立即完成
                                asynchronous: !pageSlot.isCurrent
                                source: pageSlot._activated ? pageSlot.source : ""
                                onLoaded: {
                                    root._configureLoadedPage(item, pageSlot.pageId)
                                    if ("stageOpacity" in item)
                                        item.stageOpacity = Qt.binding(function() {
                                            return pageSlot.opacity * pageStackFade.value
                                        })
                                }
                            }
                        }
                    }
                }

                SubRoute {
                    current: root._subRoute === "savedata"
                    source: Qt.resolvedUrl("pages/SavedataPage.qml")
                    onPageLoaded: function(page) { root._configureLoadedPage(page) }
                }

                SubRoute {
                    id: logRoute
                    current: root._subRoute === "logs"
                    source: Qt.resolvedUrl("pages/LogPage.qml")
                    onPageLoaded: function(page) {
                        root._configureLoadedPage(page)
                        page.gameName = root._logGameName
                    }
                }

                Connections {
                    target: root
                    function on_LogGameNameChanged() {
                        // 退场期间保留日志内容，避免淡出前先变空
                        if (logRoute.item && root._logGameName !== "")
                            logRoute.item.gameName = root._logGameName
                    }
                }
            }

            // 共享游戏详情页（挂在采样层内，顶栏与 Dock 才能采到）
            Item {
                id: detailLayer
                objectName: "detailLayer"
                anchors.fill: parent
                enabled: root._subRoute === ""

                Loader {
                    id: detailLoader
                    anchors.fill: parent
                    z: 10
                    active: GameEditor.mode !== "" || root._detailRetained
                    onLoaded: {
                        root._detailRetained = true
                        item._noteDrafts = root._detailNoteDrafts
                        // 装载发生在编辑器切换模式之后，页面自身收不到该信号
                        if (GameEditor.mode === "edit" && GameEditor.originalName !== "")
                            LibraryViewModel.selectedName = GameEditor.originalName
                        if (GameEditor.mode !== "")
                            item.open()
                    }

                    sourceComponent: Component {
                        GameDetailPage {
                            id: detailPage
                            sourceItem: backdropHost
                            overlayParent: mainCanvas
                            stageOpacity: {
                                var slot = root._pageSlotById(root._effectiveDetailOwner)
                                return (slot ? slot.opacity : 1.0) * pageStackFade.value
                            }
                            topContentInset: root._topContentInset
                            bottomContentInset: root._bottomContentInset
                            selectedGame: LibraryViewModel.selectedGame
                            onExportRequested: function(gameName) {
                                var libPage = root._pageItemById("library")
                                if (libPage && typeof libPage.openExport === "function")
                                    libPage.openExport(gameName, true)
                            }
                            onDeleteRequested: function(gameName) {
                                LibraryViewModel.delete(gameName)
                            }
                            onToastRequested: function(msg, kind) {
                                root.showToast(msg, kind || "info")
                            }
                            onAccountSettingsRequested: {
                                root.openSettingsPage("settings.metadata")
                            }
                            onRequestCloseOrigin: function(gameName) {
                                var owner = root._pageItemById(root._effectiveDetailOwner)
                                if (owner && typeof owner.findCardRects === "function") {
                                    var rects = owner.findCardRects(gameName)
                                    detailPage.originRect = rects.card
                                    detailPage.originCoverRect = rects.cover
                                } else {
                                    detailPage.originRect = Qt.rect(0, 0, 0, 0)
                                    detailPage.originCoverRect = Qt.rect(0, 0, 0, 0)
                                }
                            }
                        }
                    }
                }

                Timer {
                    objectName: "detailReleaseTimer"
                    interval: Motion.idleReleaseInterval
                    running: root._detailRetained && GameEditor.mode === "" && root._detailProgress <= Theme.transitionEpsilon
                    onTriggered: root._releaseDetailPage()
                }
            }
        }

        // 顶部滚动边缘淡出，保证悬浮组件间隙处的可读性
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: root._topContentInset
            z: 19
            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.alpha(Theme.windowBackground, Theme.navEdgeFade) }
                GradientStop { position: 1.0; color: Qt.alpha(Theme.windowBackground, 0.0) }
            }
        }

        LGlassBackdrop {
            id: toolbarBackdrop
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: root._topContentInset
            sourceItem: backdropHost
        }

        // 顶部悬浮组件行：无整条底板，每个控件各自一块玻璃，空白处可拖动窗口
        Item {
            id: floatingToolbar
            objectName: "floatingToolbar"
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.navInset
            height: root._toolbarHeight
            z: 20

            readonly property bool _compact: width < 960
            readonly property bool _tight: width < 760

            LWindowDragArea {
                anchors.fill: parent
                targetWindow: root
            }

            // 独立于工具行，与资料库按钮原位交替淡入，避免把它们挤开
            LButton {
                id: detailBackButton
                objectName: "detailBackButton"
                anchors.left: parent.left
                height: parent.height
                z: 1
                visible: root._inGameDetail
                opacity: 1.0 - libraryToolbarFade.value
                variant: "bordered"
                sourceItem: toolbarBackdrop
                floating: true
                iconName: "chevron-left"
                text: floatingToolbar._tight
                    ? ""
                    : (root._effectiveDetailOwner === "collections" ? qsTr("Back") : qsTr("Back to Library"))
                tooltipText: floatingToolbar._tight
                    ? (root._effectiveDetailOwner === "collections" ? qsTr("Back") : qsTr("Back to Library"))
                    : ""
                onClicked: root.closeCurrentDetail()
            }

            RowLayout {
                anchors.left: parent.left
                anchors.right: windowControlsPill.left
                anchors.rightMargin: spacing
                height: parent.height
                opacity: toolbarSwap.value
                spacing: floatingToolbar._compact ? Theme.spaceXs : Theme.spaceSm

                LButton {
                    id: collectionsBackButton
                    objectName: "collectionsBackButton"
                    visible: root._inCollectionsWallDetail
                    Layout.preferredHeight: Theme.controlHeightLg
                    variant: "bordered"
                    sourceItem: toolbarBackdrop
                    floating: true
                    iconName: "chevron-left"
                    text: floatingToolbar._tight ? "" : qsTr("Back")
                    tooltipText: floatingToolbar._tight ? qsTr("Back") : ""
                    onClicked: root._pageItemById("collections").closeCollection()
                }

                LButton {
                    id: statsBackButton
                    objectName: "statsBackButton"
                    visible: root._inStatsGameDetail
                    Layout.preferredHeight: Theme.controlHeightLg
                    variant: "bordered"
                    sourceItem: toolbarBackdrop
                    floating: true
                    iconName: "chevron-left"
                    text: floatingToolbar._tight ? "" : (Stats.viewMode === "profile" ? qsTr("Profile") : qsTr("Overview"))
                    tooltipText: floatingToolbar._tight ? (Stats.viewMode === "profile" ? qsTr("Profile") : qsTr("Overview")) : ""
                    onClicked: Stats.closeGame()
                }

                LButton {
                    id: backButton
                    objectName: "subRouteBackButton"
                    visible: root._subRoute !== ""
                    Layout.preferredHeight: Theme.controlHeightLg
                    variant: "bordered"
                    sourceItem: toolbarBackdrop
                    floating: true
                    iconName: "chevron-left"
                    text: floatingToolbar._tight ? "" : qsTr("Back")
                    tooltipText: floatingToolbar._tight ? qsTr("Back") : ""
                    onClicked: root.goBack()
                }

                LButton {
                    id: libraryBackButton
                    objectName: "libraryBackButton"
                    visible: root._hasLibraryReturn
                        && libraryToolbarFade.value > Theme.transitionEpsilon
                    opacity: libraryToolbarFade.value
                    enabled: !root._inGameDetail
                    Layout.preferredHeight: Theme.controlHeightLg
                    variant: "bordered"
                    sourceItem: toolbarBackdrop
                    floating: true
                    iconName: "chevron-left"
                    text: floatingToolbar._tight ? "" : qsTr("Back")
                    tooltipText: floatingToolbar._tight ? qsTr("Back") : ""
                    onClicked: root.returnFromLibraryFilter()
                }

                LButton {
                    id: filterButton
                    objectName: "filterButton"
                    visible: root._subRoute === ""
                        && NavigationModel.currentPageId === "library"
                        && libraryToolbarFade.value > Theme.transitionEpsilon
                    opacity: libraryToolbarFade.value
                    enabled: !root._inGameDetail
                    Layout.preferredHeight: Theme.controlHeightLg
                    variant: "bordered"
                    sourceItem: toolbarBackdrop
                    floating: true
                    iconName: "sliders-horizontal"
                    text: floatingToolbar._tight ? "" : qsTr("Filter")
                    tooltipText: floatingToolbar._tight ? qsTr("Filter") : ""
                    onClicked: filterPopover.toggleFromAnchor()
                }

                // Dock 与详情页自身已标明位置，仅在子路由与筛选时显示标题
                LGlass {
                    readonly property bool _filterTitle: root._subRoute === ""
                        && NavigationModel.currentPageId === "library"
                    visible: root._subRoute !== ""
                        || (_filterTitle && libraryToolbarFade.value > Theme.transitionEpsilon
                            && LibraryViewModel.filterKind !== "all")
                    opacity: _filterTitle ? libraryToolbarFade.value : 1.0
                    level: "thin"
                    material: "tinted"
                    radius: Theme.radiusCapsule
                    sourceItem: toolbarBackdrop
                    Layout.preferredHeight: Theme.controlHeightLg
                    Layout.preferredWidth: pageTitle.implicitWidth + Theme.spaceLg * 2
                    Layout.minimumWidth: Theme.controlHeightLg * 2
                    Layout.maximumWidth: root._showSearchBar()
                        ? (floatingToolbar._tight ? 140 : (root._hasLibraryReturn && floatingToolbar._compact ? 180 : 240))
                        : Math.max(240, Math.round(floatingToolbar.width * 0.6))

                    Text {
                        id: pageTitle
                        objectName: "pageTitleText"
                        anchors.fill: parent
                        anchors.leftMargin: Theme.spaceLg
                        anchors.rightMargin: Theme.spaceLg
                        verticalAlignment: Text.AlignVCenter
                        text: {
                            if (root._subRoute === "savedata")
                                return qsTr("Manage Savedata files")
                            if (root._subRoute === "logs")
                                return qsTr("Execution Logs: %1").arg(root._logGameName)
                            if (root._inGameDetail)
                                return GameEditor.mode === "create"
                                    ? qsTr("New Game")
                                    : (GameDetail.gameName === GameEditor.originalName && GameDetail.displayName
                                        || GameEditor.name || GameEditor.originalName)
                            if (NavigationModel.currentPageId === "library" && LibraryViewModel.filterKind !== "all")
                                return root._filterDisplayTitle()
                            return NavigationModel.currentTitle
                        }
                        font: Theme.headline
                        color: Theme.label
                        elide: Text.ElideRight
                    }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.minimumWidth: Theme.spaceXs
                }

                LTextField {
                    id: searchField
                    objectName: "searchField"
                    visible: root._showSearchBar()
                    enabled: !root._inGameDetail
                    opacity: root._subRoute === "" && NavigationModel.currentPageId === "library"
                        ? libraryToolbarFade.value : 1.0
                    Layout.fillWidth: true
                    Layout.preferredHeight: Theme.controlHeightLg
                    Layout.minimumWidth: 120
                    Layout.preferredWidth: floatingToolbar._compact ? 180 : Theme.space3xl * 8
                    Layout.maximumWidth: floatingToolbar._compact ? 240 : Theme.space3xl * 11
                    leadingIcon: "search"
                    sourceItem: toolbarBackdrop
                    placeholderText: {
                        if (root._subRoute === "savedata")
                            return qsTr("Search games...")
                        if (root._subRoute === "logs")
                            return qsTr("Search logs...")
                        var page = NavigationModel.currentPageId
                        if (page === "library")
                            return qsTr("Search games...")
                        if (page === "collections")
                            return Collections.currentId !== ""
                                ? qsTr("Search games in collection...")
                                : qsTr("Search collections...")
                        if (root._inEnvPrefixes)
                            return qsTr("Search prefixes...")
                        if (root._inEnvRunners)
                            return qsTr("Search installed runners...")
                        return qsTr("Search...")
                    }
                    onTextChanged: {
                        if (root._syncingSearch)
                            return
                        if (root._subRoute === "savedata") {
                            if (SavedataManagement.filterText !== text)
                                SavedataManagement.filterText = text
                            return
                        }
                        if (root._subRoute === "logs") {
                            if (GameLogs.searchText !== text)
                                GameLogs.setSearchText(text)
                            return
                        }
                        var page = NavigationModel.currentPageId
                        if (page === "library" && LibraryViewModel.searchText !== text)
                            LibraryViewModel.searchText = text
                        else if (page === "collections" && Collections.searchText !== text)
                            Collections.searchText = text
                        else if (root._inEnvPrefixes && Prefixes.searchText !== text)
                            Prefixes.searchText = text
                        else if (root._inEnvRunners && Runners.searchText !== text)
                            Runners.searchText = text
                    }
                    Keys.onReturnPressed: function(event) { root._handleSearchReturn(event) }
                    Keys.onEnterPressed: function(event) { root._handleSearchReturn(event) }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.minimumWidth: Theme.spaceXs
                }

                RowLayout {
                    visible: root._subRoute === ""
                        && NavigationModel.currentPageId === "library"
                        && libraryToolbarFade.value > Theme.transitionEpsilon
                    opacity: libraryToolbarFade.value
                    enabled: !root._inGameDetail
                    spacing: floatingToolbar._compact ? Theme.spaceXs : Theme.spaceSm

                    LButton {
                        objectName: "runInPrefixButton"
                        visible: LibraryViewModel.hasPrefixes
                        Layout.preferredHeight: Theme.controlHeightLg
                        variant: "bordered"
                        sourceItem: toolbarBackdrop
                        floating: true
                        iconName: "terminal"
                        text: floatingToolbar._compact ? "" : qsTr("Run in prefix")
                        tooltipText: floatingToolbar._compact ? qsTr("Run in prefix") : ""
                        onClicked: root.openRunInPrefix()
                    }

                    LButton {
                        objectName: "importButton"
                        Layout.preferredHeight: Theme.controlHeightLg
                        variant: "bordered"
                        sourceItem: toolbarBackdrop
                        floating: true
                        iconName: "download"
                        text: floatingToolbar._compact ? "" : qsTr("Import")
                        tooltipText: floatingToolbar._compact ? qsTr("Import") : ""
                        onClicked: ImportCenter.openCenter("folder")
                    }
                }

                LButton {
                    id: sortBtn
                    objectName: "sortButton"
                    visible: root._subRoute === "" && (
                        (NavigationModel.currentPageId === "library" && libraryToolbarFade.value > Theme.transitionEpsilon)
                        || NavigationModel.currentPageId === "environment"
                    )
                    opacity: NavigationModel.currentPageId === "library" ? libraryToolbarFade.value : 1.0
                    enabled: !(NavigationModel.currentPageId === "library" && root._inGameDetail)
                    Layout.preferredHeight: Theme.controlHeightLg
                    variant: "bordered"
                    sourceItem: toolbarBackdrop
                    floating: true
                    iconName: "sliders-horizontal"
                    text: floatingToolbar._compact ? "" : qsTr("Sort by")
                    tooltipText: floatingToolbar._compact ? qsTr("Sort by") : ""
                    onClicked: {
                        var menuY = floatingToolbar.mapToItem(sortBtn, 0, floatingToolbar.height + Theme.spaceSm).y
                        if (root._inEnvPrefixes)
                            prefixSortMenu.toggleAt(sortBtn, 0, menuY)
                        else if (root._inEnvRunners)
                            runnerSortMenu.toggleAt(sortBtn, 0, menuY)
                        else
                            sortMenu.toggleAt(sortBtn, 0, menuY)
                    }
                }

                LButton {
                    id: addGameButton
                    objectName: "addGameButton"
                    visible: root._subRoute === ""
                        && NavigationModel.currentPageId === "library"
                        && libraryToolbarFade.value > Theme.transitionEpsilon
                    opacity: libraryToolbarFade.value
                    enabled: !root._inGameDetail
                    Layout.preferredHeight: Theme.controlHeightLg
                    variant: "prominent"
                    floating: true
                    iconName: "plus"
                    text: floatingToolbar._tight ? "" : qsTr("Add Game")
                    tooltipText: floatingToolbar._tight ? qsTr("Add Game") : ""
                    onClicked: addGameMenu.toggleAt(
                        addGameButton,
                        0,
                        floatingToolbar.mapToItem(addGameButton, 0, floatingToolbar.height + Theme.spaceSm).y
                    )
                }

                LButton {
                    objectName: "createPrefixToolbarButton"
                    visible: root._inEnvPrefixes
                    Layout.preferredHeight: Theme.controlHeightLg
                    variant: "prominent"
                    floating: true
                    iconName: "plus"
                    text: floatingToolbar._tight ? "" : qsTr("Create Prefix")
                    tooltipText: floatingToolbar._tight ? qsTr("Create Prefix") : ""
                    onClicked: PrefixEditor.openCreate()
                }

                LSegmented {
                    id: collectionsViewModeSegmented
                    objectName: "collectionsViewModeSegmented"
                    visible: root._subRoute === ""
                        && NavigationModel.currentPageId === "collections"
                        && !root._inGameDetail
                    Layout.preferredHeight: Theme.controlHeightLg
                    sourceItem: toolbarBackdrop
                    floating: true
                    compact: floatingToolbar._compact
                    model: [qsTr("Wall"), qsTr("Split")]
                    currentIndex: Collections.viewMode === "split" ? 1 : 0
                    onActivated: function(idx) {
                        Collections.viewMode = (idx === 1 ? "split" : "wall")
                    }
                }

                LButton {
                    objectName: "downloadRunnerToolbarButton"
                    visible: root._inEnvRunners
                    Layout.preferredHeight: Theme.controlHeightLg
                    variant: "prominent"
                    floating: true
                    iconName: "download"
                    text: floatingToolbar._tight ? "" : qsTr("Download")
                    tooltipText: floatingToolbar._tight ? qsTr("Download") : ""
                    onClicked: Runners.openDownload()
                }
            }

            LGlass {
                id: windowControlsPill
                anchors.right: parent.right
                height: parent.height
                width: windowControls.implicitWidth + Theme.spaceXs * 2
                level: "thin"
                material: "tinted"
                radius: Theme.radiusCapsule
                sourceItem: toolbarBackdrop

                LWindowControls {
                    id: windowControls
                    anchors.centerIn: parent
                    showDivider: false
                    targetWindow: root
                }
            }

            LSegmented {
                objectName: "settingsSegmented"
                anchors.centerIn: parent
                height: Theme.controlHeightLg
                visible: root._subRoute === "" && NavigationModel.currentPageId === "settings"
                opacity: toolbarSwap.value
                compact: floatingToolbar._compact
                // 居中摆放，两侧都要让出窗口按钮的宽度
                iconOnly: fullImplicitWidth > parent.width - (windowControlsPill.width + Theme.spaceSm) * 2
                sourceItem: toolbarBackdrop
                floating: true
                model: SettingsNavigationModel.segmentedItems
                currentIndex: Math.max(0, SettingsNavigationModel.currentIndex)
                onActivated: function(idx) {
                    var item = model[idx]
                    if (item && item.pageId)
                        SettingsNavigationModel.activate(item.pageId)
                }
            }
        }

        // Dock 上方悬浮后台任务进度条（批量导入 / 自动匹配）
        ColumnLayout {
            id: taskProgressHost
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: mainDock.top
            anchors.bottomMargin: Theme.spaceSm
            width: Math.min(Theme.space3xl * 12, parent.width - Theme.contentInset * 2)
            spacing: Theme.spaceXs
            z: 18

            LSidebarImportProgress {
                Layout.fillWidth: true
                sourceItem: backdropHost
            }

            LSidebarMatchProgress {
                Layout.fillWidth: true
                sourceItem: backdropHost
            }
        }

        // 底部悬浮玻璃 Dock（由 NavigationModel.dockItems 驱动）
        LDock {
            id: mainDock
            objectName: "mainDock"
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: Theme.navInset
            sourceItem: backdropHost
            model: NavigationModel.dockItems
            currentId: root._subRoute === "" ? NavigationModel.currentPageId : ""
            z: 20
            onActivated: function(pageId) {
                root._subRoute = ""
                root._logGameName = ""
                NavigationModel.activate(pageId)
            }
            // 指针停在图标上时提前异步创建，抵消按需装载的首次延迟
            onItemHovered: function(pageId) {
                var slot = root._pageSlotById(pageId)
                if (slot)
                    slot.preload()
            }
        }

        // 顶栏左侧「筛选」Popover：全部游戏、状态/目录/开发商筛选与折叠持久化
        LPopover {
            id: filterPopover
            objectName: "filterPopover"
            parent: mainCanvas
            anchorItem: filterButton
            verticalAnchorItem: floatingToolbar
            sourceItem: backdropHost
            preferredEdge: "bottom"
            focus: true
            popupWidth: Theme.space3xl * 10
            popupHeight: Math.min(
                Math.max(Theme.space3xl * 10, root.height - root._topContentInset - root._bottomContentInset),
                Theme.space3xl * 19
            )

            ColumnLayout {
                anchors.fill: parent
                spacing: Theme.spaceSm

                // 顶部：全部游戏
                LListRow {
                    objectName: "filterAllGamesRow"
                    Layout.fillWidth: true
                    iconName: "gamepad-2"
                    title: qsTr("All Games")
                    selected: LibraryViewModel.filterKind === "all"
                    onClicked: {
                        LibraryViewModel.setFilter("all", "")
                        filterPopover.close()
                    }

                    LBadge {
                        text: String(LibraryViewModel.totalCount)
                        numeric: true
                        variant: LibraryViewModel.filterKind === "all" ? "accent" : "neutral"
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    height: Theme.borderWidth
                    color: Theme.separator
                }

                // 中部：可折叠分组滚动列表
                Flickable {
                    id: filterScroll
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentWidth: width
                    contentHeight: filterGroupsCol.implicitHeight
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: LScrollBar {}

                    ColumnLayout {
                        id: filterGroupsCol
                        width: filterScroll.width
                        spacing: Theme.spaceSm

                        Repeater {
                            model: LibraryViewModel.sidebarGroups || []

                            ColumnLayout {
                                id: groupBlock
                                required property var modelData
                                readonly property string groupId: String(modelData.id || "")
                                readonly property bool expanded: modelData.expanded !== false
                                readonly property var groupItems: modelData.items || []

                                Layout.fillWidth: true
                                spacing: Theme.spaceXs

                                RowLayout {
                                    objectName: "filterGroupHeader_" + groupBlock.groupId
                                    Layout.fillWidth: true
                                    spacing: Theme.spaceXs

                                    MouseArea {
                                        Layout.fillWidth: true
                                        implicitHeight: Theme.controlHeightSm
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: LibraryViewModel.toggleGroupExpanded(groupBlock.groupId)

                                        RowLayout {
                                            anchors.fill: parent
                                            spacing: Theme.spaceXs

                                            LIcon {
                                                id: groupArrow
                                                name: "chevron-right"
                                                size: Theme.iconSm
                                                color: Theme.secondaryLabel
                                                rotation: arrowSpring.value

                                                SpringValue {
                                                    id: arrowSpring
                                                    epsilon: Motion.pixelEpsilon
                                                    preset: Motion.quick
                                                    settleOnLoad: true
                                                    target: groupBlock.expanded ? 90 : 0
                                                }
                                            }

                                            Text {
                                                Layout.fillWidth: true
                                                text: String(groupBlock.modelData.title || "")
                                                font: Theme.subheadline
                                                color: Theme.secondaryLabel
                                                elide: Text.ElideRight
                                            }
                                        }
                                    }
                                }

                                LCollapsible {
                                    id: groupCollapsible
                                    objectName: "filterGroupCollapsible_" + groupBlock.groupId
                                    Layout.fillWidth: true
                                    expanded: groupBlock.expanded
                                    collapsedHeight: 0
                                    // 仅在展开或收起动画期间挂载委托，完全折叠后立即释放
                                    readonly property bool keepLoaded: groupBlock.expanded || groupCollapsible.contentActive

                                    ColumnLayout {
                                        width: parent.width
                                        spacing: Theme.spaceXs

                                        Repeater {
                                            model: groupCollapsible.keepLoaded ? groupBlock.groupItems : []

                                            LListRow {
                                                id: filterEntryRow
                                                required property var modelData
                                                readonly property bool isCurrent: (
                                                    LibraryViewModel.filterKind === String(modelData.filterKind || "")
                                                    && LibraryViewModel.filterValue === String(modelData.filterValue || "")
                                                )
                                                Layout.fillWidth: true
                                                iconName: String(modelData.icon || "")
                                                title: String(modelData.text || "")
                                                selected: isCurrent
                                                onClicked: {
                                                    LibraryViewModel.setFilter(
                                                        String(modelData.filterKind || "all"),
                                                        String(modelData.filterValue || "")
                                                    )
                                                    filterPopover.close()
                                                }

                                                LBadge {
                                                    visible: filterEntryRow.modelData.count !== undefined
                                                    text: String(filterEntryRow.modelData.count || 0)
                                                    numeric: true
                                                    variant: filterEntryRow.isCurrent ? "accent" : "neutral"
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    height: Theme.borderWidth
                    color: Theme.separator
                }

                // 底部操作入口：分来源补全资料 / 拉取我的线上记录
                LListRow {
                    objectName: "popoverCompleteVndbButton"
                    Layout.fillWidth: true
                    iconName: "search"
                    title: qsTr("Complete Metadata from VNDB…")
                    enabled: !AutoMatch.running && MetadataSettings.vndbEnabled
                    onClicked: {
                        filterPopover.close()
                        root._completeLibrarySource = "vndb"
                        completeLibraryDialog.ask(
                            qsTr("Complete Metadata from VNDB"),
                            qsTr("Search VNDB and complete missing metadata for all games without details? Only VNDB data will be used.")
                        )
                    }
                }

                LListRow {
                    objectName: "popoverCompleteBangumiButton"
                    Layout.fillWidth: true
                    iconName: "search"
                    title: qsTr("Complete Metadata from Bangumi…")
                    enabled: !AutoMatch.running && MetadataSettings.bangumiEnabled
                    onClicked: {
                        filterPopover.close()
                        root._completeLibrarySource = "bangumi"
                        completeLibraryDialog.ask(
                            qsTr("Complete Metadata from Bangumi"),
                            qsTr("Search Bangumi and complete missing metadata for all games without details? Only Bangumi data will be used.")
                        )
                    }
                }

                LListRow {
                    objectName: "popoverPullVndbButton"
                    Layout.fillWidth: true
                    iconName: "refresh-cw"
                    title: RecordPull.running && RecordPull.runningPlatform === "vndb"
                        ? qsTr("Pulling from VNDB…")
                        : qsTr("Pull My Records from VNDB…")
                    enabled: !RecordPull.running && Accounts.vndbLoggedIn
                    onClicked: {
                        filterPopover.close()
                        RecordPull.pullPlatform("vndb")
                    }
                }

                LListRow {
                    objectName: "popoverPullBangumiButton"
                    Layout.fillWidth: true
                    iconName: "refresh-cw"
                    title: RecordPull.running && RecordPull.runningPlatform === "bangumi"
                        ? qsTr("Pulling from Bangumi…")
                        : qsTr("Pull My Records from Bangumi…")
                    enabled: !RecordPull.running && (Accounts.bangumiOAuthLoggedIn || Accounts.bangumiUsesManualToken)
                    onClicked: {
                        filterPopover.close()
                        RecordPull.pullPlatform("bangumi")
                    }
                }
            }
        }

        LAddGameMenu {
            id: addGameMenu
            sourceItem: backdropHost
        }

        LMenu {
            id: sortMenu
            objectName: "sortMenu"
            sourceItem: backdropHost

            LMenuItem {
                text: qsTr("Latest Played")
                checkable: true
                checked: LibraryViewModel.sortKey === "latest"
                onTriggered: LibraryViewModel.sortKey = "latest"
            }
            LMenuItem {
                text: qsTr("Total Playtime")
                checkable: true
                checked: LibraryViewModel.sortKey === "playtime"
                onTriggered: LibraryViewModel.sortKey = "playtime"
            }
            LMenuItem {
                text: qsTr("Prefix")
                checkable: true
                checked: LibraryViewModel.sortKey === "prefix"
                onTriggered: LibraryViewModel.sortKey = "prefix"
            }
            LMenuItem {
                text: qsTr("Name")
                checkable: true
                checked: LibraryViewModel.sortKey === "name"
                onTriggered: LibraryViewModel.sortKey = "name"
            }
        }

        LMenu {
            id: prefixSortMenu
            objectName: "prefixSortMenu"
            sourceItem: backdropHost

            LMenuItem {
                text: qsTr("Latest updated")
                checkable: true
                checked: Prefixes.sortKey === "updated"
                onTriggered: Prefixes.sortKey = "updated"
            }
            LMenuItem {
                text: qsTr("Name (A-Z)")
                checkable: true
                checked: Prefixes.sortKey === "name"
                onTriggered: Prefixes.sortKey = "name"
            }
        }

        LMenu {
            id: runnerSortMenu
            objectName: "runnerSortMenu"
            sourceItem: backdropHost

            LMenuItem {
                text: qsTr("Newest version first")
                checkable: true
                checked: Runners.sortKey === "newest"
                onTriggered: Runners.sortKey = "newest"
            }
            LMenuItem {
                text: qsTr("Oldest version first")
                checkable: true
                checked: Runners.sortKey === "oldest"
                onTriggered: Runners.sortKey = "oldest"
            }
            LMenuSeparator {}
            LMenuItem {
                text: qsTr("All types")
                checkable: true
                checked: Runners.filterType === "all"
                onTriggered: Runners.filterType = "all"
            }
            LMenuItem {
                text: qsTr("Wine only")
                checkable: true
                checked: Runners.filterType === "wine"
                onTriggered: Runners.filterType = "wine"
            }
            LMenuItem {
                text: qsTr("Proton only")
                checkable: true
                checked: Runners.filterType === "proton"
                onTriggered: Runners.filterType = "proton"
            }
        }

        // 主内容区拖放导入接入
        DropArea {
            id: mainDropArea
            objectName: "mainDropArea"
            anchors.fill: parent
            anchors.topMargin: root._topContentInset
            anchors.bottomMargin: root._bottomContentInset
            z: 5

            onEntered: function(drag) {
                if (!drag.hasUrls)
                    drag.accepted = false
            }

            onDropped: function(drop) {
                if (drop.hasUrls && drop.urls && drop.urls.length > 0) {
                    var urls = []
                    for (var i = 0; i < drop.urls.length; i++)
                        urls.push(String(drop.urls[i]))
                    ImportCenter.handleDroppedUrls(urls)
                    drop.acceptProposedAction()
                }
            }

            LGlass {
                id: dropOverlayGlass
                objectName: "dropOverlayGlass"
                anchors.fill: parent
                anchors.margins: Theme.contentInset
                level: "regular"
                radius: Theme.radiusPanel
                sourceItem: backdropHost
                active: mainDropArea.containsDrag
                visible: active || opacity > 0.01

                Rectangle {
                    anchors.fill: parent
                    anchors.margins: Theme.spaceSm
                    radius: Theme.inner(Theme.radiusPanel, Theme.spaceSm)
                    color: Theme.accentSubtle
                    border.width: Theme.focusRingWidth
                    border.color: Theme.accent

                    ColumnLayout {
                        anchors.centerIn: parent
                        spacing: Theme.spaceMd

                        LIcon {
                            Layout.alignment: Qt.AlignHCenter
                            name: "download"
                            size: Theme.iconLg + Theme.spaceMd
                            color: Theme.accent
                        }

                        Text {
                            Layout.alignment: Qt.AlignHCenter
                            text: qsTr("Drop to Import")
                            font: Theme.title2
                            color: Theme.label
                        }

                        Text {
                            Layout.alignment: Qt.AlignHCenter
                            text: qsTr("Drop a .json config, game executable, or game folder(s)")
                            font: Theme.body
                            color: Theme.secondaryLabel
                        }
                    }
                }
            }
        }

        LToast {
            id: globalToast
            objectName: "globalToast"
            parent: mainCanvas
            sourceItem: backdropHost
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: mainDock.top
            anchors.bottomMargin: Theme.spaceSm
            z: 25
        }

        DiagnosticsDialog {
            sourceItem: backdropHost
            dialogParent: Overlay.overlay
        }

        LLazyPopup {
            id: envVarManagerSheet
            active: EnvVarManager.opened || item !== null
            onLoaded: if (EnvVarManager.opened && !item.opened) item.open()
            sourceComponent: EnvVarManagerSheet {
                parent: mainCanvas
                sourceItem: backdropHost
                matchAnyOwner: true
            }
        }

        LLazyPopup {
            id: importCenterSheet
            active: ImportCenter.opened || item !== null
            onLoaded: if (ImportCenter.opened && !item.opened) item.open()
            sourceComponent: ImportCenterSheet {
                parent: mainCanvas
                sourceItem: backdropHost
            }
        }

        LLazyPopup {
            id: scanResultSheet
            active: ScanResult.opened || item !== null
            onLoaded: if (ScanResult.opened && !item.opened) item.open()
            sourceComponent: ScanResultSheet {
                parent: mainCanvas
                sourceItem: backdropHost
            }
        }

        LLazyPopup {
            id: prefixEditorSheet
            active: PrefixEditor.visible || item !== null
            onLoaded: if (PrefixEditor.visible && !item.opened) item.open()
            sourceComponent: PrefixEditorSheet {
                parent: mainCanvas
                sourceItem: backdropHost
            }
        }

        LLazyPopup {
            id: consoleSheet
            active: Console.visible || item !== null
            onLoaded: if (Console.visible && !item.opened) item.open()
            sourceComponent: ConsoleSheet {
                parent: mainCanvas
                sourceItem: backdropHost
            }
        }
    }

    ConfirmDialog {
        id: completeLibraryDialog
        objectName: "completeLibraryDialog"
        parent: mainCanvas
        sourceItem: backdropHost
        confirmText: qsTr("Start")
        onConfirmed: {
            var count = AutoMatch.completeLibrarySource(root._completeLibrarySource)
            if (count <= 0)
                root.showToast(qsTr("No games need metadata completion."), "info")
        }
    }

    LLazyPopup {
        id: recordPullDialog
        active: RecordPull.promptVisible || item !== null
        onLoaded: if (RecordPull.promptVisible && !item.opened) item.open()
        sourceComponent: RecordPullDialog {
            parent: mainCanvas
            sourceItem: backdropHost
        }
    }

    LDialog {
        id: shellErrorDialog
        objectName: "shellErrorDialog"
        parent: mainCanvas
        sourceItem: backdropHost
        implicitWidth: Theme.space3xl * 12
        title: root._shellErrorTitle

        ColumnLayout {
            width: shellErrorDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: root._shellErrorMessage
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
                    onClicked: shellErrorDialog.accept()
                }
            }
        }
    }

    // 关键同步线程未结束时的退出确认框
    LDialog {
        id: syncConfirmDialog
        objectName: "syncConfirmDialog"
        parent: mainCanvas
        sourceItem: backdropHost
        implicitWidth: Math.max(Theme.space3xl * 13, syncConfirmButtons.implicitWidth + leftPadding + rightPadding)
        title: qsTr("Cloud Sync in Progress")

        ColumnLayout {
            width: syncConfirmDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Google Drive sync is still running. Do you want to wait for it to finish before exiting?")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            RowLayout {
                id: syncConfirmButtons
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                LButton {
                    objectName: "forceQuitButton"
                    variant: "bordered"
                    destructive: true
                    text: qsTr("Force quit")
                    onClicked: {
                        syncConfirmDialog.close()
                        WindowController.forceClose = true
                        root.close()
                    }
                }

                Item { Layout.fillWidth: true }

                LButton {
                    objectName: "cancelQuitButton"
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: syncConfirmDialog.reject()
                }

                LButton {
                    objectName: "waitSyncButton"
                    variant: "prominent"
                    text: qsTr("Wait for sync")
                    onClicked: {
                        syncConfirmDialog.close()
                        syncWaitDialog.open()
                        WindowController.waitForCritical()
                    }
                }
            }
        }
    }

    // 等待关键线程结束的不可取消进度弹窗
    LDialog {
        id: syncWaitDialog
        objectName: "syncWaitDialog"
        parent: mainCanvas
        sourceItem: mainCanvas
        closePolicy: Popup.NoAutoClose
        implicitWidth: Theme.space3xl * 13
        title: qsTr("Cloud Sync")

        ColumnLayout {
            width: syncWaitDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Waiting for Google Drive sync to finish...")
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

    Component.onCompleted: {
        var geom = WindowController.restoreGeometry()
        if (geom) {
            if (geom.width > 0)
                root.width = Math.max(root.minimumWidth, geom.width)
            if (geom.height > 0)
                root.height = Math.max(root.minimumHeight, geom.height)
            root._normalWidth = root.width
            root._normalHeight = root.height
            if (geom.maximized)
                root.visibility = Window.Maximized
        }
        _syncPage()
        _syncToolbarSearch()
    }
}
