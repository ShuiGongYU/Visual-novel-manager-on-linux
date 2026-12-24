import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// Runner 下载面板：支持 Wine / Proton 切换、发布日期/大小/已安装状态、出错重试与分页拉取
LSheet {
    id: root
    objectName: "runnerDownloadSheet"

    readonly property var dl: Runners.download

    title: qsTr("Download New Runner")
    sheetWidth: Theme.space3xl * 16

    onClosed: {
        if (root.dl.visible)
            root.dl.cancel()
    }

    Connections {
        target: root.dl

        function onVisibleChanged() {
            if (root.dl.visible && !root.opened)
                root.open()
            else if (!root.dl.visible && root.opened)
                root.close()
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.spaceMd

        LSegmented {
            id: downloadTypeSegmented
            objectName: "runnerDownloadTypeSegmented"
            sourceItem: root.sourceItem
            model: [qsTr("Wine"), qsTr("Proton")]
            currentIndex: root.dl.runnerType === "proton" ? 1 : 0
            onActivated: function(idx) {
                root.dl.switchType(idx === 1 ? "proton" : "wine")
            }
        }

        Text {
            Layout.fillWidth: true
            text: qsTr("Select a version to download:")
            font: Theme.body
            color: Theme.secondaryLabel
            elide: Text.ElideRight
        }
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.space3xl * 9
        radius: Theme.radiusCard
        color: Theme.secondaryFill
        border.width: Theme.borderWidth
        border.color: Theme.separator

        CrossFade {
            anchors.fill: parent
            // 依次为：列表、加载中、错误、空
            currentIndex: root.dl.loading ? 1
                : (root.dl.error !== "" ? 2 : ((root.dl.items || []).length > 0 ? 0 : 3))

            ListView {
                id: releaseListView
                // 避免隐形高亮项空转重绘
                highlightResizeDuration: 0
                objectName: "runnerDownloadListView"
                anchors.fill: parent
                anchors.margins: Theme.spaceXs
                clip: true
                spacing: Theme.spaceXs
                model: root.dl.items
                ScrollBar.vertical: LScrollBar {}

                delegate: LListRow {
                    required property var modelData
                    required property int index

                    readonly property bool isInstalled: Boolean(modelData.installed)
                    readonly property string metaText: {
                        var parts = []
                        if (modelData.publishedAt)
                            parts.push(String(modelData.publishedAt))
                        if (modelData.sizeText)
                            parts.push(String(modelData.sizeText))
                        return parts.join(" · ")
                    }

                    width: ListView.view ? ListView.view.width : 0
                    enabled: !isInstalled
                    title: String(modelData.label || "")
                    subtitle: metaText
                    selected: !isInstalled && root.dl.selectedIndex === index
                    onClicked: {
                        if (!isInstalled)
                            root.dl.select(index)
                    }

                    LBadge {
                        visible: isInstalled
                        text: qsTr("Installed")
                        variant: "accent"
                    }
                }
            }

            ColumnLayout {
                anchors.centerIn: parent
                width: Math.min(parent.width - Theme.spaceXl * 2, Theme.space3xl * 10)
                spacing: Theme.spaceMd

                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: qsTr("Loading releases...")
                    font: Theme.callout
                    color: Theme.secondaryLabel
                }

                LProgressBar {
                    objectName: "runnerDownloadProgressBar"
                    Layout.fillWidth: true
                    indeterminate: true
                }
            }

            ColumnLayout {
                anchors.centerIn: parent
                width: parent.width - Theme.spaceXl * 2
                spacing: Theme.spaceMd

                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: root.dl.error
                    font: Theme.callout
                    color: Theme.danger
                    wrapMode: Text.WordWrap
                }

                LButton {
                    objectName: "runnerRetryButton"
                    Layout.alignment: Qt.AlignHCenter
                    variant: "bordered"
                    iconName: "refresh-cw"
                    text: qsTr("Retry")
                    onClicked: root.dl.retry()
                }
            }

            Text {
                anchors.centerIn: parent
                width: parent.width - Theme.spaceXl * 2
                horizontalAlignment: Text.AlignHCenter
                text: qsTr("No more releases found.")
                font: Theme.callout
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }
        }
    }

    // 分页导航栏
    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.spaceSm

        LButton {
            objectName: "runnerPrevPageButton"
            variant: "bordered"
            enabled: root.dl.canPrev
            text: qsTr("← Previous")
            onClicked: root.dl.prevPage()
        }

        Text {
            objectName: "runnerPageLabel"
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            text: qsTr("Page %1").arg(root.dl.page)
            font: Theme.callout
            color: Theme.secondaryLabel
        }

        LButton {
            objectName: "runnerNextPageButton"
            variant: "bordered"
            enabled: root.dl.canNext
            text: qsTr("Next →")
            onClicked: root.dl.nextPage()
        }
    }

    footerData: [
        Item { Layout.fillWidth: true },
        LButton {
            objectName: "cancelDownloadRunnerButton"
            variant: "bordered"
            text: qsTr("Cancel")
            onClicked: root.dl.cancel()
        },
        LButton {
            objectName: "confirmDownloadRunnerButton"
            variant: "prominent"
            enabled: !root.dl.loading && root.dl.selectedIndex >= 0
            text: qsTr("Download")
            onClicked: root.dl.confirm()
        }
    ]
}
