import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import vnmanager.app 1.0

// 共用游戏右键菜单及其依赖弹窗（删除确认、新建收藏夹、导出与桌面快捷方式）
Item {
    id: root

    property Item backdropSource: null
    property Item overlayParent: null
    property bool showRemoveFromCollection: false
    property string collectionId: ""

    property string _menuGameName: ""
    property var _menuState: ({})
    property string _pendingDeleteName: ""
    property string _pendingFolderGame: ""
    property string _pendingExportGame: ""
    property bool _exportFromInspector: false
    property string _pendingShortcutGame: ""

    readonly property bool hasOpenPopup: (
        gameMenu.visible
        || deleteConfirmDialog.visible
        || addFolderSheet.visible
        || exportFileDialog.visible
        || shortcutFileDialog.visible
    )

    signal editRequested(string gameName)
    signal advancedRequested(string gameName)
    signal imagesRequested(string gameName)
    signal removeFromCollectionRequested(string collectionId, string gameName)

    function openForGame(name, anchorItem, mx, my) {
        _menuGameName = name
        _menuState = LibraryViewModel.menuStateFor(name)
        _rebuildFolderSubmenu()
        _syncWineSubmenu()
        gameMenu.openAt(anchorItem, mx, my)
    }

    function openExport(name, fromInspector) {
        _exportFromInspector = Boolean(fromInspector)
        _pendingExportGame = name
        exportFileDialog.currentFile = name + ".json"
        exportFileDialog.open()
    }

    function openShortcutSave(name, defaultPath) {
        _pendingShortcutGame = name
        shortcutFileDialog.currentFile = "file://" + defaultPath
        shortcutFileDialog.open()
    }

    Connections {
        target: LibraryViewModel

        function onGameDeleted(name) {
            if (deleteConfirmDialog.opened && root._pendingDeleteName === name) {
                deleteDialogSlide.finish()
                deleteConfirmDialog.accept()
            }
        }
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

    Component {
        id: folderMenuItemFactory
        LMenuItem {
            property string folderId: ""
            checkable: true
            onTriggered: LibraryViewModel.toggleGameFolder(root._menuGameName, folderId)
        }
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
            onTriggered: root.editRequested(root._menuGameName)
        }

        LMenuItem {
            visible: Boolean(root._menuState.advancedSupported)
            height: visible ? implicitHeight : 0
            iconName: "sliders-horizontal"
            text: qsTr("Advanced Settings")
            onTriggered: root.advancedRequested(root._menuGameName)
        }

        LMenuItem {
            iconName: "image"
            text: qsTr("Manage Images")
            onTriggered: root.imagesRequested(root._menuGameName)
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

        LMenuItem {
            objectName: "menuFavoriteItem"
            iconName: "heart"
            text: Boolean(root._menuState.isFavorite)
                ? qsTr("Remove from Favorites")
                : qsTr("Add to Favorites")
            onTriggered: Collections.toggleFavorite(root._menuGameName)
        }

        LMenu {
            id: folderSubMenu
            objectName: "foldersSubMenu"
            title: qsTr("Add to Collection")
            sourceItem: root.backdropSource

            LMenuSeparator {
                visible: (root._menuState.allFolders || []).length > 0
                height: visible ? implicitHeight : 0
            }

            LMenuItem {
                objectName: "menuNewFolderItem"
                text: qsTr("New Collection...")
                onTriggered: {
                    root._pendingFolderGame = root._menuGameName
                    newFolderInput.text = ""
                    addFolderSheet.open()
                    newFolderInput.forceActiveFocus()
                }
            }
        }

        LMenuItem {
            objectName: "menuRemoveFromCollectionItem"
            visible: root.showRemoveFromCollection && root.collectionId !== "" && root.collectionId !== "favorites"
            height: visible ? implicitHeight : 0
            iconName: "x"
            text: qsTr("Remove from Collection")
            onTriggered: root.removeFromCollectionRequested(root.collectionId, root._menuGameName)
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
            onTriggered: root.openExport(root._menuGameName, false)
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
                deleteDialogSlide.reset()
                deleteConfirmDialog.open()
            }
        }
    }

    // 删除确认弹窗（滑动确认不可撤销操作）
    LDialog {
        id: deleteConfirmDialog
        objectName: "deleteConfirmDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Math.max(Theme.space3xl * 12, Theme.slideConfirmWidth + leftPadding + rightPadding)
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

            LSlideToConfirm {
                id: deleteDialogSlide
                objectName: "confirmDeleteButton"
                Layout.fillWidth: true
                text: qsTr("Slide to delete")
                busyText: qsTr("Deleting...")
                doneText: qsTr("Deleted")
                destructive: true
                sourceItem: root.backdropSource
                onConfirmed: LibraryViewModel.delete(root._pendingDeleteName)
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                Item { Layout.fillWidth: true }

                LButton {
                    objectName: "cancelDeleteButton"
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: deleteConfirmDialog.reject()
                }
            }
        }
    }

    // 新增收藏夹面板
    LSheet {
        id: addFolderSheet
        objectName: "addFolderSheet"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        title: qsTr("New Collection")

        LFormSection {
            Layout.fillWidth: true
            LFormRow {
                label: qsTr("Collection")
                LTextField {
                    id: newFolderInput
                    objectName: "addFolderInput"
                    placeholderText: qsTr("Enter collection name...")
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
}
