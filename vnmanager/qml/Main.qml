import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "dialogs"

// VN Manager 主窗口外壳：预烘焙封面底图、全窗口穿透内容区、悬浮玻璃顶栏与底部 Dock
ApplicationWindow {
    id: root

    minimumWidth: 960
    minimumHeight: 600
    width: 1200
    height: 800
    visible: true
    title: "VN Manager"
    color: Theme.windowBackground

    readonly property int _toolbarHeight: Theme.controlHeightLg + Theme.spaceSm * 2
    readonly property int _topContentInset: _toolbarHeight + Theme.floatInset * 2 + Theme.spaceSm
    readonly property int _bottomContentInset: Theme.dockHeight + Theme.floatInset * 3
    readonly property alias toast: globalToast

    property int _normalWidth: 1200
    property int _normalHeight: 800
    property int _activeSlot: 0
    property bool _initialized: false

    // 子路由（非 Dock 项）："" | "savedata" | "logs"
    property string _subRoute: ""
    property string _logGameName: ""

    property string _renameFolderId: ""
    property string _pendingDeleteFolderId: ""
    property string _pendingDeleteFolderName: ""
    property string _pickerFolderName: ""
    property string _shellErrorTitle: ""
    property string _shellErrorMessage: ""
    property bool _syncingSearch: false

    property string _lastValidCoverBlurUrl: ""

    readonly property bool _inGameDetail: (
        root._subRoute === ""
        && NavigationModel.currentPageId === "library"
        && GameEditor.mode !== ""
    )
    readonly property string _backdropUrl: {
        if (root._subRoute === "" && NavigationModel.currentPageId === "library")
            return LibraryViewModel.selectedCoverBlurUrl
        if (Theme.secondaryBackdropMode === "last_cover" && root._lastValidCoverBlurUrl !== "")
            return root._lastValidCoverBlurUrl
        return ""
    }

    SpringValue {
        id: libraryToolbarFade
        preset: Motion.fade
        value: 1.0
        target: root._inGameDetail ? 0.0 : 1.0
    }

    readonly property var _folderItems: {
        var groups = LibraryViewModel.sidebarGroups || []
        for (var i = 0; i < groups.length; ++i) {
            if (groups[i].id === "folders")
                return groups[i].items || []
        }
        return []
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
        else if (kind === "folder")
            groupId = "folders"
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
        } else {
            var page = NavigationModel.currentPageId
            if (page === "library")
                target = LibraryViewModel.searchText
            else if (page === "prefixes")
                target = Prefixes.searchText
            else if (page === "runners")
                target = Runners.searchText
        }
        if (searchField.text !== target)
            searchField.text = target
        _syncingSearch = false
    }

    function _showSearchBar() {
        if (root._inGameDetail)
            return false
        if (root._subRoute === "savedata")
            return true
        if (root._subRoute !== "")
            return false
        var page = NavigationModel.currentPageId
        return page === "library" || page === "prefixes" || page === "runners"
    }

    function showToast(text, kind, duration) {
        globalToast.show(text, kind, duration)
    }

    function notify(titleText, messageText) {
        var settingsItem = _activeSlot === 0 ? slot0.item : slot1.item
        if (settingsItem && typeof settingsItem.notify === "function") {
            settingsItem.notify(titleText, messageText)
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

    function goBack() {
        root._subRoute = ""
        root._logGameName = ""
        _syncToolbarSearch()
    }

    function openRunInPrefix() {
        var activeLoader = _activeSlot === 0 ? slot0 : slot1
        if (activeLoader.item && typeof activeLoader.item.openRunInPrefix === "function")
            activeLoader.item.openRunInPrefix()
    }

    function openFolderManager() {
        if (filterPopover.opened)
            filterPopover.close()
        folderManagerSheet.open()
    }

    function _configureLoadedPage(item) {
        if (!item)
            return
        if ("backdropSource" in item)
            item.backdropSource = backdropHost
        if ("dialogBackground" in item)
            item.dialogBackground = mainCanvas
        if ("overlayParent" in item)
            item.overlayParent = mainCanvas
        if ("topContentInset" in item)
            item.topContentInset = root._topContentInset
        if ("bottomContentInset" in item)
            item.bottomContentInset = root._bottomContentInset
    }

    function _syncPage() {
        var src = NavigationModel.currentSource
        if (!src || src.toString() === "")
            return
        if (!_initialized) {
            _initialized = true
            slot0.setSource(src, { navModel: NavigationModel })
            return
        }
        sweepTransition.trigger()
        var nextSlot = 1 - _activeSlot
        var targetLoader = nextSlot === 0 ? slot0 : slot1
        targetLoader.setSource(src, { navModel: NavigationModel })
        _activeSlot = nextSlot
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
        if (!visible)
            GameEditor.flush()
    }

    Shortcut {
        sequence: "Ctrl+F"
        onActivated: if (searchField.visible) searchField.forceActiveFocus()
    }

    Shortcut {
        sequence: "Ctrl+,"
        onActivated: root.openSettings()
    }

    Connections {
        target: NavigationModel
        function onCurrentPageIdChanged() {
            if (root._subRoute !== "") {
                root._subRoute = ""
                root._logGameName = ""
            }
            if (NavigationModel.currentPageId !== "library") {
                LibraryViewModel.clearBackdropPreview()
                if (GameEditor.mode !== "")
                    GameEditor.close()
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
        function onSelectedCoverBlurUrlChanged() {
            if (LibraryViewModel.selectedCoverBlurUrl !== "")
                root._lastValidCoverBlurUrl = LibraryViewModel.selectedCoverBlurUrl
        }
    }

    Connections {
        target: Prefixes
        function onSearchTextChanged() {
            if (root._subRoute === "" && NavigationModel.currentPageId === "prefixes" && searchField.text !== Prefixes.searchText) {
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
            if (root._subRoute === "" && NavigationModel.currentPageId === "runners" && searchField.text !== Runners.searchText) {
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
        target: GameEditor
        function onToastRequested(text, kind) {
            root.showToast(text, kind)
        }
        function onModeChanged() {
            if (GameEditor.mode === "")
                LibraryViewModel.clearPendingNewGameFolder()
        }
    }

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

        // 底层底图与铺满整个窗口的内容区（供顶栏、Dock 与浮层实时玻璃折射）
        Item {
            id: backdropHost
            anchors.fill: parent

            LCoverBackdrop {
                id: coverBackdrop
                objectName: "mainCoverBackdrop"
                anchors.fill: parent
                source: root._backdropUrl
                fallbackColor: Theme.windowBackground
            }

            Item {
                id: pageHost
                anchors.fill: parent

                CrossFade {
                    id: pageFade
                    anchors.fill: parent
                    visible: root._subRoute === ""
                    currentIndex: root._activeSlot

                    Loader {
                        id: slot0
                        anchors.fill: parent
                        onLoaded: root._configureLoadedPage(item)
                    }

                    Loader {
                        id: slot1
                        anchors.fill: parent
                        onLoaded: root._configureLoadedPage(item)
                    }
                }

                Loader {
                    id: savedataLoader
                    anchors.fill: parent
                    active: root._subRoute === "savedata"
                    visible: active
                    source: Qt.resolvedUrl("pages/SavedataPage.qml")
                    onLoaded: root._configureLoadedPage(item)
                }

                Loader {
                    id: logLoader
                    anchors.fill: parent
                    active: root._subRoute === "logs"
                    visible: active
                    source: Qt.resolvedUrl("pages/LogPage.qml")
                    onLoaded: {
                        root._configureLoadedPage(item)
                        if (item)
                            item.gameName = root._logGameName
                    }
                }

                Connections {
                    target: root
                    function on_LogGameNameChanged() {
                        if (logLoader.item)
                            logLoader.item.gameName = root._logGameName
                    }
                }
            }

            LSweepTransition {
                id: sweepTransition
                anchors.fill: parent
                sourceItem: pageHost
            }
        }

        // 顶部悬浮玻璃栏（同行控件统一等高 Theme.controlHeightLg）
        LGlass {
            id: floatingToolbar
            objectName: "floatingToolbar"
            level: "regular"
            radius: Theme.radiusPanel
            sourceItem: backdropHost
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.floatInset
            height: root._toolbarHeight
            z: 20

            readonly property bool _compact: width < 960
            readonly property bool _tight: width < 760

            LWindowDragArea {
                anchors.fill: parent
                targetWindow: root
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.spaceMd
                anchors.rightMargin: Theme.spaceMd
                spacing: floatingToolbar._compact ? Theme.spaceXs : Theme.spaceSm

                LButton {
                    id: backButton
                    objectName: "subRouteBackButton"
                    visible: root._subRoute !== ""
                    Layout.preferredHeight: Theme.controlHeightLg
                    variant: "bordered"
                    iconName: "chevron-left"
                    text: floatingToolbar._tight ? "" : qsTr("Back")
                    tooltipText: floatingToolbar._tight ? qsTr("Back") : ""
                    onClicked: root.goBack()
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
                    iconName: "sliders-horizontal"
                    text: floatingToolbar._tight ? "" : qsTr("Filter")
                    tooltipText: floatingToolbar._tight ? qsTr("Filter") : ""
                    onClicked: {
                        if (filterPopover.opened)
                            filterPopover.close()
                        else
                            filterPopover.openFromAnchor()
                    }
                }

                Text {
                    objectName: "pageTitleText"
                    Layout.minimumWidth: 48
                    Layout.maximumWidth: root._showSearchBar()
                        ? (floatingToolbar._tight ? 140 : 240)
                        : Math.max(240, Math.round(floatingToolbar.width * 0.6))
                    text: {
                        if (root._subRoute === "savedata")
                            return qsTr("Manage Savedata files")
                        if (root._subRoute === "logs")
                            return qsTr("Execution Logs: %1").arg(root._logGameName)
                        if (root._inGameDetail)
                            return GameEditor.mode === "create"
                                ? qsTr("New Game")
                                : (GameEditor.name || GameEditor.originalName)
                        if (NavigationModel.currentPageId === "library" && LibraryViewModel.filterKind !== "all")
                            return root._filterDisplayTitle()
                        return NavigationModel.currentTitle
                    }
                    font: Theme.title2
                    color: Theme.label
                    elide: Text.ElideRight
                }

                Item {
                    Layout.fillWidth: true
                    Layout.minimumWidth: Theme.spaceXs
                }

                LTextField {
                    id: searchField
                    objectName: "searchField"
                    visible: root._showSearchBar()
                    Layout.fillWidth: true
                    Layout.preferredHeight: Theme.controlHeightLg
                    Layout.minimumWidth: 120
                    Layout.preferredWidth: floatingToolbar._compact ? 180 : Theme.space3xl * 8
                    Layout.maximumWidth: floatingToolbar._compact ? 240 : Theme.space3xl * 11
                    leadingIcon: "search"
                    placeholderText: {
                        if (root._subRoute === "savedata")
                            return qsTr("Search games...")
                        var page = NavigationModel.currentPageId
                        if (page === "library")
                            return qsTr("Search games...")
                        if (page === "prefixes")
                            return qsTr("Search prefixes...")
                        if (page === "runners")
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
                        var page = NavigationModel.currentPageId
                        if (page === "library" && LibraryViewModel.searchText !== text)
                            LibraryViewModel.searchText = text
                        else if (page === "prefixes" && Prefixes.searchText !== text)
                            Prefixes.searchText = text
                        else if (page === "runners" && Runners.searchText !== text)
                            Runners.searchText = text
                    }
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
                        iconName: "terminal"
                        text: floatingToolbar._compact ? "" : qsTr("Run in prefix")
                        tooltipText: floatingToolbar._compact ? qsTr("Run in prefix") : ""
                        onClicked: root.openRunInPrefix()
                    }

                    LButton {
                        objectName: "importButton"
                        Layout.preferredHeight: Theme.controlHeightLg
                        variant: "bordered"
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
                        || NavigationModel.currentPageId === "prefixes"
                        || NavigationModel.currentPageId === "runners"
                    )
                    opacity: NavigationModel.currentPageId === "library" ? libraryToolbarFade.value : 1.0
                    enabled: !(NavigationModel.currentPageId === "library" && root._inGameDetail)
                    Layout.preferredHeight: Theme.controlHeightLg
                    variant: "bordered"
                    iconName: "sliders-horizontal"
                    text: floatingToolbar._compact ? "" : qsTr("Sort by")
                    tooltipText: floatingToolbar._compact ? qsTr("Sort by") : ""
                    onClicked: {
                        var page = NavigationModel.currentPageId
                        if (page === "prefixes")
                            prefixSortMenu.openAt(sortBtn, 0, sortBtn.height + Theme.spaceXs)
                        else if (page === "runners")
                            runnerSortMenu.openAt(sortBtn, 0, sortBtn.height + Theme.spaceXs)
                        else
                            sortMenu.openAt(sortBtn, 0, sortBtn.height + Theme.spaceXs)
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
                    iconName: "plus"
                    text: floatingToolbar._tight ? "" : qsTr("Add Game")
                    tooltipText: floatingToolbar._tight ? qsTr("Add Game") : ""
                    onClicked: addGameMenu.openAt(addGameButton, 0, addGameButton.height + Theme.spaceXs)
                }

                LButton {
                    objectName: "createPrefixToolbarButton"
                    visible: root._subRoute === "" && NavigationModel.currentPageId === "prefixes"
                    Layout.preferredHeight: Theme.controlHeightLg
                    variant: "prominent"
                    iconName: "plus"
                    text: floatingToolbar._tight ? "" : qsTr("Create Prefix")
                    tooltipText: floatingToolbar._tight ? qsTr("Create Prefix") : ""
                    onClicked: PrefixEditor.openCreate()
                }

                LButton {
                    objectName: "downloadRunnerToolbarButton"
                    visible: root._subRoute === "" && NavigationModel.currentPageId === "runners"
                    Layout.preferredHeight: Theme.controlHeightLg
                    variant: "prominent"
                    iconName: "download"
                    text: floatingToolbar._tight ? "" : qsTr("Download")
                    tooltipText: floatingToolbar._tight ? qsTr("Download") : ""
                    onClicked: Runners.openDownload()
                }

                LWindowControls {
                    Layout.preferredHeight: Theme.controlHeightLg
                    targetWindow: root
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
            }

            LSidebarMatchProgress {
                Layout.fillWidth: true
            }
        }

        // 底部悬浮玻璃 Dock（由 NavigationModel.dockItems 驱动）
        LDock {
            id: mainDock
            objectName: "mainDock"
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: Theme.floatInset
            sourceItem: backdropHost
            model: NavigationModel.dockItems
            currentId: root._subRoute === "" ? NavigationModel.currentPageId : ""
            z: 20
            onActivated: function(pageId) {
                root._subRoute = ""
                root._logGameName = ""
                NavigationModel.activate(pageId)
            }
        }

        // 顶栏左侧「筛选」Popover：全部游戏、状态/目录/文件夹/开发商筛选与折叠持久化
        LPopover {
            id: filterPopover
            objectName: "filterPopover"
            parent: mainCanvas
            anchorItem: filterButton
            sourceItem: backdropHost
            preferredEdge: "bottom"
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
                                                name: groupBlock.expanded ? "chevron-down" : "chevron-right"
                                                size: Theme.iconSm
                                                color: Theme.secondaryLabel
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

                                Repeater {
                                    model: groupBlock.expanded ? groupBlock.groupItems : []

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

                Rectangle {
                    Layout.fillWidth: true
                    height: Theme.borderWidth
                    color: Theme.separator
                }

                // 底部操作入口：管理文件夹 / 从 VNDB 补全开发商
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceXs

                    LButton {
                        id: manageFoldersBtn
                        objectName: "manageFoldersButton"
                        Layout.fillWidth: true
                        variant: "bordered"
                        iconName: "folder"
                        text: qsTr("Manage")
                        onClicked: root.openFolderManager()
                    }

                    LButton {
                        objectName: "popoverFillDevelopersButton"
                        variant: "plain"
                        iconName: "refresh-cw"
                        enabled: !LibraryViewModel.fillingDevelopers
                        tooltipText: qsTr("Fill Developers from VNDB")
                        onClicked: LibraryViewModel.fillDevelopers()
                    }
                }
            }
        }

        // 文件夹与开发商管理面板（承接原侧栏右键菜单全部能力）
        LSheet {
            id: folderManagerSheet
            objectName: "folderManagerSheet"
            parent: mainCanvas
            sourceItem: backdropHost
            title: qsTr("Manage Folders")
            sheetWidth: Math.min(Theme.space3xl * 20, mainCanvas.width - Theme.space2xl * 2)

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                LButton {
                    objectName: "manageNewFolderButton"
                    variant: "prominent"
                    iconName: "plus"
                    text: qsTr("New Folder...")
                    onClicked: {
                        newSidebarFolderInput.text = ""
                        newSidebarFolderSheet.open()
                        newSidebarFolderInput.forceActiveFocus()
                    }
                }

                LButton {
                    objectName: "manageFillDevelopersButton"
                    variant: "bordered"
                    iconName: "refresh-cw"
                    enabled: !LibraryViewModel.fillingDevelopers
                    text: qsTr("Fill Developers from VNDB")
                    onClicked: LibraryViewModel.fillDevelopers()
                }

                Item { Layout.fillWidth: true }
            }

            Rectangle {
                Layout.fillWidth: true
                height: Theme.borderWidth
                color: Theme.separator
            }

            Text {
                Layout.fillWidth: true
                visible: root._folderItems.length === 0
                text: qsTr("No custom folders yet. Click \"New Folder...\" to create one.")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            ListView {
                id: manageFolderList
                objectName: "manageFolderList"
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(Theme.space3xl * 10, Math.max(Theme.space3xl * 3, contentHeight))
                visible: root._folderItems.length > 0
                clip: true
                spacing: Theme.spaceXs
                model: root._folderItems
                ScrollBar.vertical: LScrollBar {}

                delegate: Rectangle {
                    id: folderRow
                    required property var modelData
                    required property int index
                    readonly property string folderId: String(modelData.filterValue || "")
                    readonly property string folderName: String(modelData.text || "")
                    readonly property bool canUp: Boolean(modelData.canMoveUp)
                    readonly property bool canDown: Boolean(modelData.canMoveDown)

                    width: manageFolderList.width
                    height: Theme.controlHeightXl
                    radius: Theme.radiusControl
                    color: Theme.secondaryFill
                    border.width: Theme.borderWidth
                    border.color: Theme.separator

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.spaceMd
                        anchors.rightMargin: Theme.spaceSm
                        spacing: Theme.spaceXs

                        LIcon {
                            name: "folder"
                            size: Theme.iconMd
                            color: Theme.accent
                        }

                        Text {
                            Layout.fillWidth: true
                            text: folderRow.folderName
                            font: Theme.body
                            color: Theme.label
                            elide: Text.ElideRight
                        }

                        LBadge {
                            text: String(folderRow.modelData.count || 0)
                        }

                        LIconButton {
                            objectName: "manageFolderAddExisting_" + folderRow.index
                            iconName: "layers"
                            tooltipText: qsTr("Add Existing Games…")
                            onClicked: {
                                root._pickerFolderName = folderRow.folderName
                                LibraryViewModel.openFolderPicker(folderRow.folderId)
                                folderPickGamesSearch.text = ""
                                folderPickGamesSheet.open()
                                folderPickGamesSearch.forceActiveFocus()
                            }
                        }

                        LIconButton {
                            objectName: "manageFolderNewGame_" + folderRow.index
                            iconName: "plus"
                            tooltipText: qsTr("New Game…")
                            onClicked: {
                                folderManagerSheet.close()
                                LibraryViewModel.setPendingNewGameFolder(folderRow.folderId)
                                GameEditor.startCreate()
                            }
                        }

                        LIconButton {
                            objectName: "manageFolderMoveUp_" + folderRow.index
                            iconName: "chevron-right"
                            iconRotation: -90
                            enabled: folderRow.canUp
                            tooltipText: qsTr("Move Up")
                            onClicked: LibraryViewModel.moveFolder(folderRow.folderId, -1)
                        }

                        LIconButton {
                            objectName: "manageFolderMoveDown_" + folderRow.index
                            iconName: "chevron-right"
                            iconRotation: 90
                            enabled: folderRow.canDown
                            tooltipText: qsTr("Move Down")
                            onClicked: LibraryViewModel.moveFolder(folderRow.folderId, 1)
                        }

                        LIconButton {
                            objectName: "manageFolderRename_" + folderRow.index
                            iconName: "pencil"
                            tooltipText: qsTr("Rename...")
                            onClicked: {
                                root._renameFolderId = folderRow.folderId
                                renameFolderInput.text = folderRow.folderName
                                renameFolderSheet.open()
                                renameFolderInput.forceActiveFocus()
                                renameFolderInput.selectAll()
                            }
                        }

                        LIconButton {
                            objectName: "manageFolderDelete_" + folderRow.index
                            iconName: "trash-2"
                            tooltipText: qsTr("Delete")
                            onClicked: {
                                root._pendingDeleteFolderId = folderRow.folderId
                                root._pendingDeleteFolderName = folderRow.folderName
                                deleteFolderDialog.ask(
                                    qsTr("Delete Folder"),
                                    qsTr("Delete folder \"%1\"? Games will not be deleted.").arg(folderRow.folderName)
                                )
                            }
                        }
                    }
                }
            }

            footerData: [
                Item { Layout.fillWidth: true },
                LButton {
                    variant: "bordered"
                    text: qsTr("Close")
                    onClicked: folderManagerSheet.close()
                }
            ]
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

        EnvVarManagerSheet {
            id: envVarManagerSheet
            parent: mainCanvas
            sourceItem: backdropHost
            matchAnyOwner: true
        }

        ImportCenterSheet {
            id: importCenterSheet
            parent: mainCanvas
            sourceItem: backdropHost
        }

        ScanResultSheet {
            id: scanResultSheet
            parent: mainCanvas
            sourceItem: backdropHost
        }

        PrefixEditorSheet {
            id: prefixEditorSheet
            parent: mainCanvas
            sourceItem: backdropHost
        }

        ConsoleSheet {
            id: consoleSheet
            parent: mainCanvas
            sourceItem: backdropHost
        }

        // 重命名文件夹表单
        LSheet {
            id: renameFolderSheet
            objectName: "renameFolderSheet"
            parent: mainCanvas
            sourceItem: backdropHost
            title: qsTr("Rename Folder")

            LFormSection {
                Layout.fillWidth: true

                LFormRow {
                    label: qsTr("Folder")
                    LTextField {
                        id: renameFolderInput
                        objectName: "renameFolderInput"
                        placeholderText: qsTr("Enter folder name...")
                        onAccepted: if (renameFolderAcceptBtn.enabled) renameFolderAcceptBtn.clicked()
                    }
                }
            }

            footerData: [
                Item { Layout.fillWidth: true },
                LButton {
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: renameFolderSheet.close()
                },
                LButton {
                    id: renameFolderAcceptBtn
                    objectName: "renameFolderAcceptButton"
                    variant: "prominent"
                    text: qsTr("Accept")
                    enabled: renameFolderInput.text.trim() !== ""
                    onClicked: {
                        if (LibraryViewModel.renameFolder(root._renameFolderId, renameFolderInput.text.trim()))
                            renameFolderSheet.close()
                    }
                }
            ]
        }

        // 新建文件夹表单
        LSheet {
            id: newSidebarFolderSheet
            objectName: "newSidebarFolderSheet"
            parent: mainCanvas
            sourceItem: backdropHost
            title: qsTr("New Folder")

            LFormSection {
                Layout.fillWidth: true

                LFormRow {
                    label: qsTr("Folder")
                    LTextField {
                        id: newSidebarFolderInput
                        objectName: "newSidebarFolderInput"
                        placeholderText: qsTr("Enter folder name...")
                        onAccepted: if (newSidebarFolderAcceptBtn.enabled) newSidebarFolderAcceptBtn.clicked()
                    }
                }
            }

            footerData: [
                Item { Layout.fillWidth: true },
                LButton {
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: newSidebarFolderSheet.close()
                },
                LButton {
                    id: newSidebarFolderAcceptBtn
                    objectName: "newSidebarFolderAcceptButton"
                    variant: "prominent"
                    text: qsTr("Accept")
                    enabled: newSidebarFolderInput.text.trim() !== ""
                    onClicked: {
                        if (LibraryViewModel.createFolder(newSidebarFolderInput.text.trim()) !== "")
                            newSidebarFolderSheet.close()
                    }
                }
            ]
        }

        // 选择库中游戏加入文件夹面板
        LSheet {
            id: folderPickGamesSheet
            objectName: "folderPickGamesSheet"
            parent: mainCanvas
            sourceItem: backdropHost
            title: qsTr("Add Games to \"%1\"").arg(root._pickerFolderName)
            sheetWidth: Theme.space3xl * 14

            LTextField {
                id: folderPickGamesSearch
                objectName: "folderPickGamesSearch"
                Layout.fillWidth: true
                placeholderText: qsTr("Search games...")
                clearable: true
                onTextChanged: LibraryViewModel.setFolderPickerSearch(text)
            }

            ListView {
                id: folderPickGamesList
                objectName: "folderPickGamesList"
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.space3xl * 9
                clip: true
                model: LibraryViewModel.folderPickerModel
                spacing: Theme.spaceXs / 2
                ScrollBar.vertical: LScrollBar {}

                delegate: LListRow {
                    id: pickGameRow
                    required property int index
                    required property string name
                    required property string prefix
                    required property bool checked

                    width: folderPickGamesList.width
                    title: pickGameRow.name
                    subtitle: pickGameRow.prefix
                    selected: pickGameRow.checked
                    onClicked: LibraryViewModel.toggleFolderPickerRow(pickGameRow.index)

                    LCheckBox {
                        objectName: "folderPickGameCheck_" + pickGameRow.index
                        checked: pickGameRow.checked
                        onClicked: LibraryViewModel.toggleFolderPickerRow(pickGameRow.index)
                    }
                }
            }

            footerData: [
                Item { Layout.fillWidth: true },
                LButton {
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: folderPickGamesSheet.close()
                },
                LButton {
                    id: folderPickGamesAcceptBtn
                    objectName: "folderPickGamesAcceptButton"
                    variant: "prominent"
                    text: qsTr("Accept")
                    onClicked: {
                        if (LibraryViewModel.commitFolderPicker())
                            folderPickGamesSheet.close()
                    }
                }
            ]
        }
    }

    LDialog {
        id: deleteFolderDialog
        objectName: "deleteFolderConfirmDialog"
        parent: mainCanvas
        backgroundItem: mainCanvas
        sourceItem: backdropHost
        implicitWidth: Math.max(Theme.space3xl * 12, Theme.slideConfirmWidth + leftPadding + rightPadding)

        property string message: ""
        signal confirmed()

        function ask(titleText, messageText) {
            title = titleText
            message = messageText
            deleteFolderSlide.reset()
            open()
        }

        ColumnLayout {
            width: deleteFolderDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: deleteFolderDialog.message
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LSlideToConfirm {
                id: deleteFolderSlide
                objectName: "confirmDeleteFolderButton"
                Layout.fillWidth: true
                text: qsTr("Slide to delete folder")
                busyText: qsTr("Deleting...")
                doneText: qsTr("Deleted")
                destructive: true
                sourceItem: backdropHost
                onConfirmed: {
                    LibraryViewModel.deleteFolder(root._pendingDeleteFolderId)
                    deleteFolderSlide.finish()
                    deleteFolderDialog.accept()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                LButton {
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: deleteFolderDialog.reject()
                }
            }
        }
    }

    LDialog {
        id: shellErrorDialog
        objectName: "shellErrorDialog"
        parent: mainCanvas
        backgroundItem: mainCanvas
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
        backgroundItem: mainCanvas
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
        if (LibraryViewModel.selectedCoverBlurUrl !== "")
            root._lastValidCoverBlurUrl = LibraryViewModel.selectedCoverBlurUrl
    }
}
