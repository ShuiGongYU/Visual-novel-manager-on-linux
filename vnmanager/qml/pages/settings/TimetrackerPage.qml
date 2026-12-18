import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 时长记录设置：启用开关、AFK 与定期保存间隔、自动开始与 Gdrive 同步
SettingsPageBase {
    id: root
    objectName: "timetrackerSettingsPage"

    readonly property bool _enabled: Boolean(root.v("timetracker.timetracking"))

    Component.onCompleted: AppSettings.refreshGdrive()

    Text {
        width: parent.width
        leftPadding: Theme.spaceMd
        rightPadding: Theme.spaceMd
        text: qsTr("Native Wayland tracking is supported on KDE, Hyprland, and GNOME with the VN Manager Shell extension. Other desktops use XWayland.")
        font: Theme.footnote
        color: Theme.secondaryLabel
        wrapMode: Text.WordWrap
    }

    LFormSection {
        width: parent.width
        title: qsTr("Timetracker")

        LFormRow {
            visible: AppSettings.isGnome
            label: qsTr("GNOME integration")
            description: qsTr("GNOME native Wayland tracking requires the VN Manager Shell extension. After installing or updating it, log out and log back in to restart the session.")
            LButton {
                objectName: "installGnomeExtensionButton"
                variant: "bordered"
                text: qsTr("Install / Update GNOME Extension")
                onClicked: AppSettings.installGnomeExtension()
            }
        }

        LFormRow {
            label: qsTr("Enable timetracking")
            LSwitch {
                objectName: "timetrackingSwitch"
                checked: root._enabled
                onToggled: AppSettings.setValue("timetracker.timetracking", checked)
            }
        }

        LFormRow {
            label: qsTr("AFK Idle Timer")
            description: qsTr("Minutes (requires swayidle)")
            enabled: root._enabled
            LSpinBox {
                objectName: "afkTimerSpin"
                from: 0
                to: 999
                editable: true
                value: Number(root.v("timetracker.afk_timer"))
                onValueModified: AppSettings.setValue("timetracker.afk_timer", value)
            }
        }

        LFormRow {
            label: qsTr("Periodic Save Interval")
            description: qsTr("Minutes")
            enabled: root._enabled
            LSpinBox {
                objectName: "periodicSaveSpin"
                from: 1
                to: 999
                editable: true
                value: Number(root.v("timetracker.log_periodic_save"))
                onValueModified: AppSettings.setValue("timetracker.log_periodic_save", value)
            }
        }

        LFormRow {
            label: qsTr("Auto Start")
            description: qsTr("Automatically Start Time Tracking When Game Launches")
            enabled: root._enabled
            LSwitch {
                objectName: "autostartSwitch"
                checked: root.v("timetracker.autostart")
                onToggled: AppSettings.setValue("timetracker.autostart", checked)
            }
        }

        LFormRow {
            label: qsTr("Gdrive sync")
            description: qsTr("Automatically sync timetracker files for games with Gdrive savedata sync enabled")
            enabled: root._enabled && AppSettings.gdriveLoggedIn
            LSwitch {
                objectName: "trackingSyncSwitch"
                checked: root.v("timetracker.sync_tracking")
                onToggled: AppSettings.setValue("timetracker.sync_tracking", checked)
            }
        }
    }
}
