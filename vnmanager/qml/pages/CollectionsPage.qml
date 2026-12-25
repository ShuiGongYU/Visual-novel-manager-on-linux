import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 收藏夹页：歌单墙与分栏共用同一详情区，支持拖动排序、编辑封面与成员选择
Item {
    id: root
    objectName: "collectionsPage"

    property var navModel: NavigationModel
    property Item backdropSource: null
    property Item overlayParent: null
    property bool detailOpened: false
    property real detailProgress: 0.0
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
    property int bottomContentInset: Theme.dockHeight + Theme.floatInset * 3

    readonly property bool _isSplit: Collections.viewMode === "split"
    readonly property bool _showWall: !root._isSplit && (Collections.currentId === "" || root.closingDetail)
    // 详情淡出期间保留当前收藏夹与原布局，淡出后再清理
    property bool closingDetail: false
    property bool _splitLayout: false
    readonly property int _splitSidebarWidth: Math.min(260, Math.max(168, Math.round(root.width * 0.24)))
    readonly property real _detailFade: Math.max(0.0, 1.0 - root.detailProgress * Theme.gridFadeOutMultiplier)

    readonly property int _minWallCellWidth: 196
    readonly property int _minGameCellWidth: Theme.cardMinWidth
    readonly property int _gameCardAspectH: Math.round((_minGameCellWidth - Theme.spaceMd) * Theme.cardAspectRatio)
    readonly property int _gameCellHeight: _gameCardAspectH + Theme.space3xl + Theme.spaceMd

    // 编辑/新建弹窗草稿（点保存才提交）
    property string _editMode: "create"
    property string _editCollectionId: ""
    property bool _editIsBuiltin: false
    property url _draftPreviewUrl: ""
    property string _draftCoverFileUrl: ""
    property bool _draftClearCover: false
    property bool _draftHasCustomCover: false
    property string _pendingDeleteId: ""
    property string _pendingDeleteName: ""
    property string _errorTitle: ""
    property string _errorMessage: ""

    // 拖动排序状态
    property bool _isDraggingGame: false
    property string _dragGameName: ""
    property int _dragSourceIndex: -1
    property int _dragInsertIndex: -1
    property real _dragLocalY: 0
    property real _dragLocalX: 0
    property point _dragLayerPos: Qt.point(0, 0)

    function openCollection(collectionId) {
        root.closingDetail = false
        root._splitLayout = root._isSplit
        Collections.currentId = collectionId
    }

    function closeCollection() {
        root.closingDetail = true
        root._finishClose()
    }

    function _finishClose() {
        if (!root.closingDetail || detailReveal.present)
            return
        Collections.currentId = ""
        root._splitLayout = false
        root.closingDetail = false
    }

    function _applyViewMode() {
        if (!root._isSplit) {
            root.closeCollection()
            return
        }
        root.closingDetail = false
        if (!root._splitLayout) {
            root._splitLayout = true
            detailReveal.snap(0)
        }
        root._ensureSplitSelection()
    }

    // 旧视图基本淡出后新视图才淡入，避免卡片重影
    readonly property real _swapThreshold: 0.2
    LReveal { id: wallReveal; shown: root._showWall && detailReveal.value < root._swapThreshold }
    LReveal {
        id: detailReveal
        shown: !root._showWall && wallReveal.value < root._swapThreshold
        onPresentChanged: if (!present) Qt.callLater(root._finishClose)
    }

    Component.onCompleted: root._splitLayout = root._isSplit

    function _ensureSplitSelection() {
        if (root._isSplit)
            Collections.ensureSelection()
    }

    function openCreateSheet() {
        root._editMode = "create"
        root._editCollectionId = ""
        root._editIsBuiltin = false
        root._draftPreviewUrl = ""
        root._draftCoverFileUrl = ""
        root._draftClearCover = false
        root._draftHasCustomCover = false
        nameInput.text = ""
        descInput.text = ""
        editSheet.open()
        nameInput.forceActiveFocus()
    }

    function openEditSheet() {
        var col = Collections.currentCollection
        if (!col || !col.collectionId)
            return
        root._editMode = "edit"
        root._editCollectionId = String(col.collectionId || "")
        root._editIsBuiltin = Boolean(col.isBuiltin)
        root._draftPreviewUrl = col.coverUrl || ""
        root._draftCoverFileUrl = ""
        root._draftClearCover = false
        root._draftHasCustomCover = Boolean(col.hasCustomCover)
        nameInput.text = String(col.name || "")
        descInput.text = String(col.description || "")
        editSheet.open()
        if (!root._editIsBuiltin)
            nameInput.forceActiveFocus()
        else
            descInput.forceActiveFocus()
    }

    function _saveEditSheet() {
        var cleanName = nameInput.text.trim()
        var cleanDesc = descInput.text.trim()
        if (root._editMode === "create") {
            var createdId = Collections.create(cleanName, cleanDesc)
            if (createdId === "")
                return
            if (root._draftCoverFileUrl !== "") {
                if (!Collections.setCover(createdId, root._draftCoverFileUrl)) {
                    root._editMode = "edit"
                    root._editCollectionId = createdId
                    return
                }
            }
            root.openCollection(createdId)
            editSheet.close()
            return
        }

        if (!Collections.updateDetails(root._editCollectionId, cleanName, cleanDesc))
            return
        if (root._draftClearCover) {
            Collections.clearCover(root._editCollectionId)
        } else if (root._draftCoverFileUrl !== "") {
            if (!Collections.setCover(root._editCollectionId, root._draftCoverFileUrl))
                return
        }
        editSheet.close()
    }

    function openPickerForCurrent() {
        if (!Collections.currentId)
            return
        Collections.openPicker(Collections.currentId)
        pickerSearchInput.text = ""
        pickerSheet.open()
        pickerSearchInput.forceActiveFocus()
    }

    function confirmDeleteCurrent() {
        var col = Collections.currentCollection
        if (!col || !col.collectionId || col.isBuiltin)
            return
        root._pendingDeleteId = String(col.collectionId)
        root._pendingDeleteName = String(col.name || "")
        deleteSlide.reset()
        deleteCollectionDialog.open()
    }

    function _rectsForItem(cardItem, coverItem) {
        var target = root.overlayParent ? root.overlayParent : root
        if (!cardItem)
            return { card: Qt.rect(0, 0, 0, 0), cover: Qt.rect(0, 0, 0, 0) }
        var pt = cardItem.mapToItem(target, 0, 0)
        var cardRect = Qt.rect(pt.x, pt.y, cardItem.width, cardItem.height)
        var coverRect = cardRect
        if (coverItem && coverItem.width > 0 && coverItem.height > 0) {
            var cpt = coverItem.mapToItem(target, 0, 0)
            coverRect = Qt.rect(cpt.x, cpt.y, coverItem.width, coverItem.height)
        }
        return { card: cardRect, cover: coverRect }
    }

    function findCardRects(gameName) {
        var content = detailGrid.contentItem
        if (content && content.childItems) {
            var items = content.childItems
            for (var i = 0; i < items.length; ++i) {
                var child = items[i]
                if (child && child.name === gameName && child.cardVisual)
                    return root._rectsForItem(child.cardVisual, child.coverVisual)
            }
        }
        return { card: Qt.rect(0, 0, 0, 0), cover: Qt.rect(0, 0, 0, 0) }
    }

    function _openDetail(gameName, cardItem, coverItem) {
        var win = root.Window.window
        var rects = root._rectsForItem(cardItem, coverItem)
        if (win && typeof win.openGameDetail === "function")
            win.openGameDetail(gameName, rects.card, rects.cover, "collections")
    }

    function _updateDragPosition(layerX, layerY) {
        root._dragLayerPos = Qt.point(layerX, layerY)
        dragOverlayProxy.moveDrag(layerX, layerY)
        var layer = dragOverlayProxy.parent
        if (!layer)
            return
        var pt = layer.mapToItem(detailGrid, layerX, layerY)
        root._dragLocalX = pt.x
        root._dragLocalY = pt.y
        var inside = pt.x >= 0 && pt.x <= detailGrid.width && pt.y >= 0 && pt.y <= detailGrid.height
        if (!inside) {
            root._dragInsertIndex = -1
            return
        }
        var headerH = detailGrid.headerItem ? detailGrid.headerItem.height : 0
        var contentY = pt.y + (detailGrid.contentY - detailGrid.originY) - headerH
        var count = detailGrid.count
        if (contentY < 0 || count === 0) {
            root._dragInsertIndex = 0
            return
        }
        var cols = Math.max(1, detailGrid.columns)
        var col = Math.max(0, Math.min(cols, Math.floor((pt.x + detailGrid.cellWidth * 0.5) / detailGrid.cellWidth)))
        var row = Math.max(0, Math.floor(contentY / detailGrid.cellHeight))
        var rawIdx = row * cols + col
        root._dragInsertIndex = Math.max(0, Math.min(count, rawIdx))
    }

    function _finishDrag() {
        var inside = root._dragLocalX >= 0 && root._dragLocalX <= detailGrid.width
            && root._dragLocalY >= 0 && root._dragLocalY <= detailGrid.height
        var targetIdx = root._dragInsertIndex
        var gname = root._dragGameName
        root._isDraggingGame = false
        root._dragGameName = ""
        root._dragInsertIndex = -1
        if (inside && targetIdx >= 0 && Collections.canReorderGames && gname !== "") {
            // 插入位按移除前计算，向后移动需扣除自身
            var target = targetIdx > root._dragSourceIndex ? targetIdx - 1 : targetIdx
            Collections.moveGame(Collections.currentId, gname, target)
            var layer = dragOverlayProxy.parent
            var dropPt = layer
                ? detailGrid.mapToItem(layer, root._dragLocalX, root._dragLocalY)
                : Qt.point(root._dragLocalX, root._dragLocalY)
            dragOverlayProxy.acceptDropAt(dropPt.x, dropPt.y)
        } else {
            dragOverlayProxy.endDrag()
        }
    }

    onVisibleChanged: {
        if (visible) {
            Collections.refresh()
            root._ensureSplitSelection()
        }
    }

    Connections {
        target: Collections

        function onViewModeChanged() {
            root._applyViewMode()
        }

        function onErrorOccurred(title, text) {
            root._errorTitle = title
            root._errorMessage = text
            errorDialog.open()
        }
    }

    // 拖动至列表上下边缘时自动滚动
    Timer {
        id: autoScrollTimer
        interval: 16
        repeat: true
        running: root._isDraggingGame
        onTriggered: {
            var edge = Theme.space3xl
            var topEdge = root.topContentInset + edge
            var botEdge = detailGrid.height - root.bottomContentInset - edge
            var step = 0
            if (root._dragLocalY < topEdge && root._dragLocalY >= 0)
                step = -Math.ceil((topEdge - root._dragLocalY) * 0.25)
            else if (root._dragLocalY > botEdge && root._dragLocalY <= detailGrid.height)
                step = Math.ceil((root._dragLocalY - botEdge) * 0.25)
            if (step === 0)
                return
            var minY = detailGrid.originY
            var maxY = Math.max(minY, detailGrid.originY + detailGrid.contentHeight - detailGrid.height)
            detailGrid.contentY = Math.max(minY, Math.min(maxY, detailGrid.contentY + step))
            root._updateDragPosition(root._dragLayerPos.x, root._dragLayerPos.y)
        }
    }

    component CollectionTile: Item {
        id: tile

        property string title: ""
        property string subtitle: ""
        property url coverSource: ""
        property string iconName: "folder"
        property bool highlighted: false

        signal clicked()

        SpringValue {
            id: tileLift
            preset: Motion.hoverY
            value: 0.0
            target: (tileMouse.containsMouse && !Motion.reduceMotion) ? 1.0 : 0.0
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: Theme.spaceXs
            radius: Theme.radiusCard
            color: Theme.detailStatCardBg
            border.width: Theme.borderWidth
            border.color: tileMouse.containsMouse ? Theme.accent : Theme.glassBorder
            transform: Translate { y: -tileLift.value * Theme.cardHoverLift }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Theme.spaceSm
                spacing: Theme.spaceSm

                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: Theme.inner(Theme.radiusCard, Theme.spaceSm)
                    color: Theme.secondaryFill
                    clip: true

                    LIcon {
                        anchors.centerIn: parent
                        visible: tileCover.status === Image.Null || tileCover.status === Image.Error
                        name: tile.iconName
                        size: Theme.iconLg + Theme.spaceMd
                        color: tile.highlighted ? Theme.accent : Theme.secondaryLabel
                    }

                    LRoundedImage {
                        id: tileCover
                        anchors.fill: parent
                        source: tile.coverSource
                        radius: Theme.inner(Theme.radiusCard, Theme.spaceSm)
                        fillMode: Image.PreserveAspectCrop
                        asynchronous: true
                        sourceSize: Qt.size(400, 400)
                        fadeIn: true
                    }
                }

                Text {
                    Layout.fillWidth: true
                    text: tile.title
                    font: Theme.headline
                    color: Theme.label
                    elide: Text.ElideRight
                }

                Text {
                    Layout.fillWidth: true
                    text: tile.subtitle
                    font: Theme.subheadline
                    color: Theme.secondaryLabel
                    elide: Text.ElideRight
                }
            }

            MouseArea {
                id: tileMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: tile.clicked()
            }
        }
    }

    LItemTransitions { id: itemTransitions }

    // ── 歌单墙视图 ──
    Item {
        id: wallView
        objectName: "collectionsWallView"
        anchors.fill: parent
        visible: wallReveal.present && root._detailFade > Theme.transitionEpsilon
        opacity: root._detailFade * wallReveal.value
        enabled: root._showWall && !root.detailOpened

        readonly property int _cols: Math.max(1, Math.floor((width - Theme.contentInset * 2) / root._minWallCellWidth))
        readonly property int _cellW: Math.floor((width - Theme.contentInset * 2) / _cols)
        readonly property int _cellH: _cellW + Theme.space3xl
        readonly property bool _showAddCard: Collections.searchText.trim() === ""

        LReveal { id: addTileReveal; shown: wallView._showAddCard }
        LReveal { id: wallNoMatchReveal; shown: wallGrid.count === 0 && !wallView._showAddCard }

        GridView {
            id: wallGrid
            objectName: "collectionsWallGrid"
            anchors.fill: parent
            anchors.leftMargin: Theme.contentInset
            anchors.rightMargin: Theme.contentInset
            clip: true
            cellWidth: wallView._cellW
            cellHeight: wallView._cellH
            model: Collections.collectionsModel
            add: itemTransitions.add
            remove: itemTransitions.remove
            move: itemTransitions.displaced
            displaced: itemTransitions.displaced
            ScrollBar.vertical: LScrollBar {}
            onOriginYChanged: if (atYBeginning) contentY = originY

            header: Item {
                width: 1
                height: root.topContentInset
            }
            footer: Item {
                width: 1
                height: root.bottomContentInset
                    + (wallView._showAddCard && wallGrid.count % wallView._cols === 0 ? wallGrid.cellHeight : 0)
            }

            delegate: CollectionTile {
                id: wallCell
                required property string collectionId
                required property string name
                required property url coverUrl
                required property int count
                required property bool isBuiltin

                width: wallGrid.cellWidth
                height: wallGrid.cellHeight
                title: name
                subtitle: qsTr("%1 games").arg(count)
                coverSource: coverUrl
                iconName: isBuiltin ? "heart" : "folder"
                highlighted: isBuiltin
                onClicked: root.openCollection(collectionId)
            }

            // 新建入口跟在最后一张卡片之后，不进入模型以保留滚动位置
            CollectionTile {
                objectName: "collectionsWallAddTile"
                parent: wallGrid.contentItem
                visible: wallView._showAddCard
                opacity: addTileReveal.value
                width: wallGrid.cellWidth
                height: wallGrid.cellHeight
                x: (wallGrid.count % wallView._cols) * wallGrid.cellWidth
                y: Math.floor(wallGrid.count / wallView._cols) * wallGrid.cellHeight
                title: qsTr("New Collection")
                iconName: "plus"
                highlighted: true
                onClicked: root.openCreateSheet()
            }
        }

        // 搜索收藏夹无结果
        LCard {
            anchors.centerIn: parent
            anchors.verticalCenterOffset: root.topContentInset / 2
            visible: wallNoMatchReveal.present
            opacity: wallNoMatchReveal.value
            width: Math.min(parent.width - Theme.contentInset * 2, Theme.space3xl * 12)
            padding: Theme.space2xl

            ColumnLayout {
                width: parent.width
                spacing: Theme.spaceMd

                LIcon {
                    Layout.alignment: Qt.AlignHCenter
                    name: "search"
                    size: Theme.iconLg
                    color: Theme.tertiaryLabel
                }

                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: qsTr("No Matching Collections")
                    font: Theme.title3
                    color: Theme.label
                }
            }
        }
    }

    // 页面自身位于全局底图内，玻璃不能对祖先取样，改用同色底
    Rectangle {
        id: panelBackdrop
        anchors.fill: parent
        visible: false
        color: Theme.windowBackground
    }

    // ── 分栏左侧列表 ──
    LPanel {
        id: splitSidebar
        objectName: "collectionsSplitSidebar"
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.leftMargin: Theme.contentInset
        anchors.topMargin: root.topContentInset
        anchors.bottomMargin: root.bottomContentInset
        readonly property real _labelOpacity: Math.max(0.0, Math.min(1.0, expandSpring.value * 2.0 - 1.0))
        // 收起后恰好容纳一列图标
        readonly property int _collapsedWidth: Theme.controlHeightSm + (Theme.spaceMd + Theme.spaceSm) * 2
        width: _collapsedWidth + (root._splitSidebarWidth - _collapsedWidth) * expandSpring.value
        padding: Theme.spaceSm
        level: "thin"
        sourceItem: panelBackdrop
        // 高面板的投影会在两侧连成深色竖条
        showShadow: false
        transform: Translate { x: (detailReveal.value - 1.0) * Motion.pageSlideOffset }
        visible: root._splitLayout && detailReveal.present && root._detailFade > Theme.transitionEpsilon
        opacity: root._detailFade * detailReveal.value
        enabled: root._isSplit && !root.detailOpened

        SpringValue {
            id: expandSpring
            objectName: "collectionsSidebarSpring"
            preset: Motion.sheet
            settleOnLoad: true
            target: Collections.sidebarCollapsed ? 0.0 : 1.0
        }

        Text {
            anchors.verticalCenter: collapseButton.verticalCenter
            x: Theme.spaceMd
            visible: opacity > Theme.transitionEpsilon
            opacity: splitSidebar._labelOpacity
            text: qsTr("Collections")
            font: Theme.subheadline
            color: Theme.secondaryLabel
        }

        LIconButton {
            id: collapseButton
            objectName: "collectionsSidebarToggle"
            x: splitSidebar.availableWidth - width - Theme.spaceSm * (1.0 - expandSpring.value)
            iconName: "chevron-left"
            iconRotation: 180 * (1.0 - expandSpring.value)
            tooltipText: Collections.sidebarCollapsed ? qsTr("Expand Sidebar") : qsTr("Collapse Sidebar")
            sourceItem: root.backdropSource
            onClicked: Collections.sidebarCollapsed = !Collections.sidebarCollapsed
        }

        ListView {
            id: splitList
            // 避免隐形高亮项空转重绘
            highlightResizeDuration: 0
            objectName: "collectionsSplitList"
            y: collapseButton.height + Theme.spaceXs
            width: splitSidebar.availableWidth
            height: Math.max(0, splitSidebar.availableHeight - y)
            clip: true
            spacing: Theme.spaceXs
            model: Collections.collectionsModel
            add: itemTransitions.add
            remove: itemTransitions.remove
            move: itemTransitions.displaced
            displaced: itemTransitions.displaced
            ScrollBar.vertical: LScrollBar {}

            delegate: LListRow {
                id: sideRow
                required property string collectionId
                required property string name
                required property url coverUrl
                required property int count
                required property bool isBuiltin

                width: splitList.width
                iconName: isBuiltin ? "heart" : "folder"
                coverSource: coverUrl
                leadingSize: Theme.controlHeightSm
                labelOpacity: splitSidebar._labelOpacity
                title: name
                selected: Collections.currentId === collectionId
                onClicked: root.openCollection(collectionId)

                LBadge {
                    text: String(sideRow.count)
                    numeric: true
                    variant: sideRow.selected ? "accent" : "neutral"
                }

                LToolTip {
                    parent: sideRow
                    placement: "right"
                    visible: Collections.sidebarCollapsed && sideRow.hovered
                    text: sideRow.name
                    sourceItem: root.backdropSource
                }
            }

            footer: Item {
                id: splitFooter
                width: splitList.width
                height: newCollectionRow.height + (splitList.count > 0 ? Theme.spaceXs : 0)

                LListRow {
                    id: newCollectionRow
                    objectName: "splitNewCollectionButton"
                    anchors.bottom: parent.bottom
                    width: parent.width
                    iconName: "plus"
                    leadingSize: Theme.controlHeightSm
                    labelOpacity: splitSidebar._labelOpacity
                    title: qsTr("New Collection")
                    transform: Translate { y: footerSpring.value - splitFooter.y }
                    onClicked: root.openCreateSheet()

                    LToolTip {
                        parent: newCollectionRow
                        placement: "right"
                        visible: Collections.sidebarCollapsed && newCollectionRow.hovered
                        text: newCollectionRow.title
                        sourceItem: root.backdropSource
                    }
                }

                // 列表增减时新建入口平滑移位
                SpringValue {
                    id: footerSpring
                    preset: Motion.sheet
                    epsilon: 0.5
                    settleOnLoad: true
                    target: splitFooter.y
                }
            }
        }
    }

    // ── 共用收藏夹详情区（歌单墙点击进入 & 分栏右侧共用同一实例） ──
    Item {
        id: detailContainer
        objectName: "collectionDetailView"
        anchors.left: root._splitLayout ? splitSidebar.right : parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        visible: detailReveal.present && root._detailFade > Theme.transitionEpsilon
        opacity: root._detailFade * detailReveal.value
        enabled: !root._showWall && !root.detailOpened

        LReveal { id: collectionEmptyReveal; shown: detailGrid.count === 0 }

        GridView {
            id: detailGrid
            objectName: "collectionGamesGrid"
            anchors.fill: parent
            anchors.leftMargin: Theme.contentInset
            anchors.rightMargin: Theme.contentInset
            clip: true
            readonly property int columns: Math.max(1, Math.floor(width / root._minGameCellWidth))
            cellWidth: Math.floor(width / columns)
            cellHeight: root._gameCellHeight
            model: Collections.currentGamesModel
            // 切换收藏夹后回到顶部，标题区高度变化会让列表停在半途
            readonly property string collectionId: Collections.currentId
            onCollectionIdChanged: Qt.callLater(detailGrid.positionViewAtBeginning)
            add: itemTransitions.add
            remove: itemTransitions.remove
            move: itemTransitions.displaced
            displaced: itemTransitions.displaced
            ScrollBar.vertical: LScrollBar {}
            onOriginYChanged: if (atYBeginning) contentY = originY

            // 插入位置指示条
            Rectangle {
                id: dropIndicator
                objectName: "collectionDropIndicator"
                z: 10
                width: 3
                height: Math.max(40, detailGrid.cellHeight - Theme.spaceMd)
                radius: 2
                color: Theme.accent
                visible: root._isDraggingGame && root._dragInsertIndex >= 0
                x: {
                    var cols = Math.max(1, detailGrid.columns)
                    var col = root._dragInsertIndex % cols
                    return col * detailGrid.cellWidth - width / 2
                }
                y: {
                    var headerH = detailGrid.headerItem ? detailGrid.headerItem.height : 0
                    var cols = Math.max(1, detailGrid.columns)
                    var row = Math.floor(root._dragInsertIndex / cols)
                    return headerH + row * detailGrid.cellHeight - (detailGrid.contentY - detailGrid.originY) + Theme.spaceXs
                }
            }

            header: Column {
                width: detailGrid.width
                spacing: Theme.spaceMd
                bottomPadding: Theme.spaceMd

                Item {
                    width: 1
                    height: root.topContentInset - Theme.spaceMd
                }

                RowLayout {
                    width: parent.width
                    spacing: Theme.spaceLg

                    Rectangle {
                        Layout.preferredWidth: 112
                        Layout.preferredHeight: 112
                        radius: Theme.radiusCard
                        color: Theme.secondaryFill
                        clip: true

                        LIcon {
                            anchors.centerIn: parent
                            visible: headerCoverImg.status !== Image.Ready
                            name: Boolean(Collections.currentCollection.isBuiltin) ? "heart" : "folder"
                            size: Theme.iconLg + Theme.spaceMd
                            color: Boolean(Collections.currentCollection.isBuiltin) ? Theme.accent : Theme.secondaryLabel
                        }

                        LRoundedImage {
                            id: headerCoverImg
                            anchors.fill: parent
                            source: Collections.currentCollection.coverUrl || ""
                            radius: Theme.radiusCard
                            fillMode: Image.PreserveAspectCrop
                            asynchronous: true
                            sourceSize: Qt.size(256, 256)
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceXs

                        Text {
                            objectName: "collectionDetailTitle"
                            Layout.fillWidth: true
                            text: String(Collections.currentCollection.name || "")
                            font: Theme.title1
                            color: Theme.label
                            elide: Text.ElideRight
                        }

                        Text {
                            objectName: "collectionDetailDescription"
                            Layout.fillWidth: true
                            visible: String(Collections.currentCollection.description || "") !== ""
                            text: String(Collections.currentCollection.description || "")
                            font: Theme.body
                            color: Theme.secondaryLabel
                            wrapMode: Text.WordWrap
                        }

                        Text {
                            Layout.fillWidth: true
                            text: qsTr("%1 games").arg(Number(Collections.currentCollection.count || 0))
                            font: Theme.callout
                            color: Theme.tertiaryLabel
                        }

                        Flow {
                            Layout.fillWidth: true
                            Layout.topMargin: Theme.spaceXs
                            spacing: Theme.spaceSm

                            LButton {
                                objectName: "collectionAddGamesButton"
                                variant: "prominent"
                                iconName: "plus"
                                text: qsTr("Add Games")
                                onClicked: root.openPickerForCurrent()
                            }

                            LButton {
                                objectName: "collectionNewGameButton"
                                variant: "bordered"
                                iconName: "gamepad-2"
                                text: qsTr("New Game")
                                onClicked: {
                                    Collections.setPendingNewGameCollection(Collections.currentId)
                                    GameEditor.startCreate()
                                }
                            }

                            LButton {
                                objectName: "collectionEditButton"
                                variant: "bordered"
                                iconName: "pencil"
                                text: qsTr("Edit")
                                onClicked: root.openEditSheet()
                            }

                            LButton {
                                id: moreButton
                                objectName: "collectionMoreButton"
                                visible: !Boolean(Collections.currentCollection.isBuiltin)
                                variant: "bordered"
                                iconName: "ellipsis"
                                tooltipText: qsTr("More")
                                onClicked: moreMenu.toggleAt(moreButton, 0, moreButton.height + Theme.spaceXs)
                            }
                        }
                    }
                }
            }

            footer: Item {
                width: 1
                height: root.bottomContentInset
            }

            delegate: LGameCoverCard {
                required property int index
                width: detailGrid.cellWidth
                height: detailGrid.cellHeight
                selected: LibraryViewModel.selectedName === name
                draggable: Collections.canReorderGames
                preventStealing: draggable
                dragLayer: dragOverlayProxy.parent
                onClicked: function(cardItem, coverItem) {
                    LibraryViewModel.selectedName = name
                    root._openDetail(name, cardItem, coverItem)
                }
                onDoubleClicked: LibraryViewModel.launch(name)
                onRightClicked: function(anchorItem, mx, my) {
                    LibraryViewModel.selectedName = name
                    gameContextMenu.ensure().openForGame(name, anchorItem, mx, my)
                }
                onDragStarted: function(px, py, originX, originY) {
                    root._isDraggingGame = true
                    root._dragGameName = name
                    root._dragSourceIndex = index
                    dragOverlayProxy.beginDrag(name, coverUrl, px, py, originX, originY)
                    root._updateDragPosition(px, py)
                }
                onDragMoved: function(px, py) {
                    root._updateDragPosition(px, py)
                }
                onDragEnded: root._finishDrag()
            }
        }

        // 空收藏夹 / 搜索无结果
        ColumnLayout {
            objectName: "collectionEmptyState"
            readonly property real _headerBottom: detailGrid.headerItem ? detailGrid.headerItem.height : 0
            anchors.horizontalCenter: parent.horizontalCenter
            y: _headerBottom + Math.max(0, (parent.height - root.bottomContentInset - _headerBottom - height) / 2)
            width: Math.min(parent.width - Theme.contentInset * 2, Theme.space3xl * 12)
            visible: Collections.currentId !== "" && detailGrid.count === 0
            opacity: collectionEmptyReveal.value
            spacing: Theme.spaceMd

            LIcon {
                Layout.alignment: Qt.AlignHCenter
                name: Collections.searchText.trim() !== "" ? "search" : "heart"
                size: Theme.iconLg + Theme.spaceMd
                color: Theme.secondaryLabel
                // 图标着色不保留颜色透明度
                opacity: Theme.disabledOpacity
            }

            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                text: Collections.searchText.trim() !== ""
                    ? qsTr("No Matching Games")
                    : qsTr("No Games in This Collection")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }
        }
    }

    LGameDragProxy {
        id: dragOverlayProxy
        objectName: "collectionDragProxy"
        parent: root.overlayParent ? root.overlayParent : root
    }

    LLazyPopup {
        id: gameContextMenu
        sourceComponent: LGameContextMenu {
            backdropSource: root.backdropSource
            overlayParent: root.overlayParent
            showRemoveFromCollection: !Boolean(Collections.currentCollection.isBuiltin)
            collectionId: Collections.currentId
            onEditRequested: function(gameName) {
                LibraryViewModel.selectedName = gameName
                root._openDetail(gameName, null, null)
            }
            onAdvancedRequested: function(gameName) {
                LibraryViewModel.selectedName = gameName
                var win = root.Window.window
                if (win && typeof win.openGameDetailAdvanced === "function")
                    win.openGameDetailAdvanced(gameName, "collections")
            }
            onImagesRequested: function(gameName) {
                LibraryViewModel.selectedName = gameName
                var win = root.Window.window
                if (win && typeof win.openGameDetailImages === "function")
                    win.openGameDetailImages(gameName, "collections")
            }
            onRemoveFromCollectionRequested: function(cid, gameName) {
                Collections.removeGame(cid, gameName)
            }
        }
    }

    LMenu {
        id: moreMenu
        objectName: "collectionMoreMenu"
        sourceItem: root.backdropSource

        LMenuItem {
            objectName: "collectionMoveUpItem"
            enabled: Boolean(Collections.currentCollection.canMoveUp)
            text: qsTr("Move Up")
            onTriggered: Collections.moveCollection(Collections.currentId, -1)
        }
        LMenuItem {
            objectName: "collectionMoveDownItem"
            enabled: Boolean(Collections.currentCollection.canMoveDown)
            text: qsTr("Move Down")
            onTriggered: Collections.moveCollection(Collections.currentId, 1)
        }
        LMenuSeparator {}
        LMenuItem {
            objectName: "collectionDeleteItem"
            iconName: "trash-2"
            destructive: true
            text: qsTr("Delete Collection")
            onTriggered: root.confirmDeleteCurrent()
        }
    }

    // 新建 / 编辑收藏夹弹窗
    LSheet {
        id: editSheet
        objectName: "collectionEditSheet"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        title: root._editMode === "create" ? qsTr("New Collection") : qsTr("Edit Collection")
        sheetWidth: Math.min(Theme.space3xl * 16, root.width - Theme.space2xl * 2)

        LFormSection {
            Layout.fillWidth: true

            LFormRow {
                visible: !root._editIsBuiltin
                label: qsTr("Name")
                LTextField {
                    id: nameInput
                    objectName: "collectionNameInput"
                    Layout.preferredWidth: Theme.space3xl * 8
                    placeholderText: qsTr("Enter collection name...")
                }
            }

            LFormRow {
                label: qsTr("Description")
                LTextArea {
                    id: descInput
                    objectName: "collectionDescriptionInput"
                    Layout.preferredWidth: Theme.space3xl * 8
                    Layout.preferredHeight: Theme.space3xl * 3
                    placeholderText: qsTr("Optional description...")
                }
            }

            LFormRow {
                label: qsTr("Cover")
                RowLayout {
                    spacing: Theme.spaceMd

                    Rectangle {
                        Layout.preferredWidth: 72
                        Layout.preferredHeight: 72
                        radius: Theme.radiusControl
                        color: Theme.secondaryFill
                        clip: true

                        LIcon {
                            anchors.centerIn: parent
                            visible: draftCoverImg.status !== Image.Ready
                            name: root._editIsBuiltin ? "heart" : "image"
                            size: Theme.iconLg
                            color: Theme.secondaryLabel
                        }

                        LRoundedImage {
                            id: draftCoverImg
                            anchors.fill: parent
                            source: root._draftPreviewUrl
                            radius: Theme.radiusControl
                            fillMode: Image.PreserveAspectCrop
                        }
                    }

                    ColumnLayout {
                        spacing: Theme.spaceXs

                        LButton {
                            objectName: "collectionChooseCoverButton"
                            variant: "bordered"
                            iconName: "image"
                            text: qsTr("Choose Image…")
                            onClicked: coverFileDialog.open()
                        }

                        LButton {
                            objectName: "collectionClearCoverButton"
                            variant: "plain"
                            enabled: !root._draftClearCover && (root._draftCoverFileUrl !== "" || root._draftHasCustomCover)
                            text: qsTr("Use Auto Cover")
                            onClicked: {
                                root._draftCoverFileUrl = ""
                                root._draftClearCover = true
                                root._draftPreviewUrl = ""
                            }
                        }
                    }
                }
            }
        }

        footerData: [
            Item { Layout.fillWidth: true },
            LButton {
                objectName: "collectionEditCancelButton"
                variant: "bordered"
                text: qsTr("Cancel")
                onClicked: editSheet.close()
            },
            LButton {
                objectName: "collectionEditSaveButton"
                variant: "prominent"
                text: qsTr("Save")
                enabled: root._editIsBuiltin || nameInput.text.trim() !== ""
                onClicked: root._saveEditSheet()
            }
        ]
    }

    // 从游戏库选择游戏加入收藏夹弹窗
    LSheet {
        id: pickerSheet
        objectName: "folderPickGamesSheet"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        title: qsTr("Add Games to \"%1\"").arg(String(Collections.currentCollection.name || ""))
        sheetWidth: Theme.space3xl * 14

        LTextField {
            id: pickerSearchInput
            objectName: "folderPickGamesSearch"
            Layout.fillWidth: true
            placeholderText: qsTr("Search games...")
            clearable: true
            onTextChanged: Collections.setPickerSearch(text)
        }

        ListView {
            id: pickerList
            // 避免隐形高亮项空转重绘
            highlightResizeDuration: 0
            objectName: "folderPickGamesList"
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.space3xl * 9
            clip: true
            model: Collections.pickerModel
            spacing: Theme.spaceXs / 2
            ScrollBar.vertical: LScrollBar {}

            delegate: LListRow {
                id: pickGameRow
                required property int index
                required property string name
                required property string displayName
                required property string prefix
                required property bool checked

                width: pickerList.width
                title: pickGameRow.displayName
                subtitle: pickGameRow.prefix
                selected: pickGameRow.checked
                onClicked: Collections.togglePickerRow(pickGameRow.index)

                LCheckBox {
                    objectName: "folderPickGameCheck_" + pickGameRow.index
                    checked: pickGameRow.checked
                    onClicked: Collections.togglePickerRow(pickGameRow.index)
                }
            }
        }

        footerData: [
            Item { Layout.fillWidth: true },
            LButton {
                variant: "bordered"
                text: qsTr("Cancel")
                onClicked: pickerSheet.close()
            },
            LButton {
                id: pickerAcceptBtn
                objectName: "folderPickGamesAcceptButton"
                variant: "prominent"
                text: qsTr("Accept")
                onClicked: {
                    if (Collections.commitPicker())
                        pickerSheet.close()
                }
            }
        ]
    }

    LDialog {
        id: deleteCollectionDialog
        objectName: "deleteCollectionDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Math.max(Theme.space3xl * 12, Theme.slideConfirmWidth + leftPadding + rightPadding)
        title: qsTr("Delete Collection")

        ColumnLayout {
            width: deleteCollectionDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Delete collection \"%1\"? Games will not be deleted.").arg(root._pendingDeleteName)
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LSlideToConfirm {
                id: deleteSlide
                objectName: "confirmDeleteCollectionButton"
                Layout.fillWidth: true
                text: qsTr("Slide to delete collection")
                busyText: qsTr("Deleting...")
                doneText: qsTr("Deleted")
                destructive: true
                sourceItem: root.backdropSource
                onConfirmed: {
                    Collections.remove(root._pendingDeleteId)
                    deleteSlide.finish()
                    deleteCollectionDialog.accept()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                LButton {
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: deleteCollectionDialog.reject()
                }
            }
        }
    }

    LDialog {
        id: errorDialog
        objectName: "collectionErrorDialog"
        parent: root.overlayParent ? root.overlayParent : root
        sourceItem: root.backdropSource
        implicitWidth: Theme.space3xl * 12
        title: root._errorTitle

        ColumnLayout {
            width: errorDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: root._errorMessage
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                LButton {
                    variant: "prominent"
                    text: qsTr("OK")
                    onClicked: errorDialog.accept()
                }
            }
        }
    }

    FileDialog {
        id: coverFileDialog
        title: qsTr("Select Collection Cover")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")]
        onAccepted: {
            root._draftCoverFileUrl = selectedFile.toString()
            root._draftPreviewUrl = selectedFile
            root._draftClearCover = false
        }
    }
}
