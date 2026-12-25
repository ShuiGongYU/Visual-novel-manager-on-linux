import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import vnmanager.app 1.0
import components 1.0

// 主窗口内执行日志子路由页：工具行与增量纯文本日志区
Item {
    id: root
    objectName: "logPage"

    property string gameName: ""
    property Item backdropSource: null
    property int topContentInset: Theme.controlHeightLg + Theme.navInset * 2
    property int bottomContentInset: Theme.dockHeight + Theme.navInset * 2

    readonly property var _levelKeys: ["all", "warning", "error"]
    readonly property color _errorFg: Theme.dark ? Theme.danger : Qt.darker(Theme.danger, 1.30)
    readonly property color _warningFg: Theme.dark ? Theme.warning : Qt.darker(Theme.warning, 1.42)
    readonly property color _matchBg: Theme.dark ? Qt.alpha(Theme.warning, 0.30) : Qt.alpha(Theme.warning, 0.36)
    readonly property color _currentMatchBg: Theme.dark ? Qt.alpha(Theme.warning, 0.90) : Qt.darker(Theme.warning, 1.05)
    readonly property color _currentMatchFg: Theme.dark ? Theme.windowBackground : Theme.accentOn

    property string _openedGame: ""
    property bool _alive: true

    function _syncSession() {
        var next = root.visible ? root.gameName : ""
        if (next === root._openedGame)
            return
        root._openedGame = next
        if (next !== "") {
            GameLogs.openGame(next)
        } else {
            GameLogs.closeGame()
        }
    }

    function _syncHighlightColors() {
        GameLogs.setHighlightColors(
            root._errorFg.toString(),
            root._warningFg.toString(),
            root._matchBg.toString(),
            root._currentMatchBg.toString(),
            root._currentMatchFg.toString()
        )
    }

    function _selectedRunIndex() {
        var list = GameLogs.runs || []
        for (var i = 0; i < list.length; ++i) {
            if (list[i].id === GameLogs.selectedRunId)
                return i
        }
        return list.length > 0 ? 0 : -1
    }

    function _copyLogs() {
        var selected = logArea.selectedText
        GameLogs.copyText(selected.length > 0 ? selected : logArea.text)
    }

    onGameNameChanged: _syncSession()
    onVisibleChanged: _syncSession()
    on_ErrorFgChanged: _syncHighlightColors()
    on_WarningFgChanged: _syncHighlightColors()
    on_MatchBgChanged: _syncHighlightColors()
    on_CurrentMatchBgChanged: _syncHighlightColors()
    on_CurrentMatchFgChanged: _syncHighlightColors()

    Connections {
        target: GameLogs

        function onDocumentReset(text) {
            logArea.text = text
            Qt.callLater(function() {
                if (root._alive)
                    logArea.scrollToBottomKeepSelection()
            })
        }

        function onLinesAppended(text, trimChars) {
            logArea.appendWithTrim(text, trimChars)
        }

        function onMatchJumpRequested(pos) {
            logArea.ensurePositionVisible(pos)
        }
    }

    Component.onCompleted: {
        GameLogs.attachDocument(logArea.textDocument)
        _syncHighlightColors()
        _syncSession()
    }

    Component.onDestruction: {
        _alive = false
        GameLogs.detachDocument()
        if (_openedGame !== "") {
            GameLogs.closeGame()
            _openedGame = ""
        }
    }

    LTextArea {
        id: logArea
        objectName: "logTextArea"
        anchors.fill: parent
        anchors.leftMargin: Theme.contentInset
        anchors.rightMargin: Theme.contentInset
        background: null
        mono: true
        readOnly: true
        textFormat: TextEdit.PlainText
        wrapMode: TextEdit.NoWrap
        topContentInset: root.topContentInset + headerColumn.height + Theme.spaceSm
        bottomContentInset: root.bottomContentInset
    }

    // 空状态与加载态居中提示
    Item {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: headerColumn.bottom
        anchors.bottom: parent.bottom
        anchors.bottomMargin: root.bottomContentInset
        visible: !GameLogs.hasLogs

        Text {
            objectName: "logEmptyText"
            anchors.centerIn: parent
            text: {
                if (GameLogs.loading)
                    return qsTr("Loading logs...")
                if (GameLogs.levelFilter !== "all" && (GameLogs.runs || []).length > 0)
                    return qsTr("No log lines match the current filter.")
                return qsTr("No logs available for this game.")
            }
            font: Theme.body
            color: Theme.secondaryLabel
        }
    }

    Column {
        id: headerColumn
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: Theme.contentInset
        anchors.rightMargin: Theme.contentInset
        anchors.top: parent.top
        anchors.topMargin: root.topContentInset
        spacing: Theme.spaceXs
        z: 5

        // 工具行：运行记录、级别筛选、匹配计数与跳转、复制、导出、更多菜单
        LGlass {
            id: toolBar
            objectName: "logToolBar"
            width: parent.width
            height: toolContent.implicitHeight + Theme.spaceXs * 2
            level: "thin"
            material: "tinted"
            radius: Theme.radiusPanel
            sourceItem: root.backdropSource

            RowLayout {
                id: toolContent
                anchors.fill: parent
                anchors.leftMargin: Theme.spaceSm
                anchors.rightMargin: Theme.spaceSm
                anchors.topMargin: Theme.spaceXs
                anchors.bottomMargin: Theme.spaceXs
                spacing: Theme.spaceSm

                LComboBox {
                    id: runCombo
                    objectName: "logRunCombo"
                    Layout.preferredWidth: 280
                    Layout.maximumWidth: 360
                    Layout.minimumWidth: 160
                    enabled: (GameLogs.runs || []).length > 0
                    sourceItem: root.backdropSource
                    model: GameLogs.runs
                    textRole: "label"
                    currentIndex: root._selectedRunIndex()
                    onActivated: function(idx) {
                        var list = GameLogs.runs || []
                        if (idx >= 0 && idx < list.length)
                            GameLogs.selectRun(list[idx].id)
                    }
                }

                LSegmented {
                    id: levelSegmented
                    objectName: "logLevelSegmented"
                    model: [qsTr("All"), qsTr("Warning"), qsTr("Error")]
                    currentIndex: Math.max(0, root._levelKeys.indexOf(GameLogs.levelFilter))
                    onActivated: function(idx) {
                        GameLogs.setLevelFilter(root._levelKeys[idx])
                    }
                }

                Item {
                    Layout.fillWidth: true
                }

                RowLayout {
                    spacing: Theme.spaceXs

                    Text {
                        id: matchCountText
                        objectName: "logMatchCountText"
                        visible: GameLogs.searchText !== ""
                        text: GameLogs.matchStatusText
                        font: Theme.numeric
                        color: GameLogs.matchCount > 0 ? Theme.label : Theme.secondaryLabel
                        Layout.rightMargin: Theme.spaceXs
                    }

                    LIconButton {
                        objectName: "logPrevMatchButton"
                        iconName: "chevron-down"
                        iconRotation: 180
                        enabled: GameLogs.matchCount > 0
                        tooltipText: qsTr("Previous match")
                        onClicked: GameLogs.prevMatch()
                    }

                    LIconButton {
                        objectName: "logNextMatchButton"
                        iconName: "chevron-down"
                        enabled: GameLogs.matchCount > 0
                        tooltipText: qsTr("Next match")
                        onClicked: GameLogs.nextMatch()
                    }

                    Rectangle {
                        width: Theme.borderWidth
                        height: Theme.controlHeightSm - Theme.spaceXs
                        color: Theme.separator
                        Layout.leftMargin: Theme.spaceXs
                        Layout.rightMargin: Theme.spaceXs
                    }

                    LIconButton {
                        objectName: "logCopyButton"
                        iconName: "copy"
                        enabled: GameLogs.hasLogs
                        tooltipText: qsTr("Copy")
                        onClicked: root._copyLogs()
                    }

                    LIconButton {
                        objectName: "logExportButton"
                        iconName: "download"
                        enabled: (GameLogs.runs || []).length > 0
                        tooltipText: qsTr("Export logs")
                        onClicked: {
                            exportDialog.selectedFile = GameLogs.suggestedExportFileUrl()
                            exportDialog.open()
                        }
                    }

                    LIconButton {
                        id: moreButton
                        objectName: "logMoreButton"
                        iconName: "ellipsis"
                        enabled: root.gameName !== ""
                        tooltipText: qsTr("More")
                        onClicked: moreMenu.toggleAt(moreButton, 0, moreButton.height + Theme.spaceXs)
                    }
                }
            }
        }

        // 超过显示行数上限时的简短提示与文件入口
        LGlass {
            id: truncationBanner
            objectName: "logTruncationBanner"
            visible: GameLogs.truncated
            width: parent.width
            height: visible ? truncationRow.implicitHeight + Theme.spaceXs * 2 : 0
            level: "thin"
            material: "tinted"
            radius: Theme.radiusControl
            sourceItem: root.backdropSource

            RowLayout {
                id: truncationRow
                anchors.fill: parent
                anchors.leftMargin: Theme.spaceMd
                anchors.rightMargin: Theme.spaceSm
                spacing: Theme.spaceSm

                LIcon {
                    name: "triangle-alert"
                    size: Theme.iconSm
                    color: Theme.warning
                }

                Text {
                    Layout.fillWidth: true
                    text: qsTr("Showing the last %1 lines.").arg(GameLogs.maxLines)
                    font: Theme.footnote
                    color: Theme.secondaryLabel
                    elide: Text.ElideRight
                }

                LButton {
                    objectName: "logOpenLocationButton"
                    visible: !GameLogs.isMemoryFallback
                    variant: "plain"
                    text: qsTr("Open file location")
                    onClicked: GameLogs.openLogLocation()
                }
            }
        }
    }

    LMenu {
        id: moreMenu
        objectName: "logMoreMenu"
        sourceItem: root.backdropSource

        LMenuItem {
            objectName: "logOpenFolderMenuItem"
            text: qsTr("Open logs folder")
            iconName: "folder"
            onTriggered: GameLogs.openLogLocation()
        }

        LMenuItem {
            objectName: "logExportDiagnosticsMenuItem"
            text: Diagnostics.busy ? qsTr("Exporting...") : qsTr("Export Diagnostics Package")
            iconName: "download"
            enabled: !Diagnostics.busy && root.gameName !== ""
            onTriggered: Diagnostics.openForGame(root.gameName)
        }
    }

    FileDialog {
        id: exportDialog
        title: qsTr("Export Logs")
        fileMode: FileDialog.SaveFile
        defaultSuffix: "log"
        nameFilters: [qsTr("Log Files (*.log)"), qsTr("All Files (*)")]
        onAccepted: GameLogs.exportRun(selectedFile.toString())
    }
}
