import QtQuick
import theme 1.0

// Liquid Glass 玻璃容器：外扩抓取 mipmap LOD 折射管线，支持共享截取与模态 scrim 压暗
Item {
    id: root

    property string level: "regular"
    property int radius: Theme.radiusPanel
    // clear | tinted
    property string material: "clear"
    // 0 = 磨砂，1 = 透明折射透镜
    property real lens: 0.0
    // 模态层传入遮罩色与进场强度，避免弹窗透出 scrim 之下未压暗的高亮背景
    property color scrimColor: "transparent"
    property real scrimStrength: 0.0
    // 场景 Item，或供多块玻璃共用的 LGlassBackdrop
    property Item sourceItem: null
    property bool active: true
    property bool showShadow: true
    // 是否响应鼠标指针产生实时镜面高光（受 Theme.liquidOptics 控制）
    property bool interactiveSpecular: true
    // 宿主使用 Translate 等变换动画时绑定该属性，触发实时截屏坐标同步
    property real captureSyncValue: 0
    // 可选水滴形变（仅弹层启用，默认关闭时渲染与性能与普通玻璃完全一致）
    property bool morphEnabled: false
    property bool morphHasNeck: true
    property rect morphSourceRect: Qt.rect(0, 0, 0, 0)
    property real morphSourceRadius: 0
    property real morphProgress: 1.0
    default property alias contentData: contentSlot.data

    readonly property var _spec: level === "thick"
        ? Theme.glassThick
        : (level === "thin" ? Theme.glassThin : Theme.glassRegular)
    readonly property bool _perf: Theme.performanceMode
    readonly property real _lens: _perf ? 0.0 : Math.max(0.0, Math.min(1.0, lens))
    readonly property Item _backdrop: sourceItem && sourceItem.isGlassBackdrop === true ? sourceItem : null
    readonly property Item _scene: _backdrop ? _backdrop.sourceItem : sourceItem
    // 场景自带 mipmap 图层时直接采样，不再重绘场景
    readonly property bool _layered: _scene !== null && _scene.layer.enabled && _scene.layer.mipmap
    readonly property bool _selfSampling: _isAncestorOrSelf(_scene)
    readonly property bool _morphActive: morphEnabled && isFinite(morphProgress)
        && Math.abs(morphProgress - 1.0) > 0.001
    readonly property bool _morphNeckActive: _morphActive && morphHasNeck
        && shaderActive && !_perf && morphSourceRect.width > 0 && morphSourceRect.height > 0
    readonly property bool shaderActive: !Theme.reduceTransparency && _scene !== null
        && !_selfSampling && visible
        && (morphEnabled ? _clampNum(morphProgress, 0.0, 1.0, 1.0) > 0.002 : active)
    readonly property rect morphPanelRect: _morphState.panelRect
    readonly property int overscanPx: Math.min(
        Theme.glassOverscanMax,
        Math.max(Theme.glassOverscanMin, Math.ceil(Math.pow(2.0, _spec.frostLod)))
    )
    readonly property rect captureRect: _captureRect

    function _clampNum(v, lo, hi, fallback) {
        if (typeof v !== "number" || !isFinite(v))
            return fallback
        return Math.max(lo, Math.min(hi, v))
    }

    function _smoothstep(edge0, edge1, x) {
        var t = _clampNum((x - edge0) / Math.max(1e-4, edge1 - edge0), 0.0, 1.0, 0.0)
        return t * t * (3.0 - 2.0 * t)
    }

    readonly property var _morphState: {
        var fw = Math.max(1, isFinite(width) ? width : 1)
        var fh = Math.max(1, isFinite(height) ? height : 1)
        var fr = _clampNum(radius, 0, Math.min(fw, fh) * 0.5, 0)
        if (!morphEnabled) {
            return {
                u: 1.0,
                panelRect: Qt.rect(0, 0, fw, fh),
                panelRadius: fr,
                canvasRect: Qt.rect(0, 0, fw, fh),
                srcRect: Qt.rect(0, 0, 1, 1),
                srcRadius: 0,
                origSrcRect: Qt.rect(0, 0, 1, 1),
                origSrcRadius: 0,
                blend: 0.0,
                neck: false
            }
        }
        var rawP = _clampNum(morphProgress, -0.2, 1.25, 1.0)
        var u = _clampNum(rawP, 0.0, 1.0, 1.0)
        var over = _clampNum(rawP - 1.0, -0.08, 0.12, 0.0)

        var hasSrc = morphSourceRect.width > 0 && morphSourceRect.height > 0
        var sw = hasSrc ? Math.max(1, morphSourceRect.width) : Math.min(16, fw)
        var sh = hasSrc ? Math.max(1, morphSourceRect.height) : Math.min(16, fh)
        var sx = hasSrc ? _clampNum(morphSourceRect.x, -4000, 4000, 0) : 0
        var sy = hasSrc ? _clampNum(morphSourceRect.y, -4000, 4000, 0) : 0
        var sr = _clampNum(morphSourceRadius, 0, Math.min(sw, sh) * 0.5, 0)

        var scx = sx + sw * 0.5
        var scy = sy + sh * 0.5
        var fcx = fw * 0.5
        var fcy = fh * 0.5

        var neck = _morphNeckActive
        // 位移略领先于尺寸，呈现“从按钮拉出液颈再断开”的顺序感
        var tPos = neck ? Math.pow(u, 0.76) : Math.pow(u, 0.75)
        var tSize = neck ? Math.pow(u, 1.24) : u

        var breathe = 1.0 + over * 0.08
        var pw = Math.max(1, (sw + (fw - sw) * tSize) * breathe)
        var ph = Math.max(1, (sh + (fh - sh) * tSize) * breathe)
        var pcx = scx + (fcx - scx) * (tPos + over * 0.15)
        var pcy = scy + (fcy - scy) * (tPos + over * 0.15)
        var pr = _clampNum(sr + (fr - sr) * tSize, 0, Math.min(pw, ph) * 0.5, 0)

        var blend = 0.0
        var bsw = sw
        var bsh = sh
        var bsr = sr
        if (neck) {
            var baseK = _clampNum(Math.min(sw, sh) * 1.15, Theme.glassMorphBlendMin, Theme.glassMorphBlendMax, Theme.glassMorphBlendMin)
            blend = baseK * _smoothstep(0.0, 0.32, u) * (1.0 - _smoothstep(0.42, 0.76, u))
            var srcScale = 1.0 - _smoothstep(0.38, 0.80, u) * 0.42
            // 两形状重合时融合会整体外胀，内缩源形状抵消，避免按钮外冒出一圈
            var inset = blend * 0.5
            bsw = Math.max(1, sw * srcScale - inset)
            bsh = Math.max(1, sh * srcScale - inset)
            bsr = _clampNum(sr * srcScale, 0, Math.min(bsw, bsh) * 0.5, 0)
        }

        var pad = Theme.glassMorphPad
        var minX = pcx - pw * 0.5
        var minY = pcy - ph * 0.5
        var maxX = pcx + pw * 0.5
        var maxY = pcy + ph * 0.5
        if (neck) {
            minX = Math.min(minX, sx)
            minY = Math.min(minY, sy)
            maxX = Math.max(maxX, sx + sw)
            maxY = Math.max(maxY, sy + sh)
        }
        var cRect = _morphActive
            ? Qt.rect(minX - pad, minY - pad, Math.max(1, (maxX - minX) + pad * 2), Math.max(1, (maxY - minY) + pad * 2))
            : Qt.rect(0, 0, fw, fh)

        return {
            u: u,
            panelRect: Qt.rect(pcx - pw * 0.5, pcy - ph * 0.5, pw, ph),
            panelRadius: pr,
            canvasRect: cRect,
            srcRect: Qt.rect(scx - bsw * 0.5, scy - bsh * 0.5, bsw, bsh),
            srcRadius: bsr,
            origSrcRect: Qt.rect(sx, sy, sw, sh),
            origSrcRadius: sr,
            blend: blend,
            neck: neck
        }
    }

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
    property string _syncedRect: ""
    property vector2d _uvOffset: Qt.vector2d(0, 0)
    property vector2d _uvScale: Qt.vector2d(1, 1)
    property vector4d _sourceBounds: Qt.vector4d(0, 0, 1, 1)
    property vector2d _captureSize: Qt.vector2d(1, 1)

    function _sceneRect() {
        var r = root.mapToItem(_scene, 0, 0, root.width, root.height)
        return r.x + "," + r.y + "," + r.width + "," + r.height
    }

    function updateCaptureRect() {
        if (!shaderActive || !root._morphState || root.width <= 0 || root.height <= 0)
            return
        var cr = root._morphState.canvasRect
        var tl = root.mapToItem(_scene, cr.x, cr.y)
        var br = root.mapToItem(_scene, cr.x + cr.width, cr.y + cr.height)
        var w = Math.max(1, br.x - tl.x)
        var h = Math.max(1, br.y - tl.y)
        var ov = root.overscanPx
        _syncedRect = _sceneRect()
        var shared = _layered ? Qt.rect(0, 0, _scene.width, _scene.height)
            : (_backdrop ? _backdrop.captureRect : null)
        var capX = shared ? shared.x : tl.x - ov
        var capY = shared ? shared.y : tl.y - ov
        var capW = shared ? shared.width : w + ov * 2
        var capH = shared ? shared.height : h + ov * 2
        var srcW = Math.max(1, _scene.width)
        var srcH = Math.max(1, _scene.height)

        _captureRect = Qt.rect(capX, capY, capW, capH)
        _captureSize = Qt.vector2d(capW, capH)
        _uvOffset = Qt.vector2d((tl.x - capX) / capW, (tl.y - capY) / capH)
        _uvScale = Qt.vector2d(w / capW, h / capH)
        _sourceBounds = Qt.vector4d(
            Math.max(0.0, Math.min(1.0, (0.0 - capX) / capW)),
            Math.max(0.0, Math.min(1.0, (0.0 - capY) / capH)),
            Math.max(0.0, Math.min(1.0, (srcW - capX) / capW)),
            Math.max(0.0, Math.min(1.0, (srcH - capY) / capH))
        )
    }

    function _rectToCanvasVec4(r, canvas) {
        var cx = (r.x + r.width * 0.5) - (canvas.x + canvas.width * 0.5)
        var cy = (r.y + r.height * 0.5) - (canvas.y + canvas.height * 0.5)
        return Qt.vector4d(cx, cy, Math.max(0.5, r.width * 0.5), Math.max(0.5, r.height * 0.5))
    }

    onXChanged: updateCaptureRect()
    onYChanged: updateCaptureRect()
    onWidthChanged: updateCaptureRect()
    onHeightChanged: updateCaptureRect()
    onSourceItemChanged: updateCaptureRect()
    onCaptureSyncValueChanged: Qt.callLater(updateCaptureRect)
    onMorphProgressChanged: if (morphEnabled) updateCaptureRect()
    onMorphSourceRectChanged: if (morphEnabled) updateCaptureRect()
    onMorphEnabledChanged: updateCaptureRect()
    onLevelChanged: updateCaptureRect()
    on_LayeredChanged: updateCaptureRect()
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

    // 祖先布局位移不会触发自身 x/y 变化，随渲染帧校准坐标
    Connections {
        target: root.shaderActive ? root.Window.window : null
        function onAfterAnimating() {
            // 共用图层时仅在实际位移或缩放后重算
            if (!root._layered || root._sceneRect() !== root._syncedRect)
                root.updateCaptureRect()
        }
    }

    Connections {
        target: root._scene
        ignoreUnknownSignals: true
        function onWidthChanged() { root.updateCaptureRect() }
        function onHeightChanged() { root.updateCaptureRect() }
    }

    // 出现/消失时的材质缩放与透明度过渡
    SpringValue {
        id: materializeSpring
        objectName: "materializeSpring"
        preset: Motion.fade
        settleOnLoad: true
        target: root.active ? 1.0 : 0.0
    }

    readonly property bool _pointerOpticsEnabled: root.shaderActive
        && root.interactiveSpecular && Theme.liquidOptics && !root._perf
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

    scale: root.morphEnabled ? 1.0 : (0.96 + 0.04 * materializeSpring.value)
    opacity: root.morphEnabled ? 1.0 : materializeSpring.value

    LGlassShadow {
        visible: root.showShadow && (root.morphEnabled ? root._morphState.u > 0.01 : root.active)
        customRect: root.morphEnabled
        targetRect: root._morphState.panelRect
        radius: root.morphEnabled ? Math.max(0, Math.round(root._morphState.panelRadius)) : root.radius
        spec: root._spec
        strength: root.morphEnabled ? root._clampNum(root._morphState.u, 0.0, 1.0, 0.0) : materializeSpring.value
    }

    // 单阶段管线：外扩背景截取（mipmap）-> textureLod 折射着色器
    Loader {
        id: blurLoader
        objectName: "glassBlurLoader"
        anchors.fill: parent
        active: root.shaderActive

        sourceComponent: Item {
            anchors.fill: parent

            ShaderEffectSource {
                id: bgSource
                width: Math.max(1, root._captureRect.width)
                height: Math.max(1, root._captureRect.height)
                sourceItem: root._backdrop || root._layered ? null : root._scene
                sourceRect: root._captureRect
                textureSize: root._perf
                    ? Qt.size(Math.max(1, Math.round(root._captureRect.width * Theme.glassPerformanceTextureScale)),
                              Math.max(1, Math.round(root._captureRect.height * Theme.glassPerformanceTextureScale)))
                    : Qt.size(0, 0)
                mipmap: true
                smooth: true
                hideSource: false
                visible: false
            }

            ShaderEffect {
                id: liquidGlassShader
                objectName: "liquidGlassShader"
                x: root._morphState.canvasRect.x
                y: root._morphState.canvasRect.y
                width: Math.max(1, root._morphState.canvasRect.width)
                height: Math.max(1, root._morphState.canvasRect.height)
                blending: true

                property variant source: root._layered ? root._scene
                    : (root._backdrop ? root._backdrop.texture : bgSource)
                property vector2d resolution: Qt.vector2d(Math.max(1, width), Math.max(1, height))
                property vector2d captureSize: root._captureSize
                property vector2d uvOffset: root._uvOffset
                property vector2d uvScale: root._uvScale
                property vector4d sourceBounds: root._sourceBounds
                property real cornerRadius: root.radius
                property real bevelWidth: root._lens > 0.001 ? Theme.glassLensBevel : root._spec.bevelWidth
                property real refractStrength: Theme.glassLensRefract
                property real frostRefract: root._spec.refract
                property real frostDispersion: root._perf ? 0.0 : Theme.glassFrostDispersion
                property real dispersion: Theme.glassLensDispersion
                property real magnification: Theme.glassLensMagnification
                property real lens: root._lens
                property real tinted: root.material === "tinted" ? 1.0 : 0.0
                property real darkMix: Theme.glassDarkMix
                property real lodCenter: root._spec.lodCenter
                property real lodEdge: root._spec.lodEdge
                // 性能模式自行截取时为半分辨率，LOD 相应下调保持同等逻辑像素模糊半径
                property real frostLod: root._perf && !root._layered
                    ? root._spec.frostLod + Math.log2(Theme.glassPerformanceTextureScale)
                    : root._spec.frostLod
                property real saturationBoost: root._spec.saturationBoost
                property real brightnessBoost: root._spec.brightnessBoost
                property real rimOpacity: root._spec.rimOpacity
                property real frostOpacity: root._spec.frostOpacity
                property real innerShadow: Theme.glassInnerShadow
                property real materialize: root.morphEnabled
                    ? root._clampNum(root._morphState.u / 0.14, 0.0, 1.0, 1.0)
                    : materializeSpring.value
                property vector2d pointerPos: root._pointerNorm
                property real pointerStrength: pointerSpring.value
                property color scrimColor: root.scrimColor
                property real scrimStrength: Math.max(0.0, Math.min(1.0, root.scrimStrength))
                property color tintColor: root.material === "tinted" ? Theme.glassTintNeutral : Theme.glassTintClear
                property color frostCenterColor: Theme.glassFrostCenter
                property color frostEdgeColor: Theme.glassFrostEdge
                property color fallbackBgColor: Theme.windowBackground
                property color borderColor: Theme.glassBorder
                property color highlightColor: Theme.glassHighlight
                property real morphActive: root._morphActive ? 1.0 : 0.0
                // 面板被挤到盖住按钮时，扣空区随内容淡入一并填回
                property real morphMaskSource: root._morphState.neck
                    ? 1.0 - root._smoothstep(0.72, 0.94, root._morphState.u) : 0.0
                property real morphPanelRadius: root._morphState.panelRadius
                property real morphSrcRadius: root._morphState.srcRadius
                property real morphOrigSrcRadius: root._morphState.origSrcRadius
                property real morphBlend: root._morphState.blend
                property vector4d morphPanelRect: root._rectToCanvasVec4(root._morphState.panelRect, root._morphState.canvasRect)
                property vector4d morphSrcRect: root._rectToCanvasVec4(root._morphState.srcRect, root._morphState.canvasRect)
                property vector4d morphOrigSrcRect: root._rectToCanvasVec4(root._morphState.origSrcRect, root._morphState.canvasRect)

                fragmentShader: Qt.resolvedUrl("shaders/liquid_glass.frag.qsb")
            }
        }
    }

    // 降级表面（减少透明度或无 sourceItem 时的实色层；形变时仅做面板缩放，不画液颈）
    Rectangle {
        x: root.morphEnabled ? root._morphState.panelRect.x : 0
        y: root.morphEnabled ? root._morphState.panelRect.y : 0
        width: root.morphEnabled ? Math.max(1, root._morphState.panelRect.width) : root.width
        height: root.morphEnabled ? Math.max(1, root._morphState.panelRect.height) : root.height
        visible: !root.shaderActive && (!root.morphEnabled || root._morphState.u > 0.005)
        radius: root.morphEnabled ? root._morphState.panelRadius : root.radius
        color: root._spec.solid
        border.width: Theme.borderWidth
        border.color: Theme.separator
    }

    Item {
        id: contentSlot
        anchors.fill: parent
    }
}
