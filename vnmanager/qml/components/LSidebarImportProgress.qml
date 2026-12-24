import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import vnmanager.app 1.0

// 侧栏底部导入进度块：显示后台批量导入进度、可点击展开跳过/失败详情
LGlass {
    id: root
    objectName: "sidebarImportProgress"

    LReveal {
        id: blockReveal
        shown: ImportCenter.importing || ImportCenter.importResultVisible
    }

    visible: blockReveal.present
    opacity: blockReveal.value
    implicitHeight: contentCol.implicitHeight + Theme.spaceSm * 2
    level: "regular"
    material: "tinted"
    radius: Theme.radiusCard

    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: ImportCenter.toggleImportDetailsExpanded()
    }

    ColumnLayout {
        id: contentCol
        anchors.fill: parent
        anchors.margins: Theme.spaceSm
        spacing: Theme.spaceXs

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceXs

            LIcon {
                name: {
                    if (ImportCenter.importing)
                        return "download"
                    return ImportCenter.importIssueCount > 0 ? "triangle-alert" : "check"
                }
                size: Theme.iconSm
                color: {
                    if (ImportCenter.importing)
                        return Theme.accent
                    return ImportCenter.importIssueCount > 0 ? Theme.warning : Theme.success
                }
            }

            Text {
                objectName: "sidebarImportStatusText"
                Layout.fillWidth: true
                text: ImportCenter.importing
                    ? qsTr("Importing %1/%2").arg(ImportCenter.importCurrent).arg(ImportCenter.importTotal)
                    : ImportCenter.importSummaryText
                font: Theme.callout
                color: Theme.label
                elide: Text.ElideRight
            }

            LIconButton {
                objectName: "sidebarImportActionButton"
                iconName: "x"
                tooltipText: ImportCenter.importing ? qsTr("Cancel") : qsTr("Dismiss")
                onClicked: {
                    if (ImportCenter.importing)
                        ImportCenter.cancelBatchImport()
                    else
                        ImportCenter.dismissImportResult()
                }
            }
        }

        LProgressBar {
            objectName: "sidebarImportProgressBar"
            Layout.fillWidth: true
            visible: ImportCenter.importing
            from: 0
            to: Math.max(1, ImportCenter.importTotal)
            value: ImportCenter.importCurrent
        }

        ColumnLayout {
            id: detailsBox
            objectName: "sidebarImportDetailsBox"
            Layout.fillWidth: true
            visible: ImportCenter.importDetailsExpanded
            spacing: Theme.spaceXs

            Rectangle {
                Layout.fillWidth: true
                height: Theme.borderWidth
                color: Theme.separator
            }

            Text {
                Layout.fillWidth: true
                visible: ImportCenter.importDetails.length === 0
                text: qsTr("No failed or skipped items.")
                font: Theme.footnote
                color: Theme.secondaryLabel
            }

            Flickable {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(Theme.space3xl * 3, detailsListCol.implicitHeight)
                visible: ImportCenter.importDetails.length > 0
                clip: true
                contentWidth: width
                contentHeight: detailsListCol.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: LScrollBar {}

                ColumnLayout {
                    id: detailsListCol
                    width: parent.width
                    spacing: Theme.spaceXs

                    Repeater {
                        model: ImportCenter.importDetails

                        ColumnLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            spacing: 0

                            Text {
                                Layout.fillWidth: true
                                text: String(modelData.name || "")
                                font: Theme.footnote
                                color: Theme.label
                                elide: Text.ElideRight
                            }

                            Text {
                                Layout.fillWidth: true
                                text: String(modelData.message || "")
                                font: Theme.footnote
                                color: Theme.secondaryLabel
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }
            }

            LButton {
                objectName: "sidebarImportReportButton"
                Layout.fillWidth: true
                variant: "plain"
                visible: !ImportCenter.importing && ImportCenter.lastResultSourceId !== ""
                text: qsTr("View Scan Report")
                onClicked: ScanResult.openForSource(ImportCenter.lastResultSourceId)
            }
        }
    }
}
