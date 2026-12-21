import QtQuick
import theme 1.0

// 全窗口封面虚化底图：直接展示预烘焙小图并交叉淡化，无运行时大半径模糊
Item {
    id: root

    property string source: ""
    property color fallbackColor: Theme.windowBackground

    property string _sourceA: ""
    property string _sourceB: ""
    property bool _showB: false

    function _applySource(url) {
        if (!url || url === "") {
            _showB = false
            _sourceA = ""
            _sourceB = ""
            return
        }
        if (_showB) {
            if (_sourceB === url)
                return
            _sourceA = url
            _showB = false
        } else {
            if (_sourceA === url)
                return
            _sourceB = url
            _showB = true
        }
    }

    onSourceChanged: _applySource(source)
    Component.onCompleted: _applySource(source)

    SpringValue {
        id: crossFade
        objectName: "backdropFade"
        preset: Motion.fade
        value: 0.0
        target: root._showB ? 1.0 : 0.0
    }

    // 兜底底色（reduceTransparency 时直接停留在纯色）
    Rectangle {
        anchors.fill: parent
        color: root.fallbackColor
    }

    // 无封面图时的柔和强调色渐变底图（纯渐变着色，无实时模糊开销；切换强调色平滑过渡）
    Rectangle {
        anchors.fill: parent
        visible: !Theme.reduceTransparency && root.source === ""
        gradient: Gradient {
            orientation: Gradient.Vertical
            GradientStop {
                position: 0.0
                color: Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, Theme.accentBackdropTopAlpha)
                Behavior on color {
                    enabled: !Motion.reduceMotion
                    ColorAnimation { duration: Motion.colorDuration }
                }
            }
            GradientStop {
                position: 0.55
                color: Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, Theme.accentBackdropMidAlpha)
                Behavior on color {
                    enabled: !Motion.reduceMotion
                    ColorAnimation { duration: Motion.colorDuration }
                }
            }
            GradientStop {
                position: 1.0
                color: "transparent"
            }
        }
    }

    Rectangle {
        anchors.fill: parent
        visible: !Theme.reduceTransparency && root.source === ""
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop {
                position: 0.0
                color: Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, Theme.accentBackdropMidAlpha)
                Behavior on color {
                    enabled: !Motion.reduceMotion
                    ColorAnimation { duration: Motion.colorDuration }
                }
            }
            GradientStop {
                position: 1.0
                color: "transparent"
            }
        }
    }

    // 双缓冲预烘焙封面图（零运行时模糊）
    Image {
        anchors.fill: parent
        visible: !Theme.reduceTransparency && root._sourceA !== ""
        source: root._sourceA
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        cache: true
        opacity: 1.0 - crossFade.value
    }

    Image {
        anchors.fill: parent
        visible: !Theme.reduceTransparency && root._sourceB !== ""
        source: root._sourceB
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        cache: true
        opacity: crossFade.value
    }

    // 亮暗可读性遮罩
    Rectangle {
        anchors.fill: parent
        visible: !Theme.reduceTransparency && root.source !== ""
        color: Theme.dark ? Theme.backdropScrimDark : Theme.backdropScrimLight
    }
}
