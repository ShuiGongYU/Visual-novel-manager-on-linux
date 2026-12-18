import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "../../dialogs"

// 存档设置：存档管理开关与入口、Google Drive 凭据与账号状态
SettingsPageBase {
    id: root
    objectName: "savedataSettingsPage"

    readonly property bool _enabled: Boolean(root.v("savedata_management.enabled"))
    readonly property string _guideUrl: "https://github.com/ShuiGongYU/Visual-novel-manager-on-linux/wiki/Google-Drive-Cloud-Project-Setup"

    Component.onCompleted: AppSettings.refreshGdrive()

    LFormSection {
        width: parent.width
        title: qsTr("Savedata Management")

        LFormRow {
            label: qsTr("Savedata management")
            LSwitch {
                objectName: "savedataEnableSwitch"
                checked: root._enabled
                onToggled: AppSettings.setValue("savedata_management.enabled", checked)
            }
        }

        LFormRow {
            label: qsTr("Auto Detect Save")
            description: qsTr("Automatically tries to auto detect the save data folder for the game after closing the game if it hasn't been set")
            enabled: root._enabled
            LSwitch {
                objectName: "autoDetectSwitch"
                checked: root.v("savedata_management.auto_detect_save")
                onToggled: AppSettings.setValue("savedata_management.auto_detect_save", checked)
            }
        }

        LFormRow {
            label: qsTr("Manage savedata")
            enabled: root._enabled
            LButton {
                objectName: "manageSavedataButton"
                variant: "bordered"
                text: qsTr("Manage Savedata")
                onClicked: SavedataManagement.requestWindow()
            }
        }
    }

    LFormSection {
        width: parent.width
        title: qsTr("Google Drive Options")

        LFormRow {
            label: qsTr("Google cloud setup guide")
            LButton {
                variant: "plain"
                iconName: "external-link"
                text: qsTr("Open guide")
                onClicked: AppSettings.openUrl(root._guideUrl)
            }
        }

        LFormRow {
            label: qsTr("Automatically enable")
            description: qsTr("Automatically enables GDrive Sync for all new games (Recommended). Recommended to enable the sync from the start in secondary devices. Will autofetch and create the savedata folder and avoid conflicts.")
            enabled: root._enabled && AppSettings.gdriveLoggedIn
            LSwitch {
                objectName: "gdriveAllGamesSwitch"
                checked: AppSettings.gdriveLoggedIn && root.v("savedata_management.gdrive_all_games")
                onToggled: AppSettings.setValue("savedata_management.gdrive_all_games", checked)
            }
        }

        LFormRow {
            label: qsTr("Gdrive Client ID")
            enabled: root._enabled
            SecretField {
                fieldObjectName: "gdriveClientIdField"
                text: String(root.v("savedata_management.gdrive_client_id"))
                onCommitted: function(value) { AppSettings.setGdriveCredential("client_id", value) }
            }
        }

        LFormRow {
            label: qsTr("Gdrive Client Secret")
            enabled: root._enabled
            SecretField {
                fieldObjectName: "gdriveClientSecretField"
                text: String(root.v("savedata_management.gdrive_client_secret"))
                onCommitted: function(value) { AppSettings.setGdriveCredential("client_secret", value) }
            }
        }

        LFormRow {
            label: qsTr("Gdrive Account")
            enabled: root._enabled

            Rectangle {
                width: Theme.spaceSm
                height: Theme.spaceSm
                radius: Theme.radiusCapsule
                color: AppSettings.gdriveLoggedIn ? Theme.success : Theme.tertiaryLabel
            }

            Text {
                objectName: "gdriveStatusText"
                text: AppSettings.gdriveLoggedIn ? qsTr("Connected") : qsTr("Not connected")
                font: Theme.body
                color: Theme.label
            }

            LButton {
                id: authButton
                objectName: "gdriveAuthButton"
                variant: "plain"
                destructive: AppSettings.gdriveLoggedIn
                text: AppSettings.gdriveLoggedIn ? qsTr("Log out") : qsTr("Sign in to Google Drive")
                onClicked: {
                    if (AppSettings.gdriveLoggedIn) {
                        logoutDialog.ask(
                            qsTr("Log out"),
                            qsTr("Do you want to log out of Google Drive? Gdrive sync will stop working until you sign in again.")
                        )
                        return
                    }
                    // 让凭据输入框先失焦提交，再读取凭据发起登录
                    authButton.forceActiveFocus()
                    GdriveAuth.start()
                }
            }
        }
    }

    ConfirmDialog {
        id: logoutDialog
        objectName: "gdriveLogoutDialog"
        parent: root.dialogParent
        backgroundItem: root.dialogBackground
        sourceItem: root.backdropSource
        confirmText: qsTr("Log out")
        destructive: true
        onConfirmed: AppSettings.logoutGdrive()
    }
}
