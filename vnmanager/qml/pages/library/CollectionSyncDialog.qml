import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 账号收藏同步差异确认对话框：逐字段勾选，写入期间禁止关闭与重复提交
LDialog {
    id: root
    objectName: "collectionSyncDialog"

    readonly property bool isApplying: CollectionSync.state === "applying"
    readonly property bool isPreviewing: CollectionSync.state === "previewing"
    readonly property bool isReadyLike: CollectionSync.state === "ready"
        || CollectionSync.state === "remote_changed"
        || CollectionSync.state === "local_changed"
    readonly property bool isDone: CollectionSync.state === "done"
    readonly property bool isBlockedState: CollectionSync.state === "not_logged_in"
        || CollectionSync.state === "no_id"
        || CollectionSync.state === "error"

    signal matchRequested()

    modal: true
    closePolicy: isApplying ? Popup.NoAutoClose : Popup.CloseOnEscape
    implicitWidth: Math.min(parent ? parent.width - Theme.space2xl * 2 : 560, 560)
    title: {
        var plat = CollectionSync.platform === "bangumi" ? "Bangumi" : "VNDB"
        return CollectionSync.direction === "download"
            ? qsTr("Pull from %1").arg(plat)
            : qsTr("Upload to %1").arg(plat)
    }

    function _fieldLabel(field) {
        switch (field) {
        case "status": return qsTr("Play Status")
        case "rating": return qsTr("Rating")
        case "comment": return qsTr("Comment")
        case "private_comment": return qsTr("Private Comment")
        default: return field
        }
    }

    function _formatValue(field, val) {
        if (field === "status") {
            switch (String(val || "")) {
            case "not_started": return qsTr("Not Started")
            case "playing": return qsTr("Playing")
            case "completed": return qsTr("Completed")
            case "on_hold": return qsTr("On Hold")
            default: return "—"
            }
        }
        if (field === "rating") {
            var n = Number(val || 0)
            return n > 0 ? (n + " / 10") : qsTr("Unrated")
        }
        if (field === "private_comment") {
            return Boolean(val) ? qsTr("Private") : qsTr("Public")
        }
        var s = String(val || "").trim()
        return s !== "" ? s : "—"
    }

    function _hintText(key) {
        switch (String(key || "")) {
        case "mapped_dropped_to_on_hold":
            return qsTr("Remote \"Dropped\" is mapped to \"On Hold\".")
        case "mapped_wishlist_to_not_started":
            return qsTr("Remote \"Wishlist\" is mapped to \"Not Started\".")
        case "bangumi_new_collection_requires_status":
            return qsTr("Creating a new Bangumi collection requires selecting a play status first.")
        case "skip_not_started_status":
            return qsTr("\"Not Started\" status will not be uploaded.")
        case "skip_unrated":
            return qsTr("Unrated games will not upload a rating.")
        case "skip_clear_comment":
            return qsTr("Source comment is empty; unchecked by default to avoid clearing the existing one.")
        case "skip_clear_rating":
            return qsTr("Remote rating is empty; unchecked by default to avoid clearing local rating.")
        case "skip_make_public":
            return qsTr("This would make the comment public; unchecked by default to protect privacy.")
        case "remote_not_collected":
            return qsTr("This game is not in your online collection yet.")
        default:
            return ""
        }
    }

    contentItem: ColumnLayout {
        spacing: Theme.spaceMd

        LProgressBar {
            Layout.fillWidth: true
            visible: root.isPreviewing || root.isApplying
            indeterminate: true
        }

        Text {
            objectName: "syncStatusText"
            Layout.fillWidth: true
            visible: CollectionSync.statusText !== ""
            text: CollectionSync.statusText
            font: Theme.callout
            color: root.isDone ? Theme.successText : Theme.secondaryLabel
            wrapMode: Text.WordWrap
        }

        Rectangle {
            Layout.fillWidth: true
            visible: root.isBlockedState && CollectionSync.errorText !== ""
            implicitHeight: errText.implicitHeight + Theme.spaceSm * 2
            radius: Theme.radiusControl
            color: Theme.dangerSubtle

            Text {
                id: errText
                objectName: "syncErrorText"
                anchors.fill: parent
                anchors.margins: Theme.spaceSm
                text: CollectionSync.errorText
                font: Theme.callout
                color: Theme.danger
                wrapMode: Text.WordWrap
            }
        }

        Rectangle {
            Layout.fillWidth: true
            visible: root.isReadyLike && CollectionSync.blockedHintKey !== ""
            implicitHeight: blockedHintLabel.implicitHeight + Theme.spaceSm * 2
            radius: Theme.radiusControl
            color: Theme.warningSubtle

            Text {
                id: blockedHintLabel
                objectName: "syncBlockedHintText"
                anchors.fill: parent
                anchors.margins: Theme.spaceSm
                text: root._hintText(CollectionSync.blockedHintKey)
                font: Theme.callout
                color: Theme.warning
                wrapMode: Text.WordWrap
            }
        }

        Flickable {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(diffCol.implicitHeight, 340)
            visible: root.isReadyLike && (CollectionSync.diffs || []).length > 0
            clip: true
            contentWidth: width
            contentHeight: diffCol.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: LScrollBar {}

            ColumnLayout {
                id: diffCol
                width: parent.width
                spacing: Theme.spaceSm

                Repeater {
                    model: CollectionSync.diffs

                    delegate: Rectangle {
                        id: diffRow
                        required property var modelData
                        readonly property string fieldKey: String(modelData.field || "")
                        readonly property string hintStr: root._hintText(modelData.hintKey)

                        Layout.fillWidth: true
                        implicitHeight: diffInner.implicitHeight + Theme.spaceSm * 2
                        radius: Theme.radiusControl
                        color: modelData.changed ? Theme.secondaryFill : "transparent"
                        border.width: Theme.borderWidth
                        border.color: modelData.changed ? Theme.separator : Theme.quaternaryLabel

                        ColumnLayout {
                            id: diffInner
                            anchors.fill: parent
                            anchors.margins: Theme.spaceSm
                            spacing: Theme.spaceXs

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spaceSm

                                LCheckBox {
                                    objectName: "syncCheck_" + diffRow.fieldKey
                                    checked: Boolean(diffRow.modelData.selected)
                                    enabled: Boolean(diffRow.modelData.selectable) && !root.isApplying
                                    onToggled: CollectionSync.setFieldSelected(diffRow.fieldKey, checked)
                                }

                                Text {
                                    text: root._fieldLabel(diffRow.fieldKey)
                                    font: Theme.headline
                                    color: diffRow.modelData.changed ? Theme.label : Theme.secondaryLabel
                                }

                                Item { Layout.fillWidth: true }

                                LBadge {
                                    visible: !diffRow.modelData.changed
                                    text: qsTr("Unchanged")
                                    variant: "neutral"
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                Layout.leftMargin: Theme.space2xl
                                spacing: Theme.spaceMd

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Text {
                                        text: qsTr("Local")
                                        font: Theme.footnote
                                        color: Theme.secondaryLabel
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: root._formatValue(diffRow.fieldKey, diffRow.modelData.localValue)
                                        textFormat: Text.PlainText
                                        font: Theme.callout
                                        color: Theme.label
                                        wrapMode: Text.WordWrap
                                    }
                                }

                                LIcon {
                                    name: CollectionSync.direction === "download" ? "chevron-left" : "chevron-right"
                                    size: Theme.iconSm
                                    color: Theme.secondaryLabel
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Text {
                                        text: qsTr("Online")
                                        font: Theme.footnote
                                        color: Theme.secondaryLabel
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: root._formatValue(diffRow.fieldKey, diffRow.modelData.remoteValue)
                                        textFormat: Text.PlainText
                                        font: Theme.callout
                                        color: Theme.label
                                        wrapMode: Text.WordWrap
                                    }
                                }
                            }

                            Text {
                                Layout.fillWidth: true
                                Layout.leftMargin: Theme.space2xl
                                visible: diffRow.hintStr !== ""
                                text: diffRow.hintStr
                                font: Theme.footnote
                                color: Theme.warning
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }
            }
        }

        Text {
            Layout.fillWidth: true
            visible: CollectionSync.state === "not_logged_in"
            text: qsTr("Open Settings → Metadata to sign in to your account.")
            font: Theme.footnote
            color: Theme.secondaryLabel
            wrapMode: Text.WordWrap
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceSm

            LButton {
                objectName: "syncLinkIdButton"
                visible: CollectionSync.state === "no_id"
                variant: "bordered"
                text: qsTr("Match Metadata")
                onClicked: {
                    CollectionSync.cancel()
                    root.close()
                    root.matchRequested()
                }
            }

            Item { Layout.fillWidth: true }

            LButton {
                objectName: "syncCancelButton"
                variant: "bordered"
                enabled: !root.isApplying
                text: root.isDone ? qsTr("Close") : qsTr("Cancel")
                onClicked: {
                    CollectionSync.cancel()
                    root.close()
                }
            }

            LButton {
                objectName: "syncConfirmButton"
                visible: root.isReadyLike
                variant: "prominent"
                enabled: CollectionSync.hasSelectedChanges && !root.isApplying
                text: CollectionSync.direction === "download"
                    ? qsTr("Apply Pull")
                    : qsTr("Apply Upload")
                onClicked: CollectionSync.confirm()
            }
        }
    }
}
