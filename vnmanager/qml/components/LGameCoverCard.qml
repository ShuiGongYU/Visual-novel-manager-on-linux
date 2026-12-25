import QtQuick
import QtQuick.Layouts
import theme 1.0

// 共用游戏封面卡片：支持悬停抬起、镜面高光、可选拖拽与右键菜单回调
Item {
    id: cellRoot

    required property string name
    required property url coverUrl
    required property string playtimeText
    required property bool isRunning
    required property string displayName
    required property string subtitle

    property bool selected: false
    property bool draggable: false
    property Item dragLayer: null
    property alias preventStealing: cardMouse.preventStealing

    readonly property string initialChar: displayName.length > 0 ? displayName.charAt(0).toUpperCase() : "?"
    readonly property Item cardVisual: cardFrame
    readonly property Item coverVisual: coverBox

    signal clicked(Item cardVisual, Item coverVisual)
    signal doubleClicked()
    signal rightClicked(Item anchorItem, real mouseX, real mouseY)
    signal dragStarted(real px, real py, real originX, real originY)
    signal dragMoved(real px, real py)
    signal dragEnded()

    SpringValue {
        id: hoverLiftSpring
        preset: Motion.hoverY
        value: 0.0
        target: (cardMouse.containsMouse && !Motion.reduceMotion) ? 1.0 : 0.0
    }

    SpringValue {
        id: hoverScaleSpring
        preset: Motion.quick
        value: 1.0
        target: (cardMouse.containsMouse && !Motion.reduceMotion) ? Theme.cardHoverScale : 1.0
    }

    Rectangle {
        id: cardFrame
        anchors.fill: parent
        anchors.margins: Theme.spaceXs
        radius: Theme.radiusCard
        color: Theme.detailStatCardBg
        scale: hoverScaleSpring.value
        transform: Translate {
            y: -hoverLiftSpring.value * Theme.cardHoverLift
        }
        border.width: cellRoot.selected ? Theme.focusRingWidth : Theme.borderWidth
        border.color: cellRoot.selected ? Theme.accent : Theme.glassBorder

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Theme.spaceXs
            spacing: Theme.spaceSm

            Rectangle {
                id: coverBox
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: Theme.inner(Theme.radiusCard, Theme.spaceXs)
                color: Theme.secondaryFill

                Text {
                    anchors.centerIn: parent
                    visible: coverImg.status === Image.Null || coverImg.status === Image.Error
                    text: cellRoot.initialChar
                    font: Theme.largeTitle
                    color: Theme.secondaryLabel
                }

                LRoundedImage {
                    id: coverImg
                    anchors.fill: parent
                    source: cellRoot.coverUrl
                    radius: Theme.inner(Theme.radiusCard, Theme.spaceXs)
                    fillMode: Image.PreserveAspectCrop
                    asynchronous: true
                    fadeIn: true
                    sourceSize: Qt.size(360, 500)
                }

                // 悬停顶边镜面高光
                Rectangle {
                    anchors.top: parent.top
                    anchors.left: parent.left
                    anchors.right: parent.right
                    height: Math.round(parent.height * Theme.gridSheenHeightRatio)
                    radius: Theme.inner(Theme.radiusCard, Theme.spaceXs)
                    opacity: Theme.gridSheenBaseOpacity + hoverLiftSpring.value * Theme.gridSheenHoverOpacity
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: Theme.textOnMedia }
                        GradientStop { position: 1.0; color: "transparent" }
                    }
                }

                LBadge {
                    anchors.top: parent.top
                    anchors.right: parent.right
                    anchors.margins: Theme.spaceXs
                    visible: cellRoot.isRunning
                    text: qsTr("Running")
                    variant: "success"
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.leftMargin: Theme.spaceXs
                Layout.rightMargin: Theme.spaceXs
                Layout.bottomMargin: Theme.spaceXs
                spacing: Theme.spaceXs / 2

                Text {
                    Layout.fillWidth: true
                    text: cellRoot.displayName
                    font: Theme.headline
                    color: Theme.label
                    elide: Text.ElideRight
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceXs

                    Text {
                        Layout.fillWidth: true
                        text: cellRoot.subtitle
                        font: Theme.subheadline
                        color: Theme.secondaryLabel
                        elide: Text.ElideRight
                    }

                    Text {
                        visible: cellRoot.playtimeText !== ""
                        text: cellRoot.playtimeText
                        font: Theme.numeric
                        color: Theme.accent
                    }
                }
            }
        }

        MouseArea {
            id: cardMouse
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            cursorShape: cardMouse._dragStarted ? Qt.ClosedHandCursor : Qt.PointingHandCursor
            property real _pressX: 0
            property real _pressY: 0
            property bool _dragStarted: false
            property bool _ignoreNextClick: false
            readonly property real _dragThreshold: Math.max(Theme.spaceSm, Qt.styleHints.startDragDistance)

            onPressed: function(mouse) {
                if (mouse.button === Qt.LeftButton) {
                    _pressX = mouse.x
                    _pressY = mouse.y
                    _dragStarted = false
                    _ignoreNextClick = false
                }
            }
            onPositionChanged: function(mouse) {
                if (!cellRoot.draggable || !(mouse.buttons & Qt.LeftButton))
                    return
                var layer = cellRoot.dragLayer
                if (!layer)
                    return
                var pt = cardMouse.mapToItem(layer, mouse.x, mouse.y)
                if (!_dragStarted) {
                    if (Math.hypot(mouse.x - _pressX, mouse.y - _pressY) >= _dragThreshold) {
                        _dragStarted = true
                        _ignoreNextClick = true
                        var originPt = cardFrame.mapToItem(layer, cardFrame.width / 2, cardFrame.height / 2)
                        cellRoot.dragStarted(pt.x, pt.y, originPt.x, originPt.y)
                    }
                } else {
                    cellRoot.dragMoved(pt.x, pt.y)
                }
            }
            onReleased: function() {
                if (_dragStarted) {
                    cellRoot.dragEnded()
                    _dragStarted = false
                }
            }
            onCanceled: {
                if (_dragStarted) {
                    cellRoot.dragEnded()
                    _dragStarted = false
                }
            }
            onClicked: function(mouse) {
                if (_ignoreNextClick) {
                    _ignoreNextClick = false
                    return
                }
                if (mouse.button === Qt.RightButton)
                    cellRoot.rightClicked(cardFrame, mouse.x, mouse.y)
                else
                    cellRoot.clicked(cardFrame, coverBox)
            }
            onDoubleClicked: function(mouse) {
                if (_ignoreNextClick)
                    return
                if (mouse.button === Qt.LeftButton)
                    cellRoot.doubleClicked()
            }
        }
    }
}
