import QtQuick
import QtQuick.Layouts
import theme 1.0

// 侧栏导航轨道：Apple 源列表风格（可折叠分组、右对齐计数、右键菜单、弹簧选中指示块）
FocusScope {
    id: root

    property var model: []
    property int currentIndex: 0

    readonly property alias pillSpring: pillY
    signal activated(int index)
    signal groupToggled(string groupId)
    signal itemContextMenuRequested(int index, var modelData, real x, real y)
    signal groupContextMenuRequested(string groupId, var modelData, real x, real y)
    signal gameDroppedOnFolder(string gameName, string folderId)

    function _itemAt(idx) {
        if (!root.model || idx < 0 || idx >= root.model.length)
            return null
        return root.model[idx]
    }

    function _isHeader(item) {
        if (!item)
            return false
        if (item.groupHeader === true)
            return true
        return item.section !== undefined && item.section !== ""
    }

    function _headerText(item) {
        if (!item)
            return ""
        if (item.section !== undefined && item.section !== "")
            return String(item.section)
        return item.text !== undefined ? String(item.text) : ""
    }

    function _isCollapsible(item) {
        return Boolean(item && item.collapsible === true && item.groupId !== undefined && String(item.groupId) !== "")
    }

    function _isExpanded(item) {
        if (!item || item.expanded === undefined)
            return true
        return Boolean(item.expanded)
    }

    function _isHidden(idx) {
        var item = _itemAt(idx)
        if (!item || _isHeader(item))
            return false
        if (item.hidden === true)
            return true
        for (var i = idx - 1; i >= 0; --i) {
            var prev = _itemAt(i)
            if (_isHeader(prev))
                return _isCollapsible(prev) && !_isExpanded(prev)
        }
        return false
    }

    function _isSelectable(idx) {
        var item = _itemAt(idx)
        return Boolean(item && !_isHeader(item) && !_isHidden(idx))
    }

    function _findFirstSelectable() {
        var count = root.model ? root.model.length : 0
        for (var i = 0; i < count; ++i) {
            if (_isSelectable(i))
                return i
        }
        return -1
    }

    function _stepIndex(fromIdx, delta) {
        var count = root.model ? root.model.length : 0
        var i = fromIdx + delta
        while (i >= 0 && i < count) {
            if (_isSelectable(i))
                return i
            i += delta
        }
        return fromIdx
    }

    function _ensureValidInitialIndex() {
        var count = root.model ? root.model.length : 0
        if (count === 0)
            return
        var cur = _itemAt(root.currentIndex)
        if (!cur || _isHeader(cur)) {
            var first = _findFirstSelectable()
            if (first >= 0 && first !== root.currentIndex)
                root.currentIndex = first
        }
    }

    function _syncPill(immediate) {
        if (!_isSelectable(root.currentIndex)) {
            if (immediate)
                pillH.jump(0)
            else
                pillH.target = 0
            return
        }
        var delegate = itemRepeater.itemAt(root.currentIndex)
        if (!delegate || delegate.height <= 0) {
            if (immediate)
                pillH.jump(0)
            else
                pillH.target = 0
            return
        }
        if (immediate || Motion.reduceMotion || pillH.value <= 0) {
            pillY.jump(delegate.y)
            pillH.jump(delegate.height)
        } else {
            pillY.target = delegate.y
            pillH.target = delegate.height
        }
    }

    focusPolicy: Qt.StrongFocus
    implicitWidth: Theme.space3xl * 6
    implicitHeight: railCol.implicitHeight

    Keys.onUpPressed: function(event) {
        var next = _stepIndex(root.currentIndex, -1)
        if (next !== root.currentIndex && _isSelectable(next)) {
            root.currentIndex = next
            _syncPill(false)
            root.activated(next)
            event.accepted = true
        }
    }

    Keys.onDownPressed: function(event) {
        var next = _stepIndex(root.currentIndex, 1)
        if (next !== root.currentIndex && _isSelectable(next)) {
            root.currentIndex = next
            _syncPill(false)
            root.activated(next)
            event.accepted = true
        }
    }

    onCurrentIndexChanged: _syncPill(false)
    onModelChanged: {
        _ensureValidInitialIndex()
        Qt.callLater(function() {
            if (root && typeof root._syncPill === "function")
                root._syncPill(false)
        })
    }

    SpringValue {
        id: pillY
        objectName: "pillSpring"
        preset: Motion.standard
        value: 0
        target: 0
    }

    SpringValue {
        id: pillH
        preset: Motion.standard
        value: 0
        target: 0
    }

    // 选中指示块（accent 实底圆角胶囊 + 液态顶边光泽）
    Rectangle {
        id: selectionPill
        x: 0
        y: pillY.value
        width: railCol.width
        height: pillH.value
        radius: Theme.radiusControl
        color: Theme.accent
        visible: itemRepeater.count > 0 && pillH.value > 0 && root._isSelectable(root.currentIndex)

        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusControl
            visible: !Theme.reduceTransparency
            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.rgba(1, 1, 1, 0.24) }
                GradientStop { position: 0.5; color: Qt.rgba(1, 1, 1, 0.0) }
            }
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: -(Theme.focusRingWidth + Theme.borderWidth)
            radius: Theme.radiusControl + Theme.focusRingWidth
            color: Qt.rgba(0, 0, 0, 0)
            border.width: Theme.focusRingWidth
            border.color: Theme.focusRing
            visible: root.activeFocus
        }
    }

    Column {
        id: railCol
        width: root.width
        spacing: Theme.spaceXs / 2

        Repeater {
            id: itemRepeater
            model: root.model

            delegate: Item {
                id: rowItem
                required property var modelData
                required property int index

                readonly property bool isHeader: root._isHeader(modelData)
                readonly property bool isHidden: root._isHidden(index)
                readonly property bool collapsible: isHeader && root._isCollapsible(modelData)
                readonly property bool headerExpanded: !isHeader || root._isExpanded(modelData)
                readonly property string headerGroupId: isHeader && modelData && modelData.groupId !== undefined ? String(modelData.groupId) : ""
                readonly property bool selected: !isHeader && !isHidden && index === root.currentIndex
                readonly property bool isFolderRow: !isHeader && modelData && modelData.filterKind === "folder"
                readonly property string itemText: isHeader ? root._headerText(modelData) : (modelData && modelData.text !== undefined ? String(modelData.text) : "")
                readonly property string itemIcon: !isHeader && modelData && modelData.icon !== undefined ? String(modelData.icon) : ""
                readonly property bool hasCount: !isHeader && modelData && modelData.count !== undefined && modelData.count !== null && modelData.count !== ""
                readonly property string countText: hasCount ? String(modelData.count) : ""

                width: railCol.width
                visible: !isHidden
                height: isHidden
                    ? 0
                    : (isHeader
                        ? (Theme.controlHeightSm + (index > 0 ? Theme.spaceSm : 0))
                        : Theme.controlHeightMd)

                onYChanged: if (selected && !isHidden) root._syncPill(false)
                onHeightChanged: if (selected && !isHidden) root._syncPill(false)
                onVisibleChanged: {
                    if (visible && !isHeader) {
                        if (Motion.reduceMotion) {
                            revealOpacity.jump(1)
                            revealShift.jump(0)
                        } else {
                            revealOpacity.jump(0)
                            revealOpacity.target = 1
                            revealShift.jump(-Theme.spaceXs)
                            revealShift.target = 0
                        }
                    }
                }

                SpringValue {
                    id: chevronSpring
                    preset: Motion.quick
                    value: rowItem.headerExpanded ? 90 : 0
                    target: rowItem.headerExpanded ? 90 : 0
                }

                Connections {
                    target: rowItem
                    function onHeaderExpandedChanged() {
                        if (Motion.reduceMotion)
                            chevronSpring.jump(rowItem.headerExpanded ? 90 : 0)
                    }
                }

                SpringValue {
                    id: revealOpacity
                    preset: Motion.fade
                    value: 1
                    target: 1
                }

                SpringValue {
                    id: revealShift
                    preset: Motion.fade
                    value: 0
                    target: 0
                }

                // 分组标题（普通不可折叠节 / 可折叠分组头）
                Item {
                    id: headerContainer
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: Theme.controlHeightSm
                    visible: rowItem.isHeader

                    Rectangle {
                        anchors.fill: parent
                        radius: Theme.radiusControl
                        color: (rowItem.collapsible && headerMouse.containsMouse) ? Theme.hoverFill : Qt.rgba(0, 0, 0, 0)
                    }

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: rowItem.collapsible ? Theme.spaceSm : Theme.spaceMd
                        anchors.rightMargin: Theme.spaceSm
                        spacing: Theme.spaceXs

                        LIcon {
                            visible: rowItem.collapsible
                            name: "chevron-right"
                            size: Theme.iconSm
                            color: Theme.secondaryLabel
                            rotation: chevronSpring.value
                        }

                        Text {
                            Layout.fillWidth: true
                            text: rowItem.itemText
                            font: Theme._makeFont(Theme.fontSizeCallout, Font.DemiBold)
                            color: Theme.secondaryLabel
                            elide: Text.ElideRight
                        }
                    }

                    MouseArea {
                        id: headerMouse
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        hoverEnabled: true
                        cursorShape: rowItem.collapsible ? Qt.PointingHandCursor : Qt.ArrowCursor
                        onClicked: function(mouse) {
                            if (mouse.button === Qt.RightButton && rowItem.headerGroupId !== "") {
                                var pt = mapToItem(root, mouse.x, mouse.y)
                                root.groupContextMenuRequested(rowItem.headerGroupId, rowItem.modelData, pt.x, pt.y)
                            } else if (mouse.button === Qt.LeftButton && rowItem.collapsible) {
                                root.groupToggled(rowItem.headerGroupId)
                            }
                        }
                    }
                }

                // 导航条目（左图标 + 标题 + 右侧计数 + 文件夹拖放接收区）
                Item {
                    id: navEntryContainer
                    anchors.fill: parent
                    visible: !rowItem.isHeader && !rowItem.isHidden
                    opacity: revealOpacity.value
                    scale: dropScaleSpring.value
                    transform: Translate { y: revealShift.value }

                    SpringValue {
                        id: dropScaleSpring
                        preset: Motion.quick
                        value: 1.0
                        target: (!Motion.reduceMotion && folderDropArea.containsDrag) ? 1.03 : 1.0
                    }

                    SpringValue {
                        id: countRollY
                        preset: Motion.quick
                        value: 0
                        target: 0
                    }

                    SpringValue {
                        id: countRollOpacity
                        preset: Motion.quick
                        value: 1.0
                        target: 1.0
                    }

                    Connections {
                        target: rowItem
                        function onCountTextChanged() {
                            if (!rowItem.isFolderRow)
                                return
                            if (Motion.reduceMotion) {
                                countRollY.jump(0)
                                countRollOpacity.jump(1.0)
                            } else {
                                countRollY.jump(Theme.spaceSm)
                                countRollY.target = 0
                                countRollOpacity.jump(0.2)
                                countRollOpacity.target = 1.0
                            }
                        }
                    }

                    Rectangle {
                        anchors.fill: parent
                        radius: Theme.radiusControl
                        visible: !rowItem.selected || folderDropArea.containsDrag
                        border.width: folderDropArea.containsDrag ? Theme.borderWidth : 0
                        border.color: Theme.accent
                        color: folderDropArea.containsDrag
                            ? Theme.accentSubtle
                            : (itemMouse.containsPress
                                ? Theme.pressedFill
                                : (itemMouse.containsMouse ? Theme.hoverFill : Qt.rgba(0, 0, 0, 0)))

                        Behavior on color {
                            enabled: !Motion.reduceMotion
                            ColorAnimation { duration: Motion.colorDuration }
                        }
                    }

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.spaceMd
                        anchors.rightMargin: Theme.spaceMd
                        spacing: Theme.spaceSm

                        LIcon {
                            visible: rowItem.itemIcon !== ""
                            name: rowItem.itemIcon
                            size: Theme.iconMd
                            color: rowItem.selected ? Theme.accentOn : Theme.secondaryLabel
                        }

                        Text {
                            Layout.fillWidth: true
                            text: rowItem.itemText
                            font: rowItem.selected ? Theme.headline : Theme.body
                            color: rowItem.selected ? Theme.accentOn : Theme.label
                            elide: Text.ElideRight
                        }

                        Text {
                            visible: rowItem.hasCount
                            text: rowItem.countText
                            opacity: countRollOpacity.value
                            transform: Translate { y: countRollY.value }
                            font: Theme._makeFont(Theme.fontSizeCallout, Font.Normal, ({ "tnum": 1 }))
                            color: rowItem.selected ? Theme.accentOn : Theme.secondaryLabel
                        }
                    }

                    DropArea {
                        id: folderDropArea
                        objectName: rowItem.isFolderRow ? ("folderDropArea_" + String(rowItem.modelData.filterValue || "")) : ""
                        anchors.fill: parent
                        enabled: rowItem.isFolderRow
                        keys: ["vnmanager/game"]
                        onDropped: function(drop) {
                            if (!rowItem.isFolderRow || !drop.source)
                                return
                            var gameName = String(drop.source.gameName || "")
                            var folderId = String(rowItem.modelData.filterValue || "")
                            if (gameName === "" || folderId === "")
                                return
                            if (drop.source.parent && typeof drop.source.acceptDropAt === "function") {
                                var pt = navEntryContainer.mapToItem(drop.source.parent, navEntryContainer.width / 2, navEntryContainer.height / 2)
                                drop.source.acceptDropAt(pt.x, pt.y)
                            }
                            drop.accept(Qt.CopyAction)
                            root.gameDroppedOnFolder(gameName, folderId)
                        }
                    }

                    MouseArea {
                        id: itemMouse
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: function(mouse) {
                            if (mouse.button === Qt.RightButton) {
                                var pt = mapToItem(root, mouse.x, mouse.y)
                                root.itemContextMenuRequested(rowItem.index, rowItem.modelData, pt.x, pt.y)
                            } else {
                                root.currentIndex = rowItem.index
                                root._syncPill(false)
                                root.activated(rowItem.index)
                            }
                        }
                    }
                }
            }
        }
    }

    Component.onCompleted: {
        _ensureValidInitialIndex()
        Qt.callLater(function() {
            if (root && typeof root._syncPill === "function")
                root._syncPill(true)
        })
    }
}
