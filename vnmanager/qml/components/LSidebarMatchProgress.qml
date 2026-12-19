import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import vnmanager.app 1.0

// 侧栏底部自动匹配进度块：匹配中显示进度与取消，完成后显示摘要并自动淡出
Rectangle {
    id: root
    objectName: "sidebarMatchProgress"

    readonly property bool _shown: AutoMatch.running || AutoMatch.resultVisible

    SpringValue {
        id: opacitySpring
        preset: Motion.fade
        target: root._shown ? 1 : 0
    }

    visible: opacity > 0.01
    opacity: opacitySpring.value
    implicitHeight: root._shown ? contentCol.implicitHeight + Theme.spaceSm * 2 : 0
    radius: Theme.radiusCard
    color: Theme.contentBackground
    border.width: Theme.borderWidth
    border.color: Theme.separator

    Timer {
        id: autoHideTimer
        interval: 5000
        repeat: false
        running: !AutoMatch.running && AutoMatch.resultVisible
        onTriggered: AutoMatch.dismiss()
    }

    MouseArea {
        anchors.fill: parent
        enabled: !AutoMatch.running && AutoMatch.resultVisible
        cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: AutoMatch.dismiss()
    }

    ColumnLayout {
        id: contentCol
        anchors.fill: parent
        anchors.margins: Theme.spaceSm
        spacing: Theme.spaceXs

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceXs

            LIcon {
                name: {
                    if (AutoMatch.running)
                        return "search"
                    return AutoMatch.skippedCount > 0 ? "triangle-alert" : "check"
                }
                size: Theme.iconSm
                color: {
                    if (AutoMatch.running)
                        return Theme.accent
                    return AutoMatch.skippedCount > 0 ? Theme.warning : Theme.success
                }
            }

            Text {
                objectName: "sidebarMatchStatusText"
                Layout.fillWidth: true
                text: AutoMatch.running
                    ? qsTr("Matching %1/%2").arg(AutoMatch.current).arg(AutoMatch.total)
                    : AutoMatch.summaryText
                font: Theme.callout
                color: Theme.label
                elide: Text.ElideRight
            }

            LIconButton {
                objectName: "sidebarMatchActionButton"
                iconName: "x"
                tooltipText: AutoMatch.running ? qsTr("Cancel") : qsTr("Dismiss")
                onClicked: {
                    if (AutoMatch.running)
                        AutoMatch.cancel()
                    else
                        AutoMatch.dismiss()
                }
            }
        }

        LProgressBar {
            objectName: "sidebarMatchProgressBar"
            Layout.fillWidth: true
            visible: AutoMatch.running
            indeterminate: AutoMatch.running && AutoMatch.total <= 0
            from: 0
            to: Math.max(1, AutoMatch.total)
            value: AutoMatch.current
        }
    }
}
