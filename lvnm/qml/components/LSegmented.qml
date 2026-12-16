import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 分段选择控件：选中指示块使用 settle 弹簧滑动
Control {
    id: root

    property var model: []
    property int currentIndex: 0

    readonly property alias indicatorSpring: pillX
    signal activated(int index)

    function _itemText(item) {
        if (typeof item === "string")
            return item
        return item && item.text !== undefined ? String(item.text) : ""
    }

    function _itemIcon(item) {
        if (typeof item === "object" && item !== null && item.icon !== undefined)
            return String(item.icon)
        return ""
    }

    function _select(idx) {
        if (!root.enabled || idx < 0 || idx >= itemRepeater.count)
            return
        if (root.currentIndex !== idx)
            root.currentIndex = idx
        root.activated(idx)
    }

    function _syncIndicator(immediate) {
        var item = itemRepeater.itemAt(root.currentIndex)
        if (!item)
            return
        if (immediate) {
            pillX.jump(item.x)
            pillW.jump(item.width)
        } else {
            pillX.target = item.x
            pillW.target = item.width
        }
    }

    focusPolicy: Qt.StrongFocus
    padding: Theme.spaceXs
    implicitWidth: segRow.implicitWidth + padding * 2
    implicitHeight: Theme.controlHeightMd
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    Keys.onLeftPressed: _select(Math.max(0, currentIndex - 1))
    Keys.onRightPressed: _select(Math.min(itemRepeater.count - 1, currentIndex + 1))

    onCurrentIndexChanged: _syncIndicator(false)

    SpringValue {
        id: pillX
        objectName: "indicatorSpring"
        preset: Motion.settle
    }

    SpringValue {
        id: pillW
        preset: Motion.settle
    }

    background: Rectangle {
        radius: Theme.radiusRow
        color: Theme.bgInput
        border.width: Theme.borderWidth
        border.color: Theme.borderSubtle

        Rectangle {
            anchors.fill: parent
            anchors.margins: -(Theme.focusRingWidth + Theme.borderWidth)
            radius: Theme.radiusRow + Theme.focusRingWidth
            color: Qt.rgba(0, 0, 0, 0)
            border.width: Theme.focusRingWidth
            border.color: Theme.focusRing
            visible: root.visualFocus
        }
    }

    contentItem: Item {
        implicitWidth: segRow.implicitWidth
        implicitHeight: segRow.implicitHeight

        Rectangle {
            id: pill
            x: pillX.value
            y: 0
            width: pillW.value
            height: parent.height
            radius: Theme.inner(Theme.radiusRow, root.padding)
            color: Theme.bgElevated
            border.width: Theme.borderWidth
            border.color: Theme.borderSubtle
            visible: itemRepeater.count > 0 && width > 0
        }

        Row {
            id: segRow
            height: parent.height
            spacing: Theme.spaceXs

            Repeater {
                id: itemRepeater
                model: root.model

                onCountChanged: Qt.callLater(function() { root._syncIndicator(true) })

                delegate: Item {
                    id: segItem
                    required property var modelData
                    required property int index

                    readonly property bool selected: index === root.currentIndex
                    readonly property string itemText: root._itemText(modelData)
                    readonly property string itemIcon: root._itemIcon(modelData)

                    height: segRow.height
                    implicitWidth: itemContent.implicitWidth + Theme.spaceMd * 2
                    width: implicitWidth

                    onXChanged: if (selected) root._syncIndicator(false)
                    onWidthChanged: if (selected) root._syncIndicator(false)

                    Row {
                        id: itemContent
                        anchors.centerIn: parent
                        spacing: Theme.spaceXs

                        LIcon {
                            anchors.verticalCenter: parent.verticalCenter
                            visible: segItem.itemIcon !== ""
                            name: segItem.itemIcon
                            size: Theme.iconSm
                            color: segItem.selected ? Theme.textPrimary : Theme.textSecondary
                        }

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            visible: segItem.itemText !== ""
                            text: segItem.itemText
                            font: Qt.font({
                                family: Theme.fontSans,
                                pixelSize: Theme.fontSizeCaption,
                                weight: Theme.weightDemiBold
                            })
                            color: segItem.selected || itemMouse.containsMouse
                                ? Theme.textPrimary
                                : Theme.textSecondary
                        }
                    }

                    MouseArea {
                        id: itemMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root._select(segItem.index)
                    }
                }
            }
        }
    }

    Component.onCompleted: Qt.callLater(function() { root._syncIndicator(true) })
}
