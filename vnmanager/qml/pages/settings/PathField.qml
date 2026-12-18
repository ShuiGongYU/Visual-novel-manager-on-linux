import QtQuick
import QtQuick.Layouts
import theme 1.0
import components 1.0

// 路径输入行：文本框失焦或回车提交，右侧「Browse...」交由页面弹出选择器
RowLayout {
    id: root

    property string text: ""
    property string placeholderText: ""
    property int fieldWidth: Theme.space3xl * 10
    readonly property int browseWidth: Theme.space3xl * 3
    // 与同表单内纯文本框对齐用的总宽
    readonly property int totalWidth: fieldWidth + spacing + browseWidth
    property string fieldObjectName: ""
    property string browseObjectName: ""

    signal committed(string text)
    signal browseRequested()

    spacing: Theme.spaceSm

    LTextField {
        id: field
        objectName: root.fieldObjectName
        Layout.preferredWidth: root.fieldWidth
        text: root.text
        placeholderText: root.placeholderText
        onEditingFinished: {
            if (text !== root.text)
                root.committed(text)
        }
    }

    LButton {
        objectName: root.browseObjectName
        Layout.preferredWidth: root.browseWidth
        variant: "bordered"
        text: qsTr("Browse...")
        onClicked: root.browseRequested()
    }
}
