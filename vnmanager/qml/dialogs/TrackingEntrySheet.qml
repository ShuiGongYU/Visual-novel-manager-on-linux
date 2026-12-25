import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 单条时长记录弹窗：新增手动记录与编辑单条 CSV 记录共用
LSheet {
    id: root
    objectName: "trackingEntrySheet"

    readonly property var form: TrackingEntries.form

    title: form.mode === "add" ? qsTr("Add Tracking Entry") : qsTr("Edit Tracking Entry")
    sheetWidth: Theme.space3xl * 16

    function _syncFields() {
        if (startField.text !== form.start)
            startField.text = form.start
        if (endField.text !== form.end)
            endField.text = form.end
        if (durationField.text !== form.duration)
            durationField.text = form.duration
        if (activeField.text !== form.activeTime)
            activeField.text = form.activeTime
        if (titleField.text !== form.title)
            titleField.text = form.title
        if (statusField.text !== form.status)
            statusField.text = form.status
        if (tagsField.text !== form.tags)
            tagsField.text = form.tags
    }

    onClosed: {
        if (form.visible)
            form.cancel()
    }

    Component.onCompleted: _syncFields()

    Connections {
        target: root.form

        function onVisibleChanged() {
            root._syncFields()
            if (root.form.visible && !root.opened)
                root.open()
            else if (!root.form.visible && root.opened)
                root.close()
        }

        function onFieldsChanged() {
            root._syncFields()
        }
    }

    Rectangle {
        Layout.fillWidth: true
        visible: root.form.errorText !== ""
        implicitHeight: errText.implicitHeight + Theme.spaceSm * 2
        radius: Theme.radiusControl
        color: Theme.dangerSubtle

        Text {
            id: errText
            objectName: "trackingEntryErrorText"
            anchors.fill: parent
            anchors.margins: Theme.spaceSm
            text: root.form.errorText
            font: Theme.callout
            color: Theme.danger
            wrapMode: Text.WordWrap
        }
    }

    LFormSection {
        Layout.fillWidth: true

        LFormRow {
            label: qsTr("Start:")
            LTextField {
                id: startField
                objectName: "entryStartField"
                Layout.preferredWidth: Theme.space3xl * 8
                placeholderText: qsTr("YYYY-MM-DD HH:MM:SS")
                onTextEdited: root.form.start = text
                onTextChanged: if (text === "" && root.form.start !== "") root.form.start = ""
            }
        }

        LFormRow {
            label: qsTr("End:")
            LTextField {
                id: endField
                objectName: "entryEndField"
                Layout.preferredWidth: Theme.space3xl * 8
                placeholderText: qsTr("YYYY-MM-DD HH:MM:SS")
                onTextEdited: root.form.end = text
                onTextChanged: if (text === "" && root.form.end !== "") root.form.end = ""
            }
        }

        LFormRow {
            visible: root.form.mode === "edit"
            label: qsTr("Duration:")
            LTextField {
                id: durationField
                objectName: "entryDurationField"
                Layout.preferredWidth: Theme.space3xl * 8
                placeholderText: qsTr("H:MM:SS")
                onTextEdited: root.form.duration = text
                onTextChanged: if (text === "" && root.form.duration !== "") root.form.duration = ""
            }
        }

        LFormRow {
            label: qsTr("Active time:")
            LTextField {
                id: activeField
                objectName: "entryActiveField"
                Layout.preferredWidth: Theme.space3xl * 8
                placeholderText: qsTr("Hours:minutes:seconds")
                onTextEdited: root.form.activeTime = text
                onTextChanged: if (text === "" && root.form.activeTime !== "") root.form.activeTime = ""
            }
        }

        LFormRow {
            visible: root.form.mode === "edit"
            label: qsTr("App:")
            Text {
                Layout.maximumWidth: Theme.space3xl * 8
                text: Stats.gameName
                font: Theme.callout
                color: Theme.secondaryLabel
                elide: Text.ElideRight
            }
        }

        LFormRow {
            label: qsTr("Title:")
            LTextField {
                id: titleField
                objectName: "entryTitleField"
                Layout.preferredWidth: Theme.space3xl * 8
                onTextEdited: root.form.title = text
                onTextChanged: if (text === "" && root.form.title !== "") root.form.title = ""
            }
        }

        LFormRow {
            visible: root.form.mode === "edit"
            label: qsTr("Status:")
            LTextField {
                id: statusField
                objectName: "entryStatusField"
                Layout.preferredWidth: Theme.space3xl * 8
                onTextEdited: root.form.status = text
                onTextChanged: if (text === "" && root.form.status !== "") root.form.status = ""
            }
        }

        LFormRow {
            label: qsTr("Tags:")
            LTextField {
                id: tagsField
                objectName: "entryTagsField"
                Layout.preferredWidth: Theme.space3xl * 8
                onTextEdited: root.form.tags = text
                onTextChanged: if (text === "" && root.form.tags !== "") root.form.tags = ""
            }
        }
    }

    footerData: [
        Item { Layout.fillWidth: true },
        LButton {
            objectName: "cancelTrackingEntryButton"
            variant: "bordered"
            text: qsTr("Cancel")
            onClicked: root.form.cancel()
        },
        LButton {
            objectName: "saveTrackingEntryButton"
            variant: "prominent"
            text: qsTr("Save")
            onClicked: root.form.submit()
        }
    ]
}
