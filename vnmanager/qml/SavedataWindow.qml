import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "dialogs"

// 存档管理窗口：逐游戏配置存档源、复制到 prefix、开关 Gdrive 同步并手动同步
ApplicationWindow {
    id: root
    objectName: "savedataWindow"

    readonly property int _gdriveColumn: SavedataManagement.hasPrefixColumn ? 3 : 2
    readonly property int _toolbarHeight: Theme.controlHeightLg + Theme.spaceMd
    property string _copyGame: ""
    property string _configGame: ""
    property string _overwritePrefix: ""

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

    width: 1100
    height: 560
    minimumWidth: 800
    minimumHeight: 420
    title: qsTr("Manage Savedata files")
    color: Theme.windowBackground

    onClosing: SavedataManagement.saveGeometry(width, height)
    onVisibleChanged: {
        if (visible)
            SavedataManagement.refresh()
    }

    Component.onCompleted: {
        var geom = SavedataManagement.restoreGeometry()
        if (geom.width > 0 && geom.height > 0) {
            width = Math.max(minimumWidth, geom.width)
            height = Math.max(minimumHeight, geom.height)
        }
    }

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
                            sourceItem: contentHost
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

    Item {
        id: contentHost
        anchors.fill: parent

        LAmbientBackdrop {
            anchors.fill: parent
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.topMargin: root._toolbarHeight + Theme.floatInset * 2 + Theme.spaceMd
            anchors.leftMargin: Theme.contentInset
            anchors.rightMargin: Theme.contentInset
            anchors.bottomMargin: Theme.contentInset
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

            LTable {
                id: savedataTable
                objectName: "savedataTable"
                Layout.fillWidth: true
                Layout.fillHeight: true
                model: SavedataManagement.tableModel
                rowHeight: Theme.controlHeightLg
                cellComponent: savedataCells
                cellColumns: SavedataManagement.hasPrefixColumn ? [1, 2, 3] : [1, 2]
                columnWidthProvider: function(column) { return root._columnWidth(column) }
                onSortRequested: function(column, order) {
                    SavedataManagement.sortByColumn(column, order === Qt.AscendingOrder)
                }
            }

            RowLayout {
                Layout.fillWidth: true
                visible: SavedataManagement.busy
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
    }

    LGlass {
        level: "regular"
        radius: Theme.radiusPanel
        sourceItem: contentHost
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: Theme.floatInset
        height: root._toolbarHeight

        LWindowDragArea {
            anchors.fill: parent
            targetWindow: root
        }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Theme.spaceLg
            anchors.rightMargin: Theme.spaceMd
            spacing: Theme.spaceSm

            Text {
                Layout.fillWidth: true
                Layout.minimumWidth: 80
                text: root.title
                font: Theme.title2
                color: Theme.label
                elide: Text.ElideRight
            }

            LTextField {
                id: searchField
                objectName: "savedataSearchField"
                Layout.minimumWidth: 120
                Layout.preferredWidth: Math.min(240, Math.max(140, root.width * 0.22))
                leadingIcon: "search"
                placeholderText: qsTr("Search games...")
                onTextChanged: SavedataManagement.filterText = text
            }

            LWindowControls {
                targetWindow: root
            }
        }
    }

    SavedataConfigSheet {
        id: configSheet
        parent: contentHost
        sourceItem: contentHost
        backend: SavedataManagement
        onAccepted: function(cfg) { SavedataManagement.applyConfig(root._configGame, cfg) }
    }

    LSheet {
        id: copySheet
        objectName: "copyToPrefixSheet"
        parent: contentHost
        sourceItem: contentHost
        title: qsTr("Copy Savedata to Prefix")
        sheetWidth: Theme.space3xl * 12

        LComboBox {
            id: copyCombo
            objectName: "copyPrefixCombo"
            Layout.fillWidth: true
            sourceItem: contentHost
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

    ConfirmDialog {
        id: overwriteDialog
        objectName: "overwriteSavedataDialog"
        parent: contentHost
        backgroundItem: contentHost
        confirmText: qsTr("Overwrite")
        destructive: true
        onConfirmed: SavedataManagement.copyToPrefix(root._copyGame, root._overwritePrefix, true)
    }

    SavedataConflictDialog {
        id: conflictDialog
        parent: contentHost
        backgroundItem: contentHost
        onAnswered: function(requestId, resolution) {
            SavedataManagement.answerConflict(requestId, resolution)
        }
    }

    NoticeDialog {
        id: noticeDialog
        objectName: "savedataNoticeDialog"
        parent: contentHost
        backgroundItem: contentHost
    }

    Connections {
        target: SavedataManagement

        function onConfirmOverwrite(name, prefix) {
            root._copyGame = name
            root._overwritePrefix = prefix
            overwriteDialog.ask(
                qsTr("Savedata Already Exists"),
                qsTr("Savedata for '%1' already exists in prefix '%2'.\n\nOverwrite it?").arg(name).arg(prefix)
            )
        }

        function onConflictPrompt(requestId, gameName, conflicts) {
            conflictDialog.ask(requestId, gameName, conflicts || [])
        }

        function onErrorOccurred(title, text) {
            noticeDialog.show(title, text)
        }
    }
}
