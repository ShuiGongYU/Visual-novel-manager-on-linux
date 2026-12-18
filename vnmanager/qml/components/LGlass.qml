import QtQuick
import QtQuick.Effects
import theme 1.0

// Liquid Glass 玻璃材质容器：截取并模糊下层内容，减少透明度时降级为实色
Item {
    id: root

    property string level: "regular"
    property int radius: Theme.radiusPanel
    property Item sourceItem: null
    property bool active: true
    default property alias contentData: contentSlot.data

    readonly property var _spec: level === "thick"
        ? Theme.glassThick
        : (level === "thin" ? Theme.glassThin : Theme.glassRegular)
    readonly property bool blurActive: !Theme.reduceTransparency && sourceItem !== null && visible && active

    // 仅在启用模糊时更新截取区域，避免静态时多余计算
    property rect _captureRect: Qt.rect(0, 0, 0, 0)
    function updateCaptureRect() {
        if (!blurActive || !sourceItem)
            return
        var pt = root.mapToItem(sourceItem, 0, 0)
        _captureRect = Qt.rect(pt.x, pt.y, root.width, root.height)
    }

    onXChanged: updateCaptureRect()
    onYChanged: updateCaptureRect()
    onWidthChanged: updateCaptureRect()
    onHeightChanged: updateCaptureRect()
    onSourceItemChanged: updateCaptureRect()
    onBlurActiveChanged: updateCaptureRect()
    Component.onCompleted: updateCaptureRect()

    // 出现/消失时的材质缩放与透明度过渡
    SpringValue {
        id: materializeSpring
        objectName: "materializeSpring"
        preset: Motion.fade
        value: root.active ? 1.0 : 0.0
        target: root.active ? 1.0 : 0.0
    }

    scale: 0.96 + 0.04 * materializeSpring.value
    opacity: materializeSpring.value

    // 柔和投影
    Rectangle {
        anchors.fill: parent
        anchors.margins: -Theme.spaceXs
        anchors.topMargin: 0
        radius: root.radius + Theme.spaceXs
        color: Theme.cardShadow
        opacity: root._spec.shadowOpacity
    }

    // 圆角遮罩源（供模糊层裁切圆角）
    Rectangle {
        id: glassMask
        anchors.fill: parent
        radius: root.radius
        visible: false
        layer.enabled: true
        layer.smooth: true
    }

    // 减少透明度时不创建 ShaderEffectSource 与 MultiEffect
    Loader {
        id: blurLoader
        objectName: "glassBlurLoader"
        anchors.fill: parent
        active: root.blurActive

        sourceComponent: Item {
            anchors.fill: parent

            ShaderEffectSource {
                id: bgSource
                anchors.fill: parent
                sourceItem: root.sourceItem
                sourceRect: root._captureRect
                live: root.blurActive
                hideSource: false
                visible: false
            }

            MultiEffect {
                anchors.fill: parent
                source: bgSource
                blurEnabled: true
                blurMax: 48
                blur: Math.min(1.0, (root._spec.blurRadius * materializeSpring.value) / 48.0)
                maskEnabled: true
                maskSource: glassMask
                autoPaddingEnabled: false
            }
        }
    }

    // 半透明底色与微弱外描边
    Rectangle {
        anchors.fill: parent
        radius: root.radius
        color: root._spec.background
        border.width: Theme.borderWidth
        border.color: Theme.separator
    }

    // 顶边 1px 高光
    Rectangle {
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: Math.min(root.radius, root.width / 4)
        anchors.rightMargin: Math.min(root.radius, root.width / 4)
        height: Theme.borderWidth
        color: root._spec.highlight
    }

    Item {
        id: contentSlot
        anchors.fill: parent
    }
}
