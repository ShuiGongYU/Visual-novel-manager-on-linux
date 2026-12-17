import QtQuick
import QtQuick.Layouts
import theme 1.0
import components 1.0

// 确认框：确认 / 可选的备选 / 取消三个出口，确认按钮可标为破坏性
LDialog {
    id: root

    property string message: ""
    property string confirmText: qsTr("OK")
    property string alternateText: ""
    property bool destructive: false

    signal confirmed()
    signal alternated()

    function ask(titleText, messageText) {
        title = titleText
        message = messageText
        open()
    }

    implicitWidth: Math.max(Theme.space3xl * 12, buttons.implicitWidth + leftPadding + rightPadding)

    ColumnLayout {
        width: root.availableWidth
        spacing: Theme.spaceMd

        Text {
            Layout.fillWidth: true
            text: root.message
            font: Theme.body
            color: Theme.secondaryLabel
            wrapMode: Text.WordWrap
        }

        RowLayout {
            id: buttons
            Layout.fillWidth: true
            spacing: Theme.spaceMd

            Item { Layout.fillWidth: true }

            LButton {
                objectName: "confirmCancelButton"
                variant: "plain"
                text: qsTr("Cancel")
                onClicked: root.reject()
            }

            LButton {
                objectName: "confirmAlternateButton"
                visible: root.alternateText !== ""
                variant: "bordered"
                text: root.alternateText
                onClicked: {
                    root.accept()
                    root.alternated()
                }
            }

            LButton {
                objectName: "confirmAcceptButton"
                variant: "prominent"
                destructive: root.destructive
                text: root.confirmText
                onClicked: {
                    root.accept()
                    root.confirmed()
                }
            }
        }
    }
}
