import QtQuick
import QtQuick.Effects
import theme 1.0

// Liquid Glass 玻璃材质容器：MultiEffect 模糊 + SDF 边缘折射 Shader，减少透明度时降级为实色
Item {
    id: root

    property string level: "regular"
    property int radius: Theme.radiusPanel
    property Item sourceItem: null
    property bool active: true
    // 是否响应鼠标指针产生实时镜面高光（受全局 Theme.liquidOptics 开关控制）
    property bool interactiveSpecular: true
    // 宿主使用 Translate 等变换动画时绑定该属性，触发实时截屏坐标同步
    property real captureSyncValue: 0
    default property alias contentData: contentSlot.data

    readonly property var _spec: level === "thick"
        ? Theme.glassThick
        : (level === "thin" ? Theme.glassThin : Theme.glassRegular)
    readonly property bool blurActive: !Theme.reduceTransparency && sourceItem !== null && visible && active

    // 仅在启用模糊时更新截取区域，避免静态时多余计算
    property rect _captureRect: Qt.rect(0, 0, 0, 0)
    function updateCaptureRect() {
        if (!blurActive || !sourceItem || root.width <= 0 || root.height <= 0)
            return
        var pt = root.mapToItem(sourceItem, 0, 0)
        _captureRect = Qt.rect(pt.x, pt.y, root.width, root.height)
    }

    onXChanged: updateCaptureRect()
    onYChanged: updateCaptureRect()
    onWidthChanged: updateCaptureRect()
    onHeightChanged: updateCaptureRect()
    onSourceItemChanged: updateCaptureRect()
    onCaptureSyncValueChanged: updateCaptureRect()
    onVisibleChanged: if (visible) Qt.callLater(updateCaptureRect)
    onBlurActiveChanged: {
        updateCaptureRect()
        if (blurActive)
            Qt.callLater(updateCaptureRect)
    }
    Component.onCompleted: {
        updateCaptureRect()
        Qt.callLater(updateCaptureRect)
    }

    Connections {
        target: root.parent
        ignoreUnknownSignals: true
        function onXChanged() { root.updateCaptureRect() }
        function onYChanged() { root.updateCaptureRect() }
        function onWidthChanged() { root.updateCaptureRect() }
        function onHeightChanged() { root.updateCaptureRect() }
    }

    Connections {
        target: root.sourceItem
        ignoreUnknownSignals: true
        function onWidthChanged() { root.updateCaptureRect() }
        function onHeightChanged() { root.updateCaptureRect() }
    }

    // 出现/消失时的材质缩放与透明度过渡
    SpringValue {
        id: materializeSpring
        objectName: "materializeSpring"
        preset: Motion.fade
        value: root.active ? 1.0 : 0.0
        target: root.active ? 1.0 : 0.0
    }

    readonly property bool _pointerOpticsEnabled: root.blurActive && root.interactiveSpecular && Theme.liquidOptics
    property vector2d _pointerNorm: Qt.vector2d(0.5, 0.2)

    HoverHandler {
        id: glassHover
        enabled: root._pointerOpticsEnabled
        onPointChanged: {
            if (root.width > 0 && root.height > 0) {
                root._pointerNorm = Qt.vector2d(
                    Math.max(0.0, Math.min(1.0, point.position.x / root.width)),
                    Math.max(0.0, Math.min(1.0, point.position.y / root.height))
                )
            }
        }
    }

    SpringValue {
        id: pointerSpring
        objectName: "pointerOpticsSpring"
        preset: Motion.quick
        value: 0.0
        target: (root._pointerOpticsEnabled && glassHover.hovered) ? 1.0 : 0.0
    }

    scale: 0.96 + 0.04 * materializeSpring.value
    opacity: materializeSpring.value

    // 柔和模糊投影（反向遮罩挖空内部，避免半透明降级时透黑）
    Rectangle {
        id: shadowShape
        anchors.fill: parent
        radius: root.radius
        color: "#000000"
        visible: false
        layer.enabled: true
        layer.smooth: true
    }

    MultiEffect {
        id: dropShadow
        anchors.fill: parent
        source: shadowShape
        shadowEnabled: true
        shadowColor: Qt.rgba(0, 0, 0, root._spec.shadowOpacity)
        shadowBlur: Math.min(1.0, root._spec.shadowRadius / 32.0)
        shadowHorizontalOffset: 0
        shadowVerticalOffset: Math.round(root._spec.shadowRadius * 0.25)
        maskEnabled: true
        maskSource: shadowShape
        maskInverted: true
        autoPaddingEnabled: true
    }

    // 双阶段管线：背景截取 -> 高斯模糊 -> SDF 液态玻璃折射/色散/环绕高光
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
                id: blurPass
                anchors.fill: parent
                source: bgSource
                blurEnabled: true
                blurMax: 48
                blur: Math.min(1.0, (root._spec.blurRadius * materializeSpring.value) / 48.0)
                autoPaddingEnabled: false
                visible: false
                layer.enabled: true
                layer.smooth: true
            }

            ShaderEffect {
                id: liquidGlassShader
                objectName: "liquidGlassShader"
                anchors.fill: parent
                blending: true

                property variant source: blurPass
                property vector2d resolution: Qt.vector2d(Math.max(1, width), Math.max(1, height))
                property real cornerRadius: root.radius
                property real bezelWidth: root._spec.bezelWidth
                property real refractStrength: root._spec.refractStrength
                property real dispersion: root._spec.dispersion
                property real materialize: materializeSpring.value
                property real saturationBoost: root._spec.saturationBoost
                property real brightnessBoost: root._spec.brightnessBoost
                property real rimOpacity: root._spec.rimOpacity
                property vector2d pointerPos: root._pointerNorm
                property real pointerStrength: pointerSpring.value
                property color tintColor: root._spec.background
                property color fallbackBgColor: Theme.windowBackground
                property color borderColor: Theme.separator
                property color highlightColor: root._spec.highlight

                fragmentShader: Qt.resolvedUrl("shaders/liquid_glass.frag.qsb")
            }
        }
    }

    // 降级表面（减少透明度或无 sourceItem 时绘制实色/纯半透明层）
    Rectangle {
        anchors.fill: parent
        visible: !root.blurActive
        radius: root.radius
        color: root._spec.background
        border.width: Theme.borderWidth
        border.color: Theme.separator

        Rectangle {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: Math.min(root.radius, root.width / 4)
            anchors.rightMargin: Math.min(root.radius, root.width / 4)
            height: Theme.borderWidth
            color: root._spec.highlight
        }
    }

    Item {
        id: contentSlot
        anchors.fill: parent
    }
}
