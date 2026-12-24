import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "../dialogs"

// 主窗口内存档管理子路由页：逐游戏配置存档源、复制到 prefix、开关 Gdrive 同步并手动同步
Item {
    id: root
    objectName: "savedataPage"

    property Item backdropSource: null
    property Item overlayParent: null
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
    property int bottomContentInset: Theme.dockHeight + Theme.floatInset * 3

    readonly property int _gdriveColumn: SavedataManagement.hasPrefixColumn ? 3 : 2
    readonly property Item _effectiveOverlayParent: overlayParent ? overlayParent : root
    readonly property Item _effectiveBackdrop: backdropSource ? backdropSource : root

    property string _copyGame: ""
    property string _configGame: ""
    property string _overwritePrefix: ""
    readonly property int _bottomSpace: bottomContentInset
        + (SavedataManagement.busy ? syncBar.height + Theme.spaceMd : 0)

    function _columnWidth(column) {
        var total = savedataTable.width
        var game = Theme.space3xl * 6
        var prefix = SavedataManagement.hasPrefixColumn ? Theme.space3xl * 7 : 0
        var gdrive = Theme.space3xl * 7
        if (column === 0)
            return game
        if (column === 1)
            return Math.max(Theme.space3xl * 12, total - game - prefix - gdrive)
        return column === _gdriveColumn ? gdrive : prefix
    }

    function _openConfigure(name) {
        _configGame = name
        configSheet.openWithConfig(SavedataManagement.configFor(name), SavedataManagement.initialDirFor(name))
    }

    function _openCopy(name, currentPrefix) {
        _copyGame = name
        var names = SavedataManagement.prefixNames()
        if (names.length === 0)
            return
        copyCombo.model = names
        var idx = names.indexOf(currentPrefix)
        copyCombo.currentIndex = idx >= 0 ? idx : 0
        copySheet.open()
    }

    onVisibleChanged: {
        if (visible)
            SavedataManagement.refresh()
    }

    Component.onCompleted: SavedataManagement.refresh()

    LReveal { id: busyReveal; shown: SavedataManagement.busy }

    Component {
        id: savedataCells

        Item {
            id: cell

            property int row: -1
            property int column: -1
            property var rowModel: null

            readonly property bool _isSavedata: column === 1
            readonly property bool _isPrefix: SavedataManagement.hasPrefixColumn && column === 2
            readonly property bool _isGdrive: column === root._gdriveColumn

            Loader {
                anchors.fill: parent
                sourceComponent: {
                    if (cell._isSavedata)
                        return savedataRow
                    if (cell._isPrefix)
                        return prefixRow
                    return cell._isGdrive ? gdriveRow : null
                }
            }

            Component {
                id: savedataRow

                RowLayout {
                    spacing: Theme.spaceSm

                    Text {
                        Layout.fillWidth: true
                        text: cell.rowModel ? cell.rowModel.summary : ""
                        font: Theme.body
                        color: Theme.label
                        elide: Text.ElideMiddle
                    }

                    LButton {
                        objectName: "configureSavedataButton"
                        variant: "bordered"
                        text: qsTr("Configure...")
                        onClicked: root._openConfigure(cell.rowModel.name)
                    }

                    LButton {
                        objectName: "autoDetectSavedataButton"
                        variant: "bordered"
                        text: qsTr("Auto Detect")
                        onClicked: SavedataManagement.autoDetect(cell.rowModel.name)

                        LToolTip {
                            visible: parent.hovered
                            sourceItem: root._effectiveBackdrop
                            text: qsTr("Attempts to find the savedata folder automatically")
                        }
                    }
                }
            }

            Component {
                id: prefixRow

                RowLayout {
                    spacing: Theme.spaceSm

                    Text {
                        Layout.fillWidth: true
                        text: cell.rowModel ? cell.rowModel.prefix : ""
                        font: Theme.body
                        color: Theme.label
                        elide: Text.ElideRight
                    }

                    LButton {
                        objectName: "copyToPrefixButton"
                        variant: "bordered"
                        enabled: cell.rowModel ? cell.rowModel.canCopy : false
                        text: qsTr("Copy to...")
                        onClicked: root._openCopy(cell.rowModel.name, cell.rowModel.prefix)
                    }
                }
            }

            Component {
                id: gdriveRow

                RowLayout {
                    spacing: Theme.spaceSm

                    Item { Layout.fillWidth: true }

                    LSwitch {
                        objectName: "gdriveSyncSwitch"
                        checked: cell.rowModel ? cell.rowModel.gdrive : false
                        onToggled: SavedataManagement.setGdrive(cell.rowModel.name, checked)
                    }

                    LButton {
                        objectName: "syncNowButton"
                        variant: "bordered"
                        enabled: (cell.rowModel ? cell.rowModel.gdrive : false) && !SavedataManagement.busy
                        text: qsTr("Sync Now")
                        onClicked: SavedataManagement.syncNow(cell.rowModel.name)
                    }

                    Item { Layout.fillWidth: true }
                }
            }
        }
    }

    Flickable {
        id: pageScroll
        objectName: "savedataScroll"
        anchors.fill: parent
        clip: true
        contentWidth: width
        contentHeight: pageColumn.implicitHeight + root.topContentInset + root._bottomSpace
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: LScrollBar {
            topPadding: root.topContentInset
            bottomPadding: root.bottomContentInset
        }
        onOriginYChanged: if (atYBeginning) contentY = originY

        ColumnLayout {
            id: pageColumn
            x: Theme.contentInset
            y: root.topContentInset
            width: pageScroll.width - Theme.contentInset * 2
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: SavedataManagement.hasPrefixColumn
                    ? qsTr("Add one or more savedata folders, with optional file exclusions, or select the individual files the game uses. Sources inside the game's prefix can also be copied to another prefix.")
                    : qsTr("Add one or more savedata folders, with optional file exclusions, or select the individual files the game uses.")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            Text {
                Layout.fillWidth: true
                text: SavedataManagement.hasPrefixColumn
                    ? qsTr("Enable Gdrive sync individually per game. Before changing a prefix or savedata source, copy the saves to the new prefix to avoid sync conflicts.")
                    : qsTr("Enable Gdrive sync individually per game. Cloud location information translates Windows user folders and Wine prefix folders between operating systems.")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            Rectangle {
                id: tableCard
                Layout.fillWidth: true
                // 表格按全部行展开，随整页滚动；行少时仍铺满可视区域
                Layout.preferredHeight: Math.max(
                    savedataTable.fullHeight + Theme.spaceXs * 2,
                    pageScroll.height - root.topContentInset - root._bottomSpace - tableCard.y)
                radius: Theme.radiusPanel
                color: Theme.detailSectionBg
                border.width: Theme.borderWidth
                border.color: Theme.separator
                clip: true

                LTable {
                    id: savedataTable
                    objectName: "savedataTable"
                    anchors.fill: parent
                    anchors.margins: Theme.spaceXs
                    transparentBackground: true
                    model: SavedataManagement.tableModel
                    rowHeight: Theme.controlHeightLg
                    cellComponent: savedataCells
                    cellColumns: SavedataManagement.hasPrefixColumn ? [1, 2, 3] : [1, 2]
                    columnWidthProvider: function(column) { return root._columnWidth(column) }
                    onSortRequested: function(column, order) {
                        SavedataManagement.sortByColumn(column, order === Qt.AscendingOrder)
                    }
                }
            }
        }
    }

    LGlass {
        id: syncBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.leftMargin: Theme.contentInset
        anchors.rightMargin: Theme.contentInset
        anchors.bottomMargin: root.bottomContentInset
        height: Theme.controlHeightLg
        visible: busyReveal.present
        opacity: busyReveal.value
        level: "thin"
        material: "tinted"
        radius: Theme.radiusCapsule
        sourceItem: pageScroll

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Theme.spaceLg
            anchors.rightMargin: Theme.spaceLg
            spacing: Theme.spaceMd

            Text {
                objectName: "savedataSyncText"
                text: SavedataManagement.syncText
                font: Theme.body
                color: Theme.secondaryLabel
            }

            LProgressBar {
                Layout.fillWidth: true
                indeterminate: true
            }
        }
    }

    SavedataConfigSheet {
        id: configSheet
        parent: root._effectiveOverlayParent
        sourceItem: root._effectiveBackdrop
        backend: SavedataManagement
        onAccepted: function(cfg) { SavedataManagement.applyConfig(root._configGame, cfg) }
    }

    LSheet {
        id: copySheet
        objectName: "copyToPrefixSheet"
        parent: root._effectiveOverlayParent
        sourceItem: root._effectiveBackdrop
        title: qsTr("Copy Savedata to Prefix")
        sheetWidth: Theme.space3xl * 12

        LComboBox {
            id: copyCombo
            objectName: "copyPrefixCombo"
            Layout.fillWidth: true
            sourceItem: root._effectiveBackdrop
        }

        footerData: [
            Item { Layout.fillWidth: true },
            LButton {
                variant: "bordered"
                text: qsTr("Cancel")
                onClicked: copySheet.close()
            },
            LButton {
                objectName: "copyToPrefixConfirmButton"
                variant: "prominent"
                text: qsTr("Copy")
                onClicked: {
                    var target = copyCombo.currentText
                    copySheet.close()
                    root._overwritePrefix = target
                    SavedataManagement.copyToPrefix(root._copyGame, target, false)
                }
            }
        ]
    }

    LDialog {
        id: overwriteDialog
        objectName: "overwriteSavedataDialog"
        parent: root._effectiveOverlayParent
        sourceItem: root._effectiveBackdrop
        implicitWidth: Math.max(Theme.space3xl * 12, Theme.slideConfirmWidth + leftPadding + rightPadding)
        title: qsTr("Savedata Already Exists")

        ColumnLayout {
            width: overwriteDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Savedata for '%1' already exists in prefix '%2'.\n\nOverwrite it?")
                    .arg(root._copyGame)
                    .arg(root._overwritePrefix)
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LSlideToConfirm {
                id: overwriteSlide
                objectName: "confirmOverwriteSlide"
                Layout.fillWidth: true
                text: qsTr("Slide to overwrite")
                busyText: qsTr("Overwriting...")
                doneText: qsTr("Overwritten")
                destructive: true
                sourceItem: root._effectiveBackdrop
                onConfirmed: {
                    SavedataManagement.copyToPrefix(root._copyGame, root._overwritePrefix, true)
                    overwriteSlide.finish()
                    overwriteDialog.accept()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                LButton {
                    objectName: "confirmCancelButton"
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: overwriteDialog.reject()
                }
            }
        }
    }

    SavedataConflictDialog {
        id: conflictDialog
        parent: root._effectiveOverlayParent
        sourceItem: root._effectiveBackdrop
        onAnswered: function(requestId, resolution) {
            SavedataManagement.answerConflict(requestId, resolution)
        }
    }

    NoticeDialog {
        id: noticeDialog
        objectName: "savedataNoticeDialog"
        parent: root._effectiveOverlayParent
        sourceItem: root._effectiveBackdrop
    }

    Connections {
        target: SavedataManagement

        function onConfirmOverwrite(name, prefix) {
            root._copyGame = name
            root._overwritePrefix = prefix
            overwriteSlide.reset()
            overwriteDialog.open()
        }

        function onConflictPrompt(requestId, gameName, conflicts) {
            conflictDialog.ask(requestId, gameName, conflicts || [])
        }

        function onErrorOccurred(title, text) {
            noticeDialog.show(title, text)
        }
    }
}
