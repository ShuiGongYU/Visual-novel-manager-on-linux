import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 元数据匹配与资料编辑面板：匹配来源 / 编辑资料两页，全部改动先入草稿，取消即丢弃
LSheet {
    id: root
    objectName: "gameMatchSheet"

    title: qsTr("Match Metadata")
    sheetWidth: Math.min(parent ? parent.width - Theme.space2xl * 2 : Theme.space3xl * 23, Theme.space3xl * 23)

    readonly property var _sources: [
        { key: "vndb", label: "VNDB", placeholder: "v27448 / https://vndb.org/v27448" },
        { key: "bangumi", label: "Bangumi", placeholder: "297264 / https://bgm.tv/subject/297264" },
        { key: "ymgal", label: qsTr("Ymgal"), placeholder: "12345 / https://www.ymgal.games/GA12345" }
    ]
    property string _pickingImageField: ""
    property int _fieldSyncRev: 0

    function openSheet() {
        GameDetail.openMatchSheet()
        _syncHeaderFields()
        _fieldSyncRev += 1
        open()
    }

    function _syncHeaderFields() {
        if (searchTitleField.text !== GameDetail.matchSearchTitle)
            searchTitleField.text = GameDetail.matchSearchTitle
    }

    onClosed: GameDetail.closeMatchSheet()

    Connections {
        target: GameDetail
        function onMatchFormChanged() {
            root._syncHeaderFields()
            root._fieldSyncRev += 1
        }
    }

    // 顶部两页切换
    LSegmented {
        id: matchTabs
        objectName: "matchSheetTabs"
        Layout.alignment: Qt.AlignHCenter
        model: [qsTr("Match Sources"), qsTr("Edit Metadata")]
        currentIndex: GameDetail.matchTab
        onActivated: function(idx) {
            GameDetail.setMatchTab(idx)
        }
    }

    // ==================== 分页 0：匹配来源 ====================
    ColumnLayout {
        id: matchSourcesTab
        objectName: "matchSourcesTab"
        Layout.fillWidth: true
        visible: GameDetail.matchTab === 0
        spacing: Theme.spaceMd

        Text {
            Layout.fillWidth: true
            text: qsTr("Leave a source empty to auto-match when applying, or check \"Do not link\" to keep it empty and locked.")
            font: Theme.callout
            color: Theme.secondaryLabel
            wrapMode: Text.WordWrap
        }

        // 搜索标题
        Rectangle {
            Layout.fillWidth: true
            radius: Theme.radiusCard
            color: Theme.detailSectionBg
            border.width: Theme.borderWidth
            border.color: Theme.separator
            implicitHeight: searchTitleRow.implicitHeight + Theme.spaceMd * 2

            RowLayout {
                id: searchTitleRow
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: Theme.spaceMd
                spacing: Theme.spaceSm

                Text {
                    Layout.preferredWidth: Theme.space3xl * 3 + Theme.spaceSm
                    text: qsTr("Search title")
                    font: Theme.headline
                    color: Theme.label
                    elide: Text.ElideRight
                }

                LTextField {
                    id: searchTitleField
                    objectName: "matchSearchTitleField"
                    Layout.fillWidth: true
                    placeholderText: GameDetail.gameName || qsTr("Game title used for searching")
                    onTextEdited: GameDetail.setMatchSearchTitle(text)
                    onTextChanged: {
                        if (text === "" && GameDetail.matchSearchTitle !== "")
                            GameDetail.setMatchSearchTitle("")
                    }
                }
            }
        }

        Flickable {
            id: matchScroll
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(matchCol.implicitHeight, Math.max(240, (root.parent ? root.parent.height : 720) - 340))
            clip: true
            contentWidth: width
            contentHeight: matchCol.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: LScrollBar {}

            ColumnLayout {
                id: matchCol
                width: matchScroll.width
                spacing: Theme.spaceMd

                Repeater {
                    model: root._sources

                    delegate: Rectangle {
                        id: sourceCard
                        required property var modelData
                        readonly property string srcKey: modelData.key
                        readonly property string inputVal: String((GameDetail.matchInputs || {})[srcKey] || "")
                        readonly property string errorVal: String((GameDetail.matchErrors || {})[srcKey] || "")
                        readonly property bool isLocked: Boolean((GameDetail.matchLockedSources || {})[srcKey])
                        readonly property bool isUnlinked: isLocked && inputVal.trim() === ""
                        readonly property var resultsList: (GameDetail.searchResults || {})[srcKey] || []
                        readonly property bool isLoading: Boolean((GameDetail.searchLoading || {})[srcKey])
                        readonly property bool searchDone: Boolean((GameDetail.searchDone || {})[srcKey])

                        function _syncInput() {
                            if (idField.text !== sourceCard.inputVal)
                                idField.text = sourceCard.inputVal
                        }

                        Component.onCompleted: _syncInput()

                        Connections {
                            target: root
                            function on_FieldSyncRevChanged() { sourceCard._syncInput() }
                        }

                        Layout.fillWidth: true
                        radius: Theme.radiusCard
                        color: Theme.detailSectionBg
                        border.width: Theme.borderWidth
                        border.color: sourceCard.isLocked ? Theme.accent : Theme.separator
                        implicitHeight: sourceCardCol.implicitHeight + Theme.spaceMd * 2

                        ColumnLayout {
                            id: sourceCardCol
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.margins: Theme.spaceMd
                            spacing: Theme.spaceSm

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spaceSm

                                Text {
                                    Layout.preferredWidth: Theme.space3xl * 3 + Theme.spaceSm
                                    text: sourceCard.modelData.label
                                    font: Theme.headline
                                    color: Theme.label
                                    elide: Text.ElideRight
                                }

                                LTextField {
                                    id: idField
                                    objectName: "matchInput_" + sourceCard.srcKey
                                    Layout.fillWidth: true
                                    enabled: !sourceCard.isLocked
                                    readOnly: sourceCard.isLocked
                                    placeholderText: sourceCard.isUnlinked
                                        ? qsTr("Unlinked")
                                        : sourceCard.modelData.placeholder
                                    clearable: false
                                    onTextEdited: GameDetail.setMatchInput(sourceCard.srcKey, text)
                                    onAccepted: {
                                        if (GameDetail.submitMatch())
                                            root.close()
                                    }
                                }

                                LButton {
                                    objectName: "matchSearchBtn_" + sourceCard.srcKey
                                    variant: "bordered"
                                    iconName: "search"
                                    text: sourceCard.isLoading ? qsTr("Searching...") : qsTr("Search")
                                    enabled: !sourceCard.isLoading && !sourceCard.isLocked
                                    onClicked: GameDetail.startSearch(sourceCard.srcKey, "")
                                }

                                LIconButton {
                                    objectName: "matchClearBtn_" + sourceCard.srcKey
                                    iconName: "x"
                                    tooltipText: qsTr("Clear")
                                    enabled: !sourceCard.isLocked && sourceCard.inputVal !== ""
                                    onClicked: GameDetail.clearSourceInput(sourceCard.srcKey)
                                }

                                LIconButton {
                                    objectName: "matchOpenUrlBtn_" + sourceCard.srcKey
                                    iconName: "external-link"
                                    tooltipText: qsTr("Open page")
                                    enabled: sourceCard.inputVal.trim() !== "" && sourceCard.errorVal === ""
                                    onClicked: GameDetail.openSourceUrl(sourceCard.srcKey)
                                }

                                LIconButton {
                                    id: srcLockBtn
                                    objectName: "matchLockBtn_" + sourceCard.srcKey
                                    iconName: sourceCard.isLocked ? "lock" : "lock-open"
                                    tooltipText: sourceCard.isLocked
                                        ? qsTr("Unlock source ID")
                                        : qsTr("Lock source ID")
                                    contentItem: Item {
                                        LIcon {
                                            anchors.centerIn: parent
                                            name: srcLockBtn.iconName
                                            size: srcLockBtn.iconSize
                                            color: sourceCard.isLocked
                                                ? Theme.accent
                                                : (srcLockBtn.hovered ? Theme.label : Theme.secondaryLabel)
                                        }
                                    }
                                    onClicked: GameDetail.setSourceLocked(sourceCard.srcKey, !sourceCard.isLocked)
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spaceSm

                                LCheckBox {
                                    objectName: "matchUnlinkCheck_" + sourceCard.srcKey
                                    text: qsTr("Do not link")
                                    checked: sourceCard.isUnlinked
                                    onToggled: GameDetail.setSourceUnlinked(sourceCard.srcKey, checked)
                                }

                                Text {
                                    Layout.fillWidth: true
                                    visible: !sourceCard.isLocked && sourceCard.inputVal.trim() === ""
                                    text: qsTr("Left empty: will auto-match on apply.")
                                    font: Theme.footnote
                                    color: Theme.secondaryLabel
                                    elide: Text.ElideRight
                                }

                                Text {
                                    Layout.fillWidth: true
                                    visible: sourceCard.isLocked && !sourceCard.isUnlinked
                                    text: qsTr("Locked: auto-match will not overwrite this ID.")
                                    font: Theme.footnote
                                    color: Theme.accent
                                    elide: Text.ElideRight
                                }
                            }

                            Text {
                                objectName: "matchError_" + sourceCard.srcKey
                                Layout.fillWidth: true
                                visible: sourceCard.errorVal !== ""
                                text: sourceCard.errorVal
                                font: Theme.footnote
                                color: Theme.danger
                                wrapMode: Text.WordWrap
                            }

                            LProgressBar {
                                Layout.fillWidth: true
                                visible: sourceCard.isLoading
                                indeterminate: true
                            }

                            Text {
                                objectName: "matchNoResults_" + sourceCard.srcKey
                                Layout.fillWidth: true
                                visible: !sourceCard.isLoading && sourceCard.searchDone && sourceCard.resultsList.length === 0
                                text: qsTr("No results found.")
                                font: Theme.footnote
                                color: Theme.secondaryLabel
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                visible: sourceCard.resultsList.length > 0
                                spacing: Theme.spaceXs

                                Repeater {
                                    model: sourceCard.resultsList

                                    delegate: Rectangle {
                                        id: resultRow
                                        required property var modelData
                                        required property int index

                                        Layout.fillWidth: true
                                        implicitHeight: Math.max(56, resContent.implicitHeight + Theme.spaceSm * 2)
                                        radius: Theme.radiusControl
                                        color: resMouse.containsMouse ? Theme.hoverFill : Theme.secondaryFill
                                        border.width: Theme.borderWidth
                                        border.color: Theme.separator

                                        RowLayout {
                                            id: resContent
                                            anchors.fill: parent
                                            anchors.margins: Theme.spaceSm
                                            spacing: Theme.spaceSm

                                            Rectangle {
                                                Layout.preferredWidth: 34
                                                Layout.preferredHeight: 46
                                                radius: Theme.radiusSmall
                                                color: Theme.fill

                                                LRoundedImage {
                                                    anchors.fill: parent
                                                    source: String(resultRow.modelData.thumbUrl || "")
                                                    radius: Theme.radiusSmall
                                                    fillMode: Image.PreserveAspectCrop
                                                    asynchronous: true
                                                }
                                            }

                                            ColumnLayout {
                                                Layout.fillWidth: true
                                                spacing: Theme.spaceXs / 2

                                                Text {
                                                    Layout.fillWidth: true
                                                    text: String(resultRow.modelData.title || "")
                                                    textFormat: Text.PlainText
                                                    font: Theme.headline
                                                    color: Theme.label
                                                    elide: Text.ElideRight
                                                }

                                                Text {
                                                    Layout.fillWidth: true
                                                    visible: String(resultRow.modelData.subtitle || "") !== ""
                                                    text: String(resultRow.modelData.subtitle || "")
                                                    textFormat: Text.PlainText
                                                    font: Theme.footnote
                                                    color: Theme.secondaryLabel
                                                    elide: Text.ElideRight
                                                }
                                            }

                                            LBadge {
                                                text: String(resultRow.modelData.id || "")
                                                variant: "neutral"
                                                numeric: true
                                            }
                                        }

                                        MouseArea {
                                            id: resMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: GameDetail.selectSearchResult(sourceCard.srcKey, resultRow.index)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // ==================== 分页 1：编辑资料 ====================
    ColumnLayout {
        id: editMetadataTab
        objectName: "matchEditTab"
        Layout.fillWidth: true
        visible: GameDetail.matchTab === 1
        spacing: Theme.spaceSm

        Text {
            Layout.fillWidth: true
            text: qsTr("Unlocking a cover only allows future updates. To switch back to a source cover, choose its source or enable \"Replace cover image\".")
            font: Theme.footnote
            color: Theme.secondaryLabel
            wrapMode: Text.WordWrap
        }

        Text {
            objectName: "matchNoSourceValuesHint"
            Layout.fillWidth: true
            visible: !GameDetail.matchHasSourceValues
            text: qsTr("Fetch metadata once to enable per-field source selection.")
            font: Theme.footnote
            color: Theme.warning
            wrapMode: Text.WordWrap
        }

        Flickable {
            id: editScroll
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(editCol.implicitHeight, Math.max(240, (root.parent ? root.parent.height : 720) - 340))
            clip: true
            contentWidth: width
            contentHeight: editCol.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: LScrollBar {}

            ColumnLayout {
                id: editCol
                width: editScroll.width
                spacing: Theme.spaceSm

                Repeater {
                    // 按数量建模：字段内容逐键刷新时不重建委托，否则输入框会丢焦点
                    model: GameDetail.matchFields.length

                    delegate: Rectangle {
                        id: fieldCard
                        required property int index
                        readonly property var fieldData: GameDetail.matchFields[index] || {}
                        readonly property string fieldKey: String(fieldData.key || "")
                        readonly property string ctrlType: String(fieldData.controlType || "text")
                        readonly property bool isLocked: Boolean(fieldData.locked)
                        readonly property var sourceOptions: fieldData.availableSources || []
                        readonly property string selectedSrc: String(fieldData.selectedSource || "")
                        readonly property string errText: String(fieldData.error || "")
                        readonly property string previewUrl: String(fieldData.previewUrl || "")

                        function _syncControlValue() {
                            var val = fieldCard.fieldData.value
                            if (ctrlType === "textarea") {
                                var nextArea = String(val || "")
                                if (editArea.text !== nextArea) {
                                    editArea._syncing = true
                                    editArea.text = nextArea
                                    editArea._syncing = false
                                }
                            } else if (ctrlType === "spinbox") {
                                var nextNum = Number(val || 0)
                                if (editSpin.value !== nextNum)
                                    editSpin.value = nextNum
                            } else if (ctrlType === "text" || ctrlType === "date") {
                                var nextTxt = String(val || "")
                                if (editText.text !== nextTxt)
                                    editText.text = nextTxt
                            }
                        }

                        Component.onCompleted: _syncControlValue()

                        Connections {
                            target: root
                            function on_FieldSyncRevChanged() { fieldCard._syncControlValue() }
                        }

                        Layout.fillWidth: true
                        radius: Theme.radiusCard
                        color: Theme.detailSectionBg
                        border.width: Theme.borderWidth
                        border.color: fieldCard.isLocked ? Theme.accent : Theme.separator
                        implicitHeight: fieldCol.implicitHeight + Theme.spaceMd * 2

                        ColumnLayout {
                            id: fieldCol
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.margins: Theme.spaceMd
                            spacing: Theme.spaceXs

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spaceSm

                                Text {
                                    Layout.fillWidth: true
                                    text: String(fieldCard.fieldData.label || "")
                                    font: Theme.headline
                                    color: fieldCard.isLocked ? Theme.accent : Theme.label
                                    elide: Text.ElideRight
                                }

                                LBadge {
                                    visible: Boolean(fieldCard.fieldData.isSpoilerRisk)
                                    text: qsTr("May contain spoilers")
                                    variant: "warning"
                                }

                                LComboBox {
                                    id: sourceCombo
                                    objectName: "fieldSource_" + fieldCard.fieldKey
                                    visible: fieldCard.sourceOptions.length > 0
                                    enabled: !fieldCard.isLocked
                                    Layout.preferredWidth: Theme.space3xl * 3 + Theme.spaceXl
                                    model: fieldCard.sourceOptions
                                    textRole: "label"
                                    valueRole: "value"
                                    currentIndex: {
                                        for (var i = 0; i < fieldCard.sourceOptions.length; ++i) {
                                            if (String(fieldCard.sourceOptions[i].value || "") === fieldCard.selectedSrc)
                                                return i
                                        }
                                        return 0
                                    }
                                    onActivated: function(idx) {
                                        if (idx >= 0 && idx < fieldCard.sourceOptions.length)
                                            GameDetail.setFieldSource(fieldCard.fieldKey, String(fieldCard.sourceOptions[idx].value || ""))
                                    }
                                }

                                LIconButton {
                                    id: fieldLockBtn
                                    objectName: "fieldLock_" + fieldCard.fieldKey
                                    iconName: fieldCard.isLocked ? "lock" : "lock-open"
                                    tooltipText: fieldCard.isLocked
                                        ? qsTr("Unlock field to restore source data")
                                        : qsTr("Lock current value")
                                    contentItem: Item {
                                        LIcon {
                                            anchors.centerIn: parent
                                            name: fieldLockBtn.iconName
                                            size: fieldLockBtn.iconSize
                                            color: fieldCard.isLocked
                                                ? Theme.accent
                                                : (fieldLockBtn.hovered ? Theme.label : Theme.secondaryLabel)
                                        }
                                    }
                                    onClicked: GameDetail.setFieldLocked(fieldCard.fieldKey, !fieldCard.isLocked)
                                }
                            }

                            // 文本 / 日期控件
                            LTextField {
                                id: editText
                                objectName: "fieldInput_" + fieldCard.fieldKey
                                Layout.fillWidth: true
                                visible: fieldCard.ctrlType === "text" || fieldCard.ctrlType === "date"
                                clearable: false
                                placeholderText: {
                                    if (fieldCard.ctrlType === "date")
                                        return "YYYY / YYYY-MM / YYYY-MM-DD"
                                    if (fieldCard.fieldKey === "developers" || fieldCard.fieldKey === "tags")
                                        return qsTr("Comma separated")
                                    return ""
                                }
                                onTextEdited: GameDetail.setFieldValue(fieldCard.fieldKey, text)
                            }

                            // 简介多行编辑
                            LTextArea {
                                id: editArea
                                objectName: "fieldInput_" + fieldCard.fieldKey
                                property bool _syncing: false
                                Layout.fillWidth: true
                                Layout.preferredHeight: Theme.space3xl * 3
                                visible: fieldCard.ctrlType === "textarea"
                                onTextChanged: {
                                    if (!editArea._syncing)
                                        GameDetail.setFieldValue(fieldCard.fieldKey, text)
                                }
                            }

                            // 预计时长步进
                            LSpinBox {
                                id: editSpin
                                objectName: "fieldInput_" + fieldCard.fieldKey
                                visible: fieldCard.ctrlType === "spinbox"
                                from: 0
                                to: 99999
                                editable: true
                                suffix: qsTr("min")
                                onValueModified: GameDetail.setFieldValue(fieldCard.fieldKey, value)
                            }

                            // 封面 / 横幅图片预览与选择
                            RowLayout {
                                Layout.fillWidth: true
                                visible: fieldCard.ctrlType === "image"
                                spacing: Theme.spaceMd

                                Rectangle {
                                    Layout.preferredWidth: fieldCard.fieldKey === "banner" ? 136 : 56
                                    Layout.preferredHeight: fieldCard.fieldKey === "banner" ? 64 : 78
                                    radius: Theme.radiusSmall
                                    color: Theme.secondaryFill
                                    border.width: Theme.borderWidth
                                    border.color: Theme.separator

                                    LIcon {
                                        anchors.centerIn: parent
                                        visible: imgPreview.status !== Image.Ready
                                        name: "image"
                                        size: Theme.iconMd
                                        color: Theme.tertiaryLabel
                                    }

                                    LRoundedImage {
                                        id: imgPreview
                                        anchors.fill: parent
                                        source: fieldCard.previewUrl
                                        radius: Theme.radiusSmall
                                        fillMode: Image.PreserveAspectCrop
                                        asynchronous: true
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: Theme.spaceXs

                                    LButton {
                                        objectName: "fieldPickImage_" + fieldCard.fieldKey
                                        variant: "bordered"
                                        iconName: "folder"
                                        text: qsTr("Choose Image...")
                                        onClicked: {
                                            root._pickingImageField = fieldCard.fieldKey
                                            imageFileDialog.open()
                                        }
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        visible: String(fieldCard.fieldData.value || "") !== ""
                                        text: String(fieldCard.fieldData.value || "")
                                        textFormat: Text.PlainText
                                        font: Theme.footnote
                                        color: Theme.secondaryLabel
                                        elide: Text.ElideMiddle
                                    }
                                }
                            }

                            Text {
                                objectName: "fieldError_" + fieldCard.fieldKey
                                Layout.fillWidth: true
                                visible: fieldCard.errText !== ""
                                text: fieldCard.errText
                                font: Theme.footnote
                                color: Theme.danger
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }
            }
        }
    }

    // 替换封面开关（封面锁定时禁用）
    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.spaceSm

        LSwitch {
            id: replaceCoverSwitch
            objectName: "matchReplaceCoverSwitch"
            enabled: !GameDetail.matchCoverLocked
            checked: !GameDetail.matchCoverLocked && GameDetail.matchReplaceCover
            onToggled: GameDetail.setMatchReplaceCover(checked)
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceXs / 2

            Text {
                text: qsTr("Replace cover image")
                font: Theme.body
                color: GameDetail.matchCoverLocked ? Theme.secondaryLabel : Theme.label
            }

            Text {
                text: GameDetail.matchCoverLocked
                    ? qsTr("Disabled while cover is locked.")
                    : qsTr("When enabled, download and overwrite the current vertical cover.")
                font: Theme.footnote
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }
        }
    }

    Text {
        objectName: "matchSubmitErrorText"
        Layout.fillWidth: true
        visible: GameDetail.matchSubmitError !== ""
        text: GameDetail.matchSubmitError
        font: Theme.footnote
        color: Theme.danger
        wrapMode: Text.WordWrap
    }

    FileDialog {
        id: imageFileDialog
        title: qsTr("Select Image")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif)"), qsTr("All Files (*)")]
        onAccepted: {
            if (root._pickingImageField !== "")
                GameDetail.pickLocalImage(root._pickingImageField, selectedFile.toString())
        }
    }

    footerData: [
        Item { Layout.fillWidth: true },
        LButton {
            objectName: "matchCancelButton"
            variant: "bordered"
            text: qsTr("Cancel")
            onClicked: root.close()
        },
        LButton {
            objectName: "matchSubmitButton"
            variant: "prominent"
            text: GameDetail.matchWillFetch ? qsTr("Apply & Fetch") : qsTr("Save")
            onClicked: {
                if (GameDetail.submitMatch())
                    root.close()
            }
        }
    ]
}
