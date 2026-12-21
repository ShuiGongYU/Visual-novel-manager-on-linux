import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "../dialogs"

// Runner 管理页：切换 Wine / Proton、浏览或删除已装 Runner 及触发下载弹窗
Item {
    id: root

    property var navModel: NavigationModel
    property Item backdropSource: null
    property Item dialogBackground: null
    property Item overlayParent: null
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
    property int bottomContentInset: Theme.dockHeight + Theme.floatInset * 3

    property string _pendingDeleteName: ""
    property string _errorTitle: ""
    property string _errorMessage: ""

    function _confirmDelete(name) {
        if (!name)
            return
        root._pendingDeleteName = name
        deleteRunnerSlide.reset()
        deleteRunnerDialog.open()
    }

    Connections {
        target: Runners

        function onErrorOccurred(title, text) {
            root._errorTitle = title
            root._errorMessage = text
            errorDialog.open()
        }
    }

    // 空白区域右键直接触发下载
    MouseArea {
        anchors.fill: parent
        z: -1
        acceptedButtons: Qt.RightButton
        onClicked: function(mouse) {
            blankMenu.popup(root, mouse.x, mouse.y)
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: root.topContentInset
        anchors.leftMargin: Theme.contentInset
        anchors.rightMargin: Theme.contentInset
        anchors.bottomMargin: root.bottomContentInset
        spacing: Theme.spaceMd

        // 页顶类型切换栏
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceMd

            LSegmented {
                id: typeSegmented
                objectName: "runnerTypeSegmented"
                model: [qsTr("Wine"), qsTr("Proton")]
                currentIndex: Runners.runnerType === "proton" ? 1 : 0
                onActivated: function(idx) {
                    Runners.runnerType = (idx === 1 ? "proton" : "wine")
                }
            }

            Text {
                text: Runners.runnerType === "proton"
                    ? qsTr("Installed Proton Runners")
                    : qsTr("Installed Wine Runners")
                font: Theme.headline
                color: Theme.secondaryLabel
                elide: Text.ElideRight
            }

            Item { Layout.fillWidth: true }
        }

        // 已装列表
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ListView {
                id: runnersList
                objectName: "runnersListView"
                anchors.fill: parent
                visible: Runners.filteredCount > 0
                clip: true
                spacing: Theme.spaceSm
                model: Runners
                ScrollBar.vertical: LScrollBar {}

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
                    required property var usedBy
                    required property string displayName

                    width: ListView.view ? ListView.view.width : 0
                    height: rowItem.implicitHeight

                    LGlassListCard {
                        id: rowItem
                        anchors.fill: parent
                        iconName: "cpu"
                        title: rowWrap.name
                        subtitle: (rowWrap.usedBy || []).length > 0
                            ? qsTr("Used by: %1").arg(rowWrap.usedBy.join(", "))
                            : ""
                        selected: Runners.selectedName === rowWrap.name
                        onClicked: Runners.select(rowWrap.name)
                        onRightClicked: function(mx, my) {
                            Runners.select(rowWrap.name)
                            rowMenu.popup(rowWrap, mx, my)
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
                            onClicked: root._confirmDelete(rowWrap.name)
                        }
                    }
                }
            }

            // 空状态：当前类型未安装 Runner
            LCard {
                id: emptyCard
                objectName: "emptyRunnersCard"
                anchors.centerIn: parent
                visible: Runners.count === 0
                width: Math.min(parent.width, Theme.space3xl * 13)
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
                            text: Runners.runnerType === "proton"
                                ? qsTr("No Proton Runners Installed")
                                : qsTr("No Wine Runners Installed")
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

            // 搜索无结果状态
            LCard {
                id: noMatchCard
                objectName: "noMatchRunnersCard"
                anchors.centerIn: parent
                visible: Runners.count > 0 && Runners.filteredCount === 0
                width: Math.min(parent.width, Theme.space3xl * 12)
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

                    LButton {
                        Layout.alignment: Qt.AlignHCenter
                        variant: "bordered"
                        text: qsTr("Clear Search")
                        onClicked: Runners.searchText = ""
                    }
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
            iconName: "trash-2"
            text: qsTr("Delete Runner")
            onTriggered: root._confirmDelete(Runners.selectedName)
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
        backgroundItem: root.dialogBackground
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
                    Runners.deleteRunner(root._pendingDeleteName)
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
        backgroundItem: root.dialogBackground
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
