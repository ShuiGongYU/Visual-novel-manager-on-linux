import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 手动选择计时窗口面板：选择游戏窗口、按 Wine/Proton 过滤并附加或停止追踪
LSheet {
    id: root
    objectName: "manualTrackingSheet"

    title: qsTr("Manual Tracking Selection")
    sheetWidth: Theme.space3xl * 17

    onAboutToShow: {
        if ((GameEditor.trackingWindows || []).length > 0 && windowCombo.currentIndex < 0)
            windowCombo.currentIndex = 0
    }

    LFormSection {
        Layout.fillWidth: true

        LFormRow {
            label: qsTr("Select Game Window:")
            LComboBox {
                id: windowCombo
                objectName: "trackingWindowCombo"
                sourceItem: root.sourceItem
                Layout.preferredWidth: Theme.space3xl * 6
                model: GameEditor.trackingWindows
            }
            LButton {
                objectName: "refreshTrackingWindowsButton"
                variant: "bordered"
                iconName: "refresh-cw"
                text: qsTr("Refresh")
                onClicked: GameEditor.refreshTrackingWindows()
            }
        }

        LFormRow {
            visible: GameEditor.features.wineConfiguration
            label: qsTr("Only Show Wine/Proton Processes")
            LCheckBox {
                objectName: "wineOnlyCheckBox"
                checked: GameEditor.wineOnly
                onToggled: GameEditor.wineOnly = checked
            }
        }
    }

    footerData: [
        LButton {
            objectName: "stopTrackingButton"
            variant: "bordered"
            destructive: true
            text: qsTr("Stop Current tracking")
            onClicked: {
                GameEditor.stopTracking()
                root.close()
            }
        },
        Item { Layout.fillWidth: true },
        LButton {
            variant: "bordered"
            text: qsTr("Cancel")
            onClicked: root.close()
        },
        LButton {
            objectName: "attachTrackingButton"
            variant: "prominent"
            enabled: windowCombo.currentIndex >= 0 && (GameEditor.trackingWindows || []).length > 0
            text: qsTr("Attach Tracking")
            onClicked: {
                GameEditor.attachTracking(windowCombo.currentIndex)
                root.close()
            }
        }
    ]
}
