import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0

// 自动补全输入框：LTextField + 玻璃下拉列表，支持 ↑↓ 循环、Enter 选中、Esc 与失焦关闭
FocusScope {
    id: root

    property var model: []
    property bool loading: false
    property bool autocompleteEnabled: true
    property bool compact: false
    property Item sourceItem: null
    property alias text: field.text
    property alias placeholderText: field.placeholderText
    property alias leadingIcon: field.leadingIcon
    property alias clearable: field.clearable
    property Item inputField: field

    property int highlightedIndex: -1
    readonly property alias popupOpen: suggestionPopup.opened

    signal accepted(int index)
    signal returnPressed()
    signal textEdited(string text)
    signal editingFinished()

    implicitWidth: field.implicitWidth
    implicitHeight: field.implicitHeight

    function _syncPopup() {
        var count = root.model ? root.model.length : 0
        if (root.autocompleteEnabled && count > 0 && (field.activeFocus || root.activeFocus)) {
            root.highlightedIndex = -1
            if (!suggestionPopup.opened)
                suggestionPopup.open()
        } else if (suggestionPopup.opened) {
            suggestionPopup.close()
        }
    }

    function _acceptIndex(idx) {
        var count = root.model ? root.model.length : 0
        if (idx < 0 || idx >= count)
            return
        suggestionPopup.close()
        root.accepted(idx)
    }

    function openPopup() {
        if (root.autocompleteEnabled && root.model && root.model.length > 0 && !suggestionPopup.opened)
            suggestionPopup.open()
    }

    function closePopup() {
        if (suggestionPopup.opened)
            suggestionPopup.close()
    }

    onModelChanged: _syncPopup()
    onAutocompleteEnabledChanged: _syncPopup()

    Connections {
        target: root.Window.window
        function onActiveChanged() {
            var win = root.Window.window
            if (win && !win.active && suggestionPopup.opened)
                suggestionPopup.close()
        }
    }

    LTextField {
        id: field
        anchors.fill: parent
        focus: true
        rightPadding: {
            var base = (root.clearable && text.length > 0)
                ? (Theme.spaceMd + Theme.iconSm + Theme.spaceSm)
                : Theme.spaceMd
            return root.loading ? (base + Theme.spaceXl) : base
        }

        onTextEdited: root.textEdited(text)
        onEditingFinished: root.editingFinished()
        onAccepted: root.returnPressed()
        onActiveFocusChanged: {
            if (!activeFocus && suggestionPopup.opened)
                suggestionPopup.close()
        }

        Keys.onDownPressed: function(event) {
            var count = suggestionList.count
            if (suggestionPopup.opened && count > 0) {
                root.highlightedIndex = (root.highlightedIndex + 1) % count
                suggestionList.positionViewAtIndex(root.highlightedIndex, ListView.Contain)
                event.accepted = true
            }
        }

        Keys.onUpPressed: function(event) {
            var count = suggestionList.count
            if (suggestionPopup.opened && count > 0) {
                root.highlightedIndex = root.highlightedIndex <= 0
                    ? count - 1
                    : root.highlightedIndex - 1
                suggestionList.positionViewAtIndex(root.highlightedIndex, ListView.Contain)
                event.accepted = true
            }
        }

        Keys.onReturnPressed: function(event) {
            if (suggestionPopup.opened && root.highlightedIndex >= 0 && root.highlightedIndex < suggestionList.count) {
                root._acceptIndex(root.highlightedIndex)
                event.accepted = true
            }
        }

        Keys.onEnterPressed: function(event) {
            if (suggestionPopup.opened && root.highlightedIndex >= 0 && root.highlightedIndex < suggestionList.count) {
                root._acceptIndex(root.highlightedIndex)
                event.accepted = true
            }
        }

        Keys.onEscapePressed: function(event) {
            if (suggestionPopup.opened) {
                suggestionPopup.close()
                event.accepted = true
            }
        }

        Item {
            id: spinnerSlot
            visible: root.loading
            width: Theme.spaceXl
            height: Theme.spaceXl
            anchors.verticalCenter: parent.verticalCenter
            anchors.right: parent.right
            anchors.rightMargin: (root.clearable && field.text.length > 0 && field.enabled)
                ? (Theme.spaceXl + Theme.spaceSm)
                : Theme.spaceSm

            LIcon {
                id: spinnerIcon
                anchors.centerIn: parent
                name: "refresh-cw"
                size: Theme.iconSm
                color: Theme.secondaryLabel

                FrameAnimation {
                    running: root.loading && root.visible && !Motion.reduceMotion
                    onTriggered: spinnerIcon.rotation = (spinnerIcon.rotation + frameTime * 360) % 360
                }
            }
        }
    }

    Popup {
        id: suggestionPopup
        objectName: "autocompletePopup"
        parent: field
        x: 0
        y: field.height + Theme.spaceXs
        width: field.width
        padding: Theme.spaceXs
        focus: false
        modal: false
        closePolicy: Popup.CloseOnPressOutsideParent

        readonly property int _rowHeight: root.compact ? (Theme.controlHeightMd + Theme.spaceXs) : (70 + Theme.spaceSm * 2)
        implicitHeight: Math.min(Theme.space3xl * 9, suggestionList.count * _rowHeight) + topPadding + bottomPadding

        property bool _active: false

        exit: Transition {
            PauseAnimation { duration: Motion.exitDurationDroplet }
        }

        LDropletMorph {
            id: droplet
            objectName: "autocompleteDropletMorph"
            active: suggestionPopup._active
            popupVisible: suggestionPopup.visible
            anchorItem: field
            glassItem: bgGlass
            hasNeck: true
            fallbackRadius: field._radius
        }

        onAboutToShow: {
            droplet.prepareOpen()
            _active = true
        }

        onAboutToHide: {
            _active = false
        }

        onClosed: {
            _active = false
        }

        onOpened: {
            droplet.updateSourceRect()
            bgGlass.updateCaptureRect()
        }

        background: LGlass {
            id: bgGlass
            level: "regular"
            radius: Theme.radiusPanel
            sourceItem: root.sourceItem
            active: suggestionPopup._active
            morphEnabled: true
            morphHasNeck: droplet.neckActive
            morphSourceRect: droplet.sourceRect
            morphSourceRadius: droplet.sourceRadius
            morphProgress: droplet.progress
        }

        contentItem: ListView {
            id: suggestionList
            // 避免隐形高亮项空转重绘
            highlightResizeDuration: 0
            objectName: "autocompleteList"
            clip: true
            opacity: droplet.contentOpacity
            transform: [
                Translate {
                    x: droplet.contentOffsetX
                    y: droplet.contentOffsetY
                },
                Scale {
                    origin.x: suggestionList.width * 0.5
                    origin.y: suggestionList.height * 0.5
                    xScale: droplet.contentScale
                    yScale: droplet.contentScale
                }
            ]
            model: suggestionPopup.visible ? root.model : []
            currentIndex: root.highlightedIndex
            ScrollBar.vertical: LScrollBar {}

            delegate: Item {
                id: rowRoot
                required property var modelData
                required property int index

                readonly property bool highlighted: root.highlightedIndex === index
                readonly property string rowTitle: typeof modelData === "string"
                    ? modelData
                    : (modelData && modelData.title ? String(modelData.title) : "")
                readonly property string rowId: typeof modelData === "object" && modelData && modelData.id
                    ? String(modelData.id)
                    : ""

                width: ListView.view ? ListView.view.width : suggestionPopup.availableWidth
                height: suggestionPopup._rowHeight

                Rectangle {
                    anchors.fill: parent
                    radius: Theme.inner(Theme.radiusPanel, Theme.spaceXs)
                    color: rowRoot.highlighted ? Theme.accent : Qt.rgba(0, 0, 0, 0)
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: root.compact ? Theme.spaceMd : Theme.spaceSm
                    anchors.rightMargin: root.compact ? Theme.spaceMd : Theme.spaceSm
                    anchors.topMargin: root.compact ? 0 : Theme.spaceSm
                    anchors.bottomMargin: root.compact ? 0 : Theme.spaceSm
                    spacing: Theme.spaceSm

                    Rectangle {
                        visible: !root.compact
                        Layout.preferredWidth: 50
                        Layout.preferredHeight: 70
                        radius: Theme.radiusSmall
                        color: Theme.secondaryFill
                        clip: true

                        LIcon {
                            anchors.centerIn: parent
                            visible: thumbImg.status !== Image.Ready
                            name: "image"
                            size: Theme.iconMd
                            color: Theme.tertiaryLabel
                        }

                        Image {
                            id: thumbImg
                            anchors.fill: parent
                            source: rowRoot.modelData && rowRoot.modelData.thumbUrl ? rowRoot.modelData.thumbUrl : ""
                            fillMode: Image.PreserveAspectCrop
                            asynchronous: true
                            sourceSize: Qt.size(100, 140)
                            visible: status === Image.Ready
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignVCenter
                        spacing: Theme.spaceXs / 2

                        Text {
                            Layout.fillWidth: true
                            text: rowRoot.rowTitle
                            font: root.compact ? Theme.body : Theme.headline
                            color: rowRoot.highlighted ? Theme.accentOn : Theme.label
                            wrapMode: Text.WordWrap
                            maximumLineCount: root.compact ? 1 : 2
                            elide: Text.ElideRight
                        }

                        Text {
                            Layout.fillWidth: true
                            visible: !root.compact && rowRoot.rowId !== ""
                            text: rowRoot.rowId
                            font: Theme.footnote
                            color: rowRoot.highlighted ? Theme.accentOn : Theme.secondaryLabel
                            elide: Text.ElideRight
                        }
                    }
                }

                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onEntered: root.highlightedIndex = rowRoot.index
                    onClicked: root._acceptIndex(rowRoot.index)
                }
            }
        }
    }
}
