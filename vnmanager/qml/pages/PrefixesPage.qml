import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// Prefix 管理页：左侧可筛可排列表，右侧浮动检查器详情、工具启动与右键菜单
Item {
    id: root

    property var navModel: NavigationModel
    property Item backdropSource: null
    property Item overlayParent: null
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
    property int bottomContentInset: Theme.dockHeight + Theme.floatInset * 3

    property string _errorTitle: ""
    property string _errorMessage: ""

    function _openInspectorFor(name) {
        Prefixes.select(name)
        if (Prefixes.selectedName !== "" && !prefixInspector.opened)
            prefixInspector.open()
    }

    onVisibleChanged: {
        if (visible)
            Prefixes.refresh()
        else if (prefixInspector.opened)
            prefixInspector.close()
    }

    Connections {
        target: Prefixes

        function onSelectedNameChanged() {
            if (Prefixes.selectedName === "" && prefixInspector.opened)
                prefixInspector.close()
        }

        function onErrorOccurred(title, text) {
            root._errorTitle = title
            root._errorMessage = text
            errorDialog.open()
        }
    }

    LReveal { id: emptyReveal; shown: Prefixes.count === 0 }
    LReveal { id: noMatchReveal; shown: Prefixes.count > 0 && Prefixes.filteredCount === 0 }

    // 离开页面或切换分段时检查器与页面同时退场
    Connections {
        target: NavigationModel
        function onCurrentPageIdChanged() {
            if (NavigationModel.currentPageId !== "environment" && prefixInspector.opened)
                prefixInspector.close()
        }
    }

    Connections {
        target: WindowController
        function onEnvironmentTabChanged() {
            if (WindowController.environmentTab !== "prefixes" && prefixInspector.opened)
                prefixInspector.close()
        }
    }

    // 空白区域右键菜单（列表未填满时直接创建 Prefix）
    MouseArea {
        anchors.fill: parent
        z: -1
        acceptedButtons: Qt.RightButton
        onClicked: function(mouse) {
            blankMenu.popup(root, mouse.x, mouse.y)
        }
    }

    ListView {
        id: prefixesList
        // 避免隐形高亮项空转重绘
        highlightResizeDuration: 0
        objectName: "prefixesListView"
        anchors.fill: parent
        anchors.leftMargin: Theme.contentInset
        anchors.rightMargin: Theme.contentInset
        visible: Prefixes.filteredCount > 0
        clip: true
        spacing: Theme.spaceSm
        model: Prefixes
        ScrollBar.vertical: LScrollBar {}
        onOriginYChanged: if (atYBeginning) contentY = originY

        header: Item {
            width: 1
            height: root.topContentInset
        }

        footer: Item {
            width: 1
            height: root.bottomContentInset
        }

        MouseArea {
            anchors.fill: parent
            z: -1
            acceptedButtons: Qt.RightButton
            onClicked: function(mouse) {
                blankMenu.popup(prefixesList, mouse.x, mouse.y)
            }
        }

        delegate: Item {
            id: rowWrap

            required property string name
            required property string displayName
            required property string runnerName
            required property string type
            required property string updateDate
            required property var usedBy
            required property bool runnerMissing

            width: ListView.view ? ListView.view.width : 0
            height: rowItem.implicitHeight

            LGlassListCard {
                id: rowItem
                anchors.fill: parent
                iconName: "layers"
                title: rowWrap.name
                subtitle: rowWrap.runnerName
                    + (rowWrap.updateDate ? " · " + rowWrap.updateDate : "")
                selected: Prefixes.selectedName === rowWrap.name
                onClicked: root._openInspectorFor(rowWrap.name)
                onDoubleClicked: {
                    Prefixes.select(rowWrap.name)
                    PrefixEditor.openEdit(rowWrap.name)
                }
                onRightClicked: function(mx, my) {
                    Prefixes.select(rowWrap.name)
                    rowMenu.popup(rowWrap, mx, my)
                }

                LBadge {
                    objectName: "runnerMissingBadge"
                    visible: rowWrap.runnerMissing
                    text: qsTr("Runner Missing")
                    variant: "danger"
                }

                LBadge {
                    visible: (rowWrap.usedBy || []).length > 0
                    text: String((rowWrap.usedBy || []).length)
                    variant: "neutral"
                    numeric: true
                }
            }
        }
    }

    // 空状态：尚无 Prefix
    LCard {
        id: emptyCard
        objectName: "emptyPrefixesCard"
        anchors.centerIn: parent
        anchors.verticalCenterOffset: root.topContentInset / 2
        visible: emptyReveal.present
        opacity: emptyReveal.value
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
                    name: "layers"
                    size: Theme.iconLg + Theme.spaceSm
                    color: Theme.accent
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: qsTr("No Prefixes Yet")
                    font: Theme.title2
                    color: Theme.label
                }

                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: qsTr("Create a Wine or Proton prefix to organize game dependencies and settings.")
                    font: Theme.body
                    color: Theme.secondaryLabel
                    wrapMode: Text.WordWrap
                }
            }

            LButton {
                objectName: "emptyCreatePrefixButton"
                Layout.alignment: Qt.AlignHCenter
                variant: "prominent"
                iconName: "plus"
                text: qsTr("Create Prefix")
                onClicked: PrefixEditor.openCreate()
            }
        }
    }

    // 搜索无结果状态
    LCard {
        id: noMatchCard
        objectName: "noMatchPrefixesCard"
        anchors.centerIn: parent
        anchors.verticalCenterOffset: root.topContentInset / 2
        visible: noMatchReveal.present
        opacity: noMatchReveal.value
        width: Math.min(parent.width - Theme.contentInset * 2, Theme.space3xl * 12)
        padding: Theme.space2xl

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceMd

            LIcon {
                Layout.alignment: Qt.AlignHCenter
                name: "search"
                size: Theme.iconLg
                color: Theme.tertiaryLabel
            }

            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                text: qsTr("No Matching Prefixes")
                font: Theme.title3
                color: Theme.label
            }

            LButton {
                Layout.alignment: Qt.AlignHCenter
                variant: "bordered"
                text: qsTr("Clear Search")
                onClicked: Prefixes.searchText = ""
            }
        }
    }

    // 右侧 Prefix 检查器
    LDrawer {
        id: prefixInspector
        objectName: "prefixInspectorDrawer"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        drawerWidth: Theme.space3xl * 14
        topOffset: root.topContentInset > 0 ? root.topContentInset : Theme.floatInset
        bottomOffset: root.bottomContentInset > 0 ? root.bottomContentInset : Theme.floatInset
        title: Prefixes.selectedName

        onClosed: {
            if (Prefixes.selectedName !== "")
                Prefixes.select("")
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: Theme.spaceMd

            Flickable {
                id: inspectorScroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: width
                contentHeight: inspectorCol.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: LScrollBar {}

                ColumnLayout {
                    id: inspectorCol
                    width: inspectorScroll.width
                    spacing: Theme.spaceLg

                    // 运行器丢失提示
                    Rectangle {
                        objectName: "runnerMissingBanner"
                        Layout.fillWidth: true
                        visible: Boolean(Prefixes.selected.runnerMissing)
                        implicitHeight: missingCol.implicitHeight + Theme.spaceMd * 2
                        radius: Theme.radiusPanel
                        color: Theme.dangerSubtle

                        ColumnLayout {
                            id: missingCol
                            anchors.fill: parent
                            anchors.margins: Theme.spaceMd
                            spacing: Theme.spaceSm

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spaceSm

                                LIcon {
                                    name: "triangle-alert"
                                    size: Theme.iconMd
                                    color: Theme.danger
                                }

                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("Configured runner is missing or invalid.")
                                    font: Theme.headline
                                    color: Theme.danger
                                    wrapMode: Text.WordWrap
                                }
                            }

                            LButton {
                                objectName: "replaceRunnerButton"
                                variant: "bordered"
                                destructive: true
                                iconName: "refresh-cw"
                                text: qsTr("Change Runner")
                                onClicked: PrefixEditor.openEdit(Prefixes.selectedName)
                            }
                        }
                    }

                    LFormSection {
                        Layout.fillWidth: true
                        title: qsTr("Info")

                        readonly property int _valW: Math.max(Theme.space3xl * 4, inspectorScroll.width - Theme.space3xl * 5)

                        LFormRow {
                            label: qsTr("Path:")

                            TextInput {
                                id: copyablePathText
                                Layout.preferredWidth: Math.max(Theme.space3xl * 3, inspectorScroll.width - Theme.space3xl * 6 - Theme.spaceXl)
                                Layout.maximumWidth: Layout.preferredWidth
                                readOnly: true
                                selectByMouse: true
                                font: Theme.callout
                                color: Theme.secondaryLabel
                                clip: true
                                text: String(Prefixes.selected.path || "")
                                onTextChanged: cursorPosition = 0
                            }

                            LIconButton {
                                objectName: "copyPrefixPathButton"
                                iconName: "copy"
                                tooltipText: qsTr("Copy")
                                onClicked: {
                                    copyablePathText.selectAll()
                                    copyablePathText.copy()
                                    copyablePathText.deselect()
                                }
                            }
                        }

                        LFormRow {
                            label: qsTr("Runner:")
                            Text {
                                Layout.preferredWidth: parent.parent ? (inspectorScroll.width - Theme.space3xl * 5) : Theme.space3xl * 6
                                Layout.maximumWidth: Math.max(Theme.space3xl * 4, inspectorScroll.width - Theme.space3xl * 5)
                                horizontalAlignment: Text.AlignRight
                                text: String(Prefixes.selected.runner || "")
                                font: Theme.callout
                                color: Theme.secondaryLabel
                                wrapMode: Text.WrapAnywhere
                            }
                        }

                        LFormRow {
                            label: qsTr("Type:")
                            Text {
                                text: {
                                    var t = String(Prefixes.selected.type || "")
                                    return t ? t.charAt(0).toUpperCase() + t.slice(1) : ""
                                }
                                font: Theme.callout
                                color: Theme.secondaryLabel
                            }
                        }

                        LFormRow {
                            label: qsTr("Last Updated:")
                            Text {
                                text: String(Prefixes.selected.updateDate || "") || qsTr("Never")
                                font: Theme.callout
                                color: Theme.secondaryLabel
                            }
                        }

                        LFormRow {
                            label: qsTr("Used By:")
                            Text {
                                Layout.preferredWidth: Math.max(Theme.space3xl * 4, inspectorScroll.width - Theme.space3xl * 5)
                                Layout.maximumWidth: Layout.preferredWidth
                                horizontalAlignment: Text.AlignRight
                                text: {
                                    var list = Prefixes.selected.usedBy || []
                                    return list.length > 0 ? list.join(", ") : qsTr("None")
                                }
                                font: Theme.callout
                                color: Theme.secondaryLabel
                                wrapMode: Text.WordWrap
                            }
                        }
                    }

                    LFormSection {
                        Layout.fillWidth: true
                        title: qsTr("Features")

                        LFormRow {
                            label: qsTr("Options")
                            Flow {
                                Layout.preferredWidth: Math.min(implicitWidth, Math.max(Theme.space3xl * 4, inspectorScroll.width - Theme.space3xl * 4 - Theme.spaceXl))
                                Layout.maximumWidth: Math.max(Theme.space3xl * 4, inspectorScroll.width - Theme.space3xl * 4 - Theme.spaceXl)
                                spacing: Theme.spaceXs

                                LBadge {
                                    text: qsTr("Fonts")
                                    variant: Prefixes.selected.fonts ? "accent" : "neutral"
                                }
                                LBadge {
                                    text: qsTr("Auto DPI")
                                    variant: Prefixes.selected.dpi ? "accent" : "neutral"
                                }
                                LBadge {
                                    text: qsTr("Wayland")
                                    variant: Prefixes.selected.wayland ? "accent" : "neutral"
                                }
                                LBadge {
                                    visible: Boolean(Prefixes.selected.threetwop)
                                    text: qsTr("32 bit")
                                    variant: "neutral"
                                }
                            }
                        }

                        LFormRow {
                            label: qsTr("Codecs")
                            Text {
                                Layout.preferredWidth: Math.min(implicitWidth, Math.max(Theme.space3xl * 4, inspectorScroll.width - Theme.space3xl * 5))
                                Layout.maximumWidth: Math.max(Theme.space3xl * 4, inspectorScroll.width - Theme.space3xl * 5)
                                horizontalAlignment: Text.AlignRight
                                text: String(Prefixes.selected.codecs || "") || qsTr("None")
                                font: Theme.callout
                                color: Theme.secondaryLabel
                                wrapMode: Text.WordWrap
                            }
                        }

                        LFormRow {
                            label: qsTr("Winetricks")
                            Text {
                                Layout.preferredWidth: Math.min(implicitWidth, Math.max(Theme.space3xl * 4, inspectorScroll.width - Theme.space3xl * 5))
                                Layout.maximumWidth: Math.max(Theme.space3xl * 4, inspectorScroll.width - Theme.space3xl * 5)
                                horizontalAlignment: Text.AlignRight
                                text: String(Prefixes.selected.winetricks || "") || qsTr("None")
                                font: Theme.callout
                                color: Theme.secondaryLabel
                                wrapMode: Text.WordWrap
                            }
                        }

                        LFormRow {
                            label: qsTr("Environment Variables")
                            Text {
                                objectName: "prefixEnvVarsValue"
                                Layout.preferredWidth: Math.min(implicitWidth, Math.max(Theme.space3xl * 4, inspectorScroll.width - Theme.space3xl * 5))
                                Layout.maximumWidth: Math.max(Theme.space3xl * 4, inspectorScroll.width - Theme.space3xl * 5)
                                horizontalAlignment: Text.AlignRight
                                text: String(Prefixes.selected.envvarText || "") || qsTr("None")
                                font: Theme.callout
                                color: Theme.secondaryLabel
                                wrapMode: Text.WordWrap
                            }
                        }
                    }

                    PrefixLifecycleSections {
                        Layout.fillWidth: true
                        backdropSource: root.backdropSource
                        overlayParent: root.overlayParent ? root.overlayParent : root
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceSm

                        Text {
                            leftPadding: Theme.spaceMd
                            text: qsTr("Wine Tools")
                            font: Theme.footnote
                            color: Theme.secondaryLabel
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: toolsFlow.implicitHeight + Theme.spaceMd * 2
                            radius: Theme.radiusPanel
                            color: Theme.detailSectionBg
                            border.width: Theme.borderWidth
                            border.color: Theme.separator

                            Flow {
                                id: toolsFlow
                                width: parent.width - Theme.spaceMd * 2
                                x: Theme.spaceMd
                                y: Theme.spaceMd
                                spacing: Theme.spaceSm

                                LButton {
                                    variant: "bordered"
                                    text: qsTr("Regedit")
                                    onClicked: Prefixes.runTool("regedit")
                                }
                                LButton {
                                    variant: "bordered"
                                    text: qsTr("Winecfg")
                                    onClicked: Prefixes.runTool("winecfg")
                                }
                                LButton {
                                    variant: "bordered"
                                    text: qsTr("Winefile")
                                    onClicked: Prefixes.runTool("winefile")
                                }
                                LButton {
                                    variant: "bordered"
                                    text: qsTr("wineboot cmd")
                                    onClicked: Prefixes.runTool("wineconsole")
                                }
                                LButton {
                                    variant: "bordered"
                                    text: qsTr("Bash")
                                    onClicked: Prefixes.openBash()
                                }
                            }
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                LButton {
                    objectName: "editPrefixButton"
                    variant: "bordered"
                    iconName: "pencil"
                    text: qsTr("Edit Prefix")
                    onClicked: PrefixEditor.openEdit(Prefixes.selectedName)
                }

                LButton {
                    objectName: "browsePrefixButton"
                    variant: "bordered"
                    iconName: "folder"
                    text: qsTr("Browse Files")
                    onClicked: Prefixes.browseFiles()
                }

                Item { Layout.fillWidth: true }

                LButton {
                    objectName: "deletePrefixButton"
                    variant: "bordered"
                    destructive: true
                    iconName: "trash-2"
                    text: qsTr("Delete Prefix")
                    onClicked: {
                        deletePrefixSlide.reset()
                        deletePrefixDialog.open()
                    }
                }
            }
        }
    }

    // 行右键菜单
    LMenu {
        id: rowMenu
        objectName: "prefixContextMenu"
        sourceItem: root.backdropSource

        LMenuItem {
            iconName: "pencil"
            text: qsTr("Edit Prefix")
            onTriggered: PrefixEditor.openEdit(Prefixes.selectedName)
        }
        LMenuItem {
            iconName: "folder"
            text: qsTr("Browse files")
            onTriggered: Prefixes.browseFiles()
        }
        LMenuItem {
            iconName: "save"
            text: qsTr("Create Backup")
            onTriggered: Prefixes.createBackup()
        }
        LMenuItem {
            iconName: "copy"
            text: qsTr("Clone Prefix")
            onTriggered: {
                cloneNameField.text = Prefixes.selectedName + "-copy"
                clonePrefixDialog.open()
            }
        }
        LMenuItem {
            iconName: "trash-2"
            text: qsTr("Delete Prefix")
            onTriggered: {
                deletePrefixSlide.reset()
                deletePrefixDialog.open()
            }
        }
        LMenuSeparator {}
        LMenuItem {
            text: qsTr("Open Regedit")
            onTriggered: Prefixes.runTool("regedit")
        }
        LMenuItem {
            text: qsTr("Open Winecfg")
            onTriggered: Prefixes.runTool("winecfg")
        }
        LMenuItem {
            text: qsTr("Open Windows Cmd")
            onTriggered: Prefixes.runTool("wineconsole")
        }
        LMenuItem {
            iconName: "terminal"
            text: qsTr("Open Bash Terminal")
            onTriggered: Prefixes.openBash()
        }
    }

    // 空白右键菜单
    LMenu {
        id: blankMenu
        objectName: "prefixBlankMenu"
        sourceItem: root.backdropSource

        LMenuItem {
            iconName: "plus"
            text: qsTr("Create Prefix")
            onTriggered: PrefixEditor.openCreate()
        }
    }

    LDialog {
        id: clonePrefixDialog
        objectName: "clonePrefixDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Theme.space3xl * 12
        title: qsTr("Clone Prefix")

        ColumnLayout {
            width: clonePrefixDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Clone %1 to a new independent prefix (game associations are not copied).").arg(Prefixes.selectedName)
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LTextField {
                id: cloneNameField
                objectName: "clonePrefixNameField"
                Layout.fillWidth: true
                placeholderText: qsTr("New prefix name")
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm
                Item { Layout.fillWidth: true }
                LButton {
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: clonePrefixDialog.reject()
                }
                LButton {
                    objectName: "confirmClonePrefixButton"
                    variant: "prominent"
                    enabled: cloneNameField.text.trim() !== ""
                    text: qsTr("Clone")
                    onClicked: {
                        Prefixes.cloneSelected(cloneNameField.text.trim())
                        clonePrefixDialog.accept()
                    }
                }
            }
        }
    }

    LDialog {
        id: deletePrefixDialog
        objectName: "deletePrefixDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Math.max(Theme.space3xl * 12, Theme.slideConfirmWidth + leftPadding + rightPadding)
        title: qsTr("Delete?")

        ColumnLayout {
            width: deletePrefixDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Delete Prefix %1? Its backups will also be deleted.").arg(Prefixes.selectedName)
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LSlideToConfirm {
                id: deletePrefixSlide
                objectName: "confirmDeletePrefixButton"
                Layout.fillWidth: true
                text: qsTr("Slide to delete prefix")
                busyText: qsTr("Deleting...")
                doneText: qsTr("Deleted")
                destructive: true
                sourceItem: root.backdropSource
                onConfirmed: {
                    Prefixes.deleteSelected()
                    deletePrefixSlide.finish()
                    deletePrefixDialog.accept()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                Item { Layout.fillWidth: true }

                LButton {
                    objectName: "cancelDeletePrefixButton"
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: deletePrefixDialog.reject()
                }
            }
        }
    }

    LDialog {
        id: errorDialog
        objectName: "prefixErrorDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Theme.space3xl * 12
        title: root._errorTitle

        ColumnLayout {
            width: errorDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: root._errorMessage
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                LButton {
                    variant: "prominent"
                    text: qsTr("OK")
                    onClicked: errorDialog.accept()
                }
            }
        }
    }
}
