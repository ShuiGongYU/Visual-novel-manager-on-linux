import QtQuick
import theme 1.0

// Liquid Glass 玻璃容器：单阶段 mipmap LOD 折射管线，减少透明度时降级为实色
Item {
    id: root

    property string level: "regular"
    property int radius: Theme.radiusPanel
    // clear | tinted
    property string material: "clear"
    // 0 = 磨砂，1 = 透明折射透镜
    property real lens: 0.0
    property Item sourceItem: null
    property bool active: true
    property bool showShadow: true
    // 是否响应鼠标指针产生实时镜面高光（受 Theme.liquidOptics 控制）
    property bool interactiveSpecular: true
    // 宿主使用 Translate 等变换动画时绑定该属性，触发实时截屏坐标同步
    property real captureSyncValue: 0
    default property alias contentData: contentSlot.data

    readonly property var _spec: level === "thick"
        ? Theme.glassThick
        : (level === "thin" ? Theme.glassThin : Theme.glassRegular)
    readonly property bool _perf: Theme.performanceMode
    readonly property real _lens: _perf ? 0.0 : Math.max(0.0, Math.min(1.0, lens))
    readonly property bool _selfSampling: _isAncestorOrSelf(sourceItem)
    readonly property bool shaderActive: !Theme.reduceTransparency && sourceItem !== null
        && !_selfSampling && visible && active

    function _isAncestorOrSelf(item) {
        if (!item)
            return false
        for (var p = root; p; p = p.parent) {
            if (p === item)
                return true
        }
        return false
    }

    property rect _captureRect: Qt.rect(0, 0, 0, 0)
    function updateCaptureRect() {
        if (!shaderActive || root.width <= 0 || root.height <= 0)
            return
        var tl = root.mapToItem(sourceItem, 0, 0)
        var br = root.mapToItem(sourceItem, root.width, root.height)
        _captureRect = Qt.rect(tl.x, tl.y, Math.max(1, br.x - tl.x), Math.max(1, br.y - tl.y))
    }

    onXChanged: updateCaptureRect()
    onYChanged: updateCaptureRect()
    onWidthChanged: updateCaptureRect()
    onHeightChanged: updateCaptureRect()
    onSourceItemChanged: updateCaptureRect()
    onCaptureSyncValueChanged: updateCaptureRect()
    onVisibleChanged: if (visible) Qt.callLater(updateCaptureRect)
    onShaderActiveChanged: {
        updateCaptureRect()
        if (shaderActive)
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

    readonly property bool _pointerOpticsEnabled: root.shaderActive && root.interactiveSpecular
        && Theme.liquidOptics && !root._perf
    property vector2d _pointerNorm: Qt.vector2d(0.75, 0.25)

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

    // 解析投影（玻璃内部挖空；性能模式降为单层）
    ShaderEffect {
        id: dropShadow
        objectName: "glassShadow"
        visible: root.showShadow && root.active
        x: -Theme.glassShadowPad
        y: -Theme.glassShadowPad
        width: root.width + Theme.glassShadowPad * 2
        height: root.height + Theme.glassShadowPad * 2
        blending: true

        readonly property real sizeScale: Math.min(1.0,
            Math.max(Theme.glassShadowMinScale, root.height / Theme.glassShadowRefHeight))
        property vector2d resolution: Qt.vector2d(Math.max(1, width), Math.max(1, height))
        property vector2d boxSize: Qt.vector2d(Math.max(1, root.width), Math.max(1, root.height))
        property real cornerRadius: root.radius
        property real nearOffsetY: root._spec.shadowOffsetY * sizeScale
        property real nearSoftness: root._spec.shadowSoftness * sizeScale
        property real shadowAlpha: root._spec.shadowOpacity * materializeSpring.value
        property real singleLayer: root._perf ? 1.0 : 0.0

        fragmentShader: Qt.resolvedUrl("shaders/glass_shadow.frag.qsb")
    }

    // 单阶段管线：背景截取（mipmap）-> textureLod 折射着色器
    Loader {
        id: blurLoader
        objectName: "glassBlurLoader"
        anchors.fill: parent
        active: root.shaderActive

        sourceComponent: Item {
            anchors.fill: parent

            ShaderEffectSource {
                id: bgSource
                anchors.fill: parent
                sourceItem: root.sourceItem
                sourceRect: root._captureRect
                textureSize: root._perf
                    ? Qt.size(Math.max(1, Math.round(width * Theme.glassPerformanceTextureScale)),
                              Math.max(1, Math.round(height * Theme.glassPerformanceTextureScale)))
                    : Qt.size(0, 0)
                mipmap: true
                smooth: true
                live: !root._perf
                hideSource: false
                visible: false
            }

            Timer {
                interval: Theme.glassPerformanceInterval
                repeat: true
                running: root._perf && root.shaderActive
                onTriggered: bgSource.scheduleUpdate()
            }

            ShaderEffect {
                id: liquidGlassShader
                objectName: "liquidGlassShader"
                anchors.fill: parent
                blending: true

                property variant source: bgSource
                property vector2d resolution: Qt.vector2d(Math.max(1, width), Math.max(1, height))
                property real cornerRadius: root.radius
                property real bevelWidth: root._lens > 0.001 ? Theme.glassLensBevel : root._spec.bevelWidth
                property real refractStrength: Theme.glassLensRefract
                property real dispersion: Theme.glassLensDispersion
                property real magnification: Theme.glassLensMagnification
                property real lens: root._lens
                property real tinted: root.material === "tinted" ? 1.0 : 0.0
                property real darkMix: Theme.glassDarkMix
                property real lodCenter: root._spec.lodCenter
                property real lodEdge: root._spec.lodEdge
                // 性能模式半分辨率截取，LOD 相应下调保持同等模糊半径
                property real frostLod: root._perf
                    ? root._spec.frostLod + Math.log2(Theme.glassPerformanceTextureScale)
                    : root._spec.frostLod
                property real saturationBoost: root._spec.saturationBoost
                property real brightnessBoost: root._spec.brightnessBoost
                property real rimOpacity: root._spec.rimOpacity
                property real frostOpacity: Theme.glassFrostOpacity
                property real innerShadow: Theme.glassInnerShadow
                property real materialize: materializeSpring.value
                property vector2d pointerPos: root._pointerNorm
                property real pointerStrength: pointerSpring.value
                property color tintColor: root.material === "tinted" ? Theme.glassTintNeutral : Theme.glassTintClear
                property color frostCenterColor: Theme.glassFrostCenter
                property color frostEdgeColor: Theme.glassFrostEdge
                property color fallbackBgColor: Theme.windowBackground
                property color borderColor: Theme.glassBorder
                property color highlightColor: Theme.glassHighlight

                fragmentShader: Qt.resolvedUrl("shaders/liquid_glass.frag.qsb")
            }
        }
    }

    // 降级表面（减少透明度或无 sourceItem 时的实色层）
    Rectangle {
        anchors.fill: parent
        visible: !root.shaderActive
        radius: root.radius
        color: root._spec.solid
        border.width: Theme.borderWidth
        border.color: Theme.separator
    }

    Item {
        id: contentSlot
        anchors.fill: parent
    }
}
