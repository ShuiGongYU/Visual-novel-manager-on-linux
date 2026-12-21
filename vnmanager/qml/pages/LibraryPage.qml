import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Effects
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "library"
import "../dialogs"

// 游戏库页面：封面网格、标签分段、右键菜单、只读检查器与启动前同步/冲突弹框
Item {
    id: root

    property var navModel: NavigationModel
    property Item backdropSource: null
    property Item dialogBackground: null
    property Item overlayParent: null
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
    property int bottomContentInset: Theme.dockHeight + Theme.floatInset * 3

    readonly property int _minCellWidth: Theme.space3xl * 5 + Theme.spaceLg
    readonly property int _cardAspectH: Math.round((_minCellWidth - Theme.spaceMd) * 1.5)
    readonly property int _cellHeight: _cardAspectH + Theme.space3xl + Theme.spaceXl

    property string _menuGameName: ""
    property var _menuState: ({})
    property string _sectionMenuLabel: ""
    property bool _sectionCanMoveUp: false
    property bool _sectionCanMoveDown: false
    property string _pendingDeleteName: ""
    property string _pendingFolderGame: ""
    property string _pendingExportGame: ""
    property bool _exportFromInspector: false
    property string _pendingShortcutGame: ""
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

    function openGameContextMenu(name, anchorItem, mx, my) {
        _menuGameName = name
        _menuState = LibraryViewModel.menuStateFor(name)
        _rebuildFolderSubmenu()
        _syncWineSubmenu()
        gameMenu.openAt(anchorItem, mx, my)
    }

    function _rebuildFolderSubmenu() {
        while (folderSubMenu.count > 2) {
            var oldItem = folderSubMenu.takeItem(0)
            if (oldItem)
                oldItem.destroy()
        }
        var folders = _menuState.allFolders || []
        var cur = _menuState.folders || []
        for (var i = 0; i < folders.length; i++) {
            var f = folders[i]
            var fid = String(f.id || "")
            var fname = String(f.name || "")
            // 传入 null 父对象再交给 insertItem 接管，避免未挂入场景的 QML 警告
            var created = folderMenuItemFactory.createObject(null, {
                objectName: "menuFolderItem",
                text: fname,
                checked: cur.indexOf(fid) >= 0,
                folderId: fid
            })
            folderSubMenu.insertItem(i, created)
        }
    }

    function _syncWineSubmenu() {
        var menuItem = wineSubMenu.menuItem
        if (!menuItem)
            return
        var hasWine = Boolean(_menuState.isWine)
        menuItem.visible = hasWine
        menuItem.height = hasWine ? menuItem.implicitHeight : 0
    }

    component GameCoverCard: Item {
        id: cellRoot

        required property string name
        required property url coverUrl
        required property string prefix
        required property string playtimeText
        required property bool isRunning

        readonly property bool selected: LibraryViewModel.selectedName === name
        readonly property string initialChar: name.length > 0 ? name.charAt(0).toUpperCase() : "?"

        SpringValue {
            id: hoverScaleSpring
            preset: Motion.quick
            value: 1.0
            target: (cardMouse.containsMouse && !Motion.reduceMotion) ? 1.025 : 1.0
        }

        Rectangle {
            id: cardFrame
            anchors.fill: parent
            anchors.margins: Theme.spaceXs
            radius: Theme.radiusCard
            color: Theme.contentBackground
            scale: hoverScaleSpring.value
            border.width: cellRoot.selected ? Theme.focusRingWidth : Theme.borderWidth
            border.color: cellRoot.selected ? Theme.accent : Theme.separator

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Theme.spaceXs
                spacing: Theme.spaceSm

                Rectangle {
                    id: coverBox
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: Theme.inner(Theme.radiusCard, Theme.spaceXs)
                    color: Theme.secondaryFill
                    clip: true

                    Text {
                        anchors.centerIn: parent
                        visible: coverImg.status !== Image.Ready
                        text: cellRoot.initialChar
                        font: Theme.largeTitle
                        color: Theme.secondaryLabel
                    }

                    Image {
                        id: coverImg
                        anchors.fill: parent
                        source: cellRoot.coverUrl
                        fillMode: Image.PreserveAspectCrop
                        asynchronous: true
                        sourceSize: Qt.size(320, 480)
                        visible: status === Image.Ready
                    }

                    LBadge {
                        anchors.top: parent.top
                        anchors.right: parent.right
                        anchors.margins: Theme.spaceXs
                        visible: cellRoot.isRunning
                        text: qsTr("Running")
                        variant: "success"
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: Theme.spaceXs
                    Layout.rightMargin: Theme.spaceXs
                    Layout.bottomMargin: Theme.spaceXs
                    spacing: Theme.spaceXs / 2

                    Text {
                        Layout.fillWidth: true
                        text: cellRoot.name
                        font: Theme.headline
                        color: Theme.label
                        elide: Text.ElideRight
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceXs

                        Text {
                            Layout.fillWidth: true
                            text: cellRoot.prefix
                            font: Theme.subheadline
                            color: Theme.secondaryLabel
                            elide: Text.ElideRight
                        }

                        Text {
                            visible: cellRoot.playtimeText !== ""
                            text: cellRoot.playtimeText
                            font: Theme.numeric
                            color: Theme.accent
                        }
                    }
                }
            }

            MouseArea {
                id: cardMouse
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                cursorShape: cardMouse._dragStarted ? Qt.ClosedHandCursor : Qt.PointingHandCursor
                property real _pressX: 0
                property real _pressY: 0
                property bool _dragStarted: false
                property bool _ignoreNextClick: false
                readonly property real _dragThreshold: Math.max(Theme.spaceSm, Qt.styleHints.startDragDistance)

                onPressed: function(mouse) {
                    if (mouse.button === Qt.LeftButton) {
                        _pressX = mouse.x
                        _pressY = mouse.y
                        _dragStarted = false
                        _ignoreNextClick = false
                    }
                }
                onPositionChanged: function(mouse) {
                    if (!(mouse.buttons & Qt.LeftButton))
                        return
                    var layer = dragOverlayProxy.parent
                    if (!layer)
                        return
                    var pt = cardMouse.mapToItem(layer, mouse.x, mouse.y)
                    if (!_dragStarted) {
                        if (Math.hypot(mouse.x - _pressX, mouse.y - _pressY) >= _dragThreshold) {
                            _dragStarted = true
                            _ignoreNextClick = true
                            var originPt = cardFrame.mapToItem(layer, cardFrame.width / 2, cardFrame.height / 2)
                            dragOverlayProxy.beginDrag(cellRoot.name, cellRoot.coverUrl, pt.x, pt.y, originPt.x, originPt.y)
                        }
                    } else {
                        dragOverlayProxy.moveDrag(pt.x, pt.y)
                    }
                }
                onReleased: function(mouse) {
                    if (_dragStarted) {
                        dragOverlayProxy.endDrag()
                        _dragStarted = false
                    }
                }
                onCanceled: {
                    if (_dragStarted) {
                        dragOverlayProxy.endDrag()
                        _dragStarted = false
                    }
                }
                onClicked: function(mouse) {
                    if (_ignoreNextClick) {
                        _ignoreNextClick = false
                        return
                    }
                    LibraryViewModel.selectedName = cellRoot.name
                    if (mouse.button === Qt.RightButton) {
                        root.openGameContextMenu(cellRoot.name, cardFrame, mouse.x, mouse.y)
                    } else {
                        GameEditor.load(cellRoot.name)
                        inspectorDrawer.open()
                    }
                }
                onDoubleClicked: function(mouse) {
                    if (_ignoreNextClick)
                        return
                    if (mouse.button === Qt.LeftButton)
                        LibraryViewModel.launch(cellRoot.name)
                }
            }
        }
    }

    // 平铺封面网格（"全部游戏"与各分类筛选共用平铺视图）
    GridView {
        id: flatGridView
        objectName: "flatGridView"
        anchors.fill: parent
        anchors.leftMargin: Theme.contentInset
        anchors.rightMargin: Theme.contentInset
        visible: LibraryViewModel.filteredCount > 0
        clip: true
        readonly property int columns: Math.max(1, Math.floor(width / root._minCellWidth))
        cellWidth: Math.floor(width / columns)
        cellHeight: root._cellHeight
        model: LibraryViewModel.model
        ScrollBar.vertical: LScrollBar {}
        onOriginYChanged: if (atYBeginning) contentY = originY

        header: Item {
            width: 1
            height: root.topContentInset
        }

        footer: Item {
            width: 1
            height: root.bottomContentInset
        }

        delegate: GameCoverCard {
            width: flatGridView.cellWidth
            height: flatGridView.cellHeight
        }
    }

    // 空状态：库中尚无游戏
    LCard {
        id: emptyLibraryCard
        objectName: "emptyLibraryCard"
        anchors.centerIn: parent
        anchors.verticalCenterOffset: root.topContentInset / 2
        visible: LibraryViewModel.totalCount === 0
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
                    onClicked: addGameMenu.openAt(emptyAddGameButton, 0, emptyAddGameButton.height)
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
        visible: LibraryViewModel.totalCount > 0 && LibraryViewModel.filteredCount === 0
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

    GameInspector {
        id: inspectorDrawer
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        dialogBackground: root.dialogBackground
        overlayParent: root.overlayParent
        topOffset: root.topContentInset > 0 ? root.topContentInset : Theme.floatInset
        selectedGame: LibraryViewModel.selectedGame
        onExportRequested: function(gameName) {
            root._exportFromInspector = true
            root._pendingExportGame = gameName
            exportFileDialog.currentFile = gameName + ".json"
            exportFileDialog.open()
        }
        onDeleteRequested: function(gameName) {
            root._pendingDeleteName = gameName
            deleteConfirmDialog.open()
        }
    }

    // 跨区域拖拽缩略封面代理（SpringValue 驱动拖起缩放、飞入文件夹与无效区弹回）
    Item {
        id: dragOverlayProxy
        objectName: "gameDragProxy"
        parent: root.overlayParent ? root.overlayParent : root
        z: 999
        width: Theme.space3xl * 2.5
        height: Math.round(width * 1.4)
        visible: dragging || proxyOpacity.value > 0.01
        x: proxyX.value
        y: proxyY.value
        scale: proxyScale.value
        opacity: proxyOpacity.value

        property string gameName: ""
        property url coverUrl: ""
        property string initialChar: ""
        property bool dragging: false
        property bool _dropAccepted: false
        property real _originX: 0
        property real _originY: 0

        Drag.active: dragging
        Drag.keys: ["vnmanager/game"]
        Drag.hotSpot.x: width / 2
        Drag.hotSpot.y: height / 2

        SpringValue {
            id: proxyX
            preset: Motion.momentum
            value: 0
            target: 0
        }

        SpringValue {
            id: proxyY
            preset: Motion.momentum
            value: 0
            target: 0
        }

        SpringValue {
            id: proxyScale
            preset: Motion.quick
            value: 1.0
            target: 1.0
        }

        SpringValue {
            id: proxyOpacity
            preset: Motion.fade
            value: 0.0
            target: 0.0
        }

        function beginDrag(name, cover, startX, startY, originX, originY) {
            gameName = name
            coverUrl = cover
            initialChar = name.length > 0 ? name.charAt(0).toUpperCase() : "?"
            _originX = originX
            _originY = originY
            _dropAccepted = false
            dragging = true
            proxyX.jump(startX - width / 2)
            proxyY.jump(startY - height / 2)
            proxyScale.jump(1.0)
            proxyScale.target = Motion.reduceMotion ? 1.0 : 1.04
            proxyOpacity.jump(0.85)
            proxyOpacity.target = 1.0
        }

        function moveDrag(px, py) {
            proxyX.jump(px - width / 2)
            proxyY.jump(py - height / 2)
        }

        function acceptDropAt(centerX, centerY) {
            _dropAccepted = true
            dragging = false
            if (Motion.reduceMotion) {
                proxyOpacity.target = 0.0
            } else {
                proxyX.preset = Motion.quick
                proxyY.preset = Motion.quick
                proxyX.target = centerX - width / 2
                proxyY.target = centerY - height / 2
                proxyScale.target = 0.25
                proxyOpacity.target = 0.0
            }
        }

        function endDrag() {
            if (!dragging)
                return
            Drag.drop()
            if (!_dropAccepted) {
                dragging = false
                if (Motion.reduceMotion) {
                    proxyOpacity.target = 0.0
                } else {
                    proxyX.preset = Motion.momentum
                    proxyY.preset = Motion.momentum
                    proxyX.target = _originX - width / 2
                    proxyY.target = _originY - height / 2
                    proxyScale.target = 1.0
                    proxyOpacity.target = 0.0
                }
            }
        }

        Rectangle {
            id: proxyCardBg
            anchors.fill: parent
            radius: Theme.radiusCard
            color: Theme.contentBackground
            border.width: Theme.focusRingWidth
            border.color: Theme.accent
            clip: true

            Text {
                anchors.centerIn: parent
                visible: proxyCoverImg.status !== Image.Ready
                text: dragOverlayProxy.initialChar
                font: Theme.largeTitle
                color: Theme.secondaryLabel
            }

            Image {
                id: proxyCoverImg
                anchors.fill: parent
                source: dragOverlayProxy.coverUrl
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                visible: status === Image.Ready
            }
        }

        MultiEffect {
            source: proxyCardBg
            anchors.fill: proxyCardBg
            visible: !Theme.reduceTransparency
            shadowEnabled: true
            shadowColor: Theme.cardShadow
            shadowBlur: 0.4
            shadowVerticalOffset: Theme.spaceXs
        }
    }

    Component {
        id: folderMenuItemFactory
        LMenuItem {
            property string folderId: ""
            checkable: true
            onTriggered: LibraryViewModel.toggleGameFolder(root._menuGameName, folderId)
        }
    }

    // 游戏右键菜单（严格对照旧 GameListItem.contextMenuEvent 顺序）
    LAddGameMenu {
        id: addGameMenu
        sourceItem: root.backdropSource
    }

    LMenu {
        id: gameMenu
        objectName: "gameContextMenu"
        sourceItem: root.backdropSource

        LMenuItem {
            objectName: "menuRunStopItem"
            iconName: root._menuState.isRunning ? "square" : "play"
            text: root._menuState.isRunning ? qsTr("Stop Game") : qsTr("Run Game")
            onTriggered: LibraryViewModel.toggleRun(root._menuGameName)
        }

        LMenuItem {
            visible: Boolean(root._menuState.texthookerEnabled)
            height: visible ? implicitHeight : 0
            text: qsTr("Open texthooker")
            onTriggered: LibraryViewModel.openTexthooker(root._menuGameName)
        }

        LMenuItem {
            iconName: "terminal"
            text: qsTr("Show Logs")
            onTriggered: LibraryViewModel.openLogs(root._menuGameName)
        }

        LMenuItem {
            iconName: "pencil"
            text: qsTr("Edit...")
            onTriggered: {
                LibraryViewModel.selectedName = root._menuGameName
                GameEditor.load(root._menuGameName)
                inspectorDrawer.open()
            }
        }

        LMenuItem {
            visible: Boolean(root._menuState.advancedSupported)
            height: visible ? implicitHeight : 0
            iconName: "sliders-horizontal"
            text: qsTr("Advanced Settings")
            onTriggered: {
                LibraryViewModel.selectedName = root._menuGameName
                GameEditor.load(root._menuGameName)
                GameEditor.openAdvanced()
                inspectorDrawer.open()
            }
        }

        LMenuItem {
            iconName: "image"
            text: qsTr("Manage Images")
            onTriggered: {
                LibraryViewModel.selectedName = root._menuGameName
                GameEditor.load(root._menuGameName)
                GameEditor.openImages()
                inspectorDrawer.open()
            }
        }

        LMenuItem {
            iconName: "folder"
            text: qsTr("Browse Files")
            onTriggered: LibraryViewModel.browseFiles(root._menuGameName)
        }

        LMenuItem {
            iconName: "refresh-cw"
            text: qsTr("Refresh List")
            onTriggered: LibraryViewModel.refresh()
        }

        LMenuItem {
            objectName: "menuRematchItem"
            iconName: "search"
            text: qsTr("Rematch")
            onTriggered: LibraryViewModel.rematch(root._menuGameName)
        }

        LMenu {
            id: statusSubMenu
            objectName: "statusSubMenu"
            title: qsTr("Play Status")
            sourceItem: root.backdropSource

            LMenuItem {
                objectName: "menuStatusNotStartedItem"
                checkable: true
                checked: String(root._menuState.status || "not_started") === "not_started"
                text: qsTr("Not Started")
                onTriggered: LibraryViewModel.setGameStatus(root._menuGameName, "not_started")
            }

            LMenuItem {
                objectName: "menuStatusPlayingItem"
                checkable: true
                checked: String(root._menuState.status || "not_started") === "playing"
                text: qsTr("Playing")
                onTriggered: LibraryViewModel.setGameStatus(root._menuGameName, "playing")
            }

            LMenuItem {
                objectName: "menuStatusCompletedItem"
                checkable: true
                checked: String(root._menuState.status || "not_started") === "completed"
                text: qsTr("Completed")
                onTriggered: LibraryViewModel.setGameStatus(root._menuGameName, "completed")
            }

            LMenuItem {
                objectName: "menuStatusOnHoldItem"
                checkable: true
                checked: String(root._menuState.status || "not_started") === "on_hold"
                text: qsTr("On Hold")
                onTriggered: LibraryViewModel.setGameStatus(root._menuGameName, "on_hold")
            }
        }

        LMenu {
            id: folderSubMenu
            objectName: "foldersSubMenu"
            title: qsTr("Add to Folder")
            sourceItem: root.backdropSource

            LMenuSeparator {
                visible: (root._menuState.allFolders || []).length > 0
                height: visible ? implicitHeight : 0
            }

            LMenuItem {
                objectName: "menuNewFolderItem"
                text: qsTr("New Folder...")
                onTriggered: {
                    root._pendingFolderGame = root._menuGameName
                    newFolderInput.text = ""
                    addFolderSheet.open()
                    newFolderInput.forceActiveFocus()
                }
            }
        }

        LMenuSeparator {}

        LMenu {
            id: wineSubMenu
            title: qsTr("Wine Features")
            sourceItem: root.backdropSource

            LMenuItem {
                text: qsTr("Open Regedit")
                onTriggered: LibraryViewModel.runWineTool(root._menuGameName, "regedit")
            }
            LMenuItem {
                text: qsTr("Open Winecfg")
                onTriggered: LibraryViewModel.runWineTool(root._menuGameName, "winecfg")
            }
            LMenuItem {
                text: qsTr("Open Winefile")
                onTriggered: LibraryViewModel.runWineTool(root._menuGameName, "winefile")
            }
            LMenuItem {
                text: qsTr("Open windows cmd")
                onTriggered: LibraryViewModel.runWineTool(root._menuGameName, "wineconsole")
            }
            LMenuItem {
                iconName: "terminal"
                text: qsTr("Open Bash Terminal")
                onTriggered: LibraryViewModel.openBash(root._menuGameName)
            }
        }

        LMenuSeparator {
            visible: Boolean(root._menuState.isWine)
            height: visible ? implicitHeight : 0
        }

        LMenuItem {
            iconName: "monitor"
            text: qsTr("Desktop Shortcut")
            onTriggered: LibraryViewModel.addDesktopShortcut(root._menuGameName, "")
        }

        LMenuItem {
            visible: Boolean(root._menuState.steamSupported)
            height: visible ? implicitHeight : 0
            iconName: "gamepad"
            text: qsTr("Steam Shortcut")
            onTriggered: LibraryViewModel.addSteamShortcut(root._menuGameName)
        }

        LMenuSeparator {}

        LMenuItem {
            iconName: "upload"
            text: qsTr("Export")
            onTriggered: {
                root._pendingExportGame = root._menuGameName
                exportFileDialog.currentFile = root._menuGameName + ".json"
                exportFileDialog.open()
            }
        }

        LMenuItem {
            iconName: "copy"
            text: qsTr("Duplicate")
            onTriggered: LibraryViewModel.duplicate(root._menuGameName)
        }

        LMenuItem {
            objectName: "menuDeleteItem"
            iconName: "trash-2"
            destructive: true
            text: qsTr("Delete")
            onTriggered: {
                root._pendingDeleteName = root._menuGameName
                deleteConfirmDialog.open()
            }
        }
    }

    // 删除确认弹窗
    LDialog {
        id: deleteConfirmDialog
        objectName: "deleteConfirmDialog"
        parent: root.overlayParent ? root.overlayParent : root
        backgroundItem: root.dialogBackground
        sourceItem: root.backdropSource
        implicitWidth: Math.max(Theme.space3xl * 12, deleteBtns.implicitWidth + leftPadding + rightPadding)
        title: qsTr("Confirm Deletion")

        ColumnLayout {
            width: deleteConfirmDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Are you sure you want to delete '%1'?").arg(root._pendingDeleteName)
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            RowLayout {
                id: deleteBtns
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                Item { Layout.fillWidth: true }

                LButton {
                    objectName: "cancelDeleteButton"
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: deleteConfirmDialog.reject()
                }

                LButton {
                    objectName: "confirmDeleteButton"
                    variant: "prominent"
                    destructive: true
                    text: qsTr("Delete")
                    onClicked: {
                        deleteConfirmDialog.accept()
                        LibraryViewModel.delete(root._pendingDeleteName)
                    }
                }
            }
        }
    }

    // 新增文件夹面板
    LSheet {
        id: addFolderSheet
        objectName: "addFolderSheet"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        title: qsTr("New Folder")

        LFormSection {
            Layout.fillWidth: true
            LFormRow {
                label: qsTr("Folder")
                LTextField {
                    id: newFolderInput
                    objectName: "addFolderInput"
                    placeholderText: qsTr("Enter folder name...")
                    onAccepted: if (acceptFolderBtn.enabled) acceptFolderBtn.clicked()
                }
            }
        }

        footerData: [
            Item { Layout.fillWidth: true },
            LButton {
                variant: "bordered"
                text: qsTr("Cancel")
                onClicked: addFolderSheet.close()
            },
            LButton {
                id: acceptFolderBtn
                objectName: "addFolderAcceptButton"
                variant: "prominent"
                text: qsTr("Accept")
                enabled: newFolderInput.text.trim() !== ""
                onClicked: {
                    var name = newFolderInput.text.trim()
                    var fid = LibraryViewModel.createFolder(name)
                    if (fid !== "") {
                        if (root._pendingFolderGame !== "")
                            LibraryViewModel.addGameToFolder(root._pendingFolderGame, fid)
                        addFolderSheet.close()
                    }
                }
            }
        ]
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
        backgroundItem: root.dialogBackground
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
        backgroundItem: root.dialogBackground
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
        backgroundItem: root.dialogBackground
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
        backgroundItem: root.dialogBackground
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
        backgroundItem: root.dialogBackground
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
        id: exportFileDialog
        title: qsTr("Export Game")
        fileMode: FileDialog.SaveFile
        nameFilters: [qsTr("JSON Files (*.json)")]
        onAccepted: {
            if (root._exportFromInspector) {
                root._exportFromInspector = false
                GameEditor.exportTo(selectedFile.toString())
            } else {
                LibraryViewModel.exportTo(root._pendingExportGame, selectedFile.toString())
            }
        }
    }

    FileDialog {
        id: shortcutFileDialog
        title: qsTr("Save shortcut as")
        fileMode: FileDialog.SaveFile
        nameFilters: [qsTr("Desktop Entry (*.desktop)")]
        onAccepted: LibraryViewModel.addDesktopShortcut(root._pendingShortcutGame, selectedFile.toString())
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
            root._pendingShortcutGame = name
            shortcutFileDialog.currentFile = "file://" + defaultPath
            shortcutFileDialog.open()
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
