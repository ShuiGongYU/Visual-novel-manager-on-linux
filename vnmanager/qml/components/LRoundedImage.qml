import QtQuick
import QtQuick.Effects
import theme 1.0

// 圆角裁切图片：基于 QtQuick.Effects MultiEffect 遮罩，避免方角溢出圆角容器
Item {
    id: root

    property url source: ""
    property real radius: 0
    property int fillMode: Image.PreserveAspectCrop
    property bool asynchronous: true
    property size sourceSize: Qt.size(0, 0)
    property bool cache: true

    readonly property int status: img.status

    Image {
        id: img
        anchors.fill: parent
        source: root.source
        fillMode: root.fillMode
        asynchronous: root.asynchronous
        sourceSize: root.sourceSize
        cache: root.cache
        smooth: true
        visible: false
    }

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
        visible: img.status === Image.Ready
        maskEnabled: true
        maskSource: maskShape
        maskThresholdMin: 0.5
        maskSpreadAtMin: 1.0
    }
}
