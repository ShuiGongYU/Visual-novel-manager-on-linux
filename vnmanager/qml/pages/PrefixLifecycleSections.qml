import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 容器详情抽屉内的生命周期区块：DXVK 管理与备份列表
ColumnLayout {
    id: root

    property Item backdropSource: null
    property Item overlayParent: null

    property string _pendingBackupId: ""
    property string _pendingBackupDate: ""

    spacing: Theme.spaceLg

    function _dxvkStatusLabel() {
        var status = String(Prefixes.selected.dxvkStatus || "not_installed")
        var version = String(Prefixes.selected.dxvk || "")
        if (status === "installed")
            return version
        if (status === "unknown")
            return qsTr("Unknown version")
        return qsTr("Not installed")
    }

    // DXVK 管理（仅 Wine 容器）
    LFormSection {
        id: dxvkSection
        objectName: "dxvkSection"
        Layout.fillWidth: true
        visible: Boolean(Prefixes.selected.isWine)
        title: qsTr("DXVK")

        LFormRow {
            label: qsTr("Status:")

            LBadge {
                objectName: "dxvkStatusBadge"
                text: root._dxvkStatusLabel()
                variant: {
                    var status = String(Prefixes.selected.dxvkStatus || "not_installed")
                    if (status === "installed")
                        return "accent"
                    if (status === "unknown")
                        return "warning"
                    return "neutral"
                }
            }
        }

        LFormRow {
            label: qsTr("Actions")

            RowLayout {
                spacing: Theme.spaceSm

                LButton {
                    objectName: "installDxvkButton"
                    variant: "bordered"
                    iconName: "download"
                    text: {
                        var status = String(Prefixes.selected.dxvkStatus || "not_installed")
                        return (status === "installed" || status === "unknown")
                            ? qsTr("Update DXVK")
                            : qsTr("Install DXVK")
                    }
                    onClicked: Prefixes.installDxvk()
                }

                LButton {
                    objectName: "uninstallDxvkButton"
                    variant: "bordered"
                    destructive: true
                    iconName: "trash-2"
                    visible: {
                        var status = String(Prefixes.selected.dxvkStatus || "not_installed")
                        return status === "installed" || status === "unknown"
                    }
                    text: qsTr("Uninstall DXVK")
                    onClicked: {
                        uninstallDxvkSlide.reset()
                        uninstallDxvkDialog.open()
                    }
                }
            }
        }
    }

    // 备份管理
    ColumnLayout {
        id: backupsSection
        objectName: "prefixBackupsSection"
        Layout.fillWidth: true
        spacing: Theme.spaceSm

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceSm

            Text {
                leftPadding: Theme.spaceMd
                text: qsTr("Backups")
                font: Theme.footnote
                color: Theme.secondaryLabel
            }

            Item { Layout.fillWidth: true }

            LButton {
                objectName: "createBackupButton"
                variant: "bordered"
                iconName: "save"
                text: qsTr("Create Backup")
                onClicked: Prefixes.createBackup()
            }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: backupsCol.implicitHeight + Theme.spaceMd * 2
            radius: Theme.radiusPanel
            color: Theme.detailSectionBg
            border.width: Theme.borderWidth
            border.color: Theme.separator

            ColumnLayout {
                id: backupsCol
                width: parent.width - Theme.spaceMd * 2
                x: Theme.spaceMd
                y: Theme.spaceMd
                spacing: Theme.spaceSm

                Text {
                    Layout.fillWidth: true
                    visible: Prefixes.backups.loading
                    text: qsTr("Calculating backups...")
                    font: Theme.callout
                    color: Theme.secondaryLabel
                }

                Text {
                    Layout.fillWidth: true
                    visible: !Prefixes.backups.loading && Prefixes.backups.count === 0
                    text: qsTr("No backups yet.")
                    font: Theme.callout
                    color: Theme.tertiaryLabel
                }

                Repeater {
                    model: Prefixes.backups

                    delegate: Rectangle {
                        id: backupRow
                        required property string backupId
                        required property string createdAt
                        required property string backupType
                        required property string sizeText

                        Layout.fillWidth: true
                        implicitHeight: backupRowLayout.implicitHeight + Theme.spaceSm * 2
                        radius: Theme.radiusControl
                        color: Theme.secondaryFill

                        RowLayout {
                            id: backupRowLayout
                            anchors.fill: parent
                            anchors.margins: Theme.spaceSm
                            spacing: Theme.spaceSm

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spaceXs

                                RowLayout {
                                    spacing: Theme.spaceXs

                                    Text {
                                        text: backupRow.createdAt
                                        font: Theme.callout
                                        color: Theme.label
                                    }

                                    LBadge {
                                        text: backupRow.backupType === "auto"
                                            ? qsTr("Auto")
                                            : qsTr("Manual")
                                        variant: backupRow.backupType === "auto" ? "neutral" : "accent"
                                    }

                                    Item { Layout.fillWidth: true }
                                }

                                Text {
                                    visible: backupRow.sizeText !== ""
                                    text: backupRow.sizeText
                                    font: Theme.subheadline
                                    color: Theme.secondaryLabel
                                }
                            }

                            LIconButton {
                                objectName: "restoreBackupButton"
                                iconName: "refresh-cw"
                                tooltipText: qsTr("Restore Backup")
                                onClicked: {
                                    root._pendingBackupId = backupRow.backupId
                                    root._pendingBackupDate = backupRow.createdAt
                                    restoreBackupSlide.reset()
                                    restoreBackupDialog.open()
                                }
                            }

                            LIconButton {
                                objectName: "deleteBackupButton"
                                iconName: "trash-2"
                                tooltipText: qsTr("Delete Backup")
                                onClicked: {
                                    root._pendingBackupId = backupRow.backupId
                                    root._pendingBackupDate = backupRow.createdAt
                                    deleteBackupSlide.reset()
                                    deleteBackupDialog.open()
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    LDialog {
        id: uninstallDxvkDialog
        objectName: "uninstallDxvkDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Math.max(Theme.space3xl * 12, Theme.slideConfirmWidth + leftPadding + rightPadding)
        title: qsTr("Uninstall DXVK?")

        ColumnLayout {
            width: uninstallDxvkDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Restore built-in Wine DLLs for %1?").arg(Prefixes.selectedName)
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LSlideToConfirm {
                id: uninstallDxvkSlide
                objectName: "confirmUninstallDxvkSlide"
                Layout.fillWidth: true
                text: qsTr("Slide to uninstall DXVK")
                busyText: qsTr("Uninstalling...")
                doneText: qsTr("Done")
                destructive: true
                sourceItem: root.backdropSource
                onConfirmed: {
                    Prefixes.uninstallDxvk()
                    uninstallDxvkSlide.finish()
                    uninstallDxvkDialog.accept()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                LButton {
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: uninstallDxvkDialog.reject()
                }
            }
        }
    }

    LDialog {
        id: restoreBackupDialog
        objectName: "restoreBackupDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Math.max(Theme.space3xl * 12, Theme.slideConfirmWidth + leftPadding + rightPadding)
        title: qsTr("Restore Backup?")

        ColumnLayout {
            width: restoreBackupDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Replace current prefix %1 with backup from %2?")
                    .arg(Prefixes.selectedName)
                    .arg(root._pendingBackupDate)
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LSlideToConfirm {
                id: restoreBackupSlide
                objectName: "confirmRestoreBackupSlide"
                Layout.fillWidth: true
                text: qsTr("Slide to restore backup")
                busyText: qsTr("Restoring...")
                doneText: qsTr("Restored")
                destructive: true
                sourceItem: root.backdropSource
                onConfirmed: {
                    Prefixes.restoreBackup(root._pendingBackupId)
                    restoreBackupSlide.finish()
                    restoreBackupDialog.accept()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                LButton {
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: restoreBackupDialog.reject()
                }
            }
        }
    }

    LDialog {
        id: deleteBackupDialog
        objectName: "deleteBackupDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Math.max(Theme.space3xl * 12, Theme.slideConfirmWidth + leftPadding + rightPadding)
        title: qsTr("Delete Backup?")

        ColumnLayout {
            width: deleteBackupDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Delete backup from %1? This cannot be undone.").arg(root._pendingBackupDate)
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LSlideToConfirm {
                id: deleteBackupSlide
                objectName: "confirmDeleteBackupSlide"
                Layout.fillWidth: true
                text: qsTr("Slide to delete backup")
                busyText: qsTr("Deleting...")
                doneText: qsTr("Deleted")
                destructive: true
                sourceItem: root.backdropSource
                onConfirmed: {
                    Prefixes.deleteBackup(root._pendingBackupId)
                    deleteBackupSlide.finish()
                    deleteBackupDialog.accept()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                LButton {
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: deleteBackupDialog.reject()
                }
            }
        }
    }
}
