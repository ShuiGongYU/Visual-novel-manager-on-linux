import QtQuick
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 系统信息：只读行列表，进入页面时触发一次后台采集
SettingsPageBase {
    id: root
    objectName: "systemInfoSettingsPage"

    Component.onCompleted: SystemInfo.refresh()

    LFormSection {
        width: parent.width
        title: qsTr("System Info")

        Repeater {
            model: SystemInfo.rows

            LFormRow {
                required property var modelData

                label: modelData.label

                Text {
                    objectName: "systemInfoValue_" + modelData.key
                    Layout.maximumWidth: Theme.space3xl * 14
                    horizontalAlignment: Text.AlignRight
                    text: modelData.value
                    font: Theme.body
                    color: modelData.state === "ok" ? Theme.success
                        : (modelData.state === "missing" ? Theme.danger : Theme.secondaryLabel)
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                }
            }
        }
    }
}
