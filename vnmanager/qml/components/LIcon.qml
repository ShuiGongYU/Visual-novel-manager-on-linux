import QtQuick
import theme 1.0

// 矢量图标组件，按需从 IconImageProvider 按颜色与像素密度渲染
Image {
    id: root

    property string name: ""
    property color color: Theme.label
    property int size: Theme.iconMd

    width: size
    height: size

    fillMode: Image.PreserveAspectFit
    smooth: true
    asynchronous: false

    source: name !== ""
        ? ("image://icon/" + name + "?color=" + encodeURIComponent(color.toString()))
        : ""
    sourceSize: Qt.size(
        Math.max(1, Math.round(size * (Screen.devicePixelRatio > 0 ? Screen.devicePixelRatio : 1))),
        Math.max(1, Math.round(size * (Screen.devicePixelRatio > 0 ? Screen.devicePixelRatio : 1)))
    )
}
