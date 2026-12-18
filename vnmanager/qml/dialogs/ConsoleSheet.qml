import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 通用控制台面板：绑定 Console 单例，运行中禁止关闭，输出变化自动滚到底
LSheet {
    id: root
    objectName: "consoleSheet"

    title: Console.title
    sheetWidth: Theme.space3xl * 22
    closeOnEscape: !Console.running
    closable: !Console.running

    onClosed: {
        if (!Console.running && Console.visible)
            Console.close()
    }

    Connections {
        target: Console

        function onVisibleChanged() {
            if (Console.visible && !root.opened)
                root.open()
            else if (!Console.visible && root.opened)
                root.close()
        }

        function onTextChanged() {
            Qt.callLater(function() {
                outputArea.scrollToBottom()
            })
        }
    }

    LTextArea {
        id: outputArea
        objectName: "consoleOutputArea"
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.space3xl * 11
        mono: true
        readOnly: true
        wrapMode: TextEdit.Wrap
        text: Console.text
    }

    footerData: [
        Item { Layout.fillWidth: true },
        LButton {
            objectName: "consoleCancelButton"
            variant: "bordered"
            destructive: true
            visible: Console.running
            enabled: Console.running
            text: qsTr("Cancel")
            onClicked: Console.cancel()
        },
        LButton {
            objectName: "consoleCloseButton"
            variant: Console.succeeded ? "prominent" : "bordered"
            enabled: !Console.running
            text: qsTr("Close")
            onClicked: Console.close()
        }
    ]
}
