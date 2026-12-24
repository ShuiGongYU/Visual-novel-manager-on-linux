import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 下拉选择框：bordered 样式，弹出列表复用 LMenu 玻璃视觉与高亮规则
ComboBox {
    id: root

    property Item sourceItem: null
    property bool capsule: false

    readonly property int _radius: capsule ? Theme.radiusCapsule : Theme.radiusControl

    implicitWidth: Math.max(Theme.space3xl * 5, contentItem.implicitWidth + leftPadding + rightPadding + indicator.implicitWidth)
    implicitHeight: Theme.controlHeightMd
    leftPadding: Theme.spaceMd
    rightPadding: Theme.spaceXl + Theme.spaceSm
    opacity: root.enabled ? 1 : Theme.disabledOpacity

    background: LControlSurface {
        radius: root._radius
        hovered: root.hovered
        pressed: root.down
        focusRingVisible: root.visualFocus
    }

    indicator: LIcon {
        x: root.width - width - Theme.spaceSm
        y: (root.height - height) / 2
        name: "chevron-down"
        size: Theme.iconSm
        color: Theme.secondaryLabel
    }

    contentItem: Text {
        text: root.displayText
        font: Theme.body
        color: Theme.label
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    delegate: ItemDelegate {
        id: comboItem
        required property var modelData
        required property int index

        readonly property bool _hl: comboItem.highlighted

        width: ListView.view ? ListView.view.width : root.width
        height: Theme.controlHeightMd
        leftPadding: Theme.spaceSm
        rightPadding: Theme.spaceSm

        highlighted: root.highlightedIndex === index

        background: Rectangle {
            radius: Theme.inner(Theme.radiusPanel, Theme.spaceXs)
            color: comboItem._hl ? Theme.accent : Qt.rgba(0, 0, 0, 0)
        }

        contentItem: Row {
            spacing: Theme.spaceSm

            Item {
                width: Theme.iconSm
                height: Theme.iconSm
                anchors.verticalCenter: parent.verticalCenter

                LIcon {
                    anchors.centerIn: parent
                    visible: root.currentIndex === comboItem.index
                    name: "check"
                    size: Theme.iconSm
                    color: comboItem._hl ? Theme.accentOn : Theme.accent
                }
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: root.textRole
                    ? (comboItem.modelData[root.textRole] !== undefined ? String(comboItem.modelData[root.textRole]) : "")
                    : String(comboItem.modelData)
                font: Theme.body
                color: comboItem._hl ? Theme.accentOn : Theme.label
                elide: Text.ElideRight
            }
        }
    }

    popup: Popup {
        id: comboPopup
        objectName: "comboPopup"
        y: root.height + Theme.spaceXs
        width: Math.max(root.width, Theme.space3xl * 4)
        implicitHeight: Math.min(Theme.space3xl * 8, contentItem.implicitHeight + topPadding + bottomPadding)
        padding: Theme.spaceXs

        property bool _active: false

        exit: Transition {
            PauseAnimation { duration: Motion.exitDurationDroplet }
        }

        LDropletMorph {
            id: droplet
            objectName: "comboDropletMorph"
            active: comboPopup._active
            popupVisible: comboPopup.visible
            anchorItem: root
            glassItem: bgGlass
            hasNeck: true
            fallbackRadius: root._radius
        }

        onAboutToShow: {
            droplet.prepareOpen()
            _active = true
        }

        onOpened: {
            droplet.updateSourceRect()
            bgGlass.updateCaptureRect()
        }

        onAboutToHide: {
            _active = false
        }

        onClosed: {
            _active = false
        }

        background: LGlass {
            id: bgGlass
            level: "regular"
            material: "tinted"
            radius: Theme.radiusPanel
            sourceItem: root.sourceItem
            active: comboPopup._active
            morphEnabled: true
            morphHasNeck: droplet.neckActive
            morphSourceRect: droplet.sourceRect
            morphSourceRadius: droplet.sourceRadius
            morphProgress: droplet.progress
        }

        contentItem: ListView {
            id: comboList
            // 避免隐形高亮项空转重绘
            highlightResizeDuration: 0
            clip: true
            opacity: droplet.contentOpacity
            transform: [
                Translate {
                    x: droplet.contentOffsetX
                    y: droplet.contentOffsetY
                },
                Scale {
                    origin.x: comboList.width * 0.5
                    origin.y: comboList.height * 0.5
                    xScale: droplet.contentScale
                    yScale: droplet.contentScale
                }
            ]
            implicitHeight: contentHeight
            model: comboPopup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
            ScrollBar.vertical: LScrollBar {}
        }
    }
}
