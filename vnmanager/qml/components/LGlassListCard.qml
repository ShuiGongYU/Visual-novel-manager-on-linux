import QtQuick
import QtQuick.Layouts
import theme 1.0

// 浮在底图上的列表玻璃卡：悬停抬起与镜面高光与游戏库卡片一致，供 Prefix/Runner 等列表复用
Item {
    id: root

    property string iconName: ""
    property string title: ""
    property string subtitle: ""
    property bool selected: false
    readonly property bool hovered: cardMouse.containsMouse
    default property alias trailingData: trailingRow.data

    signal clicked()
    signal doubleClicked()
    signal rightClicked(real mx, real my)

    implicitHeight: Theme.listCardHeight

    SpringValue {
        id: hoverLift
        preset: Motion.hoverY
        value: 0.0
        target: (cardMouse.containsMouse && !Motion.reduceMotion) ? 1.0 : 0.0
    }

    Rectangle {
        id: cardBg
        anchors.fill: parent
        radius: Theme.radiusCard
        color: root.selected
            ? Theme.accentSubtle
            : (cardMouse.containsMouse ? Theme.listRowHoverSurface : Theme.listRowSurface)
        border.width: root.selected ? Theme.focusRingWidth : Theme.borderWidth
        border.color: root.selected ? Theme.accent : Theme.glassBorder
        clip: true
        transform: Translate {
            y: -hoverLift.value * (Theme.cardHoverLift * Theme.cardLiftRatio)
        }

        Behavior on color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
        }
        Behavior on border.color {
            enabled: !Motion.reduceMotion
            ColorAnimation { duration: Motion.colorDuration }
        }

        // 悬停顶边镜面高光
        Rectangle {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: Math.round(parent.height * Theme.cardSheenHeightRatio)
            radius: Theme.radiusCard
            opacity: Theme.cardSheenBaseOpacity + hoverLift.value * Theme.cardSheenHoverOpacity
            gradient: Gradient {
                GradientStop { position: 0.0; color: Theme.textOnMedia }
                GradientStop { position: 1.0; color: "transparent" }
            }
        }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Theme.spaceMd
            anchors.rightMargin: Theme.spaceMd
            spacing: Theme.spaceMd

            Rectangle {
                visible: root.iconName !== ""
                Layout.preferredWidth: Theme.listCardIconBox
                Layout.preferredHeight: Theme.listCardIconBox
                radius: Theme.inner(Theme.radiusCard, Theme.spaceXs)
                color: root.selected ? Theme.accentSubtle : Theme.secondaryFill

                LIcon {
                    anchors.centerIn: parent
                    name: root.iconName
                    size: Theme.iconMd
                    color: root.selected ? Theme.accent : Theme.secondaryLabel
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceXs / 2

                Text {
                    Layout.fillWidth: true
                    text: root.title
                    font: Theme.headline
                    color: root.selected ? Theme.accent : Theme.label
                    elide: Text.ElideRight
                }

                Text {
                    Layout.fillWidth: true
                    visible: root.subtitle !== ""
                    text: root.subtitle
                    font: Theme.callout
                    color: Theme.secondaryLabel
                    elide: Text.ElideRight
                }
            }

            RowLayout {
                id: trailingRow
                spacing: Theme.spaceSm
            }
        }

        MouseArea {
            id: cardMouse
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            cursorShape: Qt.PointingHandCursor
            onClicked: function(mouse) {
                if (mouse.button === Qt.RightButton)
                    root.rightClicked(mouse.x, mouse.y)
                else
                    root.clicked()
            }
            onDoubleClicked: function(mouse) {
                if (mouse.button === Qt.LeftButton)
                    root.doubleClicked()
            }
        }
    }
}
