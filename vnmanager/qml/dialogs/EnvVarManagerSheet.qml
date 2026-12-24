import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 环境变量管理面板：筛选、可编辑行（名称/键/值/类型/全局）及上移下移重排
LSheet {
    id: root
    objectName: "envVarManagerSheet"

    // 与 EnvVarManager.owner 一致的面板才响应打开请求；单窗口模式下可开启 matchAnyOwner
    property string owner: ""
    property bool matchAnyOwner: false

    title: qsTr("Manage Environment Variables")
    // 窄窗口（如设置窗口）内不超出父级宽度
    sheetWidth: Math.min(Theme.space3xl * 27, parent ? parent.width - Theme.space2xl * 2 : Theme.space3xl * 27)

    onClosed: {
        if (EnvVarManager.opened)
            EnvVarManager.close()
    }

    Connections {
        target: EnvVarManager

        function onOpenedChanged() {
            if (EnvVarManager.opened && !root.opened && (root.matchAnyOwner || EnvVarManager.owner === root.owner))
                root.open()
            else if (!EnvVarManager.opened && root.opened)
                root.close()
        }

        function onFilterTextChanged() {
            if (filterField.text !== EnvVarManager.filterText)
                filterField.text = EnvVarManager.filterText
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.spaceSm

        Text {
            text: qsTr("Filter:")
            font: Theme.body
            color: Theme.label
        }

        LTextField {
            id: filterField
            objectName: "envVarFilterField"
            Layout.preferredWidth: Theme.space3xl * 8
            leadingIcon: "search"
            placeholderText: qsTr("Filter...")
            onTextEdited: EnvVarManager.filterText = text
            onTextChanged: {
                if (text === "" && EnvVarManager.filterText !== "")
                    EnvVarManager.filterText = ""
            }
        }

        Item { Layout.fillWidth: true }
    }

    // 表头
    RowLayout {
        Layout.fillWidth: true
        Layout.leftMargin: Theme.spaceSm
        Layout.rightMargin: Theme.spaceSm
        spacing: Theme.spaceSm

        Text {
            Layout.fillWidth: true
            Layout.preferredWidth: Theme.space3xl * 5
            text: qsTr("Name / Description")
            font: Theme.footnote
            color: Theme.secondaryLabel
        }
        Text {
            Layout.fillWidth: true
            Layout.preferredWidth: Theme.space3xl * 4
            text: qsTr("Key")
            font: Theme.footnote
            color: Theme.secondaryLabel
        }
        Text {
            Layout.fillWidth: true
            Layout.preferredWidth: Theme.space3xl * 3
            text: qsTr("Value")
            font: Theme.footnote
            color: Theme.secondaryLabel
        }
        Text {
            Layout.preferredWidth: Theme.space3xl * 3 + Theme.spaceMd
            text: qsTr("Prefix Type")
            font: Theme.footnote
            color: Theme.secondaryLabel
        }
        Text {
            Layout.preferredWidth: Theme.space3xl * 2
            horizontalAlignment: Text.AlignHCenter
            text: qsTr("Global")
            font: Theme.footnote
            color: Theme.secondaryLabel
        }
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.space3xl * 9
        radius: Theme.radiusCard
        color: Theme.secondaryFill
        border.width: Theme.borderWidth
        border.color: Theme.separator

        ListView {
            id: envListView
            // 避免隐形高亮项空转重绘
            highlightResizeDuration: 0
            objectName: "envVarListView"
            anchors.fill: parent
            anchors.margins: Theme.spaceXs
            clip: true
            spacing: Theme.spaceXs
            model: EnvVarManager.rows
            ScrollBar.vertical: LScrollBar {}

            delegate: Item {
                id: rowItem
                required property var modelData
                required property int index

                readonly property bool rowVisible: Boolean(modelData.visible)
                readonly property bool rowSelected: EnvVarManager.selectedIndex === index
                readonly property var rowState: EnvVarManager.rowStates[index] || modelData

                width: ListView.view.width
                height: rowVisible ? (Theme.controlHeightMd + Theme.spaceXs * 2) : 0
                visible: rowVisible

                Rectangle {
                    anchors.fill: parent
                    radius: Theme.radiusSmall
                    color: rowItem.rowSelected ? Theme.accentSubtle : Qt.rgba(0, 0, 0, 0)
                    border.width: rowItem.rowSelected ? Theme.borderWidth : 0
                    border.color: Theme.accent
                }

                MouseArea {
                    anchors.fill: parent
                    z: 0
                    onPressed: function(mouse) {
                        EnvVarManager.selectedIndex = rowItem.index
                        mouse.accepted = false
                    }
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.spaceXs
                    anchors.rightMargin: Theme.spaceXs
                    spacing: Theme.spaceSm
                    z: 1

                    LTextField {
                        id: nameInput
                        Layout.fillWidth: true
                        Layout.preferredWidth: Theme.space3xl * 5
                        clearable: false
                        text: String(rowItem.modelData.name || "")
                        onActiveFocusChanged: if (activeFocus) EnvVarManager.selectedIndex = rowItem.index
                        onEditingFinished: EnvVarManager.setField(rowItem.index, "name", text)
                    }

                    LTextField {
                        id: keyInput
                        Layout.fillWidth: true
                        Layout.preferredWidth: Theme.space3xl * 4
                        clearable: false
                        text: String(rowItem.modelData.key || "")
                        onActiveFocusChanged: if (activeFocus) EnvVarManager.selectedIndex = rowItem.index
                        onEditingFinished: EnvVarManager.setField(rowItem.index, "key", text)
                    }

                    LTextField {
                        id: valueInput
                        Layout.fillWidth: true
                        Layout.preferredWidth: Theme.space3xl * 3
                        clearable: false
                        text: String(rowItem.rowState.value || "")
                        onActiveFocusChanged: if (activeFocus) EnvVarManager.selectedIndex = rowItem.index
                        onEditingFinished: EnvVarManager.setField(rowItem.index, "value", text)
                    }

                    LComboBox {
                        id: typeCombo
                        sourceItem: root.sourceItem
                        Layout.preferredWidth: Theme.space3xl * 3 + Theme.spaceMd
                        model: ["both", "proton", "wine"]
                        currentIndex: {
                            var idx = model.indexOf(String(rowItem.rowState.req || "both"))
                            return idx >= 0 ? idx : 0
                        }
                        onActivated: function(idx) {
                            EnvVarManager.selectedIndex = rowItem.index
                            EnvVarManager.setField(rowItem.index, "req", model[idx])
                        }
                    }

                    Item {
                        Layout.preferredWidth: Theme.space3xl * 2
                        Layout.fillHeight: true

                        LCheckBox {
                            id: globalCheck
                            anchors.centerIn: parent
                            checked: Boolean(rowItem.rowState.global)
                            onToggled: {
                                EnvVarManager.selectedIndex = rowItem.index
                                EnvVarManager.setField(rowItem.index, "global", checked)
                            }
                        }

                        LToolTip {
                            visible: globalCheck.hovered
                            sourceItem: root.sourceItem
                            text: qsTr(
                                "These environment variables will be automatically selected when adding a new game.\n" +
                                "They will also be automatically applied from the 'Run in Prefix' dialog."
                            )
                        }
                    }
                }
            }
        }
    }

    footerData: [
        LButton {
            objectName: "addEnvVarButton"
            variant: "bordered"
            iconName: "plus"
            text: qsTr("Add Variable")
            onClicked: EnvVarManager.addRow()
        },
        LButton {
            objectName: "removeEnvVarButton"
            variant: "bordered"
            text: qsTr("Remove Selected")
            enabled: EnvVarManager.selectedIndex >= 0
            onClicked: EnvVarManager.removeSelected()
        },
        LIconButton {
            objectName: "moveUpEnvVarButton"
            iconName: "chevron-down"
            iconRotation: 180
            enabled: EnvVarManager.canMoveUp
            tooltipText: qsTr("Move Up")
            onClicked: EnvVarManager.moveUp()
        },
        LIconButton {
            objectName: "moveDownEnvVarButton"
            iconName: "chevron-down"
            enabled: EnvVarManager.canMoveDown
            tooltipText: qsTr("Move Down")
            onClicked: EnvVarManager.moveDown()
        },
        Item { Layout.fillWidth: true },
        LButton {
            objectName: "cancelEnvVarButton"
            variant: "bordered"
            text: qsTr("Cancel")
            onClicked: EnvVarManager.close()
        },
        LButton {
            id: saveEnvBtn
            objectName: "saveEnvVarButton"
            variant: "prominent"
            text: qsTr("Save")
            onClicked: {
                saveEnvBtn.forceActiveFocus()
                EnvVarManager.accept()
            }
        }
    ]
}
