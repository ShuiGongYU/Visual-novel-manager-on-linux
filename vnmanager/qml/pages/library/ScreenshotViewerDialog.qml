import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 截图放大预览对话框：支持资料图与本地截图两种数据源，支持左右切换与敏感模糊揭示
LDialog {
    id: root
    objectName: "screenshotViewerDialog"

    property int currentIndex: 0
    property var customShots: null
    property bool localMode: false
    readonly property var shots: customShots !== null ? customShots : (GameDetail.screenshots || [])
    readonly property var currentShot: (currentIndex >= 0 && currentIndex < shots.length) ? shots[currentIndex] : ({})
    readonly property string imgUrl: String((currentShot && currentShot.url) || "")
    readonly property string localImgPath: String((currentShot && currentShot.localImagePath) || "")
    readonly property bool imgSensitive: !localMode && Boolean(currentShot && currentShot.sensitive)
    readonly property var imgState: {
        if (root.localMode) {
            return {
                localUrl: root.imgUrl,
                failed: false,
                blurred: false
            }
        }
        var _rev = GameDetail.assetRevision
        return GameDetail.imageState(root.imgUrl, root.localImgPath, root.imgSensitive, "screenshots")
    }

    modal: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    implicitWidth: Math.min(parent ? parent.width - Theme.space2xl * 2 : 900, 900)
    implicitHeight: Math.min(parent ? parent.height - Theme.space2xl * 2 : 620, 620)
    title: shots.length > 0
        ? qsTr("Screenshot %1 / %2").arg(currentIndex + 1).arg(shots.length)
        : qsTr("Screenshot")

    function openAt(index) {
        localMode = false
        customShots = null
        if (shots.length === 0)
            return
        currentIndex = Math.max(0, Math.min(shots.length - 1, index))
        open()
    }

    function openWithShots(list, index, isLocal) {
        localMode = Boolean(isLocal)
        customShots = list || []
        if (shots.length === 0)
            return
        currentIndex = Math.max(0, Math.min(shots.length - 1, index))
        open()
    }

    function prev() {
        if (shots.length > 0)
            currentIndex = (currentIndex - 1 + shots.length) % shots.length
    }

    function next() {
        if (shots.length > 0)
            currentIndex = (currentIndex + 1) % shots.length
    }

    Shortcut {
        sequence: "Left"
        enabled: root.opened
        onActivated: root.prev()
    }

    Shortcut {
        sequence: "Right"
        enabled: root.opened
        onActivated: root.next()
    }

    contentItem: ColumnLayout {
        spacing: Theme.spaceMd

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: Theme.radiusCard
            color: Theme.secondaryFill

            // 滚轮每格切换一张
            WheelHandler {
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                property real _pending: 0
                onWheel: function(event) {
                    if (event.pixelDelta.y !== 0 || root.shots.length < 2)
                        return
                    _pending += event.angleDelta.y
                    if (Math.abs(_pending) < 120)
                        return
                    if (_pending > 0)
                        root.prev()
                    else
                        root.next()
                    _pending = 0
                }
            }

            LIcon {
                anchors.centerIn: parent
                visible: viewerImg.status !== Image.Ready
                name: Boolean(root.imgState && root.imgState.failed) ? "triangle-alert" : "image"
                size: Theme.iconLg + Theme.spaceSm
                color: Theme.tertiaryLabel
            }

            LRoundedImage {
                id: viewerImg
                anchors.fill: parent
                anchors.margins: Theme.spaceXs
                blurred: Boolean(root.imgState && root.imgState.blurred)
                source: String((root.imgState && root.imgState.localUrl) || "")
                radius: Theme.inner(Theme.radiusCard, Theme.spaceXs)
                fillMode: Image.PreserveAspectFit
            }

            Rectangle {
                anchors.fill: parent
                radius: Theme.radiusCard
                visible: Boolean(root.imgState && root.imgState.blurred) && viewerImg.status === Image.Ready
                color: Qt.rgba(0, 0, 0, 0.35)

                Text {
                    anchors.centerIn: parent
                    text: qsTr("Sensitive image · Click to reveal")
                    font: Theme.headline
                    color: Theme.textOnMedia
                }

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: GameDetail.revealImage(root.imgUrl)
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceSm

            LButton {
                objectName: "screenshotPrevButton"
                variant: "bordered"
                iconName: "chevron-left"
                text: qsTr("Previous")
                enabled: root.shots.length > 1
                onClicked: root.prev()
            }

            LButton {
                objectName: "screenshotNextButton"
                variant: "bordered"
                iconName: "chevron-right"
                text: qsTr("Next")
                enabled: root.shots.length > 1
                onClicked: root.next()
            }

            Item { Layout.fillWidth: true }

            LButton {
                variant: "bordered"
                text: qsTr("Close")
                onClicked: root.close()
            }
        }
    }
}
