import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// Runner 下载面板：后台分页拉取发布版本，支持不确定加载进度与控制台安装队列
LSheet {
    id: root
    objectName: "runnerDownloadSheet"

    readonly property var dl: Runners.download

    title: qsTr("Download New Runner")
    sheetWidth: Theme.space3xl * 15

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

    Text {
        Layout.fillWidth: true
        text: qsTr("Select a version to download:")
        font: Theme.body
        color: Theme.label
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.space3xl * 9
        radius: Theme.radiusCard
        color: Theme.secondaryFill
        border.width: Theme.borderWidth
        border.color: Theme.separator

        ListView {
            id: releaseListView
            objectName: "runnerDownloadListView"
            anchors.fill: parent
            anchors.margins: Theme.spaceXs
            visible: !root.dl.loading && root.dl.error === "" && (root.dl.items || []).length > 0
            clip: true
            spacing: Theme.spaceXs
            model: root.dl.items
            ScrollBar.vertical: LScrollBar {}

            delegate: LListRow {
                required property var modelData
                required property int index

                width: ListView.view ? ListView.view.width : 0
                title: String(modelData.label || "")
                selected: root.dl.selectedIndex === index
                onClicked: root.dl.select(index)
            }
        }

        ColumnLayout {
            anchors.centerIn: parent
            width: Math.min(parent.width - Theme.spaceXl * 2, Theme.space3xl * 10)
            visible: root.dl.loading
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

        Text {
            anchors.centerIn: parent
            width: parent.width - Theme.spaceXl * 2
            visible: !root.dl.loading && root.dl.error !== ""
            horizontalAlignment: Text.AlignHCenter
            text: root.dl.error
            font: Theme.callout
            color: Theme.danger
            wrapMode: Text.WordWrap
        }

        Text {
            anchors.centerIn: parent
            width: parent.width - Theme.spaceXl * 2
            visible: !root.dl.loading && root.dl.error === "" && (root.dl.items || []).length === 0
            horizontalAlignment: Text.AlignHCenter
            text: qsTr("No more releases found.")
            font: Theme.callout
            color: Theme.secondaryLabel
            wrapMode: Text.WordWrap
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
