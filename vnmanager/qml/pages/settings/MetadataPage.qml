import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 元数据设置页：数据源开关、请求超时、Bangumi Token 与各字段优先级排序
SettingsPageBase {
    id: root
    objectName: "metadataSettingsPage"

    LFormSection {
        width: parent.width
        title: qsTr("Metadata Sources")

        LFormRow {
            label: "VNDB"
            description: qsTr("Query visual novel metadata and covers from vndb.org")
            LSwitch {
                objectName: "metadataVndbSwitch"
                checked: MetadataSettings.vndbEnabled
                onToggled: MetadataSettings.vndbEnabled = checked
            }
        }

        LFormRow {
            label: "Bangumi"
            description: qsTr("Query Chinese titles, summaries, ratings and tags from api.bgm.tv")
            LSwitch {
                objectName: "metadataBangumiSwitch"
                checked: MetadataSettings.bangumiEnabled
                onToggled: MetadataSettings.bangumiEnabled = checked
            }
        }

        LFormRow {
            label: qsTr("Ymgal")
            description: qsTr("Query Chinese visual novel metadata and developers from ymgal.games")
            LSwitch {
                objectName: "metadataYmgalSwitch"
                checked: MetadataSettings.ymgalEnabled
                onToggled: MetadataSettings.ymgalEnabled = checked
            }
        }
    }

    LFormSection {
        width: parent.width
        title: qsTr("Request & Authentication")

        LFormRow {
            label: qsTr("Total timeout")
            description: qsTr("Maximum wait time per metadata fetch; slower sources are dropped")
            LSpinBox {
                objectName: "metadataTimeoutSpinBox"
                from: 1
                to: 120
                value: MetadataSettings.timeoutSeconds
                suffix: qsTr("s")
                onValueModified: MetadataSettings.timeoutSeconds = value
            }
        }

        LFormRow {
            label: qsTr("Bangumi Token (Optional)")
            description: qsTr("Optional personal access token for Bangumi API requests")
            SecretField {
                fieldObjectName: "bangumiTokenField"
                text: MetadataSettings.bangumiToken
                placeholderText: qsTr("Enter Bangumi access token...")
                onCommitted: function(value) { MetadataSettings.bangumiToken = value }
            }
        }
    }

    LFormSection {
        width: parent.width
        title: qsTr("Field Priorities")

        Repeater {
            model: MetadataSettings.fieldPriorities

            delegate: LFormRow {
                id: fieldRow
                required property var modelData

                label: fieldRow.modelData.label
                description: qsTr("Order of preference when merging from multiple sources")

                RowLayout {
                    spacing: Theme.spaceXs

                    Repeater {
                        model: fieldRow.modelData.order

                        delegate: RowLayout {
                            id: sourceItem
                            required property string modelData
                            required property int index

                            spacing: Theme.spaceXs / 2

                            LIconButton {
                                visible: sourceItem.index > 0
                                iconName: "chevron-left"
                                tooltipText: qsTr("Move left (higher priority)")
                                onClicked: MetadataSettings.moveSourcePriority(
                                    fieldRow.modelData.field,
                                    sourceItem.modelData,
                                    -1
                                )
                            }

                            LBadge {
                                text: MetadataSettings.sourceLabel(sourceItem.modelData)
                            }
                        }
                    }
                }
            }
        }

        LFormRow {
            label: qsTr("Reset field priorities")
            LButton {
                objectName: "resetMetadataPrioritiesButton"
                variant: "bordered"
                text: qsTr("Reset")
                onClicked: MetadataSettings.resetPriorities()
            }
        }
    }
}
