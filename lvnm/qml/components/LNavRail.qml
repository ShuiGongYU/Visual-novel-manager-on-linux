import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// macOS Source List 侧栏：支持分组标题、单个 standard 弹簧指示块、键盘切换跳过分组
Control {
    id: root

    property var model: []
    property int currentIndex: 0

    readonly property alias pillSpring: pillY
    signal activated(int index)

    function _isSection(item) {
        return item && item.section !== undefined
    }

    function _firstSelectableIndex() {
        for (var i = 0; i < itemRepeater.count; i++) {
            if (!_isSection(root.model[i]))
                return i
        }
        return -1
    }

    function _stepSelectable(delta) {
        var count = itemRepeater.count
        if (count <= 0)
            return
        var idx = root.currentIndex + delta
        while (idx >= 0 && idx < count) {
            if (!_isSection(root.model[idx])) {
                _select(idx)
                return
            }
            idx += delta
        }
    }

    function _select(idx) {
        if (!root.enabled || idx < 0 || idx >= itemRepeater.count)
            return
        if (_isSection(root.model[idx]))
            return
        if (root.currentIndex !== idx)
            root.currentIndex = idx
        root.activated(idx)
    }

    function _syncPill(immediate) {
        var item = itemRepeater.itemAt(root.currentIndex)
        if (!item || _isSection(root.model[root.currentIndex]))
            return
        if (immediate) {
            pillY.jump(item.y)
            pillH.jump(item.height)
        } else {
            pillY.target = item.y
            pillH.target = item.height
        }
    }

    focusPolicy: Qt.StrongFocus
    padding: Theme.spaceXs
    implicitWidth: Theme.space3xl * 6
    implicitHeight: navColumn.implicitHeight + topPadding + bottomPadding
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    Keys.onUpPressed: _stepSelectable(-1)
    Keys.onDownPressed: _stepSelectable(1)

    onCurrentIndexChanged: _syncPill(false)

    SpringValue {
        id: pillY
        objectName: "pillSpring"
        preset: Motion.standard
    }

    SpringValue {
        id: pillH
        preset: Motion.standard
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
            y: pillY.value
            width: parent.width
            height: pillH.value
            radius: Theme.radiusControl
            color: Window.active ? Theme.accentSubtle : Theme.fill
            visible: itemRepeater.count > 0 && height > 0
        }

        Column {
            id: navColumn
            width: parent.width
            spacing: Theme.spaceXs / 2

            Repeater {
                id: itemRepeater
                model: root.model

                onCountChanged: Qt.callLater(function() {
                    if (root.currentIndex >= 0 && root.currentIndex < root.model.length && root._isSection(root.model[root.currentIndex])) {
                        var first = root._firstSelectableIndex()
                        if (first >= 0)
                            root.currentIndex = first
                    }
                    root._syncPill(true)
                })

                delegate: Item {
                    id: navItem
                    required property var modelData
                    required property int index

                    readonly property bool isSection: root._isSection(modelData)
                    readonly property bool selected: !isSection && index === root.currentIndex
                    readonly property string itemText: isSection
                        ? String(modelData.section)
                        : (modelData && modelData.text !== undefined ? String(modelData.text) : "")
                    readonly property string itemIcon: (!isSection && modelData && modelData.icon !== undefined)
                        ? String(modelData.icon)
                        : ""

                    width: navColumn.width
                    height: isSection ? Theme.controlHeightSm : Theme.controlHeightMd

                    onYChanged: if (selected) root._syncPill(false)

                    Text {
                        visible: navItem.isSection
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        anchors.leftMargin: Theme.spaceMd
                        anchors.bottomMargin: Theme.spaceXs
                        text: navItem.itemText
                        font: Theme._makeFont(Theme.fontSizeSubheadline, Font.DemiBold)
                        color: Theme.secondaryLabel
                        elide: Text.ElideRight
                    }

                    Row {
                        visible: !navItem.isSection
                        anchors.fill: parent
                        anchors.leftMargin: Theme.spaceMd
                        anchors.rightMargin: Theme.spaceMd
                        spacing: Theme.spaceSm

                        LIcon {
                            anchors.verticalCenter: parent.verticalCenter
                            visible: navItem.itemIcon !== ""
                            name: navItem.itemIcon
                            size: Theme.iconMd
                            color: Theme.accent
                        }

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            width: parent.width - (navItem.itemIcon !== "" ? (Theme.iconMd + Theme.spaceSm) : 0)
                            text: navItem.itemText
                            font: navItem.selected ? Theme.headline : Theme.body
                            color: navItem.selected || navMouse.containsMouse
                                ? Theme.label
                                : Theme.secondaryLabel
                            elide: Text.ElideRight
                        }
                    }

                    MouseArea {
                        id: navMouse
                        anchors.fill: parent
                        enabled: !navItem.isSection
                        hoverEnabled: !navItem.isSection
                        cursorShape: navItem.isSection ? Qt.ArrowCursor : Qt.PointingHandCursor
                        onClicked: {
                            root.forceActiveFocus()
                            root._select(navItem.index)
                        }
                    }
                }
            }
        }
    }

    Component.onCompleted: Qt.callLater(function() {
        if (root.currentIndex >= 0 && root.currentIndex < root.model.length && root._isSection(root.model[root.currentIndex])) {
            var first = root._firstSelectableIndex()
            if (first >= 0)
                root.currentIndex = first
        }
        root._syncPill(true)
    })
}
