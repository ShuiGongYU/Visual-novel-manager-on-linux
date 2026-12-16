import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 竖向导航栏：选中高亮胶囊上下沿分别使用 lead / trail 弹簧产生拉伸效果
Control {
    id: root

    property var model: []
    property int currentIndex: 0

    readonly property alias pillTopSpring: pillTop
    readonly property alias pillBottomSpring: pillBottom
    signal activated(int index)

    property int _lastIndex: 0

    function _select(idx) {
        if (!root.enabled || idx < 0 || idx >= itemRepeater.count)
            return
        if (root.currentIndex !== idx)
            root.currentIndex = idx
        root.activated(idx)
    }

    function _syncPill(immediate) {
        var item = itemRepeater.itemAt(root.currentIndex)
        if (!item)
            return
        var topY = item.y
        var bottomY = item.y + item.height
        if (immediate) {
            pillTop.preset = Motion.soft
            pillBottom.preset = Motion.soft
            pillTop.jump(topY)
            pillBottom.jump(bottomY)
            _lastIndex = root.currentIndex
            return
        }
        // 向下移动时下沿领先、上沿跟随；向上移动时上沿领先、下沿跟随
        var movingDown = root.currentIndex > _lastIndex
        pillTop.preset = movingDown ? Motion.trail : Motion.lead
        pillBottom.preset = movingDown ? Motion.lead : Motion.trail
        pillTop.target = topY
        pillBottom.target = bottomY
        _lastIndex = root.currentIndex
    }

    focusPolicy: Qt.StrongFocus
    padding: Theme.spaceXs
    implicitWidth: Theme.space3xl * 6
    implicitHeight: navColumn.implicitHeight + topPadding + bottomPadding
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    Keys.onUpPressed: _select(Math.max(0, currentIndex - 1))
    Keys.onDownPressed: _select(Math.min(itemRepeater.count - 1, currentIndex + 1))

    onCurrentIndexChanged: _syncPill(false)

    SpringValue {
        id: pillTop
        objectName: "pillTopSpring"
        preset: Motion.soft
    }

    SpringValue {
        id: pillBottom
        objectName: "pillBottomSpring"
        preset: Motion.soft
    }

    background: Rectangle {
        radius: Theme.radiusPanel
        color: Qt.rgba(0, 0, 0, 0)

        Rectangle {
            anchors.fill: parent
            anchors.margins: -Theme.borderWidth
            radius: Theme.radiusPanel
            color: Qt.rgba(0, 0, 0, 0)
            border.width: Theme.focusRingWidth
            border.color: Theme.focusRing
            visible: root.visualFocus
        }
    }

    contentItem: Item {
        implicitWidth: navColumn.implicitWidth
        implicitHeight: navColumn.implicitHeight

        Rectangle {
            x: 0
            y: Math.min(pillTop.value, pillBottom.value)
            width: parent.width
            height: Math.max(0, Math.abs(pillBottom.value - pillTop.value))
            radius: Theme.radiusRow
            color: Theme.bgFill
            visible: itemRepeater.count > 0 && height > 0
        }

        Column {
            id: navColumn
            width: parent.width
            spacing: Theme.spaceXs

            Repeater {
                id: itemRepeater
                model: root.model

                onCountChanged: Qt.callLater(function() { root._syncPill(true) })

                delegate: Item {
                    id: navItem
                    required property var modelData
                    required property int index

                    readonly property bool selected: index === root.currentIndex
                    readonly property string itemText: modelData && modelData.text !== undefined ? String(modelData.text) : ""
                    readonly property string itemIcon: modelData && modelData.icon !== undefined ? String(modelData.icon) : ""

                    width: navColumn.width
                    height: Theme.controlHeightMd + Theme.spaceXs

                    onYChanged: if (selected) root._syncPill(false)

                    Row {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.spaceMd
                        anchors.rightMargin: Theme.spaceMd
                        spacing: Theme.spaceMd

                        LIcon {
                            anchors.verticalCenter: parent.verticalCenter
                            visible: navItem.itemIcon !== ""
                            name: navItem.itemIcon
                            size: Theme.iconMd
                            color: navItem.selected || navMouse.containsMouse
                                ? Theme.textPrimary
                                : Theme.textSecondary
                        }

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            width: parent.width - (navItem.itemIcon !== "" ? (Theme.iconMd + Theme.spaceMd) : 0)
                            text: navItem.itemText
                            font: Qt.font({
                                family: Theme.fontSans,
                                pixelSize: Theme.fontSizeBody,
                                weight: navItem.selected ? Theme.weightDemiBold : Theme.weightMedium
                            })
                            color: navItem.selected || navMouse.containsMouse
                                ? Theme.textPrimary
                                : Theme.textSecondary
                            elide: Text.ElideRight
                        }
                    }

                    MouseArea {
                        id: navMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            root.forceActiveFocus()
                            root._select(navItem.index)
                        }
                    }
                }
            }
        }
    }

    Component.onCompleted: Qt.callLater(function() { root._syncPill(true) })
}
