import QtQuick
import QtQuick.Controls.Basic
import theme 1.0

// 浮动检查器（Inspector）：非模态、无遮罩，thick 玻璃材质，支持向右拖动关闭与橡皮筋边界
Popup {
    id: root

    property string title: ""
    property Item sourceItem: null
    property int drawerWidth: Theme.space3xl * 11 + Theme.spaceLg
    // 宿主有浮动工具栏或 Dock 时由页面传入，检查器避开顶栏与 Dock
    property int topOffset: Theme.floatInset
    property int bottomOffset: Theme.floatInset
    default property alias drawerContent: slotContainer.data

    readonly property alias slideSpring: slideSpring
    property bool _dragging: false

    SpringValue {
        id: widthSpring
        epsilon: Motion.pixelEpsilon
        objectName: "widthSpring"
        preset: Motion.sheet
        settleOnLoad: true
        target: root.drawerWidth
    }

    function beginDrag() {
        _dragging = true
    }

    function updateDrag(dx) {
        if (!root.opened)
            return
        if (dx >= 0) {
            slideSpring.jump(dx)
        } else {
            slideSpring.jump(Motion.rubberband(dx, root.width))
        }
    }

    function endDrag(vx) {
        _dragging = false
        var projected = slideSpring.value + Motion.project(vx)
        if (projected > root.width * 0.4 || slideSpring.value > root.width * 0.5) {
            slideSpring.retarget(root.width + Theme.spaceXl, vx)
            root.close()
        } else {
            slideSpring.retarget(0, vx)
        }
    }

    modal: false
    focus: true
    closePolicy: Popup.CloseOnEscape
    padding: Theme.spaceLg

    width: Math.round(widthSpring.value)
    height: parent ? Math.max(Theme.space3xl * 4, parent.height - topOffset - bottomOffset) : Theme.space3xl * 16
    x: parent ? (parent.width - width - Theme.floatInset) : 0
    y: topOffset

    property bool _active: false

    // 关闭时通过 PauseAnimation 保活，让右侧抽屉完整滑出屏幕
    exit: Transition {
        PauseAnimation { duration: Motion.exitDurationSheet }
    }

    SpringValue {
        id: slideSpring
        epsilon: Motion.pixelEpsilon
        objectName: "slideSpring"
        preset: Motion.sheet
        settleOnLoad: true
        // 拖动会接管 target，显隐时一律显式赋值
        target: root.drawerWidth + Theme.spaceXl
    }

    onAboutToShow: {
        if (!visible) {
            slideSpring.jump(root.drawerWidth + Theme.spaceXl)
        }
        _active = true
        slideSpring.target = 0
    }

    onAboutToHide: {
        _active = false
        slideSpring.target = root.drawerWidth + Theme.spaceXl
    }

    onClosed: {
        _active = false
    }

    background: LGlass {
        level: "thick"
        radius: Theme.radiusSheet
        sourceItem: root.sourceItem
        active: root._active
        captureSyncValue: slideSpring.value + widthSpring.value + root.x + root.y
        transform: Translate {
            x: slideSpring.value
        }
    }

    contentItem: Item {
        transform: Translate {
            x: slideSpring.value
        }

        // 顶部标题栏支持水平向右拖动关闭
        Item {
            id: headerArea
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: Theme.controlHeightMd

            MouseArea {
                anchors.fill: parent
                property real startX: 0
                property real prevX: 0
                property double prevTime: 0
                property real velX: 0

                onPressed: function(mouse) {
                    startX = mouse.x
                    prevX = mouse.x
                    prevTime = Date.now()
                    velX = 0
                    root.beginDrag()
                }
                onPositionChanged: function(mouse) {
                    if (!pressed)
                        return
                    var now = Date.now()
                    var dt = Math.max(1, now - prevTime) / 1000.0
                    velX = (mouse.x - prevX) / dt
                    prevX = mouse.x
                    prevTime = now
                    root.updateDrag(mouse.x - startX)
                }
                onReleased: root.endDrag(velX)
                onCanceled: root.endDrag(0)
            }

            Row {
                anchors.fill: parent
                spacing: Theme.spaceSm

                Text {
                    width: parent.width - closeBtn.width - Theme.spaceSm
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.title
                    font: Theme.title2
                    color: Theme.label
                    elide: Text.ElideRight
                }

                LIconButton {
                    id: closeBtn
                    iconName: "x"
                    tooltipText: qsTr("Close")
                    onClicked: root.close()
                }
            }
        }

        Item {
            id: slotContainer
            anchors.top: headerArea.bottom
            anchors.topMargin: Theme.spaceMd
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            clip: true
        }
    }
}
