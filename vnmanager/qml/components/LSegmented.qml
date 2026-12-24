import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 胶囊分段控件：指示镜片滑动中升起透镜并拉长，文字始终置于镜片上方清晰可读、无重影
Control {
    id: root

    property var model: []
    property int currentIndex: 0
    property bool compact: false
    // 传入后底槽改为玻璃
    property Item sourceItem: null
    property bool floating: false
    property bool iconOnly: false

    readonly property alias indicatorSpring: pillX
    readonly property bool _opticsEnabled: Theme.liquidOptics && !Theme.performanceMode
    readonly property bool _useGlass: sourceItem !== null
    readonly property Item _scene: sourceItem && sourceItem.isGlassBackdrop === true ? sourceItem.sourceItem : sourceItem
    // 按最宽字重估算完整文字宽度，与当前是否只显示图标无关，避免来回切换
    readonly property real fullImplicitWidth: {
        var items = root.model || []
        var itemPadding = (root.compact ? Theme.spaceSm : Theme.spaceMd) * 2
        var total = root.padding * 2 + Math.max(0, items.length - 1) * Theme.spaceXs
        for (var i = 0; i < items.length; ++i) {
            var text = root._itemText(items[i])
            var hasIcon = root._itemIcon(items[i]) !== ""
            total += itemPadding + (hasIcon ? Theme.iconSm : 0) + (hasIcon && text !== "" ? Theme.spaceXs : 0)
            if (text !== "")
                total += Math.ceil(fullMetrics.advanceWidth(text))
        }
        return total
    }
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

    FontMetrics {
        id: fullMetrics
        font: Theme.headline
    }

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
        LGlass {
            anchors.fill: parent
            visible: root._useGlass
            level: "thin"
            material: "tinted"
            radius: Theme.radiusCapsule
            sourceItem: root.sourceItem
            showShadow: root.floating
        }

        LControlSurface {
            anchors.fill: parent
            radius: Theme.radiusCapsule
            filled: !root._useGlass
            focusRingVisible: root.visualFocus
        }
    }

    contentItem: Item {
        id: segContent
        implicitWidth: segRow.implicitWidth
        implicitHeight: segRow.implicitHeight

        readonly property real _stretchW: root._lensValue * Theme.segmentedLensStretch
        readonly property real _stretchH: root._lensValue * Theme.segmentedLensHeightBoost

        // 移动玻璃镜片：位于文字之下，采样背景槽而非文字，避免遮挡与重影
        Item {
            id: lensHost
            z: 1
            x: pillX.value - segContent._stretchW / 2
            y: -segContent._stretchH / 2
            width: pillW.value + segContent._stretchW
            height: parent.height + segContent._stretchH
            visible: itemRepeater.count > 0 && pillW.value > 0

            Rectangle {
                id: pillShadow
                anchors.fill: parent
                anchors.topMargin: Theme.borderWidth
                anchors.bottomMargin: -Theme.borderWidth
                radius: Theme.radiusCapsule
                color: Theme.thumbShadow
                opacity: Math.max(0.0, 1.0 - root._lensValue * 0.5)
            }

            Rectangle {
                id: settledPill
                anchors.fill: parent
                radius: Theme.radiusCapsule
                color: Theme.segmentedThumb
                opacity: Math.max(0.0, 1.0 - root._lensValue * 0.85)
                border.width: Theme.borderWidth
                border.color: Theme.dark ? Qt.rgba(1, 1, 1, 0.14) : Qt.rgba(0, 0, 0, 0.06)

                Rectangle {
                    anchors.fill: parent
                    anchors.margins: Theme.borderWidth
                    radius: Theme.radiusCapsule
                    visible: !Theme.reduceTransparency
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: Theme.dark ? Qt.rgba(1, 1, 1, 0.16) : Qt.rgba(1, 1, 1, 0.85) }
                        GradientStop { position: 0.55; color: Qt.rgba(1, 1, 1, 0.0) }
                    }
                }
            }

            Loader {
                anchors.fill: parent
                active: visible || item !== null
                visible: root._lensValue > 0.02
                sourceComponent: LGlass {
                    level: "thin"
                    material: "clear"
                    radius: Theme.radiusCapsule
                    sourceItem: root.background
                    lens: root._lensValue
                    showShadow: true
                    interactiveSpecular: false
                    captureSyncValue: lensHost.x + root._lensValue * 10
                }
            }
        }

        // 文字与图标层始终置顶，清晰可读
        Row {
            id: segRow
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
                    id: segItem
                    required property var modelData
                    required property int index

                    readonly property bool selected: index === root.currentIndex
                    readonly property string itemText: root._itemText(modelData)
                    readonly property string itemIcon: root._itemIcon(modelData)

                    height: segRow.height
                    implicitWidth: itemContent.implicitWidth + (root.compact ? Theme.spaceSm : Theme.spaceMd) * 2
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
                            color: segItem.selected ? Theme.label : Theme.secondaryLabel
                        }

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            visible: segItem.itemText !== "" && !(root.iconOnly && segItem.itemIcon !== "")
                            text: segItem.itemText
                            font: segItem.selected ? Theme.headline : Theme.callout
                            color: segItem.selected || itemMouse.containsMouse
                                ? Theme.label
                                : Theme.secondaryLabel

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
                        onClicked: root._select(segItem.index)
                    }

                    Loader {
                        id: tipLoader
                        readonly property bool _wanted: root.iconOnly && itemMouse.containsMouse && segItem.itemText !== ""
                        active: _wanted || item !== null

                        sourceComponent: LToolTip {
                            parent: segItem
                            visible: tipLoader._wanted
                            text: segItem.itemText
                            sourceItem: root._scene
                        }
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
