import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import lvnm.app 1.0
import "dialogs"

// LVNM 主窗口外壳：浮动玻璃侧栏、浮动工具栏、跨页面交叉淡化区与退出同步确认
ApplicationWindow {
    id: root

    minimumWidth: 960
    minimumHeight: 600
    width: 1200
    height: 800
    visible: true
    title: "LVNM"
    color: Theme.windowBackground

    readonly property int _sidebarWidth: Theme.space3xl * 7
    readonly property int _toolbarHeight: Theme.controlHeightLg + Theme.spaceMd
    readonly property alias toast: globalToast

    property int _normalWidth: 1200
    property int _normalHeight: 800
    property int _activeSlot: 0
    property bool _initialized: false
    property var _sidebarModel: []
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

    function _rebuildSidebarModel() {
        var base = NavigationModel.navRailItems || []
        var labels = LibraryViewModel.labels || []
        var result = []
        for (var i = 0; i < base.length; i++) {
            var item = base[i]
            if (item.section !== undefined) {
                result.push(item)
                continue
            }
            if (item.pageId === "library") {
                result.push({
                    pageId: "library",
                    labelFilter: "",
                    text: item.text,
                    icon: item.icon
                })
                for (var j = 0; j < labels.length; j++) {
                    var lbl = labels[j]
                    result.push({
                        pageId: "library",
                        labelFilter: lbl.name,
                        text: lbl.name,
                        icon: "folder"
                    })
                }
                if (labels.length > 0) {
                    result.push({
                        pageId: "library",
                        labelFilter: "__none__",
                        text: qsTr("Uncategorized"),
                        icon: "folder"
                    })
                }
            } else {
                result.push({
                    pageId: item.pageId,
                    labelFilter: "",
                    text: item.text,
                    icon: item.icon
                })
            }
        }
        _sidebarModel = result
        _syncSidebarIndex()
    }

    function _syncSidebarIndex() {
        var curPage = NavigationModel.currentPageId
        var curFilter = LibraryViewModel.labelFilter
        for (var i = 0; i < _sidebarModel.length; i++) {
            var item = _sidebarModel[i]
            if (item.section !== undefined)
                continue
            if (curPage === "library") {
                if (item.pageId === "library" && item.labelFilter === curFilter) {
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
            LegacyBridge.close_all()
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

        LegacyBridge.close_all()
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
            root._rebuildSidebarModel()
        }
    }

    Connections {
        target: LibraryViewModel
        function onLabelsChanged() {
            root._rebuildSidebarModel()
        }
        function onLabelFilterChanged() {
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
        target: GameImport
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

        Item {
            id: backdropHost
            anchors.fill: parent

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

                Text {
                    Layout.leftMargin: Theme.spaceMd
                    Layout.topMargin: Theme.spaceXs
                    text: "LVNM"
                    font: Theme.title1
                    color: Theme.label
                }

                LNavRail {
                    id: navRail
                    objectName: "navRail"
                    Layout.fillWidth: true
                    model: root._sidebarModel
                    onActivated: function(idx) {
                        var item = model[idx]
                        if (!item || !item.pageId)
                            return
                        if (item.pageId === "library")
                            LibraryViewModel.labelFilter = item.labelFilter !== undefined ? item.labelFilter : ""
                        NavigationModel.activate(item.pageId)
                    }
                }

                Item {
                    Layout.fillHeight: true
                }
            }
        }

        // 顶部浮动玻璃工具栏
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

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.spaceLg
                anchors.rightMargin: Theme.spaceMd
                spacing: Theme.spaceSm

                Text {
                    objectName: "pageTitleText"
                    text: {
                        if (NavigationModel.currentPageId === "library" && LibraryViewModel.labelFilter !== "") {
                            return LibraryViewModel.labelFilter === "__none__"
                                ? qsTr("Uncategorized")
                                : LibraryViewModel.labelFilter
                        }
                        return NavigationModel.currentTitle
                    }
                    font: Theme.title2
                    color: Theme.label
                    elide: Text.ElideRight
                }

                Item {
                    Layout.fillWidth: true
                }

                RowLayout {
                    visible: NavigationModel.currentPageId === "library"
                    spacing: Theme.spaceSm

                    LButton {
                        objectName: "runInPrefixButton"
                        visible: LibraryViewModel.hasPrefixes
                        variant: "bordered"
                        iconName: "terminal"
                        text: qsTr("Run in prefix")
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
                    text: qsTr("Sort by")
                    onClicked: {
                        var page = NavigationModel.currentPageId
                        if (page === "prefixes")
                            prefixSortMenu.popup(sortBtn, 0, sortBtn.height + Theme.spaceXs)
                        else if (page === "runners")
                            runnerSortMenu.popup(sortBtn, 0, sortBtn.height + Theme.spaceXs)
                        else
                            sortMenu.popup(sortBtn, 0, sortBtn.height + Theme.spaceXs)
                    }
                }

                LTextField {
                    id: searchField
                    objectName: "searchField"
                    visible: NavigationModel.currentPageId === "library"
                        || NavigationModel.currentPageId === "prefixes"
                        || NavigationModel.currentPageId === "runners"
                    Layout.preferredWidth: Theme.space3xl * 6
                    Layout.maximumWidth: Theme.space3xl * 8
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
                    spacing: Theme.spaceSm

                    LButton {
                        objectName: "importButton"
                        variant: "bordered"
                        iconName: "download"
                        text: qsTr("Import")
                        onClicked: mainImportDialog.open()
                    }

                    LButton {
                        objectName: "addGameButton"
                        variant: "prominent"
                        iconName: "plus"
                        text: qsTr("Add Game")
                        onClicked: GameEditor.startCreate()
                    }
                }

                LButton {
                    objectName: "createPrefixToolbarButton"
                    visible: NavigationModel.currentPageId === "prefixes"
                    variant: "prominent"
                    iconName: "plus"
                    text: qsTr("Create Prefix")
                    onClicked: PrefixEditor.openCreate()
                }

                LButton {
                    objectName: "downloadRunnerToolbarButton"
                    visible: NavigationModel.currentPageId === "runners"
                    variant: "prominent"
                    iconName: "download"
                    text: qsTr("Download")
                    onClicked: Runners.openDownload()
                }

                LIconButton {
                    id: settingsBtn
                    objectName: "settingsButton"
                    iconName: "settings"
                    tooltipText: qsTr("Settings")
                    onClicked: root.openSettings()
                }
            }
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

        ImportSheet {
            id: importSheet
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
    }

    FileDialog {
        id: mainImportDialog
        title: qsTr("Import Game")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("JSON Files (*.json)")]
        onAccepted: GameImport.openFile(selectedFile.toString())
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
        _rebuildSidebarModel()
        _syncPage()
        _syncToolbarSearch()
    }
}
