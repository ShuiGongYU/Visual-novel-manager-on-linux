import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

ApplicationWindow {
    id: win

    width: 1280
    height: 820
    visible: true
    title: "VN Manager 设计系统画廊"
    color: Theme.windowBackground

    // 11 个可展示分区对应的 navRail model 索引
    readonly property var _sectionModelIndices: [1, 2, 3, 5, 6, 7, 8, 10, 11, 13, 14]
    property int currentSection: 0
    onCurrentSectionChanged: {
        if (currentSection >= 0 && currentSection < _sectionModelIndices.length)
            navRail.currentIndex = _sectionModelIndices[currentSection]
    }

    property bool springToggled: false
    property int fadeDemoIndex: 0

    function openDrawer() {
        demoDrawer.open()
    }

    function openDialog() {
        demoDialog.open()
    }

    function openSheet() {
        demoSheet.open()
    }

    function closeOverlays() {
        demoDrawer.close()
        demoDialog.close()
        demoSheet.close()
        demoMenu.close()
        demoPopover.close()
        prefPopup.close()
    }

    readonly property int _sidebarWidth: Theme.space3xl * 7
    readonly property int _toolbarHeight: Theme.controlHeightLg + Theme.spaceMd

    // 主画布（弹窗打开时可作为后推缩放目标，同时作为玻璃模糊源）
    Item {
        id: mainCanvas
        anchors.fill: parent

        // 下层可滚动内容区（延伸到浮动侧栏与工具栏下方以展示玻璃模糊）
        Item {
            id: backdropHost
            anchors.fill: parent

            // 顶部彩色背景条纹（无外部图片，供侧栏/工具栏玻璃模糊穿透展示）
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                height: Theme.space3xl * 5
                opacity: Theme.dark ? 0.28 : 0.22
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.0; color: Theme.accent }
                    GradientStop { position: 0.35; color: Theme.success }
                    GradientStop { position: 0.7; color: Theme.warning }
                    GradientStop { position: 1.0; color: Theme.danger }
                }
            }

            CrossFade {
                id: sectionFade
                anchors.fill: parent
                currentIndex: win.currentSection

                // 0. 令牌
                ScrollView {
                    anchors.fill: parent
                    contentWidth: availableWidth
                    ScrollBar.vertical: LScrollBar {}

                    ColumnLayout {
                        x: win._sidebarWidth + Theme.floatInset * 2 + Theme.contentInset
                        y: win._toolbarHeight + Theme.floatInset * 2 + Theme.contentInset
                        width: parent.width - x - Theme.contentInset
                        spacing: Theme.spaceXl

                        Text { text: "COLOR TOKENS"; font: Theme.footnote; color: Theme.secondaryLabel }

                        GridLayout {
                            Layout.fillWidth: true
                            columns: 4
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
                                            radius: Theme.inner(Theme.radiusCard, Theme.spaceSm)
                                            color: swatch
                                            border.width: Theme.borderWidth
                                            border.color: Theme.separator
                                        }

                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            spacing: Theme.spaceXs / 2
                                            Text {
                                                text: label
                                                font: Theme.callout
                                                color: Theme.label
                                                elide: Text.ElideRight
                                                Layout.fillWidth: true
                                            }
                                            Text {
                                                text: swatch.toString().toUpperCase()
                                                font: Theme.mono
                                                color: Theme.secondaryLabel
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
                                    Text { text: "RADII"; font: Theme.footnote; color: Theme.secondaryLabel }
                                    Flow {
                                        Layout.fillWidth: true
                                        spacing: Theme.spaceMd
                                        Repeater {
                                            model: [
                                                { name: "window", val: Theme.radiusWindow },
                                                { name: "sheet", val: Theme.radiusSheet },
                                                { name: "panel", val: Theme.radiusPanel },
                                                { name: "card", val: Theme.radiusCard },
                                                { name: "control", val: Theme.radiusControl },
                                                { name: "small", val: Theme.radiusSmall }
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
                                                    color: Theme.secondaryLabel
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
                                    spacing: Theme.spaceXs
                                    Text { text: "INTER TYPOGRAPHY (OPSZ + TRACKING)"; font: Theme.footnote; color: Theme.secondaryLabel }
                                    Text { text: "LargeTitle · 26px"; font: Theme.largeTitle; color: Theme.label }
                                    Text { text: "Title1 · 22px"; font: Theme.title1; color: Theme.label }
                                    Text { text: "Title2 · 17px"; font: Theme.title2; color: Theme.label }
                                    Text { text: "Title3 · 15px"; font: Theme.title3; color: Theme.label }
                                    Text { text: "Headline · 13px Semibold"; font: Theme.headline; color: Theme.label }
                                    Text { text: "Body · 13px 正文排版"; font: Theme.body; color: Theme.label }
                                    Text { text: "Callout · 12px · Subheadline 11px · Footnote 10px"; font: Theme.callout; color: Theme.secondaryLabel }
                                    Text { text: "Numeric tnum · 0123456789 · 142.5h"; font: Theme.numeric; color: Theme.accent }
                                }
                            }
                        }

                        Item { height: Theme.contentInset }
                    }
                }

                // 1. 材质（Liquid Glass 三档 + reduceTransparency 对比）
                ScrollView {
                    anchors.fill: parent
                    contentWidth: availableWidth
                    ScrollBar.vertical: LScrollBar {}

                    ColumnLayout {
                        x: win._sidebarWidth + Theme.floatInset * 2 + Theme.contentInset
                        y: win._toolbarHeight + Theme.floatInset * 2 + Theme.contentInset
                        width: parent.width - x - Theme.contentInset
                        spacing: Theme.spaceLg

                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "LIQUID GLASS LEVELS"; font: Theme.footnote; color: Theme.secondaryLabel }
                            Item { Layout.fillWidth: true }
                            LSwitch {
                                text: "性能模式"
                                checked: ThemeController.performanceMode
                                onToggled: ThemeController.performanceMode = checked
                            }
                            LSwitch {
                                text: "减少透明度"
                                checked: ThemeController.reduceTransparency
                                onToggled: ThemeController.reduceTransparency = checked
                            }
                        }

                        Item {
                            Layout.fillWidth: true
                            implicitHeight: Theme.space3xl * 16

                            // 彩色渐变与图标拼贴背景，用于验证上层玻璃模糊效果
                            Rectangle {
                                id: glassStageBg
                                anchors.fill: parent
                                radius: Theme.radiusSheet
                                clip: true
                                gradient: Gradient {
                                    orientation: Gradient.Horizontal
                                    GradientStop { position: 0.0; color: Theme.accent }
                                    GradientStop { position: 0.5; color: Theme.success }
                                    GradientStop { position: 1.0; color: Theme.warning }
                                }

                                RowLayout {
                                    anchors.centerIn: parent
                                    spacing: Theme.space3xl
                                    Repeater {
                                        model: ["gamepad-2", "layers", "cpu", "cloud", "play", "settings"]
                                        LIcon {
                                            required property string modelData
                                            name: modelData
                                            size: Theme.space3xl * 2
                                            color: Theme.accentOn
                                            opacity: 0.85
                                        }
                                    }
                                }
                            }

                            GridLayout {
                                anchors.fill: parent
                                anchors.margins: Theme.spaceXl
                                columns: 3
                                rowSpacing: Theme.spaceLg
                                columnSpacing: Theme.spaceLg

                                Repeater {
                                    model: [
                                        { lvl: "thick", title: "Thick", desc: "侧栏 / 检查器 / 警告框", lens: 0, mat: "clear" },
                                        { lvl: "regular", title: "Regular", desc: "浮层面板 / 弹出层", lens: 0, mat: "clear" },
                                        { lvl: "thin", title: "Thin", desc: "提示框 / 轻量胶囊", lens: 0, mat: "clear" },
                                        { lvl: "regular", title: "Lens", desc: "透镜折射 lens = 1", lens: 1, mat: "clear" },
                                        { lvl: "regular", title: "Tinted", desc: "Tinted 材质", lens: 0, mat: "tinted" }
                                    ]
                                    delegate: LGlass {
                                        required property var modelData
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        level: modelData.lvl
                                        lens: modelData.lens
                                        material: modelData.mat
                                        radius: Theme.radiusPanel
                                        sourceItem: glassStageBg

                                        ColumnLayout {
                                            anchors.centerIn: parent
                                            spacing: Theme.spaceSm
                                            Text {
                                                Layout.alignment: Qt.AlignHCenter
                                                text: modelData.title
                                                font: Theme.title2
                                                color: Theme.label
                                            }
                                            Text {
                                                Layout.alignment: Qt.AlignHCenter
                                                text: modelData.desc
                                                font: Theme.callout
                                                color: Theme.secondaryLabel
                                            }
                                            LBadge {
                                                Layout.alignment: Qt.AlignHCenter
                                                text: Theme.reduceTransparency ? "SOLID" : "BLURRED"
                                                variant: Theme.reduceTransparency ? "warning" : "accent"
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // 2. 图标
                ScrollView {
                    anchors.fill: parent
                    contentWidth: availableWidth
                    ScrollBar.vertical: LScrollBar {}

                    ColumnLayout {
                        x: win._sidebarWidth + Theme.floatInset * 2 + Theme.contentInset
                        y: win._toolbarHeight + Theme.floatInset * 2 + Theme.contentInset
                        width: parent.width - x - Theme.contentInset
                        spacing: Theme.spaceMd

                        Text {
                            text: "LUCIDE ICONS (" + (galleryIconNames ? galleryIconNames.length : 0) + ")"
                            font: Theme.footnote
                            color: Theme.secondaryLabel
                        }

                        Flow {
                            Layout.fillWidth: true
                            spacing: Theme.spaceSm

                            Repeater {
                                model: galleryIconNames
                                delegate: LCard {
                                    required property string modelData
                                    width: Theme.space3xl * 3 + Theme.spaceXl
                                    height: Theme.space3xl + Theme.spaceXl
                                    padding: Theme.spaceSm

                                    ColumnLayout {
                                        anchors.centerIn: parent
                                        spacing: Theme.spaceXs
                                        LIcon {
                                            Layout.alignment: Qt.AlignHCenter
                                            name: modelData
                                            size: Theme.iconLg
                                            color: Theme.label
                                        }
                                        Text {
                                            Layout.alignment: Qt.AlignHCenter
                                            text: modelData
                                            font: Theme.mono
                                            color: Theme.secondaryLabel
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // 3. 按钮
                ScrollView {
                    anchors.fill: parent
                    contentWidth: availableWidth
                    ScrollBar.vertical: LScrollBar {}

                    ColumnLayout {
                        x: win._sidebarWidth + Theme.floatInset * 2 + Theme.contentInset
                        y: win._toolbarHeight + Theme.floatInset * 2 + Theme.contentInset
                        width: parent.width - x - Theme.contentInset
                        spacing: Theme.spaceLg

                        LCard {
                            Layout.fillWidth: true
                            ColumnLayout {
                                width: parent.width
                                spacing: Theme.spaceMd
                                Text { text: "LBUTTON (CAPSULE)"; font: Theme.footnote; color: Theme.secondaryLabel }
                                RowLayout {
                                    spacing: Theme.spaceMd
                                    LButton { variant: "prominent"; iconName: "play"; text: "开始游戏" }
                                    LButton { variant: "bordered"; iconName: "plus"; text: "添加游戏"; sourceItem: backdropHost }
                                    LButton { variant: "bordered"; iconName: "sliders-horizontal"; text: "中性次按钮" }
                                    LButton { variant: "plain"; iconName: "settings"; text: "配置" }
                                    LButton { variant: "bordered"; destructive: true; text: "删除" }
                                    LButton { variant: "prominent"; text: "禁用"; enabled: false }
                                }
                            }
                        }

                        LCard {
                            Layout.fillWidth: true
                            ColumnLayout {
                                width: parent.width
                                spacing: Theme.spaceMd
                                Text { text: "LICONBUTTON (PLAIN CIRCLE)"; font: Theme.footnote; color: Theme.secondaryLabel }
                                RowLayout {
                                    spacing: Theme.spaceMd
                                    LIconButton { iconName: "search"; tooltipText: "搜索游戏"; sourceItem: backdropHost }
                                    LIconButton { iconName: "sun"; tooltipText: "切换外观"; sourceItem: backdropHost }
                                    LIconButton { iconName: "refresh-cw"; tooltipText: "刷新" }
                                    LIconButton { iconName: "trash-2"; enabled: false; tooltipText: "已禁用" }
                                }
                            }
                        }
                    }
                }

                // 4. 输入
                ScrollView {
                    anchors.fill: parent
                    contentWidth: availableWidth
                    ScrollBar.vertical: LScrollBar {}

                    ColumnLayout {
                        x: win._sidebarWidth + Theme.floatInset * 2 + Theme.contentInset
                        y: win._toolbarHeight + Theme.floatInset * 2 + Theme.contentInset
                        width: parent.width - x - Theme.contentInset
                        spacing: Theme.spaceLg

                        LCard {
                            Layout.fillWidth: true
                            ColumnLayout {
                                width: parent.width
                                spacing: Theme.spaceMd
                                Text { text: "LTEXTFIELD (CAPSULE SEARCH & CONTROL)"; font: Theme.footnote; color: Theme.secondaryLabel }
                                LTextField {
                                    Layout.fillWidth: true
                                    leadingIcon: "search"
                                    placeholderText: "胶囊搜索框：搜索游戏名称、开发商..."
                                }
                                LTextField {
                                    Layout.fillWidth: true
                                    text: "Summer Pockets REFLECTION BLUE"
                                    placeholderText: "常规圆角输入框"
                                }
                                LTextField {
                                    Layout.fillWidth: true
                                    text: "禁用状态输入内容"
                                    enabled: false
                                }
                            }
                        }
                    }
                }

                // 5. 选择控件
                ScrollView {
                    anchors.fill: parent
                    contentWidth: availableWidth
                    ScrollBar.vertical: LScrollBar {}

                    ColumnLayout {
                        x: win._sidebarWidth + Theme.floatInset * 2 + Theme.contentInset
                        y: win._toolbarHeight + Theme.floatInset * 2 + Theme.contentInset
                        width: parent.width - x - Theme.contentInset
                        spacing: Theme.spaceLg

                        LCard {
                            Layout.fillWidth: true
                            ColumnLayout {
                                width: parent.width
                                spacing: Theme.spaceMd
                                Text { text: "LSWITCH"; font: Theme.footnote; color: Theme.secondaryLabel }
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
                                Text { text: "LSEGMENTED (CAPSULE)"; font: Theme.footnote; color: Theme.secondaryLabel }
                                LSegmented { model: ["在玩", "已完成", "计划中"]; currentIndex: 0 }
                                LSegmented {
                                    model: [
                                        { text: "网格", icon: "layers" },
                                        { text: "列表", icon: "sliders-horizontal" },
                                        { text: "统计", icon: "chart-column" }
                                    ]
                                    currentIndex: 1
                                }
                            }
                        }

                        LCard {
                            Layout.fillWidth: true
                            ColumnLayout {
                                width: parent.width
                                spacing: Theme.spaceMd
                                Text { text: "LSLIDER"; font: Theme.footnote; color: Theme.secondaryLabel }
                                LSlider { Layout.fillWidth: true; from: 0; to: 100; value: 65 }
                                LSlider { Layout.fillWidth: true; from: 0; to: 100; value: 35; enabled: false }
                            }
                        }

                        LCard {
                            Layout.fillWidth: true
                            ColumnLayout {
                                width: parent.width
                                spacing: Theme.spaceMd
                                Text { text: "LCHECKBOX & LCOMBOBOX"; font: Theme.footnote; color: Theme.secondaryLabel }
                                RowLayout {
                                    spacing: Theme.spaceXl
                                    LCheckBox { text: "已勾选"; checked: true }
                                    LCheckBox { text: "未勾选"; checked: false }
                                    LCheckBox { text: "部分选中"; tristate: true; checkState: Qt.PartiallyChecked }
                                    LComboBox {
                                        model: ["Wine 9.0", "Proton-GE 9", "System Wine"]
                                        sourceItem: backdropHost
                                    }
                                    LComboBox {
                                        capsule: true
                                        model: ["全部", "在玩", "已完成"]
                                        sourceItem: backdropHost
                                    }
                                }
                            }
                        }
                    }
                }

                // 6. 反馈
                ScrollView {
                    anchors.fill: parent
                    contentWidth: availableWidth
                    ScrollBar.vertical: LScrollBar {}

                    ColumnLayout {
                        x: win._sidebarWidth + Theme.floatInset * 2 + Theme.contentInset
                        y: win._toolbarHeight + Theme.floatInset * 2 + Theme.contentInset
                        width: parent.width - x - Theme.contentInset
                        spacing: Theme.spaceLg

                        LCard {
                            Layout.fillWidth: true
                            ColumnLayout {
                                width: parent.width
                                spacing: Theme.spaceMd
                                Text { text: "LPROGRESSBAR"; font: Theme.footnote; color: Theme.secondaryLabel }
                                LProgressBar { Layout.fillWidth: true; value: 0.72 }
                                LProgressBar { Layout.fillWidth: true; indeterminate: true }
                            }
                        }

                        LCard {
                            Layout.fillWidth: true
                            ColumnLayout {
                                width: parent.width
                                spacing: Theme.spaceMd
                                Text { text: "LBADGE & LTOOLTIP"; font: Theme.footnote; color: Theme.secondaryLabel }
                                RowLayout {
                                    spacing: Theme.spaceMd
                                    LBadge { text: "Neutral"; variant: "neutral" }
                                    LBadge { text: "Accent"; variant: "accent" }
                                    LBadge { text: "Running"; variant: "success" }
                                    LBadge { text: "Syncing"; variant: "warning" }
                                    LBadge { text: "Error"; variant: "danger" }
                                    LBadge { text: "142.5h"; variant: "accent"; numeric: true }
                                    LButton {
                                        variant: "bordered"
                                        text: "悬停显示 LToolTip"
                                        LToolTip {
                                            visible: parent.hovered
                                            text: "Thin 玻璃提示框"
                                            sourceItem: backdropHost
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // 7. 容器
                ScrollView {
                    anchors.fill: parent
                    contentWidth: availableWidth
                    ScrollBar.vertical: LScrollBar {}

                    ColumnLayout {
                        x: win._sidebarWidth + Theme.floatInset * 2 + Theme.contentInset
                        y: win._toolbarHeight + Theme.floatInset * 2 + Theme.contentInset
                        width: parent.width - x - Theme.contentInset
                        spacing: Theme.spaceLg

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.spaceLg

                            LCard {
                                id: cardDemo
                                Layout.fillWidth: true
                                ColumnLayout {
                                    width: parent.width
                                    spacing: Theme.spaceMd
                                    Text { text: "LCARD (CONTENT BG)"; font: Theme.footnote; color: Theme.secondaryLabel }
                                    Rectangle {
                                        Layout.fillWidth: true
                                        height: Theme.space3xl * 2
                                        radius: cardDemo.innerRadius
                                        color: Theme.secondaryFill
                                        Text {
                                            anchors.centerIn: parent
                                            text: "同心圆角 innerRadius = " + cardDemo.innerRadius
                                            font: Theme.mono
                                            color: Theme.secondaryLabel
                                        }
                                    }
                                }
                            }

                            LPanel {
                                id: panelDemo
                                Layout.fillWidth: true
                                sourceItem: backdropHost
                                ColumnLayout {
                                    width: parent.width
                                    spacing: Theme.spaceMd
                                    Text { text: "LPANEL (REGULAR GLASS)"; font: Theme.footnote; color: Theme.secondaryLabel }
                                    Rectangle {
                                        Layout.fillWidth: true
                                        height: Theme.space3xl * 2
                                        radius: panelDemo.innerRadius
                                        color: Theme.secondaryFill
                                        Text {
                                            anchors.centerIn: parent
                                            text: "同心圆角 innerRadius = " + panelDemo.innerRadius
                                            font: Theme.mono
                                            color: Theme.secondaryLabel
                                        }
                                    }
                                }
                            }
                        }

                        LCard {
                            Layout.fillWidth: true
                            Flow {
                                width: parent.width
                                spacing: Theme.spaceMd
                                LButton {
                                    variant: "prominent"
                                    iconName: "external-link"
                                    text: "打开检查器 (LDrawer)"
                                    onClicked: demoDrawer.open()
                                }
                                LButton {
                                    variant: "bordered"
                                    iconName: "triangle-alert"
                                    text: "打开警告框 (LDialog)"
                                    onClicked: demoDialog.open()
                                }
                                LButton {
                                    variant: "bordered"
                                    iconName: "layers"
                                    text: "打开表单面板 (LSheet)"
                                    onClicked: demoSheet.open()
                                }
                                LButton {
                                    id: menuTriggerBtn
                                    variant: "bordered"
                                    iconName: "ellipsis"
                                    text: "打开菜单 (LMenu)"
                                    onClicked: demoMenu.popup(menuTriggerBtn, 0, menuTriggerBtn.height + Theme.spaceXs)
                                }
                                LButton {
                                    variant: "bordered"
                                    iconName: "info"
                                    text: "弹出 Toast"
                                    onClicked: demoToast.show("存档已同步到云端", "success")
                                }
                                LButton {
                                    id: popoverTriggerBtn
                                    variant: "bordered"
                                    iconName: "sliders-horizontal"
                                    text: "打开 Popover"
                                    onClicked: demoPopover.openFromAnchor()
                                }
                            }
                        }

                        // P7.3 新组件展示
                        LCard {
                            Layout.fillWidth: true
                            ColumnLayout {
                                width: parent.width
                                spacing: Theme.spaceMd
                                Text { text: "P7.3 · LDOCK · LSLIDETOCONFIRM"; font: Theme.footnote; color: Theme.secondaryLabel }
                                LDock {
                                    id: galleryDock
                                    Layout.alignment: Qt.AlignHCenter
                                    sourceItem: backdropHost
                                    currentId: "library"
                                    model: [
                                        { id: "library", title: "资料库", icon: "gamepad-2" },
                                        { id: "prefixes", title: "容器", icon: "layers" },
                                        { id: "runners", title: "运行器", icon: "cpu" },
                                        { id: "stats", title: "统计", icon: "chart-column" },
                                        { id: "settings", title: "设置", icon: "settings" }
                                    ]
                                }
                                LSlideToConfirm {
                                    Layout.alignment: Qt.AlignHCenter
                                    text: "右滑确认删除"
                                    onConfirmed: {
                                        demoToast.show("滑动确认已触发", "warning")
                                        finish()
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
                                    Text { text: "LDATEREEL (RANGE & DATE)"; font: Theme.footnote; color: Theme.secondaryLabel }
                                    RowLayout {
                                        spacing: Theme.spaceLg
                                        LDateReel { mode: "range"; currentIndex: 2 }
                                        LDateReel { mode: "date"; selectedYear: 2026; selectedMonth: 12; selectedDay: 21 }
                                    }
                                }
                            }

                            LCard {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    width: parent.width
                                    spacing: Theme.spaceMd
                                    Text { text: "LCOVERBACKDROP & LSWEEPTRANSITION"; font: Theme.footnote; color: Theme.secondaryLabel }
                                    Item {
                                        id: backdropPreviewStage
                                        Layout.fillWidth: true
                                        implicitHeight: Theme.space3xl * 5
                                        clip: true

                                        Item {
                                            id: backdropPreviewContent
                                            anchors.fill: parent

                                            LCoverBackdrop {
                                                id: galleryCoverBackdrop
                                                anchors.fill: parent
                                                source: ""
                                            }

                                            Text {
                                                anchors.centerIn: parent
                                                text: "封面虚化底图预览 / Sweep 转场"
                                                font: Theme.headline
                                                color: Theme.label
                                            }
                                        }

                                        LSweepTransition {
                                            id: gallerySweep
                                            anchors.fill: parent
                                            sourceItem: backdropPreviewContent
                                        }
                                    }
                                    LButton {
                                        variant: "bordered"
                                        text: "触发 Sweep 转场"
                                        onClicked: gallerySweep.trigger()
                                    }
                                }
                            }
                        }
                    }
                }

                // 8. 动效（standard / momentum 对比 + 1:1 拖拽投射橡皮筋方块）
                ScrollView {
                    anchors.fill: parent
                    contentWidth: availableWidth
                    ScrollBar.vertical: LScrollBar {}

                    ColumnLayout {
                        x: win._sidebarWidth + Theme.floatInset * 2 + Theme.contentInset
                        y: win._toolbarHeight + Theme.floatInset * 2 + Theme.contentInset
                        width: parent.width - x - Theme.contentInset
                        spacing: Theme.spaceLg

                        LCard {
                            Layout.fillWidth: true
                            ColumnLayout {
                                width: parent.width
                                spacing: Theme.spaceMd

                                RowLayout {
                                    Layout.fillWidth: true
                                    Text { text: "STANDARD vs MOMENTUM"; font: Theme.footnote; color: Theme.secondaryLabel }
                                    Item { Layout.fillWidth: true }
                                    LButton {
                                        variant: "prominent"
                                        text: "切换目标"
                                        onClicked: win.springToggled = !win.springToggled
                                    }
                                }

                                Repeater {
                                    model: [
                                        { name: "standard (1.0, 0.4)", presetObj: Motion.standard },
                                        { name: "momentum (0.8, 0.3)", presetObj: Motion.momentum }
                                    ]
                                    delegate: RowLayout {
                                        required property var modelData
                                        Layout.fillWidth: true
                                        spacing: Theme.spaceMd
                                        Text {
                                            Layout.preferredWidth: Theme.space3xl * 5
                                            text: modelData.name
                                            font: Theme.mono
                                            color: Theme.secondaryLabel
                                        }
                                        Rectangle {
                                            id: cmpTrack
                                            Layout.fillWidth: true
                                            height: Theme.controlHeightLg
                                            radius: Theme.radiusControl
                                            color: Theme.secondaryFill
                                            SpringValue {
                                                id: cmpSpring
                                                preset: modelData.presetObj
                                                target: win.springToggled ? Math.max(0, cmpTrack.width - cmpBox.width - Theme.spaceXs * 2) : 0
                                            }
                                            Rectangle {
                                                id: cmpBox
                                                x: Theme.spaceXs + cmpSpring.value
                                                y: Theme.spaceXs
                                                width: Theme.controlHeightMd
                                                height: Theme.controlHeightMd
                                                radius: Theme.inner(Theme.radiusControl, Theme.spaceXs)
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
                                Text {
                                    text: "DRAG · VELOCITY HANDOFF · RUBBERBAND · PROJECT"
                                    font: Theme.footnote
                                    color: Theme.secondaryLabel
                                }
                                Rectangle {
                                    id: dragTrack
                                    Layout.fillWidth: true
                                    height: Theme.space3xl * 2
                                    radius: Theme.radiusControl
                                    color: Theme.secondaryFill

                                    readonly property real maxTravel: Math.max(0, width - dragBox.width - Theme.spaceSm * 2)

                                    // 三个停靠点指示
                                    Repeater {
                                        model: [0.0, 0.5, 1.0]
                                        Rectangle {
                                            required property real modelData
                                            x: Theme.spaceSm + dragTrack.maxTravel * modelData + dragBox.width / 2 - width / 2
                                            y: (dragTrack.height - height) / 2
                                            width: Theme.spaceSm
                                            height: Theme.spaceSm
                                            radius: Theme.radiusCapsule
                                            color: Theme.tertiaryLabel
                                        }
                                    }

                                    SpringValue {
                                        id: dragSpring
                                        preset: Motion.momentum
                                    }

                                    Rectangle {
                                        id: dragBox
                                        x: Theme.spaceSm + dragSpring.value
                                        y: (dragTrack.height - height) / 2
                                        width: Theme.controlHeightLg
                                        height: Theme.controlHeightLg
                                        radius: Theme.inner(Theme.radiusControl, Theme.spaceXs)
                                        color: Theme.accent

                                        MouseArea {
                                            anchors.fill: parent
                                            cursorShape: Qt.OpenHandCursor
                                            property real startVal: 0
                                            property real startMouseX: 0
                                            property real prevMouseX: 0
                                            property double prevTime: 0
                                            property real velX: 0

                                            onPressed: function(mouse) {
                                                cursorShape = Qt.ClosedHandCursor
                                                var globalPt = mapToItem(dragTrack, mouse.x, 0)
                                                startMouseX = globalPt.x
                                                prevMouseX = globalPt.x
                                                startVal = dragSpring.value
                                                prevTime = Date.now()
                                                velX = 0
                                            }
                                            onPositionChanged: function(mouse) {
                                                if (!pressed)
                                                    return
                                                var globalPt = mapToItem(dragTrack, mouse.x, 0)
                                                var now = Date.now()
                                                var dt = Math.max(1, now - prevTime) / 1000.0
                                                velX = (globalPt.x - prevMouseX) / dt
                                                prevMouseX = globalPt.x
                                                prevTime = now

                                                var raw = startVal + (globalPt.x - startMouseX)
                                                if (raw < 0)
                                                    dragSpring.jump(Motion.rubberband(raw, dragTrack.width))
                                                else if (raw > dragTrack.maxTravel)
                                                    dragSpring.jump(dragTrack.maxTravel + Motion.rubberband(raw - dragTrack.maxTravel, dragTrack.width))
                                                else
                                                    dragSpring.jump(raw)
                                            }
                                            onReleased: {
                                                cursorShape = Qt.OpenHandCursor
                                                var projected = dragSpring.value + Motion.project(velX)
                                                var snaps = [0, dragTrack.maxTravel * 0.5, dragTrack.maxTravel]
                                                var best = snaps[0]
                                                var bestDist = Math.abs(projected - best)
                                                for (var i = 1; i < snaps.length; i++) {
                                                    var d = Math.abs(projected - snaps[i])
                                                    if (d < bestDist) {
                                                        bestDist = d
                                                        best = snaps[i]
                                                    }
                                                }
                                                dragSpring.retarget(best, velX)
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // 9. 表单与输入（LFormSection / LFormRow / LComboBox / LCheckBox / LSpinBox / LTextArea）
                ScrollView {
                    anchors.fill: parent
                    contentWidth: availableWidth
                    ScrollBar.vertical: LScrollBar {}

                    ColumnLayout {
                        x: win._sidebarWidth + Theme.floatInset * 2 + Theme.contentInset
                        y: win._toolbarHeight + Theme.floatInset * 2 + Theme.contentInset
                        width: parent.width - x - Theme.contentInset
                        spacing: Theme.spaceLg

                        LFormSection {
                            Layout.fillWidth: true
                            title: "通用与启动设置"

                            LFormRow {
                                label: "默认运行环境"
                                description: "选择创建新 Prefix 时默认使用的 Wine / Proton 版本"
                                LComboBox {
                                    sourceItem: backdropHost
                                    model: ["Proton-GE 9-20", "Wine 9.0 Staging", "UMU Launcher"]
                                    currentIndex: 0
                                }
                            }

                            LFormRow {
                                label: "AFK 自动暂停阈值"
                                description: "无键鼠操作超过设定分钟数后停止计时"
                                LSpinBox {
                                    from: 1
                                    to: 120
                                    value: 15
                                    suffix: "分钟"
                                }
                            }

                            LFormRow {
                                label: "启动前自动同步存档"
                                LCheckBox {
                                    text: "启用"
                                    checked: true
                                }
                            }

                            LFormRow {
                                label: "三态复选框示例"
                                LCheckBox {
                                    text: "部分同步"
                                    tristate: true
                                    checkState: Qt.PartiallyChecked
                                }
                            }

                            LFormRow {
                                label: "环境变量与高级选项"
                                description: "配置全局 DXVK、Locale 与 Gamescope 参数"
                                navigable: true
                                onClicked: demoToast.show("进入高级设置子页", "info")
                            }
                        }

                        LCard {
                            Layout.fillWidth: true
                            ColumnLayout {
                                width: parent.width
                                spacing: Theme.spaceSm
                                Text { text: "LTEXTAREA (MONO LOG)"; font: Theme.footnote; color: Theme.secondaryLabel }
                                LTextArea {
                                    Layout.fillWidth: true
                                    mono: true
                                    readOnly: true
                                    text: "[22:50:12] INFO  launch: prefix=/home/lin/Games/prefixes/default\n[22:50:13] INFO  runner: proton-ge-9-20 ready\n[22:50:14] INFO  timetracker: session started"
                                }
                            }
                        }
                    }
                }

                // 10. 表格与列表（LListRow / LTable）
                ScrollView {
                    anchors.fill: parent
                    contentWidth: availableWidth
                    ScrollBar.vertical: LScrollBar {}

                    ColumnLayout {
                        x: win._sidebarWidth + Theme.floatInset * 2 + Theme.contentInset
                        y: win._toolbarHeight + Theme.floatInset * 2 + Theme.contentInset
                        width: parent.width - x - Theme.contentInset
                        spacing: Theme.spaceLg

                        LCard {
                            Layout.fillWidth: true
                            ColumnLayout {
                                width: parent.width
                                spacing: Theme.spaceSm
                                Text { text: "LLISTROW"; font: Theme.footnote; color: Theme.secondaryLabel }
                                LListRow {
                                    Layout.fillWidth: true
                                    iconName: "cpu"
                                    title: "GE-Proton9-20"
                                    subtitle: "/home/lin/.local/share/Steam/compatibilitytools.d/GE-Proton9-20"
                                    selected: true
                                    LBadge { text: "已安装"; variant: "success" }
                                }
                                LListRow {
                                    Layout.fillWidth: true
                                    iconName: "layers"
                                    title: "default-prefix"
                                    subtitle: "Wine 9.0 · x86_64 · 12 个游戏"
                                    LBadge { text: "64-bit"; variant: "neutral" }
                                }
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: Theme.spaceSm
                            Text { text: "LTABLE (SORTABLE)"; font: Theme.footnote; color: Theme.secondaryLabel }
                            LTable {
                                Layout.fillWidth: true
                                model: galleryTableModel
                                selectedRow: 0
                                sortColumn: 1
                                onSortRequested: function(col, order) {
                                    demoToast.show("请求排序列 " + col, "info")
                                }
                            }
                        }
                    }
                }
            }
        }

        // 左侧浮动玻璃侧栏
        LGlass {
            id: floatingSidebar
            level: "thick"
            radius: Theme.radiusPanel
            sourceItem: backdropHost
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.margins: Theme.floatInset
            width: win._sidebarWidth

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Theme.spaceMd
                spacing: Theme.spaceMd

                ColumnLayout {
                    spacing: Theme.spaceXs / 2
                    Text { text: "VN Manager"; font: Theme.title1; color: Theme.label }
                    Text { text: "Liquid Glass · Apple 原生"; font: Theme.callout; color: Theme.secondaryLabel }
                }

                ScrollView {
                    id: navRail
                    property int currentIndex: 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true

                    property var model: [
                        { section: "基础" },
                        { text: "令牌", icon: "sliders-horizontal" },
                        { text: "材质", icon: "layers" },
                        { text: "图标", icon: "image" },
                        { section: "控件" },
                        { text: "按钮", icon: "play" },
                        { text: "输入", icon: "pencil" },
                        { text: "选择", icon: "check" },
                        { text: "反馈", icon: "info" },
                        { section: "容器与动效" },
                        { text: "容器", icon: "gamepad-2" },
                        { text: "动效", icon: "refresh-cw" },
                        { section: "表单与列表" },
                        { text: "表单", icon: "sliders-horizontal" },
                        { text: "表格与列表", icon: "chart-column" }
                    ]

                    ColumnLayout {
                        width: navRail.availableWidth
                        spacing: Theme.spaceXs

                        Repeater {
                            model: navRail.model
                            delegate: Loader {
                                required property var modelData
                                required property int index
                                Layout.fillWidth: true
                                sourceComponent: modelData.section !== undefined ? sectionComp : itemComp

                                Component {
                                    id: sectionComp
                                    Text {
                                        text: modelData.section || ""
                                        font: Theme.footnote
                                        color: Theme.secondaryLabel
                                        topPadding: Theme.spaceSm
                                        leftPadding: Theme.spaceSm
                                    }
                                }
                                Component {
                                    id: itemComp
                                    LListRow {
                                        iconName: modelData.icon || ""
                                        title: modelData.text || ""
                                        selected: win.currentSection === win._sectionModelIndices.indexOf(index)
                                        onClicked: {
                                            var secIdx = win._sectionModelIndices.indexOf(index)
                                            if (secIdx >= 0)
                                                win.currentSection = secIdx
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                Item { Layout.fillHeight: true }

                LBadge { text: "31 COMPONENTS"; variant: "accent" }
            }
        }

        // 顶部浮动玻璃工具栏
        LGlass {
            id: floatingToolbar
            level: "regular"
            radius: Theme.radiusPanel
            sourceItem: backdropHost
            anchors.left: floatingSidebar.right
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.floatInset
            height: win._toolbarHeight

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.spaceLg
                anchors.rightMargin: Theme.spaceMd
                spacing: Theme.spaceMd

                Text {
                    text: navRail.model[win._sectionModelIndices[win.currentSection]].text
                    font: Theme.title2
                    color: Theme.label
                }

                Item { Layout.fillWidth: true }

                LTextField {
                    Layout.preferredWidth: Theme.space3xl * 7
                    leadingIcon: "search"
                    placeholderText: "搜索组件..."
                }

                LIconButton {
                    id: prefBtn
                    iconName: "sliders-horizontal"
                    tooltipText: "外观与辅助功能"
                    onClicked: prefPopup.open()
                }
            }
        }

        // 外观设置玻璃弹出层（从触发按钮处展开）
        Popup {
            id: prefPopup
            parent: prefBtn
            x: prefBtn.width - width
            y: prefBtn.height + Theme.spaceXs
            width: Theme.space3xl * 9
            padding: 0
            closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

            background: Item {}

            contentItem: LGlass {
                level: "regular"
                radius: Theme.radiusPanel
                sourceItem: backdropHost
                active: prefPopup.opened
                transformOrigin: Item.TopRight
                implicitWidth: prefCol.implicitWidth + Theme.spaceLg * 2
                implicitHeight: prefCol.implicitHeight + Theme.spaceLg * 2

                ColumnLayout {
                    id: prefCol
                    anchors.fill: parent
                    anchors.margins: Theme.spaceLg
                    spacing: Theme.spaceMd

                    Text { text: "外观"; font: Theme.footnote; color: Theme.secondaryLabel }
                    LSegmented {
                        Layout.fillWidth: true
                        model: ["system", "light", "dark"]
                        currentIndex: ["system", "light", "dark"].indexOf(ThemeController.mode)
                        onActivated: function(idx) {
                            ThemeController.mode = ["system", "light", "dark"][idx]
                        }
                    }

                    Text { text: "系统强调色"; font: Theme.footnote; color: Theme.secondaryLabel }
                    Flow {
                        Layout.fillWidth: true
                        spacing: Theme.spaceSm
                        Repeater {
                            model: ["blue", "purple", "pink", "red", "orange", "yellow", "green", "graphite"]
                            delegate: Rectangle {
                                required property string modelData
                                width: Theme.space2xl
                                height: Theme.space2xl
                                radius: Theme.radiusCapsule
                                color: Theme.accentColorFor(modelData)
                                border.width: ThemeController.accent === modelData ? Theme.focusRingWidth : 0
                                border.color: Theme.label

                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: ThemeController.accent = modelData
                                }
                            }
                        }
                    }

                    LSwitch {
                        text: "减少动效"
                        checked: ThemeController.reduceMotion
                        onToggled: ThemeController.reduceMotion = checked
                    }

                    LSwitch {
                        text: "减少透明度"
                        checked: ThemeController.reduceTransparency
                        onToggled: ThemeController.reduceTransparency = checked
                    }
                }
            }
        }
    }

    // 浮动检查器（非模态、可向右拖出关闭）
    LDrawer {
        id: demoDrawer
        parent: mainCanvas
        sourceItem: backdropHost
        title: "检查器 · Summer Pockets"

        ColumnLayout {
            anchors.fill: parent
            spacing: Theme.spaceMd

            LCard {
                Layout.fillWidth: true
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.spaceSm
                    Text { text: "游玩统计"; font: Theme.footnote; color: Theme.secondaryLabel }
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
                text: "/home/lin/Games/prefixes/default"
            }

            Item { Layout.fillHeight: true }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd
                LButton { variant: "prominent"; iconName: "play"; text: "开始游戏"; Layout.fillWidth: true }
                LButton { variant: "bordered"; text: "关闭"; onClicked: demoDrawer.close() }
            }
        }
    }

    // 系统风格警告框（模态、背景后推 0.98）
    LDialog {
        id: demoDialog
        parent: mainCanvas
        backgroundItem: mainCanvas
        title: "删除游戏档案"

        ColumnLayout {
            width: Math.max(Theme.space3xl * 10, dialogButtons.implicitWidth)
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: "将从本地移除该游戏的启动配置与统计记录，此操作不可撤销。"
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            RowLayout {
                id: dialogButtons
                Layout.fillWidth: true
                spacing: Theme.spaceMd
                LButton { variant: "bordered"; destructive: true; text: "彻底删除"; onClicked: demoDialog.accept() }
                Item { Layout.fillWidth: true }
                LButton { variant: "bordered"; text: "取消"; onClicked: demoDialog.reject() }
                LButton { variant: "prominent"; text: "保留存档"; onClicked: demoDialog.accept() }
            }
        }
    }

    // 模态表单面板
    LSheet {
        id: demoSheet
        parent: mainCanvas
        sourceItem: backdropHost
        title: "新建 Prefix"

        LFormSection {
            Layout.fillWidth: true
            LFormRow {
                label: "Prefix 名称"
                LTextField { placeholderText: "例如 key-vn" }
            }
            LFormRow {
                label: "Runner"
                LComboBox {
                    sourceItem: backdropHost
                    model: ["Proton-GE 9-20", "Wine 9.0"]
                }
            }
        }

        footerData: [
            Item { Layout.fillWidth: true },
            LButton { variant: "bordered"; text: "取消"; onClicked: demoSheet.close() },
            LButton { variant: "prominent"; text: "创建"; onClicked: demoSheet.close() }
        ]
    }

    // 右键/下拉菜单
    LMenu {
        id: demoMenu
        sourceItem: backdropHost

        LMenuItem { iconName: "play"; text: "启动游戏"; shortcutText: "Return" }
        LMenuItem { iconName: "check"; text: "自动同步存档"; checkable: true; checked: true }
        LMenu {
            title: "运行于 Prefix"
            sourceItem: backdropHost
            LMenuItem { text: "default" }
            LMenuItem { text: "key-vn" }
        }
        LMenuSeparator {}
        LMenuItem { iconName: "trash-2"; text: "从库中移除"; destructive: true }
    }

    // 玻璃 Popover 浮层
    LPopover {
        id: demoPopover
        parent: mainCanvas
        anchorItem: popoverTriggerBtn
        sourceItem: backdropHost
        popupWidth: Theme.space3xl * 7
        popupHeight: Theme.space3xl * 4 + Theme.spaceLg

        ColumnLayout {
            anchors.fill: parent
            spacing: Theme.spaceSm
            Text { text: "筛选条件"; font: Theme.headline; color: Theme.label }
            LCheckBox { text: "仅显示运行中"; checked: false }
            LCheckBox { text: "含云存档"; checked: true }
            Item { Layout.fillHeight: true }
            LButton {
                Layout.fillWidth: true
                variant: "prominent"
                text: "完成"
                onClicked: demoPopover.close()
            }
        }
    }

    // 短提示堆叠容器
    LToast {
        id: demoToast
        parent: mainCanvas
        sourceItem: backdropHost
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Theme.spaceXl
        z: 10
    }

    function rebuildColorModel() {
        colorModel.clear()
        var entries = [
            { label: "label", swatch: Theme.label.toString() },
            { label: "secondaryLabel", swatch: Theme.secondaryLabel.toString() },
            { label: "tertiaryLabel", swatch: Theme.tertiaryLabel.toString() },
            { label: "windowBg", swatch: Theme.windowBackground.toString() },
            { label: "contentBg", swatch: Theme.contentBackground.toString() },
            { label: "fill", swatch: Theme.fill.toString() },
            { label: "accent", swatch: Theme.accent.toString() },
            { label: "success", swatch: Theme.success.toString() },
            { label: "warning", swatch: Theme.warning.toString() },
            { label: "danger", swatch: Theme.danger.toString() },
            { label: "separator", swatch: Theme.separator.toString() },
            { label: "scrim", swatch: Theme.scrim.toString() }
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
