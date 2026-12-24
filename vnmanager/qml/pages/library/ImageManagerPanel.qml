import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 检查器二级面板：图片管理（VNDB / SteamGridDB 图库挑选，推入时抽屉加宽到 640，保留显式 Save / Cancel）
ColumnLayout {
    id: root
    objectName: "imageManagerPanel"

    readonly property var imagesVm: GameEditor.images
    property Item backdropSource: null
    property int tabIndex: 0

    spacing: Theme.spaceMd

    function _syncQueries() {
        if (vndbSearchField.text !== imagesVm.vndbQuery)
            vndbSearchField.text = imagesVm.vndbQuery
        if (sgdbSearchField.text !== imagesVm.sgdbQuery)
            sgdbSearchField.text = imagesVm.sgdbQuery
    }

    Component.onCompleted: _syncQueries()

    Connections {
        target: root.imagesVm

        function onQueriesChanged() {
            root._syncQueries()
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.spaceXs

        LIconButton {
            objectName: "imagesBackButton"
            iconName: "chevron-left"
            tooltipText: qsTr("Back")
            onClicked: GameEditor.closeSubpage()
        }

        Text {
            Layout.fillWidth: true
            text: qsTr("Manage Images")
            font: Theme.title3
            color: Theme.label
            elide: Text.ElideRight
        }
    }

    Text {
        Layout.fillWidth: true
        text: qsTr("Choose one vertical cover and one horizontal layout. Changes are saved when you press Save.")
        font: Theme.footnote
        color: Theme.secondaryLabel
        wrapMode: Text.WordWrap
    }

    // 已选图片预览区
    Rectangle {
        Layout.fillWidth: true
        implicitHeight: previewRow.implicitHeight + Theme.spaceMd * 2
        radius: Theme.radiusCard
        color: Theme.secondaryFill

        RowLayout {
            id: previewRow
            anchors.fill: parent
            anchors.margins: Theme.spaceMd
            spacing: Theme.spaceLg

            ColumnLayout {
                spacing: Theme.spaceXs
                Text {
                    Layout.alignment: Qt.AlignHCenter
                    text: qsTr("Vertical cover")
                    font: Theme.footnote
                    color: Theme.secondaryLabel
                }
                Rectangle {
                    width: 76
                    height: 98
                    radius: Theme.radiusSmall
                    color: Theme.contentBackground
                    border.width: Theme.borderWidth
                    border.color: Theme.separator
                    clip: true

                    Text {
                        anchors.centerIn: parent
                        visible: coverPreviewImg.status !== Image.Ready
                        text: qsTr("None")
                        font: Theme.footnote
                        color: Theme.tertiaryLabel
                    }

                    Image {
                        id: coverPreviewImg
                        anchors.fill: parent
                        source: root.imagesVm.coverPreviewUrl
                        fillMode: Image.PreserveAspectFit
                        asynchronous: true
                        sourceSize: Qt.size(152, 196)
                        visible: status === Image.Ready
                    }
                }
                LButton {
                    Layout.alignment: Qt.AlignHCenter
                    variant: "bordered"
                    text: qsTr("Remove")
                    onClicked: root.imagesVm.clearRole(1)
                }
            }

            ColumnLayout {
                spacing: Theme.spaceXs
                Text {
                    Layout.alignment: Qt.AlignHCenter
                    text: qsTr("Horizontal layout")
                    font: Theme.footnote
                    color: Theme.secondaryLabel
                }
                Rectangle {
                    width: 124
                    height: 98
                    radius: Theme.radiusSmall
                    color: Theme.contentBackground
                    border.width: Theme.borderWidth
                    border.color: Theme.separator
                    clip: true

                    Text {
                        anchors.centerIn: parent
                        visible: layoutPreviewImg.status !== Image.Ready
                        text: qsTr("None")
                        font: Theme.footnote
                        color: Theme.tertiaryLabel
                    }

                    Image {
                        id: layoutPreviewImg
                        anchors.fill: parent
                        source: root.imagesVm.layoutPreviewUrl
                        fillMode: Image.PreserveAspectFit
                        asynchronous: true
                        sourceSize: Qt.size(248, 196)
                        visible: status === Image.Ready
                    }
                }
                LButton {
                    Layout.alignment: Qt.AlignHCenter
                    variant: "bordered"
                    text: qsTr("Remove")
                    onClicked: root.imagesVm.clearRole(2)
                }
            }

            Item { Layout.fillWidth: true }

            LButton {
                Layout.alignment: Qt.AlignTop
                variant: "bordered"
                text: qsTr("Clear all")
                onClicked: root.imagesVm.clearAll()
            }
        }
    }

    LSegmented {
        id: sourceTabs
        objectName: "imageSourceTabs"
        Layout.alignment: Qt.AlignHCenter
        model: [qsTr("VNDB"), qsTr("SteamGridDB")]
        currentIndex: root.tabIndex
        onActivated: function(idx) {
            root.tabIndex = idx
        }
    }

    // VNDB 图库页
    CrossFade {
        Layout.fillWidth: true
        Layout.fillHeight: true
        currentIndex: root.tabIndex

        ColumnLayout {
            anchors.fill: parent
            spacing: Theme.spaceSm

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                LAutocompleteField {
                    id: vndbSearchField
                    objectName: "imageVndbSearchField"
                    sourceItem: root.backdropSource
                    Layout.fillWidth: true
                    model: root.imagesVm.vndbSuggestions.results
                    loading: root.imagesVm.vndbSuggestions.loading
                    placeholderText: qsTr("Game name or VNDB ID")
                    onTextEdited: function(txt) {
                        root.imagesVm.vndbQuery = txt
                        root.imagesVm.vndbSuggestions.textEdited(txt)
                    }
                    onAccepted: function(idx) {
                        root.imagesVm.selectVndbSuggestion(idx)
                    }
                }

                LButton {
                    objectName: "imageVndbSearchButton"
                    variant: "bordered"
                    text: qsTr("Search")
                    onClicked: {
                        vndbSearchField.inputField.forceActiveFocus()
                        root.imagesVm.vndbSuggestions.searchNow(vndbSearchField.text)
                    }
                }
            }

            Text {
                Layout.fillWidth: true
                visible: root.imagesVm.vndbStatus !== ""
                text: root.imagesVm.vndbStatus
                font: Theme.callout
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            GridView {
                id: vndbGrid
                objectName: "imageVndbGrid"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                readonly property int columns: Math.max(1, Math.floor(width / (Theme.space3xl * 5 + Theme.spaceLg)))
                cellWidth: Math.floor(width / columns)
                cellHeight: Theme.space3xl * 6 + Theme.spaceXl
                model: root.imagesVm.vndbImages
                ScrollBar.vertical: LScrollBar {}

                delegate: Item {
                    required property var modelData
                    width: vndbGrid.cellWidth
                    height: vndbGrid.cellHeight

                    LCard {
                        anchors.fill: parent
                        anchors.margins: Theme.spaceXs
                        padding: Theme.spaceSm

                        ColumnLayout {
                            anchors.fill: parent
                            spacing: Theme.spaceXs

                            Image {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                source: String(modelData.thumbUrl || "")
                                fillMode: Image.PreserveAspectFit
                                asynchronous: true
                                sourceSize: Qt.size(320, 300)
                            }

                            LComboBox {
                                sourceItem: root.backdropSource
                                Layout.fillWidth: true
                                model: [qsTr("None"), qsTr("Vertical cover"), qsTr("Horizontal layout")]
                                currentIndex: Number(modelData.role || 0)
                                onActivated: function(idx) {
                                    root.imagesVm.setRole(String(modelData.key), idx)
                                }
                            }
                        }
                    }
                }
            }
        }

        // SteamGridDB 图库页
        ColumnLayout {
            anchors.fill: parent
            spacing: Theme.spaceSm

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                LAutocompleteField {
                    id: sgdbSearchField
                    objectName: "imageSgdbSearchField"
                    sourceItem: root.backdropSource
                    Layout.fillWidth: true
                    model: root.imagesVm.sgdbSuggestions.results
                    loading: root.imagesVm.sgdbSuggestions.loading
                    placeholderText: qsTr("Game name")
                    onTextEdited: function(txt) {
                        root.imagesVm.sgdbQuery = txt
                        root.imagesVm.sgdbSuggestions.textEdited(txt)
                    }
                    onAccepted: function(idx) {
                        root.imagesVm.selectSgdbSuggestion(idx)
                    }
                }

                LButton {
                    objectName: "imageSgdbSearchButton"
                    variant: "bordered"
                    text: qsTr("Search")
                    onClicked: {
                        sgdbSearchField.inputField.forceActiveFocus()
                        root.imagesVm.sgdbSuggestions.searchNow(sgdbSearchField.text)
                    }
                }
            }

            Text {
                Layout.fillWidth: true
                visible: root.imagesVm.sgdbStatus !== ""
                text: root.imagesVm.sgdbStatus
                font: Theme.callout
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            GridView {
                id: sgdbGrid
                objectName: "imageSgdbGrid"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                readonly property int columns: Math.max(1, Math.floor(width / (Theme.space3xl * 5 + Theme.spaceLg)))
                cellWidth: Math.floor(width / columns)
                cellHeight: Theme.space3xl * 7 + Theme.spaceMd
                model: root.imagesVm.sgdbImages
                ScrollBar.vertical: LScrollBar {}

                delegate: Item {
                    required property var modelData
                    width: sgdbGrid.cellWidth
                    height: sgdbGrid.cellHeight

                    LCard {
                        anchors.fill: parent
                        anchors.margins: Theme.spaceXs
                        padding: Theme.spaceSm

                        ColumnLayout {
                            anchors.fill: parent
                            spacing: Theme.spaceXs

                            Image {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                source: String(modelData.thumbUrl || "")
                                fillMode: Image.PreserveAspectFit
                                asynchronous: true
                                sourceSize: Qt.size(320, 300)
                            }

                            Text {
                                Layout.fillWidth: true
                                visible: String(modelData.meta || "") !== ""
                                text: String(modelData.meta || "")
                                font: Theme.footnote
                                color: Theme.secondaryLabel
                                horizontalAlignment: Text.AlignHCenter
                                elide: Text.ElideRight
                            }

                            LComboBox {
                                sourceItem: root.backdropSource
                                Layout.fillWidth: true
                                model: [qsTr("None"), qsTr("Vertical cover"), qsTr("Horizontal layout")]
                                currentIndex: Number(modelData.role || 0)
                                onActivated: function(idx) {
                                    root.imagesVm.setRole(String(modelData.key), idx)
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.spaceSm

        Item { Layout.fillWidth: true }

        LButton {
            objectName: "cancelImagesButton"
            variant: "bordered"
            text: qsTr("Cancel")
            onClicked: GameEditor.closeSubpage()
        }

        LButton {
            objectName: "saveImagesButton"
            variant: "prominent"
            text: qsTr("Save")
            onClicked: {
                if (root.imagesVm.save())
                    GameEditor.closeSubpage()
            }
        }
    }
}
