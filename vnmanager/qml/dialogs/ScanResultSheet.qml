import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 扫描报告面板：汇总统计、状态分段筛选以及冲突重命名/失败重试/忽略目录操作
LSheet {
    id: root
    objectName: "scanResultSheet"

    readonly property var _filterKeys: [
        "all",
        "requires_confirmation",
        "failed",
        "success",
        "already_exists",
        "skipped"
    ]

    title: ScanResult.sourceName !== ""
        ? qsTr("Scan Report: %1").arg(ScanResult.sourceName)
        : qsTr("Scan Report")
    sheetWidth: Math.min(Theme.space3xl * 25, parent ? parent.width - Theme.space2xl * 2 : Theme.space3xl * 25)

    function _statusLabel(status) {
        switch (status) {
        case "success": return qsTr("Imported")
        case "requires_confirmation": return qsTr("Needs Confirmation")
        case "failed": return qsTr("Failed")
        case "already_exists": return qsTr("Already Exists")
        case "skipped": return qsTr("Skipped")
        default: return status
        }
    }

    function _statusVariant(status) {
        switch (status) {
        case "success": return "success"
        case "requires_confirmation": return "warning"
        case "failed": return "danger"
        default: return "neutral"
        }
    }

    onClosed: {
        if (ScanResult.opened)
            ScanResult.close()
    }

    Connections {
        target: ScanResult

        function onOpenedChanged() {
            if (ScanResult.opened && !root.opened)
                root.open()
            else if (!ScanResult.opened && root.opened)
                root.close()
        }
    }

    // 来源时间与统计徽章
    Flow {
        Layout.fillWidth: true
        spacing: Theme.spaceSm

        Text {
            visible: ScanResult.scanTime !== ""
            text: qsTr("Scanned: %1").arg(ScanResult.scanTime)
            font: Theme.callout
            color: Theme.secondaryLabel
        }

        LBadge {
            text: qsTr("Total: %1").arg(ScanResult.totalCount)
            variant: "neutral"
            numeric: true
        }
        LBadge {
            text: qsTr("Imported: %1").arg(ScanResult.successCount)
            variant: "success"
            numeric: true
        }
        LBadge {
            text: qsTr("Conflicts: %1").arg(ScanResult.conflictCount)
            variant: "warning"
            numeric: true
        }
        LBadge {
            text: qsTr("Existing: %1").arg(ScanResult.existingCount)
            variant: "neutral"
            numeric: true
        }
        LBadge {
            text: qsTr("Failed: %1").arg(ScanResult.failedCount)
            variant: "danger"
            numeric: true
        }
        LBadge {
            text: qsTr("Skipped: %1").arg(ScanResult.skippedCount)
            variant: "neutral"
            numeric: true
        }
    }

    // 顶部分段筛选器
    LSegmented {
        id: filterSegmented
        objectName: "scanResultFilterSegmented"
        Layout.alignment: Qt.AlignHCenter
        model: [
            qsTr("All"),
            qsTr("Conflicts"),
            qsTr("Failed"),
            qsTr("Imported"),
            qsTr("Existing"),
            qsTr("Skipped")
        ]
        currentIndex: Math.max(0, root._filterKeys.indexOf(ScanResult.filterStatus))
        onActivated: function(idx) {
            ScanResult.filterStatus = root._filterKeys[idx]
        }
    }

    // 扫描明细列表
    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.space3xl * 13
        radius: Theme.radiusCard
        color: Theme.secondaryFill
        border.width: Theme.borderWidth
        border.color: Theme.separator

        Text {
            anchors.centerIn: parent
            visible: itemsListView.count === 0
            text: qsTr("No entries match the current filter.")
            font: Theme.body
            color: Theme.secondaryLabel
        }

        ListView {
            id: itemsListView
            // 避免隐形高亮项空转重绘
            highlightResizeDuration: 0
            objectName: "scanResultListView"
            anchors.fill: parent
            anchors.margins: Theme.spaceSm
            clip: true
            spacing: Theme.spaceSm
            model: ScanResult.items
            ScrollBar.vertical: LScrollBar {}

            delegate: Rectangle {
                id: entryRow
                required property string path
                required property string status
                required property string gameName
                required property string relatedGameName
                required property string message

                width: ListView.view ? ListView.view.width : 0
                implicitHeight: entryCol.implicitHeight + Theme.spaceMd * 2
                radius: Theme.inner(Theme.radiusCard, Theme.spaceXs)
                color: Theme.contentBackground
                border.width: Theme.borderWidth
                border.color: Theme.separator

                ColumnLayout {
                    id: entryCol
                    anchors.fill: parent
                    anchors.margins: Theme.spaceMd
                    spacing: Theme.spaceSm

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceSm

                        Text {
                            Layout.fillWidth: true
                            text: entryRow.gameName !== "" ? entryRow.gameName : entryRow.path
                            font: Theme.headline
                            color: Theme.label
                            elide: Text.ElideRight
                        }

                        LBadge {
                            text: root._statusLabel(entryRow.status)
                            variant: root._statusVariant(entryRow.status)
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: entryRow.path
                        font: Theme.footnote
                        color: Theme.secondaryLabel
                        elide: Text.ElideMiddle
                    }

                    Text {
                        Layout.fillWidth: true
                        visible: entryRow.message !== "" || entryRow.relatedGameName !== ""
                        text: entryRow.relatedGameName !== ""
                            ? (entryRow.message !== ""
                                ? qsTr("%1 (Related: %2)").arg(entryRow.message).arg(entryRow.relatedGameName)
                                : qsTr("Related game: %1").arg(entryRow.relatedGameName))
                            : entryRow.message
                        font: Theme.callout
                        color: entryRow.status === "failed" ? Theme.danger : Theme.secondaryLabel
                        wrapMode: Text.WordWrap
                    }

                    // 冲突重命名并导入行内操作区
                    RowLayout {
                        Layout.fillWidth: true
                        visible: entryRow.status === "requires_confirmation"
                        spacing: Theme.spaceSm

                        LTextField {
                            id: renameField
                            objectName: "conflictRenameField"
                            Layout.fillWidth: true
                            text: entryRow.gameName
                            placeholderText: qsTr("Enter a new unique game name...")
                        }

                        LComboBox {
                            id: conflictPrefixCombo
                            Layout.preferredWidth: Theme.space3xl * 5
                            sourceItem: root.sourceItem
                            model: ImportCenter.availablePrefixes
                            textRole: "name"
                            valueRole: "name"
                            currentIndex: -1
                            displayText: currentIndex >= 0 ? currentText : qsTr("Source Default")
                        }

                        LButton {
                            objectName: "renameAndImportButton"
                            variant: "prominent"
                            enabled: renameField.text.trim() !== ""
                            text: qsTr("Rename & Import")
                            onClicked: ScanResult.resolveConflictWithNewName(
                                entryRow.path,
                                renameField.text,
                                conflictPrefixCombo.currentIndex >= 0 ? String(conflictPrefixCombo.currentValue) : ""
                            )
                        }
                    }

                    // 失败重试与忽略目录操作行
                    RowLayout {
                        Layout.fillWidth: true
                        visible: entryRow.status !== "success"
                        spacing: Theme.spaceSm

                        LComboBox {
                            id: retryPrefixCombo
                            visible: entryRow.status === "failed"
                            Layout.preferredWidth: Theme.space3xl * 5
                            sourceItem: root.sourceItem
                            model: ImportCenter.availablePrefixes
                            textRole: "name"
                            valueRole: "name"
                            currentIndex: -1
                            displayText: currentIndex >= 0 ? currentText : qsTr("Source Default")
                        }

                        LButton {
                            objectName: "retryFailedButton"
                            visible: entryRow.status === "failed"
                            variant: "bordered"
                            iconName: "refresh-cw"
                            text: qsTr("Retry")
                            onClicked: ScanResult.retryFailedItem(
                                entryRow.path,
                                retryPrefixCombo.currentIndex >= 0 ? String(retryPrefixCombo.currentValue) : ""
                            )
                        }

                        Item { Layout.fillWidth: true }

                        LButton {
                            objectName: "ignorePathButton"
                            variant: "plain"
                            destructive: true
                            text: qsTr("Ignore Folder")
                            onClicked: ScanResult.ignorePath(entryRow.path)
                        }
                    }
                }
            }
        }
    }

    footerData: [
        Item { Layout.fillWidth: true },
        LButton {
            objectName: "closeScanResultButton"
            variant: "prominent"
            text: qsTr("Close")
            onClicked: ScanResult.close()
        }
    ]
}
