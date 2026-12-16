import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import lvnm.app 1.0

ApplicationWindow {
    id: win

    width: 1280
    height: 1580
    visible: true
    title: "LVNM 设计系统画廊"
    color: Theme.bgApp

    property bool springToggled: false

    ScrollView {
        anchors.fill: parent
        anchors.margins: Theme.spaceLg
        contentWidth: availableWidth

        ColumnLayout {
            width: win.width - Theme.spaceLg * 2
            spacing: Theme.space2xl

            // 顶部控制栏
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: headerRow.implicitHeight + Theme.spaceLg * 2
                radius: Theme.radiusPanel
                color: Theme.bgCard
                border.width: 1
                border.color: Theme.borderSubtle

                RowLayout {
                    id: headerRow
                    anchors.fill: parent
                    anchors.margins: Theme.spaceLg
                    spacing: Theme.spaceLg

                    ColumnLayout {
                        spacing: Theme.spaceXs
                        Text {
                            text: "LVNM 设计系统"
                            font: Theme.title
                            color: Theme.textPrimary
                        }
                        Text {
                            text: "Plus Jakarta Sans · JetBrains Mono · d3motion-pro"
                            font: Theme.caption
                            color: Theme.textSecondary
                        }
                    }

                    Item { Layout.fillWidth: true }

                    // 主题模式切换
                    RowLayout {
                        spacing: Theme.spaceXs
                        ButtonGroup { id: modeGroup }
                        Repeater {
                            model: ["system", "light", "dark"]
                            Button {
                                required property string modelData
                                text: modelData
                                implicitWidth: 68
                                checkable: true
                                checked: ThemeController.mode === modelData
                                ButtonGroup.group: modeGroup
                                onClicked: ThemeController.mode = modelData
                            }
                        }
                    }

                    // 强调色切换
                    RowLayout {
                        spacing: Theme.spaceXs
                        ButtonGroup { id: accentGroup }
                        Repeater {
                            model: ["blue", "indigo", "teal", "emerald", "rose"]
                            Button {
                                required property string modelData
                                text: modelData
                                implicitWidth: 74
                                checkable: true
                                checked: ThemeController.accent === modelData
                                ButtonGroup.group: accentGroup
                                onClicked: ThemeController.accent = modelData
                            }
                        }
                    }

                    // 减少动效开关
                    CheckBox {
                        text: "减少动效"
                        palette.windowText: Theme.textPrimary
                        checked: ThemeController.reduceMotion
                        onToggled: ThemeController.reduceMotion = checked
                    }
                }
            }

            // 1. 颜色令牌
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                Text {
                    text: "COLOR TOKENS"
                    font: Theme.label
                    color: Theme.textMuted
                }

                GridLayout {
                    Layout.fillWidth: true
                    columns: 6
                    columnSpacing: Theme.spaceMd
                    rowSpacing: Theme.spaceMd

                    Repeater {
                        model: ListModel {
                            id: colorModel
                        }
                        delegate: Rectangle {
                            required property string label
                            required property color swatch
                            Layout.fillWidth: true
                            implicitHeight: 68
                            radius: Theme.radiusRow
                            color: Theme.bgCard
                            border.width: 1
                            border.color: Theme.borderSubtle

                            RowLayout {
                                anchors.fill: parent
                                anchors.margins: Theme.spaceSm
                                spacing: Theme.spaceSm

                                Rectangle {
                                    width: 36
                                    height: 36
                                    radius: Theme.inner(Theme.radiusRow, Theme.spaceSm)
                                    color: swatch
                                    border.width: 1
                                    border.color: Theme.borderMedium
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Text {
                                        text: label
                                        font: Theme.caption
                                        color: Theme.textPrimary
                                        elide: Text.ElideRight
                                        Layout.fillWidth: true
                                    }
                                    Text {
                                        text: swatch.toString().toUpperCase()
                                        font: Theme.mono
                                        color: Theme.textMuted
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // 2. 圆角与间距令牌
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceLg

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: radiusCol.implicitHeight + Theme.spaceLg * 2
                    radius: Theme.radiusPanel
                    color: Theme.bgCard
                    border.width: 1
                    border.color: Theme.borderSubtle

                    ColumnLayout {
                        id: radiusCol
                        anchors.fill: parent
                        anchors.margins: Theme.spaceLg
                        spacing: Theme.spaceMd

                        Text {
                            text: "RADIUS TOKENS"
                            font: Theme.label
                            color: Theme.textMuted
                        }

                        RowLayout {
                            spacing: Theme.spaceMd
                            Repeater {
                                model: [
                                    { name: "window", val: Theme.radiusWindow },
                                    { name: "sheet", val: Theme.radiusSheet },
                                    { name: "panel", val: Theme.radiusPanel },
                                    { name: "tile", val: Theme.radiusTile },
                                    { name: "row", val: Theme.radiusRow },
                                    { name: "sm", val: Theme.radiusSm },
                                    { name: "xs", val: Theme.radiusXs }
                                ]
                                delegate: ColumnLayout {
                                    required property var modelData
                                    spacing: Theme.spaceXs
                                    Rectangle {
                                        width: 56
                                        height: 56
                                        radius: modelData.val
                                        color: Theme.accentSubtle
                                        border.width: 1
                                        border.color: Theme.accent
                                    }
                                    Text {
                                        text: modelData.name + " " + modelData.val
                                        font: Theme.mono
                                        color: Theme.textSecondary
                                    }
                                }
                            }
                        }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: spaceCol.implicitHeight + Theme.spaceLg * 2
                    radius: Theme.radiusPanel
                    color: Theme.bgCard
                    border.width: 1
                    border.color: Theme.borderSubtle

                    ColumnLayout {
                        id: spaceCol
                        anchors.fill: parent
                        anchors.margins: Theme.spaceLg
                        spacing: Theme.spaceMd

                        Text {
                            text: "SPACING SCALE"
                            font: Theme.label
                            color: Theme.textMuted
                        }

                        ColumnLayout {
                            spacing: Theme.spaceXs
                            Repeater {
                                model: [
                                    { name: "xs", val: Theme.spaceXs },
                                    { name: "sm", val: Theme.spaceSm },
                                    { name: "md", val: Theme.spaceMd },
                                    { name: "lg", val: Theme.spaceLg },
                                    { name: "xl", val: Theme.spaceXl },
                                    { name: "2xl", val: Theme.space2xl },
                                    { name: "3xl", val: Theme.space3xl }
                                ]
                                delegate: RowLayout {
                                    required property var modelData
                                    spacing: Theme.spaceSm
                                    Text {
                                        Layout.preferredWidth: 36
                                        text: modelData.name
                                        font: Theme.mono
                                        color: Theme.textSecondary
                                    }
                                    Rectangle {
                                        width: modelData.val * 4
                                        height: 10
                                        radius: Theme.radiusXs
                                        color: Theme.accent
                                    }
                                    Text {
                                        text: modelData.val + "px"
                                        font: Theme.mono
                                        color: Theme.textMuted
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // 3. 字体样式
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: typeCol.implicitHeight + Theme.spaceLg * 2
                radius: Theme.radiusPanel
                color: Theme.bgCard
                border.width: 1
                border.color: Theme.borderSubtle

                ColumnLayout {
                    id: typeCol
                    anchors.fill: parent
                    anchors.margins: Theme.spaceLg
                    spacing: Theme.spaceSm

                    Text {
                        text: "TYPOGRAPHY"
                        font: Theme.label
                        color: Theme.textMuted
                    }
                    Text {
                        text: "Display · 视觉小说启动器 36px"
                        font: Theme.display
                        color: Theme.textPrimary
                    }
                    Text {
                        text: "Title · 页面标题与焦点卡片 22px"
                        font: Theme.title
                        color: Theme.textPrimary
                    }
                    Text {
                        text: "Heading · 分区与对话框标题 17px"
                        font: Theme.heading
                        color: Theme.textPrimary
                    }
                    Text {
                        text: "Body · 正文描述与列表主文案 14px"
                        font: Theme.body
                        color: Theme.textPrimary
                    }
                    Text {
                        text: "Caption · 辅助说明与次要元信息 12px"
                        font: Theme.caption
                        color: Theme.textSecondary
                    }
                    Text {
                        text: "LABEL · UPPERCASE GROUP TAG 10PX"
                        font: Theme.label
                        color: Theme.textMuted
                    }
                    Text {
                        text: "Mono · /home/lin/.local/share/lvnm/prefixes/default"
                        font: Theme.mono
                        color: Theme.textSecondary
                    }
                    Text {
                        text: "Numeric · 0123456789 · 142.5 hrs · 2026-12-16"
                        font: Theme.numeric
                        color: Theme.accent
                    }
                }
            }

            // 4. 图标网格
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: iconCol.implicitHeight + Theme.spaceLg * 2
                radius: Theme.radiusPanel
                color: Theme.bgCard
                border.width: 1
                border.color: Theme.borderSubtle

                ColumnLayout {
                    id: iconCol
                    anchors.fill: parent
                    anchors.margins: Theme.spaceLg
                    spacing: Theme.spaceMd

                    Text {
                        text: "ICONS (" + (galleryIconNames ? galleryIconNames.length : 0) + ")"
                        font: Theme.label
                        color: Theme.textMuted
                    }

                    Flow {
                        Layout.fillWidth: true
                        spacing: Theme.spaceSm

                        Repeater {
                            model: galleryIconNames
                            delegate: Rectangle {
                                required property string modelData
                                width: 120
                                height: 54
                                radius: Theme.radiusSm
                                color: Theme.bgTray
                                border.width: 1
                                border.color: Theme.borderSubtle

                                ColumnLayout {
                                    anchors.centerIn: parent
                                    spacing: Theme.spaceXs
                                    LIcon {
                                        Layout.alignment: Qt.AlignHCenter
                                        name: modelData
                                        size: 20
                                        color: Theme.textPrimary
                                    }
                                    Text {
                                        Layout.alignment: Qt.AlignHCenter
                                        text: modelData
                                        font: Theme.mono
                                        color: Theme.textSecondary
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // 5. SpringValue 弹簧演示
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: springCol.implicitHeight + Theme.spaceLg * 2
                radius: Theme.radiusPanel
                color: Theme.bgCard
                border.width: 1
                border.color: Theme.borderSubtle

                ColumnLayout {
                    id: springCol
                    anchors.fill: parent
                    anchors.margins: Theme.spaceLg
                    spacing: Theme.spaceMd

                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            text: "SPRINGVALUE MOTION DEMO"
                            font: Theme.label
                            color: Theme.textMuted
                        }
                        Item { Layout.fillWidth: true }
                        Button {
                            text: "切换目标位置"
                            onClicked: win.springToggled = !win.springToggled
                        }
                    }

                    Repeater {
                        model: [
                            { name: "settle", presetObj: Motion.settle },
                            { name: "soft", presetObj: Motion.soft },
                            { name: "pop", presetObj: Motion.pop },
                            { name: "fade", presetObj: Motion.fade }
                        ]
                        delegate: RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            spacing: Theme.spaceMd

                            Text {
                                Layout.preferredWidth: 64
                                text: modelData.name
                                font: Theme.mono
                                color: Theme.textSecondary
                            }

                            Rectangle {
                                id: track
                                Layout.fillWidth: true
                                height: 36
                                radius: Theme.radiusSm
                                color: Theme.bgTray
                                border.width: 1
                                border.color: Theme.borderSubtle

                                SpringValue {
                                    id: springObj
                                    preset: modelData.presetObj
                                    target: win.springToggled ? Math.max(0, track.width - box.width - Theme.spaceXs * 2) : 0
                                }

                                Rectangle {
                                    id: box
                                    x: Theme.spaceXs + springObj.value
                                    y: Theme.spaceXs
                                    width: 28
                                    height: 28
                                    radius: Theme.inner(Theme.radiusSm, Theme.spaceXs)
                                    color: Theme.accent
                                }

                                MouseArea {
                                    anchors.fill: parent
                                    onClicked: win.springToggled = !win.springToggled
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // 同步颜色表到 ListModel，确保主题切换时色板即时刷新
    function rebuildColorModel() {
        colorModel.clear()
        var entries = [
            { label: "bgApp", swatch: Theme.bgApp.toString() },
            { label: "bgWindow", swatch: Theme.bgWindow.toString() },
            { label: "bgTray", swatch: Theme.bgTray.toString() },
            { label: "bgCard", swatch: Theme.bgCard.toString() },
            { label: "bgElevated", swatch: Theme.bgElevated.toString() },
            { label: "bgInput", swatch: Theme.bgInput.toString() },
            { label: "textPrimary", swatch: Theme.textPrimary.toString() },
            { label: "textSecondary", swatch: Theme.textSecondary.toString() },
            { label: "textMuted", swatch: Theme.textMuted.toString() },
            { label: "ink", swatch: Theme.ink.toString() },
            { label: "accent", swatch: Theme.accent.toString() },
            { label: "accentHover", swatch: Theme.accentHover.toString() },
            { label: "success", swatch: Theme.success.toString() },
            { label: "warning", swatch: Theme.warning.toString() },
            { label: "danger", swatch: Theme.danger.toString() }
        ]
        for (var i = 0; i < entries.length; i++) {
            colorModel.append(entries[i])
        }
    }

    Connections {
        target: Theme
        function onDarkChanged() { win.rebuildColorModel() }
        function onAccentChanged() { win.rebuildColorModel() }
    }

    Component.onCompleted: rebuildColorModel()
}
