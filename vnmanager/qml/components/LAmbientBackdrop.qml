import QtQuick
import QtQuick.Effects
import theme 1.0

// 动态氛围背景光：在窗口底层渲染柔和低饱和光晕，为上方玻璃提供自然折射层次，关闭或减少透明度时零渲染开销
Item {
    id: root

    property color tintColor: Theme.accent
    property bool active: true

    readonly property bool _enabled: Theme.ambientGlow && active
    readonly property color _targetColor: Qt.color(tintColor)

    SpringValue {
        id: rSpring
        preset: Motion.fade
        value: root._targetColor.r
        target: root._targetColor.r
    }

    SpringValue {
        id: gSpring
        preset: Motion.fade
        value: root._targetColor.g
        target: root._targetColor.g
    }

    SpringValue {
        id: bSpring
        preset: Motion.fade
        value: root._targetColor.b
        target: root._targetColor.b
    }

    readonly property color _smoothColor: Qt.rgba(
        Math.max(0, Math.min(1, rSpring.value)),
        Math.max(0, Math.min(1, gSpring.value)),
        Math.max(0, Math.min(1, bSpring.value)),
        1.0
    )

    Loader {
        id: glowLoader
        objectName: "ambientGlowLoader"
        anchors.fill: parent
        active: root._enabled

        sourceComponent: Item {
            anchors.fill: parent
            clip: true

            // 在极低分辨率离屏表面绘制光斑再由 MultiEffect 充分虚化，消除圆形硬边并最小化 GPU 带宽
            Item {
                id: orbSource
                width: 160
                height: 120
                visible: false
                layer.enabled: true
                layer.smooth: true

                // 左上方主氛围光（为侧栏与工具栏提供层次）
                Rectangle {
                    width: parent.width * 0.82
                    height: width
                    x: -width * 0.25
                    y: -height * 0.30
                    radius: width / 2
                    color: root._smoothColor
                    opacity: 0.90
                }

                // 右下方柔和互补微光（为右侧检查器与内容区提供层次）
                Rectangle {
                    width: parent.width * 0.72
                    height: width
                    x: parent.width * 0.40
                    y: parent.height * 0.26
                    radius: width / 2
                    color: Qt.lighter(root._smoothColor, Theme.dark ? 1.18 : 1.08)
                    opacity: 0.62
                }
            }

            MultiEffect {
                anchors.fill: parent
                source: orbSource
                blurEnabled: true
                blurMax: 64
                blur: 1.0
                opacity: Theme.ambientGlowOpacity
                autoPaddingEnabled: false
            }
        }
    }
}
