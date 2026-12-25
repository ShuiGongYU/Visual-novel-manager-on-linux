import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "../../dialogs"

// 元数据设置页：账号登录、敏感图片开关、数据源开关、请求超时、Bangumi Token 与字段优先级
SettingsPageBase {
    id: root
    objectName: "metadataSettingsPage"

    property string _pendingLogoutPlatform: ""

    function _avatarUrl(pathValue) {
        var raw = String(pathValue || "").trim()
        if (raw === "")
            return ""
        if (raw.indexOf("file://") === 0 || raw.indexOf("http://") === 0 || raw.indexOf("https://") === 0)
            return raw
        return "file://" + raw
    }

    function _askLogout(platform, displayName) {
        root._pendingLogoutPlatform = platform
        logoutDialog.ask(
            qsTr("Log out"),
            qsTr("Do you want to log out of %1? Account sync will stop working until you sign in again.").arg(displayName)
        )
    }

    Component.onCompleted: Accounts.refresh()

    Connections {
        target: Accounts
        function onLoggedIn(platform) {
            if (platform === "vndb")
                vndbTokenField.clear()
        }
    }

    // 圆形头像与首字母占位
    component AccountAvatar: Rectangle {
        id: avatarRoot
        property string avatarPath: ""
        property string name: ""
        readonly property url _source: root._avatarUrl(avatarPath)
        readonly property string _initial: name.trim().length > 0 ? name.trim().charAt(0).toUpperCase() : "?"

        width: Theme.controlHeightLg
        height: Theme.controlHeightLg
        Layout.preferredWidth: Theme.controlHeightLg
        Layout.preferredHeight: Theme.controlHeightLg
        radius: Theme.radiusCapsule
        color: Theme.secondaryFill
        border.width: Theme.borderWidth
        border.color: Theme.separator
        clip: true

        Text {
            anchors.centerIn: parent
            visible: avatarImg.status !== Image.Ready
            text: avatarRoot._initial
            font: Theme.headline
            color: Theme.secondaryLabel
        }

        LRoundedImage {
            id: avatarImg
            anchors.fill: parent
            source: avatarRoot._source
            radius: Theme.radiusCapsule
            fillMode: Image.PreserveAspectCrop
            asynchronous: true
            sourceSize: Qt.size(Theme.controlHeightLg * 2, Theme.controlHeightLg * 2)
        }
    }

    LFormSection {
        width: parent.width
        title: qsTr("Accounts")

        // VNDB 账号区
        Item {
            width: parent.width
            implicitHeight: vndbCol.implicitHeight + Theme.spaceMd * 2

            ColumnLayout {
                id: vndbCol
                anchors.fill: parent
                anchors.margins: Theme.spaceMd
                spacing: Theme.spaceSm

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceMd

                    AccountAvatar {
                        visible: Accounts.vndbLoggedIn
                        avatarPath: Accounts.vndbAvatarPath
                        name: Accounts.vndbUsername || "V"
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceXs / 2

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.spaceSm

                            Text {
                                text: "VNDB"
                                font: Theme.body
                                color: Theme.label
                            }

                            LBadge {
                                objectName: "vndbStatusBadge"
                                text: Accounts.vndbLoggedIn
                                    ? (Accounts.vndbUsername !== "" ? Accounts.vndbUsername : qsTr("Connected"))
                                    : qsTr("Not signed in")
                                variant: Accounts.vndbLoggedIn ? "success" : "neutral"
                            }
                        }

                        Text {
                            objectName: "vndbDescriptionText"
                            Layout.fillWidth: true
                            text: Accounts.vndbLoggedIn
                                ? qsTr("Signed in to VNDB as %1").arg(Accounts.vndbUsername || "VNDB")
                                : qsTr("Create a personal token on vndb.org with listread and listwrite permissions.")
                            font: Theme.footnote
                            color: Theme.secondaryLabel
                            wrapMode: Text.WordWrap
                        }
                    }

                    LButton {
                        objectName: "vndbLogoutButton"
                        visible: Accounts.vndbLoggedIn
                        variant: "plain"
                        destructive: true
                        text: qsTr("Log out")
                        onClicked: root._askLogout("vndb", "VNDB")
                    }

                    LButton {
                        objectName: "vndbGetTokenButton"
                        visible: !Accounts.vndbLoggedIn
                        variant: "bordered"
                        iconName: "external-link"
                        text: qsTr("Get Token")
                        onClicked: Accounts.login("vndb")
                    }
                }

                // 未登录时显示 Token 输入与提交按钮，窄窗口自动换行
                Flow {
                    Layout.fillWidth: true
                    visible: !Accounts.vndbLoggedIn
                    spacing: Theme.spaceSm

                    SecretField {
                        id: vndbTokenField
                        width: Math.min(parent.width, Theme.space3xl * 11)
                        fieldObjectName: "vndbTokenField"
                        placeholderText: qsTr("Paste VNDB token...")
                        enabled: !Accounts.vndbBusy
                    }

                    LButton {
                        objectName: "vndbSubmitButton"
                        visible: !Accounts.vndbBusy
                        variant: "prominent"
                        text: qsTr("Sign in")
                        onClicked: Accounts.submitVndbToken(vndbTokenField.inputText)
                    }

                    LButton {
                        objectName: "vndbCancelButton"
                        visible: Accounts.vndbBusy
                        variant: "bordered"
                        text: qsTr("Cancel")
                        onClicked: Accounts.cancel("vndb")
                    }
                }

                RowLayout {
                    objectName: "vndbBusyRow"
                    Layout.fillWidth: true
                    visible: Accounts.vndbBusy
                    spacing: Theme.spaceSm

                    LProgressBar {
                        Layout.fillWidth: true
                        Layout.maximumWidth: Theme.space3xl * 8
                        indeterminate: true
                    }

                    Text {
                        text: qsTr("Verifying token...")
                        font: Theme.footnote
                        color: Theme.secondaryLabel
                    }
                }

                Text {
                    objectName: "vndbErrorText"
                    Layout.fillWidth: true
                    visible: Accounts.vndbErrorText !== ""
                    text: Accounts.vndbErrorText
                    font: Theme.footnote
                    color: Theme.danger
                    wrapMode: Text.WordWrap
                }
            }
        }

        // Bangumi 账号区
        Item {
            width: parent.width
            implicitHeight: bgmCol.implicitHeight + Theme.spaceMd * 2

            Rectangle {
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.leftMargin: Theme.spaceMd
                anchors.rightMargin: Theme.spaceMd
                height: Theme.borderWidth
                color: Theme.separator
            }

            ColumnLayout {
                id: bgmCol
                anchors.fill: parent
                anchors.margins: Theme.spaceMd
                spacing: Theme.spaceSm

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceMd

                    AccountAvatar {
                        visible: Accounts.bangumiOAuthLoggedIn
                        avatarPath: Accounts.bangumiAvatarPath
                        name: Accounts.bangumiDisplayName || "B"
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceXs / 2

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.spaceSm

                            Text {
                                text: "Bangumi"
                                font: Theme.body
                                color: Theme.label
                            }

                            LBadge {
                                objectName: "bangumiStatusBadge"
                                text: {
                                    if (Accounts.bangumiReauthRequired)
                                        return qsTr("Sign in required")
                                    if (Accounts.bangumiOAuthLoggedIn)
                                        return Accounts.bangumiDisplayName !== "" ? Accounts.bangumiDisplayName : qsTr("Connected")
                                    if (Accounts.bangumiUsesManualToken)
                                        return qsTr("Manual token")
                                    return qsTr("Not signed in")
                                }
                                variant: {
                                    if (Accounts.bangumiReauthRequired)
                                        return "warning"
                                    if (Accounts.bangumiOAuthLoggedIn)
                                        return "success"
                                    return "neutral"
                                }
                            }
                        }

                        Text {
                            objectName: "bangumiDescriptionText"
                            Layout.fillWidth: true
                            text: {
                                if (!Accounts.bangumiWebLoginAvailable && !Accounts.bangumiOAuthLoggedIn)
                                    return qsTr("Web sign-in is unavailable in this build. You can still use a manual Bangumi token below.")
                                if (Accounts.bangumiReauthRequired)
                                    return qsTr("Your Bangumi session expired. Please sign in again.")
                                if (Accounts.bangumiOAuthLoggedIn)
                                    return qsTr("Signed in to Bangumi as %1").arg(Accounts.bangumiDisplayName || "Bangumi")
                                if (Accounts.bangumiUsesManualToken)
                                    return qsTr("Currently using the manual Bangumi token configured below.")
                                return qsTr("Sign in with your Bangumi account in the browser.")
                            }
                            font: Theme.footnote
                            color: Accounts.bangumiReauthRequired ? Theme.warning : Theme.secondaryLabel
                            wrapMode: Text.WordWrap
                        }
                    }

                    LButton {
                        objectName: "bangumiWebLoginButton"
                        visible: !Accounts.bangumiBusy && (!Accounts.bangumiOAuthLoggedIn || Accounts.bangumiReauthRequired)
                        variant: Accounts.bangumiReauthRequired ? "prominent" : "bordered"
                        enabled: Accounts.bangumiWebLoginAvailable
                        text: Accounts.bangumiReauthRequired ? qsTr("Sign in again") : qsTr("Web Sign-In")
                        onClicked: Accounts.login("bangumi")
                    }

                    LButton {
                        objectName: "bangumiCancelButton"
                        visible: Accounts.bangumiBusy
                        variant: "bordered"
                        text: qsTr("Cancel")
                        onClicked: Accounts.cancel("bangumi")
                    }

                    LButton {
                        objectName: "bangumiLogoutButton"
                        visible: Accounts.bangumiOAuthLoggedIn
                        variant: "plain"
                        destructive: true
                        text: qsTr("Log out")
                        onClicked: root._askLogout("bangumi", "Bangumi")
                    }
                }

                RowLayout {
                    objectName: "bangumiBusyRow"
                    Layout.fillWidth: true
                    visible: Accounts.bangumiBusy
                    spacing: Theme.spaceSm

                    LProgressBar {
                        Layout.fillWidth: true
                        Layout.maximumWidth: Theme.space3xl * 8
                        indeterminate: true
                    }

                    Text {
                        text: qsTr("Waiting for browser authorization...")
                        font: Theme.footnote
                        color: Theme.secondaryLabel
                    }
                }

                Text {
                    objectName: "bangumiUnavailableNote"
                    Layout.fillWidth: true
                    visible: !Accounts.bangumiWebLoginAvailable && Accounts.bangumiOAuthLoggedIn
                    text: qsTr("Web sign-in is unavailable in this build. You can still use a manual Bangumi token below.")
                    font: Theme.footnote
                    color: Theme.secondaryLabel
                    wrapMode: Text.WordWrap
                }

                Text {
                    objectName: "bangumiErrorText"
                    Layout.fillWidth: true
                    visible: Accounts.bangumiErrorText !== ""
                    text: Accounts.bangumiErrorText
                    font: Theme.footnote
                    color: Theme.danger
                    wrapMode: Text.WordWrap
                }

                Rectangle {
                    Layout.fillWidth: true
                    height: Theme.borderWidth
                    color: Theme.separator
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceMd

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceXs / 2

                        Text {
                            text: qsTr("Auto-sync status and rating")
                            font: Theme.body
                            color: (Accounts.bangumiOAuthLoggedIn || Accounts.bangumiUsesManualToken)
                                ? Theme.label
                                : Theme.tertiaryLabel
                        }

                        Text {
                            Layout.fillWidth: true
                            text: qsTr("Automatically sync changes to Bangumi when play status or rating is updated. Does not affect comment uploads.")
                            font: Theme.footnote
                            color: Theme.secondaryLabel
                            wrapMode: Text.WordWrap
                        }
                    }

                    LSwitch {
                        id: bangumiAutoSyncSwitch
                        objectName: "bangumiAutoSyncStateSwitch"
                        enabled: Accounts.bangumiOAuthLoggedIn || Accounts.bangumiUsesManualToken
                        checked: MetadataSettings.bangumiAutoSyncState
                        onToggled: MetadataSettings.bangumiAutoSyncState = checked
                    }
                }
            }
        }
    }

    LFormSection {
        width: parent.width
        title: qsTr("Display")

        LFormRow {
            label: qsTr("Game title language")
            description: qsTr("Choose which matched title to display on cards and pages. Manually edited names are always preserved.")
            LComboBox {
                id: titleLanguageCombo
                objectName: "metadataTitleLanguageCombo"
                sourceItem: root.backdropSource
                model: MetadataSettings.titleLanguageOptions
                textRole: "label"
                valueRole: "value"
                currentIndex: {
                    var opts = MetadataSettings.titleLanguageOptions
                    for (var i = 0; i < opts.length; ++i) {
                        if (opts[i].value === MetadataSettings.titleLanguage)
                            return i
                    }
                    return 0
                }
                onActivated: {
                    if (currentValue !== undefined)
                        MetadataSettings.titleLanguage = String(currentValue)
                }
            }
        }

        LFormRow {
            label: qsTr("Blur sensitive images")
            description: qsTr("Blur images flagged as sensitive by default; click an image to reveal it for the current session.")
            LSwitch {
                objectName: "metadataBlurSensitiveSwitch"
                checked: MetadataSettings.blurSensitiveImages
                onToggled: MetadataSettings.blurSensitiveImages = checked
            }
        }
    }

    LFormSection {
        width: parent.width
        title: qsTr("Metadata Sources")

        LFormRow {
            label: "VNDB"
            description: qsTr("Query visual novel metadata and covers from vndb.org")
            LSwitch {
                objectName: "metadataVndbSwitch"
                checked: MetadataSettings.vndbEnabled
                onToggled: MetadataSettings.vndbEnabled = checked
            }
        }

        LFormRow {
            label: "Bangumi"
            description: qsTr("Query Chinese titles, summaries, ratings and tags from api.bgm.tv")
            LSwitch {
                objectName: "metadataBangumiSwitch"
                checked: MetadataSettings.bangumiEnabled
                onToggled: MetadataSettings.bangumiEnabled = checked
            }
        }

        LFormRow {
            label: qsTr("Ymgal")
            description: qsTr("Query Chinese visual novel metadata and developers from ymgal.games")
            LSwitch {
                objectName: "metadataYmgalSwitch"
                checked: MetadataSettings.ymgalEnabled
                onToggled: MetadataSettings.ymgalEnabled = checked
            }
        }
    }

    LFormSection {
        width: parent.width
        title: qsTr("Request & Authentication")

        LFormRow {
            label: qsTr("Request timeout")
            description: qsTr("Maximum wait time for each metadata request")
            LSpinBox {
                objectName: "metadataTimeoutSpinBox"
                from: 1
                to: 120
                value: MetadataSettings.timeoutSeconds
                suffix: qsTr("s")
                onValueModified: MetadataSettings.timeoutSeconds = value
            }
        }

        LFormRow {
            label: qsTr("Bangumi Token (Optional)")
            description: qsTr("Optional personal access token for Bangumi API requests. Web sign-in takes priority when signed in.")
            SecretField {
                fieldObjectName: "bangumiTokenField"
                text: MetadataSettings.bangumiToken
                placeholderText: qsTr("Enter Bangumi access token...")
                onCommitted: function(value) {
                    MetadataSettings.bangumiToken = value
                    Accounts.refresh()
                }
            }
        }
    }

    LFormSection {
        width: parent.width
        title: qsTr("Field Priorities")

        Repeater {
            model: MetadataSettings.fieldPriorities

            delegate: LFormRow {
                id: fieldRow
                required property var modelData

                label: fieldRow.modelData.label
                description: qsTr("Order of preference when merging from multiple sources")

                RowLayout {
                    spacing: Theme.spaceXs

                    Repeater {
                        model: fieldRow.modelData.order

                        delegate: RowLayout {
                            id: sourceItem
                            required property string modelData
                            required property int index

                            spacing: Theme.spaceXs / 2

                            LIconButton {
                                visible: sourceItem.index > 0
                                iconName: "chevron-left"
                                tooltipText: qsTr("Move left (higher priority)")
                                onClicked: MetadataSettings.moveSourcePriority(
                                    fieldRow.modelData.field,
                                    sourceItem.modelData,
                                    -1
                                )
                            }

                            LBadge {
                                text: MetadataSettings.sourceLabel(sourceItem.modelData)
                            }
                        }
                    }
                }
            }
        }

        LFormRow {
            label: qsTr("Reset field priorities")
            LButton {
                objectName: "resetMetadataPrioritiesButton"
                variant: "bordered"
                text: qsTr("Reset")
                onClicked: MetadataSettings.resetPriorities()
            }
        }
    }

    ConfirmDialog {
        id: logoutDialog
        objectName: "accountLogoutDialog"
        parent: root.dialogParent
        sourceItem: root.backdropSource
        confirmText: qsTr("Log out")
        destructive: true
        onConfirmed: {
            if (root._pendingLogoutPlatform !== "") {
                Accounts.logout(root._pendingLogoutPlatform)
                root._pendingLogoutPlatform = ""
            }
        }
    }
}
