import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "../dialogs"

// Runner 管理页：合并展示 Wine / Proton、类型筛选、详情抽屉、安全删除与下载弹窗
Item {
    id: root

    property var navModel: NavigationModel
    property Item backdropSource: null
    property Item overlayParent: null
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
    property int bottomContentInset: Theme.dockHeight + Theme.floatInset * 3

    property string _pendingDeleteName: ""
    property string _pendingDeleteType: ""
    property var _pendingDeletePrefixes: []
    property string _errorTitle: ""
    property string _errorMessage: ""

    function _openInspectorFor(name) {
        Runners.select(name)
        if (Runners.selectedName !== "" && !runnerInspector.opened)
            runnerInspector.open()
    }

    function _confirmDelete(name, runnerType, usedBy) {
        if (!name)
            return
        root._pendingDeleteName = name
        root._pendingDeleteType = runnerType || ""
        root._pendingDeletePrefixes = usedBy || []
        deleteRunnerSlide.reset()
        deleteRunnerDialog.open()
    }

    onVisibleChanged: {
        if (visible) {
            Runners.refresh()
        } else {
            Runners.cancelBackgroundWork()
            if (runnerInspector.opened)
                runnerInspector.close()
        }
    }

    Connections {
        target: Runners

        function onSelectedNameChanged() {
            if (Runners.selectedName === "" && runnerInspector.opened)
                runnerInspector.close()
        }

        function onErrorOccurred(title, text) {
            root._errorTitle = title
            root._errorMessage = text
            errorDialog.open()
        }
    }

    Connections {
        target: NavigationModel
        function onCurrentPageIdChanged() {
            if (NavigationModel.currentPageId !== "environment") {
                Runners.cancelBackgroundWork()
                if (runnerInspector.opened)
                    runnerInspector.close()
            }
        }
    }

    Connections {
        target: WindowController
        function onEnvironmentTabChanged() {
            if (WindowController.environmentTab !== "runners") {
                Runners.cancelBackgroundWork()
                if (runnerInspector.opened)
                    runnerInspector.close()
            }
        }
    }

    LReveal { id: emptyReveal; shown: Runners.count === 0 }
    LReveal { id: noMatchReveal; shown: Runners.count > 0 && Runners.filteredCount === 0 }

    // 空白区域右键直接触发下载
    MouseArea {
        anchors.fill: parent
        z: -1
        acceptedButtons: Qt.RightButton
        onClicked: function(mouse) {
            blankMenu.popup(root, mouse.x, mouse.y)
        }
    }

    ListView {
        id: runnersList
        // 避免隐形高亮项空转重绘
        highlightResizeDuration: 0
        objectName: "runnersListView"
        anchors.fill: parent
        anchors.leftMargin: Theme.contentInset
        anchors.rightMargin: Theme.contentInset
        visible: Runners.filteredCount > 0
        clip: true
        spacing: Theme.spaceSm
        model: Runners
        ScrollBar.vertical: LScrollBar {
            topPadding: root.topContentInset
            bottomPadding: root.bottomContentInset
        }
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
                blankMenu.popup(runnersList, mouse.x, mouse.y)
            }
        }

        delegate: Item {
            id: rowWrap

            required property string name
            required property string runnerType
            required property string arch
            required property string sizeText
            required property var usedBy
            required property string displayName

            width: ListView.view ? ListView.view.width : 0
            height: rowItem.implicitHeight

            LGlassListCard {
                id: rowItem
                anchors.fill: parent
                iconName: "cpu"
                title: rowWrap.name
                subtitle: {
                    var parts = []
                    if (rowWrap.sizeText)
                        parts.push(rowWrap.sizeText)
                    if ((rowWrap.usedBy || []).length > 0)
                        parts.push(qsTr("Used by prefixes: %1").arg(rowWrap.usedBy.join(", ")))
                    else
                        parts.push(qsTr("Unused"))
                    return parts.join(" · ")
                }
                selected: Runners.selectedName === rowWrap.name
                onClicked: root._openInspectorFor(rowWrap.name)
                onRightClicked: function(mx, my) {
                    Runners.select(rowWrap.name)
                    rowMenu.popup(rowWrap, mx, my)
                }

                LBadge {
                    text: rowWrap.runnerType === "proton" ? qsTr("Proton") : qsTr("Wine")
                    variant: rowWrap.runnerType === "proton" ? "accent" : "neutral"
                }

                LBadge {
                    visible: rowWrap.arch !== ""
                    text: rowWrap.arch
                    variant: "neutral"
                }

                LBadge {
                    visible: (rowWrap.usedBy || []).length > 0
                    text: String((rowWrap.usedBy || []).length)
                    variant: "neutral"
                    numeric: true
                }

                LIconButton {
                    objectName: "deleteRunnerRowButton"
                    iconName: "trash-2"
                    visible: rowItem.selected || rowItem.hovered
                    tooltipText: qsTr("Delete Runner")
                    onClicked: root._confirmDelete(rowWrap.name, rowWrap.runnerType, rowWrap.usedBy)
                }
            }
        }
    }

    // 空状态：未安装任何 Runner
    LCard {
        id: emptyCard
        objectName: "emptyRunnersCard"
        anchors.centerIn: parent
        anchors.verticalCenterOffset: (root.topContentInset - root.bottomContentInset) / 2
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
                    name: "cpu"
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
                    text: qsTr("No Runners Installed")
                    font: Theme.title2
                    color: Theme.label
                }

                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: qsTr("Download a Wine or Proton runner release to initialize and launch games.")
                    font: Theme.body
                    color: Theme.secondaryLabel
                    wrapMode: Text.WordWrap
                }
            }

            LButton {
                objectName: "emptyDownloadRunnerButton"
                Layout.alignment: Qt.AlignHCenter
                variant: "prominent"
                iconName: "download"
                text: qsTr("Download")
                onClicked: Runners.openDownload()
            }
        }
    }

    // 搜索或筛选无结果状态
    LCard {
        id: noMatchCard
        objectName: "noMatchRunnersCard"
        anchors.centerIn: parent
        anchors.verticalCenterOffset: (root.topContentInset - root.bottomContentInset) / 2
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
                text: qsTr("No Matching Runners")
                font: Theme.title3
                color: Theme.label
            }

            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                spacing: Theme.spaceSm

                LButton {
                    visible: Runners.searchText !== ""
                    variant: "bordered"
                    text: qsTr("Clear Search")
                    onClicked: Runners.searchText = ""
                }

                LButton {
                    visible: Runners.filterType !== "all"
                    variant: "bordered"
                    text: qsTr("Show All")
                    onClicked: Runners.filterType = "all"
                }
            }
        }
    }

    // 右侧 Runner 检查器抽屉
    LDrawer {
        id: runnerInspector
        objectName: "runnerInspectorDrawer"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        drawerWidth: Theme.space3xl * 14
        topOffset: root.topContentInset > 0 ? root.topContentInset : Theme.floatInset
        bottomOffset: root.bottomContentInset > 0 ? root.bottomContentInset : Theme.floatInset
        title: Runners.selectedName

        onClosed: {
            if (Runners.selectedName !== "")
                Runners.select("")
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

                    LFormSection {
                        Layout.fillWidth: true
                        title: qsTr("Info")

                        LFormRow {
                            label: qsTr("Type:")
                            LBadge {
                                text: String(Runners.selected.runnerType || "") === "proton"
                                    ? qsTr("Proton")
                                    : qsTr("Wine")
                                variant: String(Runners.selected.runnerType || "") === "proton"
                                    ? "accent"
                                    : "neutral"
                            }
                        }

                        LFormRow {
                            visible: String(Runners.selected.arch || "") !== ""
                            label: qsTr("Architecture:")
                            Text {
                                text: String(Runners.selected.arch || "")
                                font: Theme.callout
                                color: Theme.secondaryLabel
                            }
                        }

                        LFormRow {
                            label: qsTr("Path:")

                            TextInput {
                                id: copyableRunnerPath
                                Layout.preferredWidth: Math.max(Theme.space3xl * 3, inspectorScroll.width - Theme.space3xl * 6 - Theme.spaceXl)
                                Layout.maximumWidth: Layout.preferredWidth
                                readOnly: true
                                selectByMouse: true
                                font: Theme.callout
                                color: Theme.secondaryLabel
                                clip: true
                                text: String(Runners.selected.path || "")
                                onTextChanged: cursorPosition = 0
                            }

                            LIconButton {
                                objectName: "copyRunnerPathButton"
                                iconName: "copy"
                                tooltipText: qsTr("Copy")
                                onClicked: {
                                    copyableRunnerPath.selectAll()
                                    copyableRunnerPath.copy()
                                    copyableRunnerPath.deselect()
                                }
                            }
                        }

                        LFormRow {
                            label: qsTr("Disk Usage:")
                            Text {
                                objectName: "runnerSizeText"
                                text: String(Runners.selected.sizeText || "") || qsTr("Calculating...")
                                font: Theme.callout
                                color: Theme.secondaryLabel
                            }
                        }

                        LFormRow {
                            label: qsTr("Used by prefixes:")
                            Text {
                                Layout.preferredWidth: Math.max(Theme.space3xl * 4, inspectorScroll.width - Theme.space3xl * 5)
                                Layout.maximumWidth: Layout.preferredWidth
                                horizontalAlignment: Text.AlignRight
                                text: {
                                    var list = Runners.selected.usedBy || []
                                    return list.length > 0 ? list.join(", ") : qsTr("Unused")
                                }
                                font: Theme.callout
                                color: Theme.secondaryLabel
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                LButton {
                    objectName: "browseRunnerButton"
                    variant: "bordered"
                    iconName: "folder"
                    text: qsTr("Browse Files")
                    onClicked: Runners.browseRunner(
                        Runners.selectedName,
                        String(Runners.selected.runnerType || "")
                    )
                }

                Item { Layout.fillWidth: true }

                LButton {
                    objectName: "deleteRunnerDrawerButton"
                    variant: "bordered"
                    destructive: true
                    iconName: "trash-2"
                    text: qsTr("Delete Runner")
                    onClicked: root._confirmDelete(
                        Runners.selectedName,
                        String(Runners.selected.runnerType || ""),
                        Runners.selected.usedBy || []
                    )
                }
            }
        }
    }

    RunnerDownloadSheet {
        id: runnerDownloadSheet
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
    }

    LMenu {
        id: rowMenu
        objectName: "runnerContextMenu"
        sourceItem: root.backdropSource

        LMenuItem {
            iconName: "folder"
            text: qsTr("Browse Files")
            onTriggered: Runners.browseRunner(
                Runners.selectedName,
                String(Runners.selected.runnerType || "")
            )
        }
        LMenuItem {
            iconName: "trash-2"
            text: qsTr("Delete Runner")
            onTriggered: root._confirmDelete(
                Runners.selectedName,
                String(Runners.selected.runnerType || ""),
                Runners.selected.usedBy || []
            )
        }
    }

    LMenu {
        id: blankMenu
        objectName: "runnerBlankMenu"
        sourceItem: root.backdropSource

        LMenuItem {
            iconName: "download"
            text: qsTr("Add New")
            onTriggered: Runners.openDownload()
        }
    }

    LDialog {
        id: deleteRunnerDialog
        objectName: "deleteRunnerDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Math.max(Theme.space3xl * 12, Theme.slideConfirmWidth + leftPadding + rightPadding)
        title: qsTr("Delete?")

        ColumnLayout {
            width: deleteRunnerDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Delete runner %1?").arg(root._pendingDeleteName)
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            // 列出受影响的容器（较多时可滚动）
            ColumnLayout {
                objectName: "affectedPrefixesSection"
                Layout.fillWidth: true
                visible: (root._pendingDeletePrefixes || []).length > 0
                spacing: Theme.spaceXs

                Text {
                    Layout.fillWidth: true
                    text: qsTr("Affected prefixes will be marked as missing runner:")
                    font: Theme.callout
                    color: Theme.warning
                    wrapMode: Text.WordWrap
                }

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: Math.min(Theme.space3xl * 3, affectedCol.implicitHeight + Theme.spaceSm * 2)
                    radius: Theme.radiusControl
                    color: Theme.warningSubtle

                    Flickable {
                        anchors.fill: parent
                        anchors.margins: Theme.spaceSm
                        clip: true
                        contentWidth: width
                        contentHeight: affectedCol.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: LScrollBar {}

                        ColumnLayout {
                            id: affectedCol
                            width: parent.width
                            spacing: Theme.spaceXs

                            Repeater {
                                model: root._pendingDeletePrefixes
                                delegate: Text {
                                    required property string modelData
                                    Layout.fillWidth: true
                                    text: "• " + modelData
                                    font: Theme.callout
                                    color: Theme.label
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }
                }
            }

            LSlideToConfirm {
                id: deleteRunnerSlide
                objectName: "confirmDeleteRunnerButton"
                Layout.fillWidth: true
                text: qsTr("Slide to delete runner")
                busyText: qsTr("Deleting...")
                doneText: qsTr("Deleted")
                destructive: true
                sourceItem: root.backdropSource
                onConfirmed: {
                    Runners.deleteRunner(root._pendingDeleteName, root._pendingDeleteType)
                    deleteRunnerSlide.finish()
                    deleteRunnerDialog.accept()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                Item { Layout.fillWidth: true }

                LButton {
                    objectName: "cancelDeleteRunnerButton"
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: deleteRunnerDialog.reject()
                }
            }
        }
    }

    LDialog {
        id: errorDialog
        objectName: "runnerErrorDialog"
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
