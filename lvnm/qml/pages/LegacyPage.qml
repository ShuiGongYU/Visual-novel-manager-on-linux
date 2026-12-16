import QtQuick
import QtQuick.Layouts
import theme 1.0
import components 1.0
import lvnm.app 1.0

// 尚未迁移页面的占位视图：展示当前页信息并提供再次打开独立旧窗口的入口
Item {
    id: root

    property var navModel: NavigationModel
    property string pageId: navModel ? navModel.currentPageId : ""
    property string pageTitle: navModel ? navModel.currentTitle : ""
    property string pageIcon: navModel ? navModel.currentIcon : ""

    LCard {
        anchors.centerIn: parent
        width: Math.min(parent.width - Theme.contentInset * 2, Theme.space3xl * 13)
        padding: Theme.space2xl

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceLg

            Rectangle {
                Layout.alignment: Qt.AlignHCenter
                width: Theme.space3xl * 2
                height: Theme.space3xl * 2
                radius: Theme.radiusPanel
                color: Theme.accentSubtle

                LIcon {
                    anchors.centerIn: parent
                    name: root.pageIcon !== "" ? root.pageIcon : "layers"
                    size: Theme.iconLg + Theme.spaceSm
                    color: Theme.accent
                }
            }

            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                text: root.pageTitle
                font: Theme.title1
                color: Theme.label
                elide: Text.ElideRight
            }

            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                text: qsTr("This page is still being migrated and is available in a separate window.")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LButton {
                objectName: "reopenLegacyButton"
                Layout.alignment: Qt.AlignHCenter
                variant: "prominent"
                iconName: "external-link"
                text: qsTr("Open in Window")
                onClicked: {
                    if (root.navModel && root.pageId !== "")
                        root.navModel.activate(root.pageId)
                }
            }
        }
    }
}
