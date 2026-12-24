import QtQuick
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// Google Drive 设备码登录面板：申请中、等待授权与失败三种状态，成功后由模型自动关闭
LSheet {
    id: root
    objectName: "gdriveLoginSheet"

    readonly property bool _isError: GdriveAuth.state === "error"

    title: qsTr("Sign in to Google Drive")
    sheetWidth: Theme.space3xl * 13

    onAboutToHide: {
        if (GdriveAuth.visible)
            GdriveAuth.cancel()
    }

    Connections {
        target: GdriveAuth

        function onVisibleChanged() {
            if (GdriveAuth.visible && !root.opened)
                root.open()
            else if (!GdriveAuth.visible && root.opened)
                root.close()
        }
    }

    Text {
        Layout.fillWidth: true
        text: {
            if (GdriveAuth.state === "waiting")
                return qsTr("Enter this code at the link below:")
            if (root._isError)
                return GdriveAuth.errorText
            return qsTr("Requesting device code...")
        }
        font: Theme.body
        color: root._isError ? Theme.danger : Theme.secondaryLabel
        wrapMode: Text.WordWrap
    }

    LReveal { id: codeReveal; shown: GdriveAuth.state === "waiting" }

    RowLayout {
        Layout.fillWidth: true
        visible: codeReveal.shown
        opacity: codeReveal.value
        spacing: Theme.spaceSm

        Text {
            objectName: "gdriveUserCode"
            text: GdriveAuth.userCode
            font: Theme.largeTitle
            color: Theme.label
        }

        LButton {
            objectName: "gdriveCopyCodeButton"
            variant: "bordered"
            iconName: "copy"
            text: qsTr("Copy")
            onClicked: GdriveAuth.copyCode()
        }

        Item { Layout.fillWidth: true }
    }

    LButton {
        objectName: "gdriveOpenLinkButton"
        Layout.fillWidth: true
        visible: codeReveal.shown
        opacity: codeReveal.value
        variant: "plain"
        iconName: "external-link"
        text: GdriveAuth.verificationUrl
        onClicked: GdriveAuth.openVerification()
    }

    LProgressBar {
        Layout.fillWidth: true
        visible: GdriveAuth.state === "requesting" || GdriveAuth.state === "waiting"
        indeterminate: true
    }

    footerData: [
        Item { Layout.fillWidth: true },
        LButton {
            objectName: "gdriveCancelButton"
            variant: "bordered"
            text: root._isError ? qsTr("Close") : qsTr("Cancel")
            onClicked: root.close()
        }
    ]
}
