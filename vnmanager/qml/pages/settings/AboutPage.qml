import QtQuick
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 关于：版本号、新版本提示与项目链接，进入页面时后台检查更新
SettingsPageBase {
    id: root
    objectName: "aboutSettingsPage"

    Component.onCompleted: About.check()

    LFormSection {
        width: parent.width
        title: qsTr("About")

        LFormRow {
            label: qsTr("VN Manager version")

            Text {
                objectName: "aboutVersionText"
                text: About.version
                font: Theme.body
                color: Theme.secondaryLabel
            }

            LButton {
                objectName: "aboutNewerVersionButton"
                visible: About.newerTag !== ""
                variant: "plain"
                iconName: "external-link"
                text: qsTr("Newest version available: %1").arg(About.newerTag)
                onClicked: About.openUrl(About.newerUrl)
            }
        }

        LFormRow {
            label: qsTr("Github")
            LButton {
                variant: "plain"
                iconName: "external-link"
                text: About.githubUrl
                onClicked: About.openUrl(About.githubUrl)
            }
        }

        LFormRow {
            label: qsTr("Github Wiki")
            LButton {
                variant: "plain"
                iconName: "external-link"
                text: About.wikiUrl
                onClicked: About.openUrl(About.wikiUrl)
            }
        }

        LFormRow {
            visible: About.showWineprefixGuide
            label: qsTr("Wineprefixes guide")
            LButton {
                variant: "plain"
                iconName: "external-link"
                text: About.wineprefixUrl
                onClicked: About.openUrl(About.wineprefixUrl)
            }
        }
    }
}
