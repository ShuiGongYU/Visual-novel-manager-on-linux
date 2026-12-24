import theme 1.0

// 显隐淡化：shown 控制目标，宿主绑定 visible: present 与 opacity: value
SpringValue {
    property bool shown: false
    readonly property bool present: shown || value > Theme.transitionEpsilon

    preset: Motion.fade
    target: shown ? 1.0 : 0.0
    settleOnLoad: true
}
