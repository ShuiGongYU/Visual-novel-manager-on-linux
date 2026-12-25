import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "statistics"
import "../dialogs"

// 游玩统计页：总览 / 画像 / 单游戏下钻三视图，悬浮切换条置于本页顶层
Item {
    id: root

    property var navModel: NavigationModel
    property Item backdropSource: null
    property Item overlayParent: null
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
    property int bottomContentInset: Theme.dockHeight + Theme.floatInset * 3

    property string _errorTitle: ""
    property string _errorMessage: ""

    readonly property var _rangeOptions: Stats.rangeOptions
    readonly property bool _isProfile: Stats.viewMode === "profile"
    readonly property int _contentWidth: Math.min(width - Theme.contentInset * 2, Theme.detailContentMaxWidth)
    readonly property int _contentX: Math.max(Theme.contentInset, Math.round((width - _contentWidth) / 2))
    readonly property Item _activeScroll: root._isProfile ? profileView.scrollItem : overviewView.scrollItem

    readonly property bool _hasOpenPopup: (
        trackingEntrySheet.opened
        || newAppSheet.opened
        || deleteEntryDialog.opened
        || deleteLogDialog.opened
        || errorDialog.opened
        || entryContextMenu.opened
        || gameView.menuOpened
    )

    function _syncProfileActive() {
        Profile.setActive(root.visible && Stats.viewMode === "profile" && !Stats.gameOpened)
    }

    function _jumpToLibrary(applyFilterFn) {
        if (GameEditor.mode !== "") {
            var win = root.Window.window
            if (win && typeof win.closeCurrentDetail === "function")
                win.closeCurrentDetail()
            else
                GameEditor.close()
        }
        if (applyFilterFn())
            NavigationModel.activate("library")
    }

    onVisibleChanged: _syncProfileActive()
    // 闲置卸载后重建时页面一开始就可见，收不到 visibleChanged
    Component.onCompleted: _syncProfileActive()

    Connections {
        target: Stats
        function onViewModeChanged() { root._syncProfileActive() }
        function onGameChanged() { root._syncProfileActive() }
    }

    Shortcut {
        sequence: "Escape"
        enabled: root.visible && Stats.gameOpened && !root._hasOpenPopup
        onActivated: Stats.closeGame()
    }

    Connections {
        target: TrackingEntries
        // 停在本页时游戏退出，刷新刚结束的那次记录
        function onEditableChanged() {
            if (root.visible && TrackingEntries.editable)
                Stats.refresh()
        }
        function onErrorOccurred(title, text) {
            root._errorTitle = title
            root._errorMessage = text
            errorDialog.open()
        }
    }

    CrossFade {
        anchors.fill: parent
        currentIndex: Stats.gameOpened ? 2 : (root._isProfile ? 1 : 0)

        StatsOverview {
            id: overviewView
            objectName: "statsOverview"
            anchors.fill: parent
            backdropSource: root.backdropSource
            topContentInset: root.topContentInset
            bottomContentInset: root.bottomContentInset
            headerHeight: floatingBar.height + Theme.spaceMd
            onAddAppRequested: {
                newAppNameField.text = ""
                newAppSheet.open()
            }
        }

        ProfileView {
            id: profileView
            objectName: "statsProfileView"
            anchors.fill: parent
            backdropSource: root.backdropSource
            overlayParent: root.overlayParent
            topContentInset: root.topContentInset
            bottomContentInset: root.bottomContentInset
            headerHeight: floatingBar.height + Theme.spaceMd
            onJumpToFilter: function(kind, value) {
                root._jumpToLibrary(function() {
                    return LibraryViewModel.openFilteredFrom("profile", kind, value)
                })
            }
            onJumpToGames: function(title, names) {
                root._jumpToLibrary(function() {
                    return LibraryViewModel.showGamesFrom("profile", title, names)
                })
            }
        }

        GameStatsView {
            id: gameView
            objectName: "gameStatsView"
            anchors.fill: parent
            backdropSource: root.backdropSource
            topContentInset: root.topContentInset
            bottomContentInset: root.bottomContentInset
            onDeleteLogRequested: {
                deleteLogSlide.reset()
                deleteLogDialog.open()
            }
            onEntryMenuRequested: function(rowIndex, anchorItem, x, y) {
                TrackingEntries.select(rowIndex)
                if (TrackingEntries.editable)
                    entryContextMenu.popup(anchorItem, x, y)
            }
        }
    }

    // 悬浮模式/范围切换条，进单游戏页时淡出并禁点
    Item {
        id: floatingBar
        x: root._contentX
        y: root.topContentInset
        width: root._contentWidth
        height: modeSegmented.height
        opacity: Stats.gameOpened ? 0.0 : 1.0
        enabled: !Stats.gameOpened
        visible: opacity > 0.01

        Behavior on opacity {
            enabled: !Motion.reduceMotion
            NumberAnimation { duration: Motion.fadeDuration }
        }

        Row {
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.spaceSm

            LSegmented {
                id: modeSegmented
                objectName: "statsModeSegmented"
                sourceItem: root._activeScroll
                floating: true
                model: [qsTr("Playtime"), qsTr("Profile")]
                currentIndex: root._isProfile ? 1 : 0
                onActivated: function(index) {
                    Stats.setViewMode(index === 1 ? "profile" : "playtime")
                }
            }

            LSegmented {
                id: rangeSegmented
                objectName: "statsRangeSegmented"
                visible: !root._isProfile && Stats.hasAnyData
                sourceItem: root._activeScroll
                floating: true
                model: root._rangeOptions.map(function(option) { return option.label })
                currentIndex: root._rangeOptions.findIndex(function(option) { return option.key === Stats.rangeKey })
                onActivated: function(index) {
                    Stats.setRange(root._rangeOptions[index].key)
                }
            }
        }

        LButton {
            objectName: "statsRefreshButton"
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            variant: "bordered"
            sourceItem: root._activeScroll
            floating: true
            iconName: "refresh-cw"
            tooltipText: qsTr("Refresh")
            onClicked: {
                Stats.refresh()
                if (root._isProfile)
                    Profile.requestRefresh()
            }
        }
    }

    TrackingEntrySheet {
        id: trackingEntrySheet
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
    }

    LSheet {
        id: newAppSheet
        objectName: "newTrackingAppSheet"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        title: qsTr("New App")
        sheetWidth: Theme.space3xl * 12

        function _commit() {
            var created = TrackingEntries.addApp(newAppNameField.text)
            if (created !== "") {
                newAppSheet.close()
                Stats.openGame(created)
            }
        }

        LFormSection {
            Layout.fillWidth: true

            LFormRow {
                label: qsTr("App name:")
                LTextField {
                    id: newAppNameField
                    objectName: "newAppNameField"
                    Layout.preferredWidth: Theme.space3xl * 7
                    onAccepted: newAppSheet._commit()
                }
            }
        }

        footerData: [
            Item { Layout.fillWidth: true },
            LButton {
                objectName: "cancelNewAppButton"
                variant: "bordered"
                text: qsTr("Cancel")
                onClicked: newAppSheet.close()
            },
            LButton {
                objectName: "confirmNewAppButton"
                variant: "prominent"
                text: qsTr("OK")
                onClicked: newAppSheet._commit()
            }
        ]
    }

    LMenu {
        id: entryContextMenu
        objectName: "entryContextMenu"
        sourceItem: root.backdropSource

        LMenuItem {
            iconName: "pencil"
            text: qsTr("Edit Entry")
            onTriggered: TrackingEntries.openEdit(TrackingEntries.selectedRow.rowIndex)
        }
        LMenuItem {
            iconName: "trash-2"
            destructive: true
            text: qsTr("Delete Entry")
            onTriggered: {
                deleteEntrySlide.reset()
                deleteEntryDialog.open()
            }
        }
    }

    LDialog {
        id: deleteEntryDialog
        objectName: "deleteEntryDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Math.max(Theme.space3xl * 12, Theme.slideConfirmWidth + leftPadding + rightPadding)
        title: qsTr("Delete Tracking Entry")

        ColumnLayout {
            width: deleteEntryDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Delete this tracking entry?")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LSlideToConfirm {
                id: deleteEntrySlide
                objectName: "confirmDeleteEntryButton"
                Layout.fillWidth: true
                text: qsTr("Slide to delete entry")
                busyText: qsTr("Deleting...")
                doneText: qsTr("Deleted")
                destructive: true
                sourceItem: root.backdropSource
                onConfirmed: {
                    TrackingEntries.deleteSelected()
                    deleteEntrySlide.finish()
                    deleteEntryDialog.accept()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                Item { Layout.fillWidth: true }

                LButton {
                    objectName: "cancelDeleteEntryButton"
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: deleteEntryDialog.reject()
                }
            }
        }
    }

    LDialog {
        id: deleteLogDialog
        objectName: "deleteLogDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Math.max(Theme.space3xl * 13, Theme.slideConfirmWidth + leftPadding + rightPadding)
        title: qsTr("Delete Tracking Log")

        ColumnLayout {
            width: deleteLogDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Delete the entire log file and all its entries?\n%1").arg(Stats.gameName)
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LSlideToConfirm {
                id: deleteLogSlide
                objectName: "confirmDeleteLogButton"
                Layout.fillWidth: true
                text: qsTr("Slide to delete log file")
                busyText: qsTr("Deleting...")
                doneText: qsTr("Deleted")
                destructive: true
                sourceItem: root.backdropSource
                onConfirmed: {
                    TrackingEntries.deleteLog()
                    deleteLogSlide.finish()
                    deleteLogDialog.accept()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                Item { Layout.fillWidth: true }

                LButton {
                    objectName: "cancelDeleteLogButton"
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: deleteLogDialog.reject()
                }
            }
        }
    }

    LDialog {
        id: errorDialog
        objectName: "trackingErrorDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Theme.space3xl * 12
        title: root._errorTitle

        ColumnLayout {
            width: errorDialog.availableWidth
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
                    onClicked: errorDialog.accept()
                }
            }
        }
    }
}
