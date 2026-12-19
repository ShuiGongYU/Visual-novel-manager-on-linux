import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "dialogs"

// VN Manager 主窗口外壳：浮动玻璃侧栏、浮动工具栏、跨页面交叉淡化区与退出同步确认
ApplicationWindow {
    id: root

    minimumWidth: 960
    minimumHeight: 600
    width: 1200
    height: 800
    visible: true
    title: "VN Manager"
    color: Theme.windowBackground

    readonly property int _sidebarWidth: Theme.space3xl * 7
    readonly property int _toolbarHeight: Theme.controlHeightLg + Theme.spaceMd
    readonly property alias toast: globalToast

    property int _normalWidth: 1200
    property int _normalHeight: 800
    property int _activeSlot: 0
    property bool _initialized: false
    readonly property color _ambientTintColor: (
        NavigationModel.currentPageId === "library"
        && LibraryViewModel.selectedCoverAccent.a > 0
    ) ? LibraryViewModel.selectedCoverAccent : Theme.accent
    // 侧栏导航模型：直接消费 LibraryViewModel.sidebarGroups 与 NavigationModel
    readonly property var _sidebarModel: {
        var result = []
        var base = NavigationModel.navRailItems || []
        var groups = LibraryViewModel.sidebarGroups || []
        var total = LibraryViewModel.totalCount

        for (var i = 0; i < base.length; ++i) {
            var item = base[i]
            if (item.section === undefined && item.pageId === "library") {
                result.push({
                    pageId: "library",
                    text: item.text,
                    icon: item.icon,
                    filterKind: "all",
                    filterValue: "",
                    count: total
                })
            }
        }

        for (var g = 0; g < groups.length; ++g) {
            var grp = groups[g]
            result.push({
                section: grp.title,
                groupId: grp.id,
                collapsible: true,
                expanded: grp.expanded !== false
            })
            var grpItems = grp.items || []
            for (var j = 0; j < grpItems.length; ++j) {
                var entry = grpItems[j]
                result.push({
                    pageId: "library",
                    text: entry.text,
                    icon: entry.icon,
                    count: entry.count,
                    filterKind: entry.filterKind,
                    filterValue: entry.filterValue,
                    groupId: grp.id,
                    canMoveUp: Boolean(entry.canMoveUp),
                    canMoveDown: Boolean(entry.canMoveDown)
                })
            }
        }

        var manageHeaderPushed = false
        for (var k = 0; k < base.length; ++k) {
            var navItem = base[k]
            if (navItem.section !== undefined) {
                if (k > 0 && !manageHeaderPushed) {
                    result.push({ section: navItem.section })
                    manageHeaderPushed = true
                }
                continue
            }
            if (navItem.pageId !== "library") {
                result.push({
                    pageId: navItem.pageId,
                    text: navItem.text,
                    icon: navItem.icon
                })
            }
        }
        return result
    }

    property string _contextFolderId: ""
    property string _contextFolderName: ""
    property bool _contextFolderCanMoveUp: false
    property bool _contextFolderCanMoveDown: false
    property string _renameFolderId: ""
    property string _pendingDeleteFolderId: ""
    property string _pendingDeleteFolderName: ""
    property string _pickerFolderName: ""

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
    property var _logWindows: ({})
    property var _savedataWindow: null
    property string _shellErrorTitle: ""
    property string _shellErrorMessage: ""
    property bool _syncingSearch: false

    function _syncToolbarSearch() {
        _syncingSearch = true
        var page = NavigationModel.currentPageId
        var target = ""
        if (page === "library")
            target = LibraryViewModel.searchText
        else if (page === "prefixes")
            target = Prefixes.searchText
        else if (page === "runners")
            target = Runners.searchText
        if (searchField.text !== target)
            searchField.text = target
        _syncingSearch = false
    }

    function showToast(text, kind, duration) {
        globalToast.show(text, kind, duration)
    }

    function openSettings() {
        if (!settingsLoader.active) {
            settingsLoader.active = true
        } else if (settingsLoader.item) {
            settingsLoader.item.show()
            settingsLoader.item.raise()
            settingsLoader.item.requestActivate()
        }
    }

    function openRunInPrefix() {
        var activeLoader = _activeSlot === 0 ? slot0 : slot1
        if (activeLoader.item && typeof activeLoader.item.openRunInPrefix === "function")
            activeLoader.item.openRunInPrefix()
    }

    function _closeSettingsWindow() {
        if (settingsLoader.item)
            settingsLoader.item.close()
        settingsLoader.active = false
    }

    function openLogWindow(name) {
        if (!name)
            return
        var existing = _logWindows[name]
        if (existing) {
            existing.show()
            existing.raise()
            existing.requestActivate()
            return
        }
        var comp = Qt.createComponent(Qt.resolvedUrl("LogWindow.qml"))
        if (comp.status !== Component.Ready)
            return
        var win = comp.createObject(null, { gameName: name })
        if (!win)
            return
        var map = _logWindows
        map[name] = win
        _logWindows = map
        win.windowClosed.connect(function(closedName) {
            var cur = root._logWindows
            if (cur[closedName]) {
                delete cur[closedName]
                root._logWindows = cur
            }
            win.destroy()
        })
        win.show()
    }

    function openSavedataWindow() {
        if (_savedataWindow) {
            _savedataWindow.show()
            _savedataWindow.raise()
            _savedataWindow.requestActivate()
            return
        }
        var comp = Qt.createComponent(Qt.resolvedUrl("SavedataWindow.qml"))
        if (comp.status !== Component.Ready)
            return
        var win = comp.createObject(null)
        if (!win)
            return
        _savedataWindow = win
        win.show()
    }

    function _closeSavedataWindow() {
        if (_savedataWindow) {
            _savedataWindow.close()
            _savedataWindow.destroy()
            _savedataWindow = null
        }
    }

    function _closeLogWindows() {
        var map = _logWindows
        for (var key in map) {
            if (map[key])
                map[key].close()
        }
        _logWindows = ({})
    }

    function _syncSidebarIndex() {
        var curPage = NavigationModel.currentPageId
        var curKind = LibraryViewModel.filterKind
        var curValue = LibraryViewModel.filterValue
        for (var i = 0; i < _sidebarModel.length; i++) {
            var item = _sidebarModel[i]
            if (item.section !== undefined)
                continue
            if (curPage === "library") {
                if (item.pageId === "library" && item.filterKind === curKind && item.filterValue === curValue) {
                    navRail.currentIndex = i
                    return
                }
            } else if (item.pageId === curPage) {
                navRail.currentIndex = i
                return
            }
        }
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
            item.topContentInset = root._toolbarHeight + Theme.floatInset * 2 + Theme.spaceSm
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
            root._closeSettingsWindow()
            root._closeLogWindows()
            root._closeSavedataWindow()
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

        root._closeSettingsWindow()
        root._closeLogWindows()
        root._closeSavedataWindow()
        close.accepted = true
    }

    Shortcut {
        sequence: "Ctrl+F"
        onActivated: searchField.forceActiveFocus()
    }

    onVisibleChanged: {
        if (!visible)
            GameEditor.flush()
    }

    Shortcut {
        sequence: "Ctrl+,"
        onActivated: root.openSettings()
    }

    Loader {
        id: settingsLoader
        active: false
        source: Qt.resolvedUrl("SettingsWindow.qml")
    }

    Connections {
        target: settingsLoader.item
        function onClosing() {
            Qt.callLater(function() {
                settingsLoader.active = false
            })
        }
    }

    Connections {
        target: NavigationModel
        function onCurrentPageIdChanged() {
            root._syncPage()
            root._syncSidebarIndex()
            root._syncToolbarSearch()
        }
        function onNavItemsChanged() {
            root._syncSidebarIndex()
        }
    }

    Connections {
        target: LibraryViewModel
        function onSidebarGroupsChanged() {
            root._syncSidebarIndex()
        }
        function onFilterChanged() {
            root._syncSidebarIndex()
        }
        function onSearchTextChanged() {
            if (NavigationModel.currentPageId === "library" && searchField.text !== LibraryViewModel.searchText) {
                root._syncingSearch = true
                searchField.text = LibraryViewModel.searchText
                root._syncingSearch = false
            }
        }
        function onToastRequested(text, kind) {
            root.showToast(text, kind)
        }
        function onLogsRequested(name) {
            root.openLogWindow(name)
        }
    }

    Connections {
        target: Prefixes
        function onSearchTextChanged() {
            if (NavigationModel.currentPageId === "prefixes" && searchField.text !== Prefixes.searchText) {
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
            if (NavigationModel.currentPageId === "runners" && searchField.text !== Runners.searchText) {
                root._syncingSearch = true
                searchField.text = Runners.searchText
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
        target: SavedataManagement
        function onWindowRequested() {
            root.openSavedataWindow()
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
        function onOpenedChanged() {
            if (ImportCenter.opened && settingsLoader.active && settingsLoader.item && settingsLoader.item.visible) {
                root.raise()
                root.requestActivate()
            }
        }
    }

    Connections {
        target: LibrarySources
        function onErrorOccurred(title, message) {
            if (settingsLoader.active && settingsLoader.item && settingsLoader.item.active)
                return
            root._shellErrorTitle = title
            root._shellErrorMessage = message
            shellErrorDialog.open()
        }
    }

    Connections {
        target: ScanResult
        function onErrorOccurred(title, message) {
            if (settingsLoader.active && settingsLoader.item && settingsLoader.item.active)
                return
            root._shellErrorTitle = title
            root._shellErrorMessage = message
            shellErrorDialog.open()
        }
        function onOpenedChanged() {
            if (ScanResult.opened && settingsLoader.active && settingsLoader.item && settingsLoader.item.visible) {
                root.raise()
                root.requestActivate()
            }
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

        Item {
            id: backdropHost
            anchors.fill: parent

            LAmbientBackdrop {
                id: ambientBackdrop
                objectName: "mainAmbientBackdrop"
                anchors.fill: parent
                tintColor: root._ambientTintColor
            }

            Item {
                anchors.fill: parent
                anchors.leftMargin: root._sidebarWidth + Theme.floatInset * 2

                CrossFade {
                    id: pageFade
                    anchors.fill: parent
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
            }
        }

        // 左侧浮动玻璃侧栏
        LGlass {
            id: floatingSidebar
            level: "thick"
            radius: Theme.radiusPanel
            sourceItem: backdropHost
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.margins: Theme.floatInset
            width: root._sidebarWidth

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Theme.spaceMd
                spacing: Theme.spaceMd

                Item {
                    Layout.fillWidth: true
                    Layout.leftMargin: Theme.spaceMd
                    Layout.rightMargin: Theme.spaceMd
                    Layout.topMargin: Theme.spaceXs
                    implicitHeight: brandRow.implicitHeight

                    LWindowDragArea {
                        anchors.fill: parent
                        targetWindow: root
                    }

                    RowLayout {
                        id: brandRow
                        anchors.fill: parent
                        spacing: Theme.spaceSm

                        Image {
                            objectName: "sidebarBrandIcon"
                            source: Qt.resolvedUrl("theme/app_icon.png")
                            Layout.preferredWidth: Theme.iconLg
                            Layout.preferredHeight: Theme.iconLg
                            sourceSize: Qt.size(Theme.iconLg * 2, Theme.iconLg * 2)
                            fillMode: Image.PreserveAspectFit
                            smooth: true
                        }

                        Text {
                            objectName: "sidebarBrandText"
                            Layout.fillWidth: true
                            text: "VN Manager"
                            font: Theme.title2
                            color: Theme.label
                            elide: Text.ElideRight
                        }
                    }
                }

                Flickable {
                    id: sidebarScroll
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentWidth: width
                    contentHeight: navRail.implicitHeight
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: LScrollBar {}
                    onContentHeightChanged: {
                        if (contentHeight <= height && contentY !== 0)
                            contentY = 0
                    }

                    LNavRail {
                        id: navRail
                        objectName: "navRail"
                        width: sidebarScroll.width
                        model: root._sidebarModel
                        onActivated: function(idx) {
                            var item = model[idx]
                            if (!item || !item.pageId)
                                return
                            if (item.pageId === "library") {
                                LibraryViewModel.setFilter(
                                    item.filterKind !== undefined ? item.filterKind : "all",
                                    item.filterValue !== undefined ? item.filterValue : ""
                                )
                            }
                            NavigationModel.activate(item.pageId)
                        }
                        onGroupToggled: function(groupId) {
                            LibraryViewModel.toggleGroupExpanded(groupId)
                        }
                        onItemContextMenuRequested: function(_idx, itemData, mx, my) {
                            if (!itemData)
                                return
                            if (itemData.filterKind === "folder") {
                                root._contextFolderId = String(itemData.filterValue || "")
                                root._contextFolderName = String(itemData.text || "")
                                root._contextFolderCanMoveUp = Boolean(itemData.canMoveUp)
                                root._contextFolderCanMoveDown = Boolean(itemData.canMoveDown)
                                sidebarFolderMenu.openAt(navRail, mx, my)
                            } else if (itemData.filterKind === "all") {
                                sidebarAllGamesMenu.openAt(navRail, mx, my)
                            }
                        }
                        onGroupContextMenuRequested: function(groupId, _groupData, mx, my) {
                            if (groupId === "folders")
                                sidebarFoldersGroupMenu.openAt(navRail, mx, my)
                            else if (groupId === "developers")
                                sidebarDevelopersGroupMenu.openAt(navRail, mx, my)
                        }
                        onGameDroppedOnFolder: function(gameName, folderId) {
                            LibraryViewModel.addGameToFolder(gameName, folderId)
                        }
                        onFolderReordered: function(folderId, targetIndex) {
                            LibraryViewModel.reorderFolder(folderId, targetIndex)
                        }
                    }
                }

                LSidebarImportProgress {
                    Layout.fillWidth: true
                }

                LSidebarMatchProgress {
                    Layout.fillWidth: true
                }
            }
        }

        // 顶部浮动玻璃工具栏（支持窄窗响应式折叠按钮文字，保证右侧窗口控制永不溢出）
        LGlass {
            id: floatingToolbar
            level: "regular"
            radius: Theme.radiusPanel
            sourceItem: backdropHost
            anchors.left: floatingSidebar.right
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.floatInset
            height: root._toolbarHeight

            readonly property bool _compact: width < 860
            readonly property bool _tight: width < 680

            LWindowDragArea {
                anchors.fill: parent
                targetWindow: root
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.spaceLg
                anchors.rightMargin: Theme.spaceMd
                spacing: floatingToolbar._compact ? Theme.spaceXs : Theme.spaceSm

                Text {
                    objectName: "pageTitleText"
                    Layout.minimumWidth: 48
                    Layout.maximumWidth: floatingToolbar._tight ? 120 : 220
                    text: {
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

                RowLayout {
                    visible: NavigationModel.currentPageId === "library"
                    spacing: floatingToolbar._compact ? Theme.spaceXs : Theme.spaceSm

                    LButton {
                        objectName: "runInPrefixButton"
                        visible: LibraryViewModel.hasPrefixes
                        variant: "bordered"
                        iconName: "terminal"
                        text: floatingToolbar._compact ? "" : qsTr("Run in prefix")
                        tooltipText: floatingToolbar._compact ? qsTr("Run in prefix") : ""
                        onClicked: root.openRunInPrefix()
                    }
                }

                LButton {
                    id: sortBtn
                    objectName: "sortButton"
                    visible: NavigationModel.currentPageId === "library"
                        || NavigationModel.currentPageId === "prefixes"
                        || NavigationModel.currentPageId === "runners"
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

                LTextField {
                    id: searchField
                    objectName: "searchField"
                    visible: NavigationModel.currentPageId === "library"
                        || NavigationModel.currentPageId === "prefixes"
                        || NavigationModel.currentPageId === "runners"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 96
                    Layout.preferredWidth: floatingToolbar._compact ? 140 : Theme.space3xl * 6
                    Layout.maximumWidth: floatingToolbar._compact ? 180 : Theme.space3xl * 8
                    leadingIcon: "search"
                    placeholderText: {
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
                        var page = NavigationModel.currentPageId
                        if (page === "library" && LibraryViewModel.searchText !== text)
                            LibraryViewModel.searchText = text
                        else if (page === "prefixes" && Prefixes.searchText !== text)
                            Prefixes.searchText = text
                        else if (page === "runners" && Runners.searchText !== text)
                            Runners.searchText = text
                    }
                }

                RowLayout {
                    visible: NavigationModel.currentPageId === "library"
                    spacing: floatingToolbar._compact ? Theme.spaceXs : Theme.spaceSm

                    LButton {
                        objectName: "importButton"
                        variant: "bordered"
                        iconName: "download"
                        text: floatingToolbar._compact ? "" : qsTr("Import")
                        tooltipText: floatingToolbar._compact ? qsTr("Import") : ""
                        onClicked: ImportCenter.openCenter("folder")
                    }

                    LButton {
                        id: addGameButton
                        objectName: "addGameButton"
                        variant: "prominent"
                        iconName: "plus"
                        text: floatingToolbar._tight ? "" : qsTr("Add Game")
                        tooltipText: floatingToolbar._tight ? qsTr("Add Game") : ""
                        onClicked: addGameMenu.openAt(addGameButton, 0, addGameButton.height)
                    }
                }

                LButton {
                    objectName: "createPrefixToolbarButton"
                    visible: NavigationModel.currentPageId === "prefixes"
                    variant: "prominent"
                    iconName: "plus"
                    text: floatingToolbar._tight ? "" : qsTr("Create Prefix")
                    tooltipText: floatingToolbar._tight ? qsTr("Create Prefix") : ""
                    onClicked: PrefixEditor.openCreate()
                }

                LButton {
                    objectName: "downloadRunnerToolbarButton"
                    visible: NavigationModel.currentPageId === "runners"
                    variant: "prominent"
                    iconName: "download"
                    text: floatingToolbar._tight ? "" : qsTr("Download")
                    tooltipText: floatingToolbar._tight ? qsTr("Download") : ""
                    onClicked: Runners.openDownload()
                }

                LIconButton {
                    id: settingsBtn
                    objectName: "settingsButton"
                    iconName: "settings"
                    tooltipText: qsTr("Settings")
                    onClicked: root.openSettings()
                }

                LWindowControls {
                    targetWindow: root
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
        }

        // 主内容区拖放导入接入
        DropArea {
            id: mainDropArea
            objectName: "mainDropArea"
            anchors.fill: parent
            anchors.leftMargin: root._sidebarWidth + Theme.floatInset * 2
            anchors.topMargin: root._toolbarHeight + Theme.floatInset * 2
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
            anchors.bottom: parent.bottom
            anchors.bottomMargin: Theme.spaceXl
            z: 10
        }

        EnvVarManagerSheet {
            id: envVarManagerSheet
            parent: mainCanvas
            sourceItem: backdropHost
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

        // 侧栏文件夹项右键菜单
        LMenu {
            id: sidebarFolderMenu
            objectName: "sidebarFolderContextMenu"
            sourceItem: backdropHost

            LMenu {
                id: sidebarFolderAddGameSubMenu
                objectName: "sidebarFolderAddGameSubMenu"
                title: qsTr("Add Game…")
                sourceItem: backdropHost

                LMenuItem {
                    objectName: "sidebarFolderAddExistingItem"
                    iconName: "layers"
                    text: qsTr("Add Existing Games…")
                    onTriggered: {
                        root._pickerFolderName = root._contextFolderName
                        LibraryViewModel.openFolderPicker(root._contextFolderId)
                        folderPickGamesSearch.text = ""
                        folderPickGamesSheet.open()
                        folderPickGamesSearch.forceActiveFocus()
                    }
                }

                LMenuItem {
                    objectName: "sidebarFolderNewGameItem"
                    iconName: "plus"
                    text: qsTr("New Game…")
                    onTriggered: {
                        LibraryViewModel.setPendingNewGameFolder(root._contextFolderId)
                        GameEditor.startCreate()
                    }
                }
            }

            LMenuSeparator {}

            LMenuItem {
                objectName: "sidebarFolderMoveUpItem"
                enabled: root._contextFolderCanMoveUp
                text: qsTr("Move Up")
                onTriggered: LibraryViewModel.moveFolder(root._contextFolderId, -1)
            }

            LMenuItem {
                objectName: "sidebarFolderMoveDownItem"
                enabled: root._contextFolderCanMoveDown
                text: qsTr("Move Down")
                onTriggered: LibraryViewModel.moveFolder(root._contextFolderId, 1)
            }

            LMenuSeparator {}

            LMenuItem {
                objectName: "sidebarFolderRenameItem"
                iconName: "pencil"
                text: qsTr("Rename...")
                onTriggered: {
                    root._renameFolderId = root._contextFolderId
                    renameFolderInput.text = root._contextFolderName
                    renameFolderSheet.open()
                    renameFolderInput.forceActiveFocus()
                    renameFolderInput.selectAll()
                }
            }

            LMenuSeparator {}

            LMenuItem {
                objectName: "sidebarFolderDeleteItem"
                iconName: "trash-2"
                destructive: true
                text: qsTr("Delete")
                onTriggered: {
                    root._pendingDeleteFolderId = root._contextFolderId
                    root._pendingDeleteFolderName = root._contextFolderName
                    deleteFolderDialog.ask(
                        qsTr("Delete Folder"),
                        qsTr("Delete folder \"%1\"? Games will not be deleted.").arg(root._contextFolderName)
                    )
                }
            }
        }

        // 侧栏文件夹分组头右键菜单
        LMenu {
            id: sidebarFoldersGroupMenu
            objectName: "sidebarFoldersGroupContextMenu"
            sourceItem: backdropHost

            LMenuItem {
                objectName: "sidebarNewFolderItem"
                iconName: "plus"
                text: qsTr("New Folder...")
                onTriggered: {
                    newSidebarFolderInput.text = ""
                    newSidebarFolderSheet.open()
                    newSidebarFolderInput.forceActiveFocus()
                }
            }
        }

        // 侧栏开发商分组头右键菜单
        LMenu {
            id: sidebarDevelopersGroupMenu
            objectName: "sidebarDevelopersGroupContextMenu"
            sourceItem: backdropHost

            LMenuItem {
                objectName: "sidebarFillDevelopersItem"
                iconName: "refresh-cw"
                enabled: !LibraryViewModel.fillingDevelopers
                text: qsTr("Fill Developers from VNDB")
                onTriggered: LibraryViewModel.fillDevelopers()
            }
        }

        // 侧栏“全部游戏”右键菜单（开发商组为空隐藏时也可触发补全）
        LMenu {
            id: sidebarAllGamesMenu
            objectName: "sidebarAllGamesContextMenu"
            sourceItem: backdropHost

            LMenuItem {
                objectName: "sidebarAllGamesFillDevelopersItem"
                iconName: "refresh-cw"
                enabled: !LibraryViewModel.fillingDevelopers
                text: qsTr("Fill Developers from VNDB")
                onTriggered: LibraryViewModel.fillDevelopers()
            }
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

    ConfirmDialog {
        id: deleteFolderDialog
        objectName: "deleteFolderConfirmDialog"
        parent: mainCanvas
        backgroundItem: mainCanvas
        sourceItem: backdropHost
        destructive: true
        confirmText: qsTr("Delete")
        onConfirmed: LibraryViewModel.deleteFolder(root._pendingDeleteFolderId)
    }

    LDialog {
        id: shellErrorDialog
        objectName: "shellErrorDialog"
        parent: mainCanvas
        backgroundItem: mainCanvas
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

                Item {
                    Layout.fillWidth: true
                }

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
        _syncSidebarIndex()
        _syncToolbarSearch()
    }
}
