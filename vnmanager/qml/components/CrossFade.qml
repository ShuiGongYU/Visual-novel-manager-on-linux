import QtQuick
import theme 1.0

// 双层交叉淡化容器：切换 currentIndex 或 stateKey 时旧层淡出、新层淡入
Item {
    id: root

    property int currentIndex: 0
    property string stateKey: ""
    default property alias contentData: stackHost.data

    readonly property alias enterSpring: enterSpring
    readonly property alias exitSpring: exitSpring

    property int _activeIndex: 0
    property int _prevIndex: -1
    property real _reduceOpacity: 1

    function _syncLayers() {
        var count = stackHost.children.length
        for (var i = 0; i < count; i++) {
            var child = stackHost.children[i]
            var isCur = (i === root._activeIndex)
            var isPrev = (i === root._prevIndex && i !== root._activeIndex)
            var op = 0
            if (isCur) {
                op = Motion.reduceMotion ? root._reduceOpacity : enterSpring.value
            } else if (isPrev) {
                op = Motion.reduceMotion ? (1 - root._reduceOpacity) : exitSpring.value
            }
            child.opacity = op
            child.visible = op > 0.001
        }
    }

    function _triggerSwap(nextIdx) {
        if (nextIdx === root._activeIndex && root._prevIndex === -1) {
            _syncLayers()
            return
        }
        root._prevIndex = root._activeIndex
        root._activeIndex = nextIdx
        enterSpring.jump(0)
        enterSpring.target = 1
        exitSpring.jump(1)
        exitSpring.target = 0
        if (Motion.reduceMotion) {
            reduceAnim.stop()
            root._reduceOpacity = 0
            reduceAnim.start()
        }
        _syncLayers()
    }

    onCurrentIndexChanged: _triggerSwap(currentIndex)
    onStateKeyChanged: _triggerSwap(currentIndex)

    SpringValue {
        id: enterSpring
        objectName: "enterSpring"
        preset: Motion.fade
        value: 1
        target: 1
        onValueChanged: root._syncLayers()
    }

    SpringValue {
        id: exitSpring
        objectName: "exitSpring"
        preset: Motion.fade
        value: 0
        target: 0
        onValueChanged: root._syncLayers()
    }

    NumberAnimation {
        id: reduceAnim
        target: root
        property: "_reduceOpacity"
        from: 0
        to: 1
        duration: Motion.fadeDuration
    }

    on_ReduceOpacityChanged: _syncLayers()

    Item {
        id: stackHost
        anchors.fill: parent
        onChildrenChanged: root._syncLayers()
    }

    Component.onCompleted: {
        _activeIndex = currentIndex
        _syncLayers()
    }
}
