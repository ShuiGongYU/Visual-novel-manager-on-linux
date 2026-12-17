import QtQuick
import QtQuick.Layouts
import theme 1.0
import components 1.0

// 单按钮提示框：标题与正文由 show() 在打开前写入
LDialog {
    id: root

    property string message: ""

    function show(titleText, messageText) {
        title = titleText
        message = messageText
        open()
    }

    implicitWidth: Theme.space3xl * 12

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
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            LButton {
                objectName: "noticeOkButton"
                variant: "prominent"
                text: qsTr("OK")
                onClicked: root.accept()
            }
        }
    }
}
