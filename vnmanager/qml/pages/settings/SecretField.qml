import QtQuick
import QtQuick.Layouts
import theme 1.0
import components 1.0

// 密文输入行：右侧图标按钮切换明文显示，失焦或回车提交
RowLayout {
    id: root

    property string text: ""
    property string placeholderText: ""
    property int fieldWidth: Theme.space3xl * 10
    property string fieldObjectName: ""
    property bool revealed: false
    property alias inputText: field.text

    signal committed(string text)

    function clear() {
        field.text = ""
        root.revealed = false
    }

    spacing: Theme.spaceSm

    LTextField {
        id: field
        objectName: root.fieldObjectName
        Layout.fillWidth: true
        Layout.preferredWidth: root.fieldWidth
        Layout.minimumWidth: Theme.space3xl * 3
        text: root.text
        placeholderText: root.placeholderText
        echoMode: root.revealed ? TextInput.Normal : TextInput.Password
        onEditingFinished: {
            if (text !== root.text)
                root.committed(text)
        }
    }

    LIconButton {
        iconName: root.revealed ? "eye-off" : "eye"
        tooltipText: qsTr("Show/Hide")
        onClicked: root.revealed = !root.revealed
    }
}
