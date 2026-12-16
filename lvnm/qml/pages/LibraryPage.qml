import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import lvnm.app 1.0

// 游戏库页面：封面网格、标签分段、右键菜单、只读检查器与启动前同步/冲突弹框
Item {
    id: root

    property var navModel: NavigationModel
    property Item backdropSource: null
    property Item dialogBackground: null
    property Item overlayParent: null
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm

    readonly property int _minCellWidth: Theme.space3xl * 5 + Theme.spaceLg
    readonly property int _cardAspectH: Math.round((_minCellWidth - Theme.spaceMd) * 1.5)
    readonly property int _cellHeight: _cardAspectH + Theme.space3xl + Theme.spaceXl

    property string _menuGameName: ""
    property var _menuState: ({})
    property string _sectionMenuLabel: ""
    property bool _sectionCanMoveUp: false
    property bool _sectionCanMoveDown: false
    property string _pendingDeleteName: ""
    property string _pendingLabelGame: ""
    property string _pendingExportGame: ""
    property string _pendingShortcutGame: ""
    property string _pendingFailureId: ""
    property string _pendingFailureMessage: ""
    property string _pendingConflictId: ""
    property string _pendingConflictGame: ""
    property string _pendingConflictBody: ""
    property string _syncStepText: ""
    property string _errorTitle: ""
    property string _errorMessage: ""

    function openRunInPrefix() {
        runExePathField.text = ""
        runInPrefixSheet.open()
    }

    function openGameContextMenu(name, anchorItem, mx, my) {
        _menuGameName = name
        _menuState = LibraryViewModel.menuStateFor(name)
        _rebuildLabelSubmenu()
        _syncWineSubmenu()
        gameMenu.popup(anchorItem, mx, my)
    }

    function _rebuildLabelSubmenu() {
        while (labelSubMenu.count > 2) {
            var oldItem = labelSubMenu.takeItem(0)
            if (oldItem)
                oldItem.destroy()
        }
        var labels = _menuState.labels || []
        var cur = _menuState.currentLabel || ""
        for (var i = 0; i < labels.length; i++) {
            var lbl = String(labels[i])
            // 传入 null 父对象再交给 insertItem 接管，避免未挂入场景的 QML 警告
            var created = labelMenuItemFactory.createObject(null, {
                text: lbl,
                checked: lbl === cur,
                labelValue: lbl
            })
            labelSubMenu.insertItem(i, created)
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

    function _formatAge(mtimeSec) {
        var delta = (Date.now() / 1000.0) - Number(mtimeSec)
        if (delta < 60)
            return qsTr("just now")
        var minutes = delta / 60.0
        if (minutes < 60)
            return qsTr("%1 min ago").arg(Math.floor(minutes))
        var hours = minutes / 60.0
        if (hours < 24)
            return qsTr("%1 hr ago").arg(hours.toFixed(1))
        return qsTr("%1 days ago").arg((hours / 24.0).toFixed(1))
    }

    function _formatConflictBody(gameName, conflicts) {
        var maxShown = 8
        var lines = []
        var limit = Math.min(conflicts.length, maxShown)
        for (var i = 0; i < limit; i++) {
            var c = conflicts[i]
            lines.push(
                qsTr("%1  (this device: %2, cloud: %3)")
                    .arg(String(c.rel_path || ""))
                    .arg(_formatAge(c.local_mtime || 0))
                    .arg(_formatAge(c.remote_mtime || 0))
            )
        }
        if (conflicts.length > maxShown)
            lines.push(qsTr("...and %1 more").arg(conflicts.length - maxShown))
        return qsTr(
            "'%1' has save file(s) that look newer than what's on Google Drive, " +
            "but this device has never synced them before:\n\n%2\n\n" +
            "This can mean real new progress on this device, or just a freshly-created save. " +
            "Which version do you want to keep?"
        ).arg(gameName).arg(lines.join("\n"))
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
                cursorShape: Qt.PointingHandCursor
                onClicked: function(mouse) {
                    LibraryViewModel.selectedName = cellRoot.name
                    if (mouse.button === Qt.RightButton) {
                        root.openGameContextMenu(cellRoot.name, cardFrame, mouse.x, mouse.y)
                    } else {
                        inspectorDrawer.open()
                    }
                }
                onDoubleClicked: function(mouse) {
                    if (mouse.button === Qt.LeftButton)
                        LibraryViewModel.launch(cellRoot.name)
                }
            }
        }
    }

    // 1. 分段封面网格（全部游戏且配置了自定义标签时显示）
    ListView {
        id: sectionsListView
        objectName: "sectionsListView"
        anchors.fill: parent
        visible: LibraryViewModel.showSections && LibraryViewModel.filteredCount > 0
        clip: true
        spacing: Theme.spaceLg
        model: LibraryViewModel.sectionsModel
        ScrollBar.vertical: LScrollBar {}
        onOriginYChanged: if (atYBeginning) contentY = originY

        header: Item {
            width: 1
            height: root.topContentInset
        }

        footer: Item {
            width: 1
            height: Theme.contentInset
        }

        delegate: ColumnLayout {
            id: sectionBlock

            required property string label
            required property string title
            required property bool expanded
            required property bool canMoveUp
            required property bool canMoveDown
            required property int count
            required property var gamesModel

            readonly property int columns: Math.max(1, Math.floor(width / root._minCellWidth))
            readonly property int gridCellW: Math.floor(width / columns)

            width: ListView.view ? (ListView.view.width - Theme.contentInset * 2) : 0
            x: Theme.contentInset
            spacing: Theme.spaceSm

            Item {
                Layout.fillWidth: true
                height: Theme.controlHeightMd

                RowLayout {
                    anchors.fill: parent
                    spacing: Theme.spaceSm

                    LIcon {
                        name: sectionBlock.expanded ? "chevron-down" : "chevron-right"
                        size: Theme.iconSm
                        color: Theme.secondaryLabel
                    }

                    Text {
                        text: sectionBlock.title
                        font: Theme.title3
                        color: Theme.label
                        elide: Text.ElideRight
                    }

                    LBadge {
                        text: String(sectionBlock.count)
                        variant: "neutral"
                        numeric: true
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        height: Theme.borderWidth
                        color: Theme.separator
                    }
                }

                MouseArea {
                    anchors.fill: parent
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    cursorShape: Qt.PointingHandCursor
                    onClicked: function(mouse) {
                        if (mouse.button === Qt.RightButton) {
                            if (sectionBlock.label === "")
                                return
                            root._sectionMenuLabel = sectionBlock.label
                            root._sectionCanMoveUp = sectionBlock.canMoveUp
                            root._sectionCanMoveDown = sectionBlock.canMoveDown
                            sectionMenu.popup(sectionBlock, mouse.x, mouse.y)
                        } else {
                            LibraryViewModel.toggleSection(sectionBlock.label, !sectionBlock.expanded)
                        }
                    }
                }
            }

            GridView {
                id: sectionGrid
                Layout.fillWidth: true
                interactive: false
                visible: sectionBlock.expanded && count > 0
                model: sectionBlock.gamesModel
                cellWidth: sectionBlock.gridCellW
                cellHeight: root._cellHeight
                Layout.preferredHeight: visible ? (Math.ceil(count / sectionBlock.columns) * cellHeight) : 0
                delegate: GameCoverCard {
                    width: sectionGrid.cellWidth
                    height: sectionGrid.cellHeight
                }
            }
        }
    }

    // 2. 平铺封面网格（无标签或已选中单个标签筛选时显示）
    GridView {
        id: flatGridView
        objectName: "flatGridView"
        anchors.fill: parent
        anchors.leftMargin: Theme.contentInset
        anchors.rightMargin: Theme.contentInset
        visible: !LibraryViewModel.showSections && LibraryViewModel.filteredCount > 0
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
            height: Theme.contentInset
        }

        delegate: GameCoverCard {
            width: flatGridView.cellWidth
            height: flatGridView.cellHeight
        }
    }

    // 3. 空状态：库中尚无游戏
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
                    variant: "bordered"
                    iconName: "download"
                    text: qsTr("Import")
                    onClicked: LibraryViewModel.openLegacyImport()
                }

                LButton {
                    variant: "prominent"
                    iconName: "plus"
                    text: qsTr("Add Game")
                    onClicked: LibraryViewModel.openLegacyAddGame()
                }
            }
        }
    }

    // 4. 空状态：搜索或标签筛选无结果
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
                text: qsTr("Try a different search keyword or switch the label filter.")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }
        }
    }

    // 只读游戏检查器（P4.3 再接入编辑表单）
    LDrawer {
        id: inspectorDrawer
        objectName: "inspectorDrawer"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        topOffset: root.topContentInset > 0 ? root.topContentInset : Theme.floatInset
        readonly property var game: LibraryViewModel.selectedGame
        title: game.name || ""

        ColumnLayout {
            anchors.fill: parent
            spacing: Theme.spaceLg
            visible: Boolean(inspectorDrawer.game && inspectorDrawer.game.name)

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                Rectangle {
                    width: Theme.space3xl * 3 + Theme.spaceLg
                    height: Math.round(width * 1.5)
                    radius: Theme.radiusCard
                    color: Theme.secondaryFill
                    clip: true

                    Text {
                        anchors.centerIn: parent
                        visible: inspectorCoverImg.status !== Image.Ready
                        text: inspectorDrawer.game.name
                            ? String(inspectorDrawer.game.name).charAt(0).toUpperCase()
                            : "?"
                        font: Theme.largeTitle
                        color: Theme.secondaryLabel
                    }

                    Image {
                        id: inspectorCoverImg
                        anchors.fill: parent
                        source: inspectorDrawer.game.coverUrl || ""
                        fillMode: Image.PreserveAspectCrop
                        asynchronous: true
                        sourceSize: Qt.size(240, 360)
                        visible: status === Image.Ready
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignTop
                    spacing: Theme.spaceSm

                    Text {
                        Layout.fillWidth: true
                        text: inspectorDrawer.game.name || ""
                        font: Theme.title2
                        color: Theme.label
                        wrapMode: Text.WordWrap
                    }

                    RowLayout {
                        spacing: Theme.spaceXs
                        LBadge {
                            text: inspectorDrawer.game.prefix || ""
                            variant: "accent"
                            visible: Boolean(inspectorDrawer.game.prefix)
                        }
                        LBadge {
                            text: qsTr("Running")
                            variant: "success"
                            visible: Boolean(inspectorDrawer.game.isRunning)
                        }
                    }

                    LButton {
                        objectName: "inspectorRunButton"
                        Layout.fillWidth: true
                        Layout.topMargin: Theme.spaceSm
                        variant: "prominent"
                        destructive: Boolean(inspectorDrawer.game.isRunning)
                        iconName: inspectorDrawer.game.isRunning ? "square" : "play"
                        text: inspectorDrawer.game.isRunning ? qsTr("Stop Game") : qsTr("Start Game")
                        onClicked: LibraryViewModel.toggleRun(inspectorDrawer.game.name)
                    }
                }
            }

            LFormSection {
                Layout.fillWidth: true
                title: qsTr("Details")

                LFormRow {
                    label: qsTr("Prefix")
                    Text {
                        text: inspectorDrawer.game.prefix || "-"
                        font: Theme.body
                        color: Theme.secondaryLabel
                    }
                }

                LFormRow {
                    label: qsTr("Total Playtime")
                    Text {
                        text: inspectorDrawer.game.playtimeText || qsTr("None")
                        font: Theme.numeric
                        color: Theme.label
                    }
                }

                LFormRow {
                    label: qsTr("Last Played")
                    Text {
                        text: inspectorDrawer.game.lastPlayedText || qsTr("Never")
                        font: Theme.body
                        color: Theme.secondaryLabel
                    }
                }
            }

            LFormSection {
                Layout.fillWidth: true
                visible: Boolean(inspectorDrawer.game.trackingActive)
                title: qsTr("Time Tracking")

                LFormRow {
                    label: qsTr("Session Length:")
                    Text {
                        text: inspectorDrawer.game.sessionLength || "00:00:00"
                        font: Theme.numeric
                        color: Theme.label
                    }
                }

                LFormRow {
                    label: qsTr("Session Playtime:")
                    Text {
                        text: inspectorDrawer.game.sessionPlaytime || "00:00:00"
                        font: Theme.numeric
                        color: Theme.label
                    }
                }

                LFormRow {
                    label: qsTr("Total Playtime:")
                    Text {
                        text: inspectorDrawer.game.sessionTotalPlaytime || "00:00:00"
                        font: Theme.numeric
                        color: Theme.accent
                    }
                }
            }

            Item { Layout.fillHeight: true }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                LButton {
                    objectName: "inspectorEditButton"
                    Layout.fillWidth: true
                    variant: "bordered"
                    iconName: "pencil"
                    text: qsTr("Edit...")
                    onClicked: LibraryViewModel.openLegacyEditor(inspectorDrawer.game.name)
                }

                LButton {
                    variant: "plain"
                    text: qsTr("Close")
                    onClicked: inspectorDrawer.close()
                }
            }
        }
    }

    Component {
        id: labelMenuItemFactory
        LMenuItem {
            property string labelValue: ""
            checkable: true
            onTriggered: LibraryViewModel.setGameLabel(root._menuGameName, labelValue)
        }
    }

    // 游戏右键菜单（严格对照旧 GameListItem.contextMenuEvent 顺序）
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
            onTriggered: LibraryViewModel.showLegacyLogs(root._menuGameName)
        }

        LMenuItem {
            iconName: "pencil"
            text: qsTr("Edit...")
            onTriggered: LibraryViewModel.openLegacyEditor(root._menuGameName)
        }

        LMenuItem {
            visible: Boolean(root._menuState.advancedSupported)
            height: visible ? implicitHeight : 0
            iconName: "sliders-horizontal"
            text: qsTr("Advanced Settings")
            onTriggered: LibraryViewModel.openLegacyAdvanced(root._menuGameName)
        }

        LMenuItem {
            iconName: "image"
            text: qsTr("Manage Images")
            onTriggered: LibraryViewModel.openLegacyImages(root._menuGameName)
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

        LMenu {
            id: labelSubMenu
            title: qsTr("Label")
            sourceItem: root.backdropSource

            LMenuSeparator {}

            LMenuItem {
                iconName: "plus"
                text: qsTr("Add new label...")
                onTriggered: {
                    root._pendingLabelGame = root._menuGameName
                    newLabelInput.text = ""
                    addLabelSheet.open()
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

    // 标签分段右键菜单
    LMenu {
        id: sectionMenu
        objectName: "sectionContextMenu"
        sourceItem: root.backdropSource

        LMenuItem {
            text: qsTr("Move Up")
            enabled: root._sectionCanMoveUp
            onTriggered: LibraryViewModel.moveLabel(root._sectionMenuLabel, -1)
        }

        LMenuItem {
            text: qsTr("Move Down")
            enabled: root._sectionCanMoveDown
            onTriggered: LibraryViewModel.moveLabel(root._sectionMenuLabel, 1)
        }

        LMenuSeparator {}

        LMenuItem {
            destructive: true
            iconName: "trash-2"
            text: qsTr("Delete Label: %1").arg(root._sectionMenuLabel)
            onTriggered: LibraryViewModel.deleteLabel(root._sectionMenuLabel)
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

    // 新增标签面板
    LSheet {
        id: addLabelSheet
        objectName: "addLabelSheet"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        title: qsTr("Add New Label")

        LFormSection {
            Layout.fillWidth: true
            LFormRow {
                label: qsTr("Label")
                LTextField {
                    id: newLabelInput
                    placeholderText: qsTr("Enter label name...")
                    onAccepted: acceptLabelBtn.clicked()
                }
            }
        }

        footerData: [
            Item { Layout.fillWidth: true },
            LButton {
                variant: "bordered"
                text: qsTr("Cancel")
                onClicked: addLabelSheet.close()
            },
            LButton {
                id: acceptLabelBtn
                variant: "prominent"
                text: qsTr("Accept")
                onClicked: {
                    var name = newLabelInput.text.trim()
                    if (LibraryViewModel.addLabel(name)) {
                        if (root._pendingLabelGame !== "")
                            LibraryViewModel.setGameLabel(root._pendingLabelGame, name)
                        addLabelSheet.close()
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

    // 存档冲突决策弹窗（四个按钮与 savedata_conflict_prompt 一致）
    LDialog {
        id: savedataConflictDialog
        objectName: "savedataConflictDialog"
        parent: root.overlayParent ? root.overlayParent : root
        backgroundItem: root.dialogBackground
        sourceItem: root.backdropSource
        closePolicy: Popup.NoAutoClose
        implicitWidth: Math.max(Theme.space3xl * 16, conflictBtns.implicitWidth + leftPadding + rightPadding)
        title: qsTr("Save Conflict Detected")

        ColumnLayout {
            width: savedataConflictDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: root._pendingConflictBody
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            Flow {
                id: conflictBtns
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                LButton {
                    variant: "prominent"
                    text: qsTr("Keep This Device's Save")
                    onClicked: {
                        savedataConflictDialog.close()
                        LibraryViewModel.answerConflict(root._pendingConflictId, "prefer_local")
                    }
                }

                LButton {
                    variant: "bordered"
                    destructive: true
                    text: qsTr("Keep Cloud Save")
                    onClicked: {
                        savedataConflictDialog.close()
                        LibraryViewModel.answerConflict(root._pendingConflictId, "prefer_remote")
                    }
                }

                LButton {
                    variant: "bordered"
                    text: qsTr("Sync Without These")
                    onClicked: {
                        savedataConflictDialog.close()
                        LibraryViewModel.answerConflict(root._pendingConflictId, "defer")
                    }
                }

                LButton {
                    variant: "plain"
                    text: qsTr("Cancel")
                    onClicked: {
                        savedataConflictDialog.close()
                        LibraryViewModel.answerConflict(root._pendingConflictId, "cancel")
                    }
                }
            }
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

    // 通用错误提示框
    LDialog {
        id: libraryErrorDialog
        objectName: "libraryErrorDialog"
        parent: root.overlayParent ? root.overlayParent : root
        backgroundItem: root.dialogBackground
        sourceItem: root.backdropSource
        implicitWidth: Theme.space3xl * 12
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
                Item { Layout.fillWidth: true }
                LButton {
                    variant: "prominent"
                    text: qsTr("OK")
                    onClicked: libraryErrorDialog.accept()
                }
            }
        }
    }

    FileDialog {
        id: exportFileDialog
        title: qsTr("Export Game")
        fileMode: FileDialog.SaveFile
        nameFilters: [qsTr("JSON Files (*.json)")]
        onAccepted: LibraryViewModel.exportTo(root._pendingExportGame, selectedFile.toString())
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

        function onConflictPrompt(requestId, gameName, conflicts) {
            root._pendingConflictId = requestId
            root._pendingConflictGame = gameName
            root._pendingConflictBody = root._formatConflictBody(gameName, conflicts || [])
            savedataConflictDialog.open()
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
}
