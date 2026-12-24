import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 全局 Prefix 创建与编辑弹窗：名称、路径预览、选项及 Codecs / Winetricks 队列提交
LSheet {
    id: root
    objectName: "prefixEditorSheet"

    title: PrefixEditor.mode === "create"
        ? qsTr("Create New Prefix")
        : qsTr("Edit Prefix: %1").arg(PrefixEditor.name)
    sheetWidth: Theme.space3xl * 18

    function _syncInputs() {
        if (nameField.text !== PrefixEditor.name)
            nameField.text = PrefixEditor.name
        if (extraTricksField.text !== PrefixEditor.extraTricks)
            extraTricksField.text = PrefixEditor.extraTricks
        if (runnerCombo.currentIndex !== PrefixEditor.runnerIndex)
            runnerCombo.currentIndex = PrefixEditor.runnerIndex
        if (presetCombo.currentIndex !== PrefixEditor.presetIndex)
            presetCombo.currentIndex = PrefixEditor.presetIndex
    }

    onClosed: {
        if (PrefixEditor.visible)
            PrefixEditor.cancel()
    }

    Component.onCompleted: _syncInputs()

    Connections {
        target: PrefixEditor

        function onVisibleChanged() {
            root._syncInputs()
            if (PrefixEditor.visible && !root.opened)
                root.open()
            else if (!PrefixEditor.visible && root.opened)
                root.close()
        }

        function onNameChanged() {
            if (nameField.text !== PrefixEditor.name)
                nameField.text = PrefixEditor.name
        }

        function onExtraTricksChanged() {
            if (extraTricksField.text !== PrefixEditor.extraTricks)
                extraTricksField.text = PrefixEditor.extraTricks
        }

        function onRunnerIndexChanged() {
            if (runnerCombo.currentIndex !== PrefixEditor.runnerIndex)
                runnerCombo.currentIndex = PrefixEditor.runnerIndex
        }

        function onPresetIndexChanged() {
            if (presetCombo.currentIndex !== PrefixEditor.presetIndex)
                presetCombo.currentIndex = PrefixEditor.presetIndex
        }
    }

    Flickable {
        id: scrollArea
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(Theme.space3xl * 15, formCol.implicitHeight)
        clip: true
        contentWidth: width
        contentHeight: formCol.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: LScrollBar {}

        ColumnLayout {
            id: formCol
            width: scrollArea.width
            spacing: Theme.spaceLg

            Rectangle {
                Layout.fillWidth: true
                visible: PrefixEditor.errorText !== ""
                implicitHeight: errLabel.implicitHeight + Theme.spaceSm * 2
                radius: Theme.radiusControl
                color: Theme.dangerSubtle

                Text {
                    id: errLabel
                    objectName: "prefixEditorErrorText"
                    anchors.fill: parent
                    anchors.margins: Theme.spaceSm
                    text: PrefixEditor.errorText
                    font: Theme.callout
                    color: Theme.danger
                    wrapMode: Text.WordWrap
                }
            }

            LFormSection {
                Layout.fillWidth: true
                title: qsTr("Basic")

                LFormRow {
                    visible: PrefixEditor.mode === "create"
                    label: qsTr("Preset:")
                    LComboBox {
                        id: presetCombo
                        objectName: "prefixPresetCombo"
                        Layout.preferredWidth: Theme.space3xl * 10
                        sourceItem: root.sourceItem
                        model: PrefixEditor.presetOptions
                        onActivated: function(idx) {
                            PrefixEditor.presetIndex = idx
                        }
                    }
                }

                LFormRow {
                    label: qsTr("Name:")
                    LTextField {
                        id: nameField
                        objectName: "prefixNameField"
                        Layout.preferredWidth: Theme.space3xl * 10
                        onTextEdited: PrefixEditor.name = text
                        onTextChanged: {
                            if (text === "" && PrefixEditor.name !== "")
                                PrefixEditor.name = ""
                        }
                    }
                }

                LFormRow {
                    label: qsTr("Path:")
                    Text {
                        Layout.maximumWidth: Theme.space3xl * 10
                        text: PrefixEditor.pathPreview
                        font: Theme.callout
                        color: Theme.secondaryLabel
                        wrapMode: Text.WrapAnywhere
                    }
                }

                LFormRow {
                    label: qsTr("Runner:")
                    LComboBox {
                        id: runnerCombo
                        objectName: "prefixRunnerCombo"
                        Layout.preferredWidth: Theme.space3xl * 10
                        sourceItem: root.sourceItem
                        model: PrefixEditor.runnerOptions
                        onActivated: function(idx) {
                            PrefixEditor.runnerIndex = idx
                        }
                    }
                }

                LFormRow {
                    visible: PrefixEditor.mode === "edit"
                    label: qsTr("Type:")
                    Text {
                        text: PrefixEditor.typeLabel
                        font: Theme.callout
                        color: Theme.secondaryLabel
                    }
                }

                LFormRow {
                    visible: PrefixEditor.mode === "edit"
                    label: qsTr("Last Updated:")
                    Text {
                        text: PrefixEditor.updateDate
                        font: Theme.callout
                        color: Theme.secondaryLabel
                    }
                }
            }

            Rectangle {
                objectName: "runnerDowngradeWarning"
                Layout.fillWidth: true
                visible: PrefixEditor.runnerDowngradeWarning !== ""
                implicitHeight: warnLabel.implicitHeight + Theme.spaceSm * 2
                radius: Theme.radiusControl
                color: Theme.warningSubtle

                Text {
                    id: warnLabel
                    anchors.fill: parent
                    anchors.margins: Theme.spaceSm
                    text: PrefixEditor.runnerDowngradeWarning
                    font: Theme.callout
                    color: Theme.warning
                    wrapMode: Text.WordWrap
                }
            }

            LFormSection {
                Layout.fillWidth: true
                title: qsTr("Options")

                LFormRow {
                    label: PrefixEditor.mode === "edit" && PrefixEditor.fontsConfigured
                        ? qsTr("Reapply font configuration")
                        : qsTr("Configure Chinese and Japanese fonts")
                    description: !PrefixEditor.hasFontFolder
                        ? qsTr("No font folder configured in Settings; system CJK fonts will be mapped only.")
                        : ""

                    LCheckBox {
                        objectName: "prefixFontsCheckBox"
                        checked: PrefixEditor.fontsChecked
                        onToggled: PrefixEditor.fontsChecked = checked
                    }
                }

                LFormRow {
                    label: qsTr("Automatically Scale DPI based on monitor resolution")

                    LCheckBox {
                        objectName: "prefixDpiCheckBox"
                        checked: PrefixEditor.dpi
                        onToggled: PrefixEditor.dpi = checked
                    }
                }

                LFormRow {
                    label: qsTr("Enable Wayland driver (Do not recommended)")

                    LCheckBox {
                        objectName: "prefixWaylandCheckBox"
                        checked: PrefixEditor.wayland
                        onToggled: PrefixEditor.wayland = checked
                    }
                }

                LFormRow {
                    visible: PrefixEditor.threetwopVisible
                    label: PrefixEditor.mode === "create"
                        ? qsTr("Make 32 bit prefix")
                        : qsTr("32 bit prefix")

                    LCheckBox {
                        objectName: "prefix32BitCheckBox"
                        checked: PrefixEditor.threetwop
                        enabled: !PrefixEditor.threetwopLocked
                        onToggled: PrefixEditor.threetwop = checked
                    }
                }
            }

            Rectangle {
                objectName: "prefixLocaleWarning"
                Layout.fillWidth: true
                visible: PrefixEditor.localeWarning !== ""
                implicitHeight: localeWarnLabel.implicitHeight + Theme.spaceSm * 2
                radius: Theme.radiusControl
                color: Theme.warningSubtle

                Text {
                    id: localeWarnLabel
                    anchors.fill: parent
                    anchors.margins: Theme.spaceSm
                    text: PrefixEditor.localeWarning
                    font: Theme.callout
                    color: Theme.warning
                    wrapMode: Text.WordWrap
                }
            }

            LFormSection {
                Layout.fillWidth: true
                title: qsTr("Environment Variables")

                Repeater {
                    model: PrefixEditor.envVars
                    delegate: LFormRow {
                        required property var modelData
                        label: String(modelData.label || "")
                        description: String(modelData.tooltip || "")
                        LCheckBox {
                            checked: Boolean(PrefixEditor.envVarStates[String(modelData.id || "")])
                            onToggled: PrefixEditor.toggleEnvVar(String(modelData.id || ""))
                        }
                    }
                }

                LFormRow {
                    objectName: "prefixManageEnvVarsRow"
                    label: qsTr("Manage Environment Variables")
                    navigable: true
                    onClicked: PrefixEditor.openEnvVarManager()
                }
            }

            // Codecs 两列可选区
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                Text {
                    leftPadding: Theme.spaceMd
                    text: qsTr("Codecs")
                    font: Theme.footnote
                    color: Theme.secondaryLabel
                }

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: Math.min(Theme.space3xl * 4, Math.max(Theme.controlHeightLg, codecsGrid.implicitHeight + Theme.spaceMd * 2))
                    radius: Theme.radiusCard
                    color: Theme.secondaryFill

                    Flickable {
                        anchors.fill: parent
                        anchors.margins: Theme.spaceMd
                        clip: true
                        contentWidth: width
                        contentHeight: codecsGrid.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: LScrollBar {}

                        GridLayout {
                            id: codecsGrid
                            width: parent.width
                            columns: 2
                            columnSpacing: Theme.spaceMd
                            rowSpacing: Theme.spaceXs

                            Repeater {
                                model: PrefixEditor.codecs

                                delegate: LCheckBox {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    text: String(modelData.id)
                                    checked: Boolean(PrefixEditor.codecStates[String(modelData.id)])
                                    enabled: !Boolean(modelData.locked)
                                    onToggled: PrefixEditor.toggleCodec(String(modelData.id))
                                }
                            }
                        }
                    }
                }
            }

            // Winetricks 两列可选区与自定义输入
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                Text {
                    leftPadding: Theme.spaceMd
                    text: qsTr("Winetricks")
                    font: Theme.footnote
                    color: Theme.secondaryLabel
                }

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: Math.min(
                        Theme.space3xl * 6 + Theme.spaceLg,
                        tricksFlick.implicitHeight + customTrickCol.implicitHeight + Theme.spaceMd * 3
                    )
                    radius: Theme.radiusCard
                    color: Theme.secondaryFill

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: Theme.spaceMd
                        spacing: Theme.spaceMd

                        Flickable {
                            id: tricksFlick
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            implicitHeight: Math.min(Theme.space3xl * 4, tricksGrid.implicitHeight)
                            clip: true
                            contentWidth: width
                            contentHeight: tricksGrid.implicitHeight
                            boundsBehavior: Flickable.StopAtBounds
                            ScrollBar.vertical: LScrollBar {}

                            GridLayout {
                                id: tricksGrid
                                width: parent.width
                                columns: 2
                                columnSpacing: Theme.spaceMd
                                rowSpacing: Theme.spaceXs

                                Repeater {
                                    model: PrefixEditor.winetricks

                                    delegate: LCheckBox {
                                        required property var modelData
                                        Layout.fillWidth: true
                                        text: String(modelData.id)
                                        checked: Boolean(PrefixEditor.winetrickStates[String(modelData.id)])
                                        enabled: !Boolean(modelData.locked)
                                        onToggled: PrefixEditor.toggleTrick(String(modelData.id))
                                    }
                                }
                            }
                        }

                        ColumnLayout {
                            id: customTrickCol
                            Layout.fillWidth: true
                            spacing: Theme.spaceXs

                            Text {
                                text: qsTr("Custom Winetricks:")
                                font: Theme.callout
                                color: Theme.secondaryLabel
                            }

                            LTextField {
                                id: extraTricksField
                                objectName: "prefixExtraTricksField"
                                Layout.fillWidth: true
                                placeholderText: qsTr("vcrun2015 dotnet45")
                                onTextEdited: PrefixEditor.extraTricks = text
                                onTextChanged: {
                                    if (text === "" && PrefixEditor.extraTricks !== "")
                                        PrefixEditor.extraTricks = ""
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    footerData: [
        Item { Layout.fillWidth: true },
        LButton {
            objectName: "cancelPrefixEditorButton"
            variant: "bordered"
            text: qsTr("Cancel")
            onClicked: PrefixEditor.cancel()
        },
        LButton {
            objectName: "submitPrefixEditorButton"
            variant: "prominent"
            enabled: PrefixEditor.canSubmit
            text: PrefixEditor.mode === "create" ? qsTr("Create Prefix") : qsTr("Save")
            onClicked: PrefixEditor.submit()
        }
    ]
}
