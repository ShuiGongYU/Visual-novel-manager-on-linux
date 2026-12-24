import QtQuick
import QtQuick.Effects
import theme 1.0

// 圆角裁切图片：着色器直接采样原图裁圆角，仅模糊时才走 MultiEffect 离屏管线
Item {
    id: root

    property url source: ""
    property real radius: 0
    property int fillMode: Image.PreserveAspectCrop
    property bool asynchronous: true
    // 未指定时按显示尺寸解码
    property size sourceSize: Qt.size(0, 0)
    property bool cache: true
    property bool blurred: false
    // 异步加载完成后淡入，创建时已就绪则直接显示
    property bool fadeIn: false
    property alias verticalAlignment: img.verticalAlignment

    readonly property int status: img.status

    readonly property bool _explicitSize: sourceSize.width > 0 && sourceSize.height > 0
    readonly property real _dpr: Screen.devicePixelRatio > 0 ? Screen.devicePixelRatio : 1
    property size _autoSize: Qt.size(0, 0)
    property url _readySource: ""
    // 仅因放大而重新解码时沿用旧图，避免闪烁
    readonly property bool _displayable: img.status === Image.Ready
        || (img.status === Image.Loading && String(_readySource) !== "" && _readySource === img.source)

    // 分档且只增不减，避免尺寸动画期间反复解码
    function _syncAutoSize() {
        if (_explicitSize || width <= 0 || height <= 0)
            return
        var step = 128
        var w = Math.ceil(width * _dpr / step) * step
        var h = Math.ceil(height * _dpr / step) * step
        if (w > _autoSize.width || h > _autoSize.height)
            _autoSize = Qt.size(Math.max(w, _autoSize.width), Math.max(h, _autoSize.height))
    }

    onWidthChanged: Qt.callLater(_syncAutoSize)
    onHeightChanged: Qt.callLater(_syncAutoSize)
    on_DprChanged: Qt.callLater(_syncAutoSize)
    Component.onCompleted: _syncAutoSize()

    Image {
        id: img
        anchors.fill: parent
        source: (root._explicitSize || root._autoSize.width > 0) ? root.source : ""
        fillMode: root.fillMode
        asynchronous: root.asynchronous
        sourceSize: root._explicitSize ? root.sourceSize : root._autoSize
        cache: root.cache
        retainWhileLoading: true
        smooth: true
        visible: false
        onStatusChanged: if (status === Image.Ready) root._readySource = source
    }

    LReveal {
        id: imageReveal
        shown: root._displayable
    }

    ShaderEffect {
        anchors.fill: parent
        visible: root._displayable && !root.blurred
        opacity: root.fadeIn ? imageReveal.value : 1.0

        property variant source: img
        property vector2d itemSize: Qt.vector2d(Math.max(1, width), Math.max(1, height))
        property vector4d paintedRect: Qt.vector4d(
            (width - img.paintedWidth) * 0.5,
            (height - img.paintedHeight) * (img.verticalAlignment === Image.AlignTop ? 0.0
                : (img.verticalAlignment === Image.AlignBottom ? 1.0 : 0.5)),
            img.paintedWidth,
            img.paintedHeight
        )
        property real cornerRadius: root.radius

        fragmentShader: Qt.resolvedUrl("shaders/rounded_image.frag.qsb")
    }

    Loader {
        anchors.fill: parent
        active: root.blurred
        sourceComponent: Item {
            Rectangle {
                id: maskShape
                anchors.fill: parent
                radius: root.radius
                color: Theme.maskColor
                antialiasing: true
                visible: false
                layer.enabled: true
                layer.smooth: true
            }

            MultiEffect {
                anchors.fill: parent
                source: img
                visible: root._displayable
                opacity: root.fadeIn ? imageReveal.value : 1.0
                // 关闭自动外扩，保持遮罩与图片尺寸一致
                autoPaddingEnabled: false
                blurEnabled: true
                blurMax: 64
                blur: 1.0
                maskEnabled: true
                maskSource: maskShape
                maskThresholdMin: 0.5
                maskSpreadAtMin: 1.0
            }
        }
    }
}
