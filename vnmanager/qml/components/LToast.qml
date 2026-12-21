import QtQuick
import QtQuick.Layouts
import theme 1.0

// 玻璃胶囊短提示：支持 success / warning / error / info 四种类型，多条堆叠并自动消失
Item {
    id: root

    property Item sourceItem: null
    property int defaultDuration: 3000
    readonly property int count: toastModel.count

    property int _nextId: 1

    function show(text, kind, duration) {
        var k = kind || "info"
        var dur = (duration !== undefined) ? duration : root.defaultDuration
        toastModel.append({
            toastId: root._nextId++,
            message: String(text),
            kind: k,
            duration: dur
        })
    }

    function dismissById(tid) {
        for (var i = 0; i < toastModel.count; i++) {
            if (toastModel.get(i).toastId === tid) {
                toastModel.remove(i)
                return
            }
        }
    }

    function clear() {
        toastModel.clear()
    }

    implicitWidth: toastColumn.implicitWidth
    implicitHeight: toastColumn.implicitHeight

    ListModel {
        id: toastModel
    }

    Column {
        id: toastColumn
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: Theme.spaceSm

        Repeater {
            model: toastModel

            delegate: LGlass {
                id: toastPill
                required property int toastId
                required property string message
                required property string kind
                required property int duration

                readonly property string _iconName: {
                    switch (kind) {
                    case "success": return "check"
                    case "warning": return "triangle-alert"
                    case "error": return "x"
                    default: return "info"
                    }
                }

                readonly property color _iconColor: {
                    switch (kind) {
                    case "success": return Theme.success
                    case "warning": return Theme.warning
                    case "error": return Theme.danger
                    default: return Theme.accent
                    }
                }

                anchors.horizontalCenter: parent.horizontalCenter
                level: "thin"
                material: "tinted"
                radius: Theme.radiusCapsule
                sourceItem: root.sourceItem
                active: !toastPill._leaving
                captureSyncValue: fadeSpring.value
                implicitWidth: toastRow.implicitWidth + Theme.spaceLg * 2
                implicitHeight: Theme.controlHeightMd + Theme.spaceXs
                width: implicitWidth
                height: implicitHeight

                property bool _leaving: false

                opacity: fadeSpring.value
                scale: Motion.reduceMotion ? 1.0 : (0.96 + 0.04 * fadeSpring.value)
                transform: Translate {
                    y: Motion.reduceMotion ? 0 : (1.0 - fadeSpring.value) * Theme.spaceSm
                }

                SpringValue {
                    id: fadeSpring
                    preset: Motion.fade
                    value: 0
                    target: toastPill._leaving ? 0 : 1
                    // 淡出结束后再移除，避免硬切换
                    onSettledChanged: {
                        if (settled && toastPill._leaving)
                            root.dismissById(toastPill.toastId)
                    }
                }

                Timer {
                    interval: Math.max(1, toastPill.duration)
                    running: toastPill.duration > 0
                    repeat: false
                    onTriggered: toastPill._leaving = true
                }

                RowLayout {
                    id: toastRow
                    anchors.centerIn: parent
                    spacing: Theme.spaceSm

                    LIcon {
                        name: toastPill._iconName
                        size: Theme.iconSm
                        color: toastPill._iconColor
                    }

                    Text {
                        text: toastPill.message
                        font: Theme.callout
                        color: Theme.label
                    }
                }
            }
        }
    }
}
