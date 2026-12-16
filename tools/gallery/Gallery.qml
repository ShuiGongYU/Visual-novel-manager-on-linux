import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import lvnm.app 1.0

ApplicationWindow {
    id: win

    width: 1280
    height: 820
    visible: true
    title: "LVNM 设计系统画廊"
    color: Theme.bgApp

    property alias currentSection: navRail.currentIndex
    property bool springToggled: false
    property int fadeDemoIndex: 0

    function openDrawer() {
        demoDrawer.open()
    }

    function openDialog() {
        demoDialog.open()
    }

    function closeOverlays() {
        demoDrawer.close()
        demoDialog.close()
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: Theme.spaceMd
        spacing: Theme.spaceMd

        // 左侧导航栏
        LCard {
            Layout.fillHeight: true
            Layout.preferredWidth: Theme.space3xl * 7
            padding: Theme.spaceMd

            ColumnLayout {
                anchors.fill: parent
                spacing: Theme.spaceLg

                ColumnLayout {
                    spacing: Theme.spaceXs
                    Text {
                        text: "LVNM"
                        font: Theme.title
                        color: Theme.textPrimary
                    }
                    Text {
                        text: "d3motion-pro · 组件库"
                        font: Theme.caption
                        color: Theme.textSecondary
                    }
                }

                LNavRail {
                    id: navRail
                    Layout.fillWidth: true
                    model: [
                        { text: "令牌", icon: "sliders-horizontal" },
                        { text: "图标", icon: "image" },
                        { text: "按钮", icon: "play" },
                        { text: "输入", icon: "pencil" },
                        { text: "选择控件", icon: "check" },
                        { text: "反馈", icon: "info" },
                        { text: "容器", icon: "layers" },
                        { text: "导航", icon: "gamepad-2" },
                        { text: "动效", icon: "refresh-cw" }
                    ]
                }

                Item { Layout.fillHeight: true }

                LBadge {
                    text: "17 COMPONENTS"
                    variant: "accent"
                }
            }
        }

        // 右侧主区域
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: Theme.radiusPanel
            color: Theme.bgWindow
            border.width: Theme.borderWidth
            border.color: Theme.borderSubtle

            ColumnLayout {
                anchors.fill: parent
                spacing: 0

                // 顶部控制栏
                Item {
                    Layout.fillWidth: true
                    implicitHeight: topControls.implicitHeight + Theme.spaceLg * 2

                    RowLayout {
                        id: topControls
                        anchors.fill: parent
                        anchors.margins: Theme.spaceLg
                        spacing: Theme.spaceMd

                        Text {
                            text: navRail.model[navRail.currentIndex].text
                            font: Theme.title
                            color: Theme.textPrimary
                        }

                        Item { Layout.fillWidth: true }

                        LSegmented {
                            id: modeSeg
                            model: ["system", "light", "dark"]
                            currentIndex: ["system", "light", "dark"].indexOf(ThemeController.mode)
                            onActivated: function(idx) {
                                ThemeController.mode = ["system", "light", "dark"][idx]
                            }
                        }

                        LSegmented {
                            id: accentSeg
                            model: ["blue", "indigo", "teal", "emerald", "rose"]
                            currentIndex: ["blue", "indigo", "teal", "emerald", "rose"].indexOf(ThemeController.accent)
                            onActivated: function(idx) {
                                ThemeController.accent = ["blue", "indigo", "teal", "emerald", "rose"][idx]
                            }
                        }

                        LSwitch {
                            text: "减少动效"
                            checked: ThemeController.reduceMotion
                            onToggled: ThemeController.reduceMotion = checked
                        }
                    }

                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        height: Theme.borderWidth
                        color: Theme.hairline
                    }
                }

                // 分区内容（CrossFade 切换）
                CrossFade {
                    id: sectionFade
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: navRail.currentIndex

                    // 0. 令牌
                    ScrollView {
                        anchors.fill: parent
                        contentWidth: availableWidth
                        ScrollBar.vertical: LScrollBar {}

                        ColumnLayout {
                            width: parent.width - Theme.spaceXl * 2
                            x: Theme.spaceXl
                            y: Theme.spaceXl
                            spacing: Theme.spaceXl

                            Text {
                                text: "COLOR TOKENS"
                                font: Theme.label
                                color: Theme.textMuted
                            }

                            GridLayout {
                                Layout.fillWidth: true
                                columns: 5
                                columnSpacing: Theme.spaceMd
                                rowSpacing: Theme.spaceMd

                                Repeater {
                                    model: ListModel { id: colorModel }
                                    delegate: LCard {
                                        required property string label
                                        required property color swatch
                                        Layout.fillWidth: true
                                        padding: Theme.spaceSm

                                        RowLayout {
                                            width: parent.width
                                            spacing: Theme.spaceSm

                                            Rectangle {
                                                width: Theme.space2xl + Theme.spaceSm
                                                height: Theme.space2xl + Theme.spaceSm
                                                radius: Theme.inner(Theme.radiusPanel, Theme.spaceSm)
                                                color: swatch
                                                border.width: Theme.borderWidth
                                                border.color: Theme.borderMedium
                                            }

                                            ColumnLayout {
                                                Layout.fillWidth: true
                                                spacing: Theme.spaceXs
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

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spaceLg

                                LCard {
                                    Layout.fillWidth: true
                                    ColumnLayout {
                                        width: parent.width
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
                                                        width: Theme.space3xl + Theme.spaceLg
                                                        height: Theme.space3xl + Theme.spaceLg
                                                        radius: modelData.val
                                                        color: Theme.accentSubtle
                                                        border.width: Theme.borderWidth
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

                                LCard {
                                    Layout.fillWidth: true
                                    ColumnLayout {
                                        width: parent.width
                                        spacing: Theme.spaceSm
                                        Text {
                                            text: "TYPOGRAPHY"
                                            font: Theme.label
                                            color: Theme.textMuted
                                        }
                                        Text { text: "Display · 36px"; font: Theme.display; color: Theme.textPrimary }
                                        Text { text: "Title · 页面标题 22px"; font: Theme.title; color: Theme.textPrimary }
                                        Text { text: "Heading · 分区标题 17px"; font: Theme.heading; color: Theme.textPrimary }
                                        Text { text: "Body · 正文描述 14px"; font: Theme.body; color: Theme.textPrimary }
                                        Text { text: "Caption · 辅助说明 12px"; font: Theme.caption; color: Theme.textSecondary }
                                        Text { text: "Numeric · 0123456789 · 142.5 hrs"; font: Theme.numeric; color: Theme.accent }
                                    }
                                }
                            }
                        }
                    }

                    // 1. 图标
                    ScrollView {
                        anchors.fill: parent
                        contentWidth: availableWidth
                        ScrollBar.vertical: LScrollBar {}

                        ColumnLayout {
                            width: parent.width - Theme.spaceXl * 2
                            x: Theme.spaceXl
                            y: Theme.spaceXl
                            spacing: Theme.spaceMd

                            Text {
                                text: "LUCIDE ICONS (" + (galleryIconNames ? galleryIconNames.length : 0) + ")"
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
                                        width: Theme.space3xl * 3 + Theme.spaceXl
                                        height: Theme.space3xl + Theme.spaceXl
                                        radius: Theme.radiusSm
                                        color: Theme.bgCard
                                        border.width: Theme.borderWidth
                                        border.color: Theme.borderSubtle

                                        ColumnLayout {
                                            anchors.centerIn: parent
                                            spacing: Theme.spaceXs
                                            LIcon {
                                                Layout.alignment: Qt.AlignHCenter
                                                name: modelData
                                                size: Theme.iconLg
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

                    // 2. 按钮
                    ScrollView {
                        anchors.fill: parent
                        contentWidth: availableWidth
                        ScrollBar.vertical: LScrollBar {}

                        ColumnLayout {
                            width: parent.width - Theme.spaceXl * 2
                            x: Theme.spaceXl
                            y: Theme.spaceXl
                            spacing: Theme.spaceLg

                            LCard {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    width: parent.width
                                    spacing: Theme.spaceMd

                                    Text { text: "LBUTTON VARIANTS"; font: Theme.label; color: Theme.textMuted }

                                    RowLayout {
                                        spacing: Theme.spaceMd
                                        LButton { variant: "primary"; iconName: "play"; text: "开始游戏" }
                                        LButton { variant: "ink"; iconName: "plus"; text: "添加游戏" }
                                        LButton { variant: "ghost"; iconName: "settings"; text: "配置" }
                                        LButton { variant: "primary"; text: "禁用状态"; enabled: false }
                                        LButton { variant: "ghost"; text: "禁用幽灵"; enabled: false }
                                    }
                                }
                            }

                            LCard {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    width: parent.width
                                    spacing: Theme.spaceMd

                                    Text { text: "LICONBUTTON"; font: Theme.label; color: Theme.textMuted }

                                    RowLayout {
                                        spacing: Theme.spaceMd
                                        LIconButton { iconName: "search"; tooltipText: "搜索游戏" }
                                        LIconButton { iconName: "sun"; circular: true; tooltipText: "切换主题" }
                                        LIconButton { iconName: "refresh-cw"; circular: true; tooltipText: "刷新" }
                                        LIconButton { iconName: "trash-2"; enabled: false; tooltipText: "已禁用" }
                                    }
                                }
                            }
                        }
                    }

                    // 3. 输入
                    ScrollView {
                        anchors.fill: parent
                        contentWidth: availableWidth
                        ScrollBar.vertical: LScrollBar {}

                        ColumnLayout {
                            width: parent.width - Theme.spaceXl * 2
                            x: Theme.spaceXl
                            y: Theme.spaceXl
                            spacing: Theme.spaceLg

                            LCard {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    width: parent.width
                                    spacing: Theme.spaceMd

                                    Text { text: "LTEXTFIELD"; font: Theme.label; color: Theme.textMuted }

                                    LTextField {
                                        Layout.fillWidth: true
                                        leadingIcon: "search"
                                        placeholderText: "搜索游戏名称、开发商或标签..."
                                    }
                                    LTextField {
                                        Layout.fillWidth: true
                                        text: "Summer Pockets REFLECTION BLUE"
                                        placeholderText: "输入游戏标题"
                                    }
                                    LTextField {
                                        Layout.fillWidth: true
                                        leadingIcon: "folder"
                                        text: "/home/lin/Games/VN"
                                        enabled: false
                                    }
                                }
                            }
                        }
                    }

                    // 4. 选择控件
                    ScrollView {
                        anchors.fill: parent
                        contentWidth: availableWidth
                        ScrollBar.vertical: LScrollBar {}

                        ColumnLayout {
                            width: parent.width - Theme.spaceXl * 2
                            x: Theme.spaceXl
                            y: Theme.spaceXl
                            spacing: Theme.spaceLg

                            LCard {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    width: parent.width
                                    spacing: Theme.spaceMd

                                    Text { text: "LSWITCH"; font: Theme.label; color: Theme.textMuted }
                                    RowLayout {
                                        spacing: Theme.spaceXl
                                        LSwitch { text: "开启"; checked: true }
                                        LSwitch { text: "关闭"; checked: false }
                                        LSwitch { text: "禁用开"; checked: true; enabled: false }
                                        LSwitch { text: "禁用关"; checked: false; enabled: false }
                                    }
                                }
                            }

                            LCard {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    width: parent.width
                                    spacing: Theme.spaceMd

                                    Text { text: "LSEGMENTED"; font: Theme.label; color: Theme.textMuted }
                                    LSegmented {
                                        model: ["在玩", "已完成", "计划中"]
                                        currentIndex: 0
                                    }
                                    LSegmented {
                                        model: [
                                            { text: "网格", icon: "layers" },
                                            { text: "列表", icon: "sliders-horizontal" },
                                            { text: "统计", icon: "chart-column" }
                                        ]
                                        currentIndex: 1
                                    }
                                    LSegmented {
                                        model: ["禁用 A", "禁用 B"]
                                        currentIndex: 0
                                        enabled: false
                                    }
                                }
                            }

                            LCard {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    width: parent.width
                                    spacing: Theme.spaceMd

                                    Text { text: "LSLIDER"; font: Theme.label; color: Theme.textMuted }
                                    LSlider {
                                        Layout.fillWidth: true
                                        from: 0
                                        to: 100
                                        value: 62
                                    }
                                    LSlider {
                                        Layout.fillWidth: true
                                        from: 0
                                        to: 100
                                        value: 35
                                        enabled: false
                                    }
                                }
                            }
                        }
                    }

                    // 5. 反馈
                    ScrollView {
                        anchors.fill: parent
                        contentWidth: availableWidth
                        ScrollBar.vertical: LScrollBar {}

                        ColumnLayout {
                            width: parent.width - Theme.spaceXl * 2
                            x: Theme.spaceXl
                            y: Theme.spaceXl
                            spacing: Theme.spaceLg

                            LCard {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    width: parent.width
                                    spacing: Theme.spaceMd

                                    Text { text: "LPROGRESSBAR"; font: Theme.label; color: Theme.textMuted }
                                    LProgressBar { Layout.fillWidth: true; value: 0.68 }
                                    LProgressBar { Layout.fillWidth: true; indeterminate: true }
                                }
                            }

                            LCard {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    width: parent.width
                                    spacing: Theme.spaceMd

                                    Text { text: "LBADGE & LTOOLTIP"; font: Theme.label; color: Theme.textMuted }
                                    RowLayout {
                                        spacing: Theme.spaceMd
                                        LBadge { text: "Neutral"; variant: "neutral" }
                                        LBadge { text: "Accent"; variant: "accent" }
                                        LBadge { text: "Running"; variant: "success" }
                                        LBadge { text: "Syncing"; variant: "warning" }
                                        LBadge { text: "Error"; variant: "danger" }
                                        LBadge { text: "142.5h"; variant: "accent"; numeric: true }
                                        LButton {
                                            variant: "ghost"
                                            text: "悬停显示 LToolTip"
                                            LToolTip {
                                                visible: parent.hovered
                                                text: "来自 LToolTip 的淡入提示"
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // 6. 容器
                    ScrollView {
                        anchors.fill: parent
                        contentWidth: availableWidth
                        ScrollBar.vertical: LScrollBar {}

                        ColumnLayout {
                            width: parent.width - Theme.spaceXl * 2
                            x: Theme.spaceXl
                            y: Theme.spaceXl
                            spacing: Theme.spaceLg

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spaceLg

                                LCard {
                                    id: cardDemo
                                    Layout.fillWidth: true
                                    hoverLift: true

                                    ColumnLayout {
                                        width: parent.width
                                        spacing: Theme.spaceMd

                                        Text { text: "LCARD (HOVER LIFT)"; font: Theme.label; color: Theme.textMuted }
                                        Rectangle {
                                            Layout.fillWidth: true
                                            height: Theme.space3xl * 2
                                            radius: cardDemo.innerRadius
                                            color: Theme.bgTray
                                            border.width: Theme.borderWidth
                                            border.color: Theme.borderSubtle

                                            Text {
                                                anchors.centerIn: parent
                                                text: "内层同心圆角 radius = " + cardDemo.innerRadius
                                                font: Theme.mono
                                                color: Theme.textSecondary
                                            }
                                        }
                                    }
                                }

                                LPanel {
                                    id: panelDemo
                                    Layout.fillWidth: true

                                    ColumnLayout {
                                        width: parent.width
                                        spacing: Theme.spaceMd

                                        Text { text: "LPANEL (ELEVATED)"; font: Theme.label; color: Theme.textMuted }
                                        Rectangle {
                                            Layout.fillWidth: true
                                            height: Theme.space3xl * 2
                                            radius: panelDemo.innerRadius
                                            color: Theme.bgInput
                                            border.width: Theme.borderWidth
                                            border.color: Theme.borderSubtle

                                            Text {
                                                anchors.centerIn: parent
                                                text: "内层同心圆角 radius = " + panelDemo.innerRadius
                                                font: Theme.mono
                                                color: Theme.textSecondary
                                            }
                                        }
                                    }
                                }
                            }

                            LCard {
                                Layout.fillWidth: true
                                RowLayout {
                                    spacing: Theme.spaceMd
                                    LButton {
                                        variant: "primary"
                                        iconName: "external-link"
                                        text: "打开 LDrawer 抽屉"
                                        onClicked: demoDrawer.open()
                                    }
                                    LButton {
                                        variant: "ink"
                                        iconName: "info"
                                        text: "打开 LDialog 对话框"
                                        onClicked: demoDialog.open()
                                    }
                                }
                            }
                        }
                    }

                    // 7. 导航
                    ScrollView {
                        anchors.fill: parent
                        contentWidth: availableWidth
                        ScrollBar.vertical: LScrollBar {}

                        RowLayout {
                            width: parent.width - Theme.spaceXl * 2
                            x: Theme.spaceXl
                            y: Theme.spaceXl
                            spacing: Theme.spaceLg

                            LCard {
                                Layout.preferredWidth: Theme.space3xl * 7
                                ColumnLayout {
                                    width: parent.width
                                    spacing: Theme.spaceMd
                                    Text { text: "LNAVRAIL DEMO"; font: Theme.label; color: Theme.textMuted }
                                    LNavRail {
                                        Layout.fillWidth: true
                                        model: [
                                            { text: "游戏库", icon: "gamepad-2" },
                                            { text: "Prefix 管理", icon: "layers" },
                                            { text: "Runner", icon: "cpu" },
                                            { text: "游玩统计", icon: "chart-column" },
                                            { text: "云端存档", icon: "cloud" }
                                        ]
                                    }
                                }
                            }

                            LCard {
                                Layout.fillWidth: true
                                Layout.preferredHeight: Theme.space3xl * 8
                                ColumnLayout {
                                    anchors.fill: parent
                                    spacing: Theme.spaceMd
                                    Text { text: "LSCROLLBAR DEMO"; font: Theme.label; color: Theme.textMuted }
                                    ScrollView {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        clip: true
                                        ScrollBar.vertical: LScrollBar {}
                                        ColumnLayout {
                                            width: parent.width - Theme.spaceLg
                                            spacing: Theme.spaceXs
                                            Repeater {
                                                model: 16
                                                delegate: Rectangle {
                                                    required property int index
                                                    Layout.fillWidth: true
                                                    height: Theme.controlHeightSm
                                                    radius: Theme.radiusXs
                                                    color: Theme.bgTray
                                                    Text {
                                                        anchors.verticalCenter: parent.verticalCenter
                                                        anchors.left: parent.left
                                                        anchors.leftMargin: Theme.spaceSm
                                                        text: "滚动条列表项 #" + (index + 1)
                                                        font: Theme.caption
                                                        color: Theme.textSecondary
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // 8. 动效
                    ScrollView {
                        anchors.fill: parent
                        contentWidth: availableWidth
                        ScrollBar.vertical: LScrollBar {}

                        ColumnLayout {
                            width: parent.width - Theme.spaceXl * 2
                            x: Theme.spaceXl
                            y: Theme.spaceXl
                            spacing: Theme.spaceLg

                            LCard {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    width: parent.width
                                    spacing: Theme.spaceMd

                                    RowLayout {
                                        Layout.fillWidth: true
                                        Text { text: "SPRINGVALUE PRESETS"; font: Theme.label; color: Theme.textMuted }
                                        Item { Layout.fillWidth: true }
                                        LButton {
                                            variant: "primary"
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
                                                Layout.preferredWidth: Theme.space3xl * 2
                                                text: modelData.name
                                                font: Theme.mono
                                                color: Theme.textSecondary
                                            }

                                            Rectangle {
                                                id: track
                                                Layout.fillWidth: true
                                                height: Theme.controlHeightMd
                                                radius: Theme.radiusSm
                                                color: Theme.bgTray
                                                border.width: Theme.borderWidth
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
                                                    width: Theme.controlHeightSm
                                                    height: Theme.controlHeightSm
                                                    radius: Theme.inner(Theme.radiusSm, Theme.spaceXs)
                                                    color: Theme.accent
                                                }
                                            }
                                        }
                                    }
                                }
                            }

                            LCard {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    width: parent.width
                                    spacing: Theme.spaceMd

                                    RowLayout {
                                        Layout.fillWidth: true
                                        Text { text: "CROSSFADE DEMO"; font: Theme.label; color: Theme.textMuted }
                                        Item { Layout.fillWidth: true }
                                        LSegmented {
                                            model: ["状态 A", "状态 B"]
                                            currentIndex: win.fadeDemoIndex
                                            onActivated: function(idx) { win.fadeDemoIndex = idx }
                                        }
                                    }

                                    CrossFade {
                                        Layout.fillWidth: true
                                        height: Theme.space3xl * 2
                                        currentIndex: win.fadeDemoIndex

                                        Rectangle {
                                            anchors.fill: parent
                                            radius: Theme.radiusRow
                                            color: Theme.accentSubtle
                                            Text {
                                                anchors.centerIn: parent
                                                text: "CrossFade 图层 A · 交叉淡化显示"
                                                font: Theme.body
                                                color: Theme.textPrimary
                                            }
                                        }

                                        Rectangle {
                                            anchors.fill: parent
                                            radius: Theme.radiusRow
                                            color: Theme.successSubtle
                                            Text {
                                                anchors.centerIn: parent
                                                text: "CrossFade 图层 B · 交叉淡化显示"
                                                font: Theme.body
                                                color: Theme.textPrimary
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // 示例抽屉
    LDrawer {
        id: demoDrawer
        parent: win.contentItem
        title: "游戏详情抽屉"

        ColumnLayout {
            anchors.fill: parent
            spacing: Theme.spaceMd

            LCard {
                Layout.fillWidth: true
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.spaceSm
                    Text { text: "运行状态"; font: Theme.label; color: Theme.textMuted }
                    RowLayout {
                        spacing: Theme.spaceSm
                        LBadge { text: "Wine 9.0"; variant: "accent" }
                        LBadge { text: "142.5h"; variant: "success"; numeric: true }
                    }
                }
            }

            LTextField {
                Layout.fillWidth: true
                leadingIcon: "folder"
                text: "/home/lin/.local/share/lvnm/prefixes/default"
            }

            Item { Layout.fillHeight: true }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd
                LButton { variant: "primary"; iconName: "play"; text: "启动游戏"; Layout.fillWidth: true }
                LButton { variant: "ghost"; text: "关闭"; onClicked: demoDrawer.close() }
            }
        }
    }

    // 示例对话框
    LDialog {
        id: demoDialog
        parent: win.contentItem
        title: "确认同步存档"

        ColumnLayout {
            width: Theme.space3xl * 10
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: "将本地存档上传到 Google Drive 并覆盖远端旧版本？此操作可在日志中追踪。"
                font: Theme.body
                color: Theme.textSecondary
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd
                Item { Layout.fillWidth: true }
                LButton { variant: "ghost"; text: "取消"; onClicked: demoDialog.reject() }
                LButton { variant: "primary"; iconName: "cloud"; text: "立即同步"; onClicked: demoDialog.accept() }
            }
        }
    }

    // 同步颜色表到 ListModel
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
