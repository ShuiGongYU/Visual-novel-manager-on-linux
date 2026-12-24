import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 底部悬浮玻璃 Dock：移动选中镜片置于图标与文字之下，悬停带 hoverX/hoverY 液态微晃
Control {
    id: root

    property var model: []
    property string currentId: ""
    property Item sourceItem: null

    readonly property alias indicatorSpring: pillX
    readonly property bool _opticsEnabled: Theme.liquidOptics && !Theme.performanceMode
    signal activated(string id)
    signal itemHovered(string id)

    function _itemId(item) {
        if (typeof item === "string")
            return item
        return item && item.id !== undefined ? String(item.id) : ""
    }

    function _itemTitle(item) {
        if (typeof item === "string")
            return item
        if (!item)
            return ""
        if (item.title !== undefined)
            return String(item.title)
        return item.text !== undefined ? String(item.text) : ""
    }

    function _itemIcon(item) {
        if (typeof item === "object" && item !== null && item.icon !== undefined)
            return String(item.icon)
        return ""
    }

    function _indexForId(targetId) {
        for (var i = 0; i < itemRepeater.count; ++i) {
            var it = itemRepeater.itemAt(i)
            if (it && it.itemId === targetId)
                return i
        }
        return -1
    }

    function _selectIndex(idx) {
        if (!root.enabled || idx < 0 || idx >= itemRepeater.count)
            return
        var it = itemRepeater.itemAt(idx)
        if (!it)
            return
        if (root.currentId !== it.itemId)
            root.currentId = it.itemId
        root.activated(it.itemId)
    }

    function _syncIndicator(immediate) {
        var idx = _indexForId(root.currentId)
        if (idx < 0 && itemRepeater.count > 0)
            idx = 0
        var item = idx >= 0 ? itemRepeater.itemAt(idx) : null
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
    padding: Theme.dockPadding
    implicitWidth: itemsRow.implicitWidth + padding * 2
    implicitHeight: Theme.dockHeight
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    Keys.onLeftPressed: {
        var idx = _indexForId(root.currentId)
        _selectIndex(Math.max(0, (idx < 0 ? 0 : idx) - 1))
    }
    Keys.onRightPressed: {
        var idx = _indexForId(root.currentId)
        _selectIndex(Math.min(itemRepeater.count - 1, (idx < 0 ? -1 : idx) + 1))
    }
    Keys.onReturnPressed: _selectIndex(_indexForId(root.currentId))
    Keys.onSpacePressed: _selectIndex(_indexForId(root.currentId))

    onCurrentIdChanged: _syncIndicator(false)

    SpringValue {
        id: pillX
        epsilon: Motion.pixelEpsilon
        objectName: "indicatorSpring"
        preset: Motion.standard
    }

    SpringValue {
        id: pillW
        epsilon: Motion.pixelEpsilon
        preset: Motion.standard
    }

    readonly property bool _moving: root._opticsEnabled && (!pillX.arrived || !pillW.arrived)

    SpringValue {
        id: lensSpring
        objectName: "lensSpring"
        preset: Motion.lens
        value: 0.0
        target: root._moving ? 1.0 : 0.0
    }

    readonly property real _lensValue: root._opticsEnabled ? Math.max(0.0, Math.min(1.0, lensSpring.value)) : 0.0

    background: Item {
        id: dockBgHost

        LGlass {
            anchors.fill: parent
            level: "thin"
            material: "tinted"
            radius: Theme.radiusCapsule
            sourceItem: root.sourceItem
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: -(Theme.focusRingWidth + Theme.borderWidth)
            radius: Theme.radiusCapsule
            color: "transparent"
            border.width: Theme.focusRingWidth
            border.color: Theme.focusRing
            visible: root.visualFocus
        }
    }

    contentItem: Item {
        id: dockContent
        implicitWidth: itemsRow.implicitWidth
        implicitHeight: itemsRow.implicitHeight

        // 兄弟槽层供移动镜片安全采样
        Item {
            id: lensTrackUnderlay
            anchors.fill: parent

            Rectangle {
                anchors.fill: parent
                radius: Theme.radiusCapsule
                color: Theme.secondaryFill
                visible: !Theme.reduceTransparency && root._lensValue > 0.02
                gradient: Gradient {
                    GradientStop { position: 0.0; color: Theme.dark ? Qt.rgba(1, 1, 1, 0.06) : Qt.rgba(0, 0, 0, 0.03) }
                    GradientStop { position: 0.5; color: Qt.rgba(1, 1, 1, 0.0) }
                    GradientStop { position: 1.0; color: Theme.dark ? Qt.rgba(1, 1, 1, 0.10) : Qt.rgba(1, 1, 1, 0.36) }
                }
            }
        }

        readonly property real _stretchW: root._lensValue * Theme.dockLensStretch
        readonly property real _stretchH: root._lensValue * Theme.dockLensHeightBoost

        Item {
            id: lensHost
            z: 2
            x: itemsRow.x + pillX.value - dockContent._stretchW / 2
            y: -dockContent._stretchH / 2
            width: pillW.value + dockContent._stretchW
            height: parent.height + dockContent._stretchH
            visible: itemRepeater.count > 0 && pillW.value > 0 && root.currentId !== ""

            Rectangle {
                id: settledPill
                anchors.fill: parent
                radius: Theme.radiusCapsule
                color: Theme.segmentedThumb
                opacity: Math.max(0.0, 1.0 - root._lensValue * 0.85)
                border.width: Theme.borderWidth
                border.color: Theme.dark ? Qt.rgba(1, 1, 1, 0.16) : Qt.rgba(0, 0, 0, 0.08)

                Rectangle {
                    anchors.fill: parent
                    anchors.margins: Theme.borderWidth
                    radius: Theme.radiusCapsule
                    visible: !Theme.reduceTransparency
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: Theme.dark ? Qt.rgba(1, 1, 1, 0.16) : Qt.rgba(1, 1, 1, 0.80) }
                        GradientStop { position: 0.55; color: Qt.rgba(1, 1, 1, 0.0) }
                    }
                }
            }

            LGlass {
                anchors.fill: parent
                level: "thin"
                material: "clear"
                radius: Theme.radiusCapsule
                sourceItem: lensTrackUnderlay
                lens: root._lensValue
                showShadow: true
                interactiveSpecular: false
                captureSyncValue: lensHost.x + root._lensValue * 10
                visible: root._lensValue > 0.02
            }
        }

        // 图标与文字始终位于镜片上方
        Row {
            id: itemsRow
            z: 5
            height: parent.height
            spacing: Theme.spaceXs

            Repeater {
                id: itemRepeater
                model: root.model

                onCountChanged: Qt.callLater(function() {
                    if (root && typeof root._syncIndicator === "function")
                        root._syncIndicator(true)
                })

                delegate: Item {
                    id: dockItem
                    required property var modelData
                    required property int index

                    readonly property string itemId: root._itemId(modelData)
                    readonly property string itemTitle: root._itemTitle(modelData)
                    readonly property string itemIcon: root._itemIcon(modelData)
                    readonly property bool selected: itemId === root.currentId

                    height: itemsRow.height
                    implicitWidth: Math.max(Theme.dockItemMinWidth, itemColumn.implicitWidth + Theme.spaceLg)
                    width: implicitWidth

                    onXChanged: if (selected) root._syncIndicator(false)
                    onWidthChanged: if (selected) root._syncIndicator(false)

                    property real _hoverTargetX: 0
                    property real _hoverTargetY: 0

                    SpringValue {
                        id: hx
                        epsilon: Motion.pixelEpsilon
                        preset: Motion.hoverX
                        value: 0
                        target: (root._opticsEnabled && itemMouse.containsMouse) ? dockItem._hoverTargetX : 0
                    }

                    SpringValue {
                        id: hy
                        epsilon: Motion.pixelEpsilon
                        preset: Motion.hoverY
                        value: 0
                        target: (root._opticsEnabled && itemMouse.containsMouse) ? dockItem._hoverTargetY : 0
                    }

                    SpringValue {
                        id: pressScale
                        preset: Motion.press
                        value: 1.0
                        target: (itemMouse.pressed && root.enabled) ? Theme.pullPressScale : 1.0
                    }

                    Column {
                        id: itemColumn
                        anchors.centerIn: parent
                        spacing: Theme.borderWidth * 2
                        transform: [
                            Translate { x: hx.value; y: hy.value },
                            Scale {
                                origin.x: itemColumn.width / 2
                                origin.y: itemColumn.height / 2
                                xScale: Motion.reduceMotion ? 1.0 : pressScale.value
                                yScale: Motion.reduceMotion ? 1.0 : pressScale.value
                            }
                        ]

                        LIcon {
                            anchors.horizontalCenter: parent.horizontalCenter
                            visible: dockItem.itemIcon !== ""
                            name: dockItem.itemIcon
                            size: Theme.iconMd
                            color: dockItem.selected ? Theme.accent : (itemMouse.containsMouse ? Theme.label : Theme.secondaryLabel)
                        }

                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            visible: dockItem.itemTitle !== ""
                            text: dockItem.itemTitle
                            font: dockItem.selected ? Theme.subheadline : Theme.footnote
                            color: dockItem.selected || itemMouse.containsMouse ? Theme.label : Theme.secondaryLabel

                            Behavior on color {
                                enabled: !Motion.reduceMotion
                                ColorAnimation { duration: Motion.colorDuration }
                            }
                        }
                    }

                    MouseArea {
                        id: itemMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onPositionChanged: (m) => {
                            if (!root._opticsEnabled || width <= 0 || height <= 0)
                                return
                            var nx = (m.x - width / 2) / (width / 2)
                            var ny = (m.y - height / 2) / (height / 2)
                            dockItem._hoverTargetX = Math.max(-1, Math.min(1, nx)) * Theme.dockHoverOffset
                            dockItem._hoverTargetY = Math.max(-1, Math.min(1, ny)) * Theme.dockHoverOffset * 0.6
                        }
                        onExited: {
                            dockItem._hoverTargetX = 0
                            dockItem._hoverTargetY = 0
                        }
                        onEntered: root.itemHovered(dockItem.itemId)
                        onClicked: root._selectIndex(dockItem.index)
                    }
                }
            }
        }
    }

    Component.onCompleted: Qt.callLater(function() {
        if (root && typeof root._syncIndicator === "function")
            root._syncIndicator(true)
    })
}
