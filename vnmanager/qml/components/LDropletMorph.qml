import QtQuick
import theme 1.0

// 弹层水滴形变控制器：统一管理弹簧进度、真实锚点映射、内容淡入及退场保活状态
// 继承 QtObject 避免在 Menu 等 Container 内被当作列表项插入 contentModel
QtObject {
    id: root

    property bool active: false
    property bool popupVisible: false
    property Item anchorItem: null
    property Item glassItem: null
    property bool hasNeck: true
    property real fallbackRadius: Theme.radiusControl
    // 右键菜单鼠标起点（在 pointAnchor 坐标系下，无锚点按钮时用作圆滴起点）
    property Item pointAnchor: null
    property point pointOrigin: Qt.point(0, 0)
    property bool hasPointOrigin: false

    readonly property real progress: _morphSpring.value
    readonly property real clampedProgress: _clamp(_morphSpring.value, 0.0, 1.0)
    readonly property bool settled: _morphSpring.settled
    readonly property bool neckActive: hasNeck && anchorItem !== null
    // 内容在面板接近最终大小时淡入，关闭时先淡出，防止文字溢出形变中的面板
    readonly property real contentOpacity: Motion.reduceMotion
        ? (active ? 1.0 : 0.0)
        : _smoothstep(0.72, 0.94, clampedProgress)
    // 透明时内容停在最终位置，避免跟随面板移到按钮上方截走点击
    readonly property bool _contentFollows: !Motion.reduceMotion && contentOpacity > 0
        && glassItem !== null && glassItem.width > 0 && glassItem.height > 0
    readonly property real contentScale: {
        if (!_contentFollows)
            return 1.0
        var pr = glassItem.morphPanelRect
        var ratio = Math.min(pr.width / glassItem.width, pr.height / glassItem.height)
        return _clamp(ratio, 0.5, 1.02)
    }
    readonly property real contentOffsetX: {
        if (!_contentFollows)
            return 0.0
        var pr = glassItem.morphPanelRect
        return (pr.x + pr.width * 0.5) - (glassItem.width * 0.5)
    }
    readonly property real contentOffsetY: {
        if (!_contentFollows)
            return 0.0
        var pr = glassItem.morphPanelRect
        return (pr.y + pr.height * 0.5) - (glassItem.height * 0.5)
    }

    property rect sourceRect: Qt.rect(0, 0, 16, 16)
    property real sourceRadius: 8

    function _clamp(v, lo, hi) {
        if (!isFinite(v))
            return lo
        return Math.max(lo, Math.min(hi, v))
    }

    function _smoothstep(edge0, edge1, x) {
        var t = _clamp((x - edge0) / Math.max(1e-4, edge1 - edge0), 0.0, 1.0)
        return t * t * (3.0 - 2.0 * t)
    }

    function _resolveAnchorRadius(item, w, h) {
        if (!item)
            return fallbackRadius
        var r = fallbackRadius
        if (typeof item.radius === "number" && isFinite(item.radius))
            r = item.radius
        else if (typeof item._radius === "number" && isFinite(item._radius))
            r = item._radius
        else if (item.background && typeof item.background.radius === "number" && isFinite(item.background.radius))
            r = item.background.radius
        return _clamp(r, 0.0, Math.min(w, h) * 0.5)
    }

    function updateSourceRect() {
        if (!glassItem)
            return
        if (neckActive) {
            var tl = anchorItem.mapToItem(glassItem, 0, 0)
            var br = anchorItem.mapToItem(glassItem, anchorItem.width, anchorItem.height)
            var sw = Math.max(1, br.x - tl.x)
            var sh = Math.max(1, br.y - tl.y)
            if (isFinite(tl.x) && isFinite(tl.y) && isFinite(sw) && isFinite(sh)) {
                sourceRect = Qt.rect(tl.x, tl.y, sw, sh)
                sourceRadius = _resolveAnchorRadius(anchorItem, sw, sh)
            }
            return
        }
        // 无按钮（右键菜单）：从鼠标处的小圆滴长大成面板，不使用整行/整卡片
        var dropSize = 16
        var half = dropSize * 0.5
        var px = half
        var py = half
        if (hasPointOrigin && pointAnchor) {
            var mapped = pointAnchor.mapToItem(glassItem, pointOrigin.x, pointOrigin.y)
            if (isFinite(mapped.x) && isFinite(mapped.y)) {
                px = _clamp(mapped.x, 0, Math.max(0, glassItem.width))
                py = _clamp(mapped.y, 0, Math.max(0, glassItem.height))
            }
        }
        sourceRect = Qt.rect(px - half, py - half, dropSize, dropSize)
        sourceRadius = half
    }

    function prepareOpen() {
        updateSourceRect()
        if (!popupVisible)
            _morphSpring.snap(Motion.reduceMotion ? 1.0 : 0.0)
        Qt.callLater(updateSourceRect)
    }

    function resetPointMode(anchor, mx, my) {
        anchorItem = null
        hasNeck = false
        pointAnchor = anchor
        pointOrigin = Qt.point(mx !== undefined ? mx : 0, my !== undefined ? my : 0)
        hasPointOrigin = anchor !== null && mx !== undefined && my !== undefined
    }

    function setAnchorMode(anchor) {
        anchorItem = anchor
        hasNeck = anchor !== null
        pointAnchor = null
        hasPointOrigin = false
    }

    function clearAnchorState() {
        anchorItem = null
        hasNeck = false
        pointAnchor = null
        hasPointOrigin = false
    }

    readonly property SpringValue _morphSpring: SpringValue {
        objectName: "dropletMorphSpring"
        preset: root.active ? Motion.dropletOpen : Motion.dropletClose
        value: 0.0
        target: root.active ? 1.0 : 0.0
    }

    readonly property Connections _windowSync: Connections {
        target: (root.popupVisible && (!root.settled || root.active) && root.glassItem)
            ? root.glassItem.Window.window
            : null
        function onAfterAnimating() { root.updateSourceRect() }
    }

    readonly property Connections _glassSync: Connections {
        target: root.glassItem
        ignoreUnknownSignals: true
        function onXChanged() { if (root.popupVisible) root.updateSourceRect() }
        function onYChanged() { if (root.popupVisible) root.updateSourceRect() }
        function onWidthChanged() { if (root.popupVisible) root.updateSourceRect() }
        function onHeightChanged() { if (root.popupVisible) root.updateSourceRect() }
    }
}
