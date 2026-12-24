import QtQuick
import theme 1.0

// 共享背景截取：同一区域内的多块玻璃共用一张 mipmap 纹理，避免逐个重绘场景
Item {
    id: root

    property Item sourceItem: null
    readonly property bool isGlassBackdrop: true
    readonly property alias texture: capture
    readonly property rect captureRect: Qt.rect(
        root.x - Theme.glassOverscanMax,
        root.y - Theme.glassOverscanMax,
        Math.max(1, root.width) + Theme.glassOverscanMax * 2,
        Math.max(1, root.height) + Theme.glassOverscanMax * 2
    )
    readonly property bool _perf: Theme.performanceMode
    readonly property bool _layered: sourceItem !== null && sourceItem.layer.enabled && sourceItem.layer.mipmap

    ShaderEffectSource {
        id: capture
        width: root.captureRect.width
        height: root.captureRect.height
        sourceItem: Theme.reduceTransparency || root._layered ? null : root.sourceItem
        sourceRect: root.captureRect
        textureSize: root._perf
            ? Qt.size(Math.max(1, Math.round(width * Theme.glassPerformanceTextureScale)),
                      Math.max(1, Math.round(height * Theme.glassPerformanceTextureScale)))
            : Qt.size(0, 0)
        mipmap: true
        smooth: true
        visible: false
    }
}
