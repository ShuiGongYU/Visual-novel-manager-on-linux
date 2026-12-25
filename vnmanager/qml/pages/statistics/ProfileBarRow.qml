import QtQuick
import QtQuick.Effects
import QtQuick.Layouts
import theme 1.0
import components 1.0

// 通用画像条形行：支持敏感标签强模糊且不泄露名称，鼠标与键盘均可触发
Item {
    id: root

    property string name: ""
    property string valueText: ""
    property real ratio: 0.0
    property bool hidden: false
    property Item backdropSource: null
    // 同一列表取同一宽度，条形右端才能对齐
    property int valueWidth: Theme.statsBarValueWidth
    readonly property string hiddenHint: qsTr("Hidden tag, click to reveal")

    signal activated()

    // 抵消内侧留白，让文字与卡片标题左右对齐
    Layout.leftMargin: -Theme.spaceXs
    Layout.rightMargin: -Theme.spaceXs
    implicitHeight: Theme.controlHeightMd
    activeFocusOnTab: root.enabled
    Accessible.role: Accessible.Button
    Accessible.name: root.hidden ? root.hiddenHint : (root.name + " " + root.valueText)

    Keys.onReturnPressed: root.activated()
    Keys.onEnterPressed: root.activated()
    Keys.onSpacePressed: root.activated()

    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusControl
        color: rowMouse.pressed
            ? Theme.pressedFill
            : (rowMouse.containsMouse ? Theme.hoverFill : "transparent")
        border.width: root.activeFocus ? Theme.focusRingWidth : 0
        border.color: Theme.focusRing

        Behavior on color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
        }
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceXs
        anchors.rightMargin: Theme.spaceXs
        spacing: Theme.spaceMd

        Item {
            id: labelSlot
            Layout.preferredWidth: Theme.statsBarLabelWidth
            Layout.fillHeight: true

            Text {
                id: labelText
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: root.name
                font: Theme.body
                color: Theme.label
                elide: Text.ElideRight
                visible: !root.hidden
            }

            // 模糊真实文字仍能认出字形，改为模糊等长的占位字块
            Row {
                id: maskBlocks
                visible: false
                height: Theme.spaceMd
                spacing: Theme.statsTagMaskGap

                Repeater {
                    model: root.hidden
                        ? Math.max(2, Math.round(labelText.contentWidth / (Theme.statsTagMaskWidth + Theme.statsTagMaskGap)))
                        : 0
                    Rectangle {
                        required property int index
                        anchors.verticalCenter: parent.verticalCenter
                        width: Theme.statsTagMaskWidth
                        height: Theme.spaceMd - [1, 4, 2][index % 3]
                        radius: Theme.statsHeatmapRadius
                        color: Theme.label
                    }
                }
            }

            MultiEffect {
                id: maskEffect
                anchors.verticalCenter: parent.verticalCenter
                width: maskBlocks.width
                height: maskBlocks.height
                source: maskBlocks
                visible: root.hidden
                blurEnabled: true
                blur: 1.0
                blurMax: Theme.statsTagBlurRadius
            }
        }

        LProgressBar {
            Layout.fillWidth: true
            value: root.ratio
        }

        Text {
            Layout.preferredWidth: Math.max(implicitWidth, root.valueWidth)
            horizontalAlignment: Text.AlignRight
            text: root.valueText
            font: Theme.numeric
            color: Theme.secondaryLabel
        }
    }

    MouseArea {
        id: rowMouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: root.activated()
    }

    Loader {
        id: tipLoader
        readonly property bool wanted: rowMouse.containsMouse && (root.hidden || labelText.truncated)
        active: wanted || item !== null
        sourceComponent: LToolTip {
            parent: labelSlot
            sourceItem: root.backdropSource
            visible: tipLoader.wanted
            text: root.hidden ? root.hiddenHint : root.name
            x: {
                var targetW = root.hidden ? Math.min(labelSlot.width, maskEffect.width) : labelSlot.width
                return Math.max(0, Math.round((targetW - implicitWidth) / 2))
            }
            y: -implicitHeight - Theme.spaceXs
        }
    }
}
