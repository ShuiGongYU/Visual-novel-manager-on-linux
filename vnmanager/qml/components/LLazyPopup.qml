import QtQuick

// 弹层按需创建：首次 ensure() 时实例化，之后保留
Loader {
    id: root

    readonly property bool opened: item ? item.opened === true : false

    active: false

    function ensure() {
        active = true
        return item
    }
}
