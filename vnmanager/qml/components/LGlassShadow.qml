import QtQuick
import theme 1.0

// 两层解析投影：铺在宿主下方，只压暗背景
ShaderEffect {
    id: root
    objectName: "glassShadow"

    property int radius: Theme.radiusPanel
    property var spec: Theme.glassThin
    property real strength: 1.0
    property rect targetRect: Qt.rect(0, 0, parent ? parent.width : 0, parent ? parent.height : 0)
    property bool customRect: false

    x: (customRect ? targetRect.x : 0) - Theme.glassShadowPad
    y: (customRect ? targetRect.y : 0) - Theme.glassShadowPad
    width: Math.max(1, customRect ? targetRect.width : (parent ? parent.width : 0)) + Theme.glassShadowPad * 2
    height: Math.max(1, customRect ? targetRect.height : (parent ? parent.height : 0)) + Theme.glassShadowPad * 2
    blending: true

    readonly property real sizeScale: Math.min(1.0,
        Math.max(Theme.glassShadowMinScale, boxSize.y / Theme.glassShadowRefHeight))
    property vector2d resolution: Qt.vector2d(Math.max(1, width), Math.max(1, height))
    property vector2d boxSize: Qt.vector2d(Math.max(1, width - Theme.glassShadowPad * 2),
                                           Math.max(1, height - Theme.glassShadowPad * 2))
    property real cornerRadius: root.radius
    property real nearOffsetY: root.spec.shadowOffsetY * sizeScale
    property real nearSoftness: root.spec.shadowSoftness * sizeScale
    property real shadowAlpha: root.spec.shadowOpacity * root.strength
    property real singleLayer: Theme.performanceMode ? 1.0 : 0.0

    fragmentShader: Qt.resolvedUrl("shaders/glass_shadow.frag.qsb")
}
