.pragma library

var _active = null

// 新提示出现时立即关闭旧提示，避免快速切换选项时重叠残影
function claim(tip) {
    if (_active && _active !== tip && _active.dismissImmediately)
        _active.dismissImmediately()
    _active = tip
}

function release(tip) {
    if (_active === tip)
        _active = null
}
