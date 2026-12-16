pragma Singleton
import QtQuick
import lvnm.app 1.0

// 动效参数与减少动效偏好
QtObject {
    readonly property bool reduceMotion: ThemeController.reduceMotion
    readonly property int fadeDuration: 120

    // 弹簧预设：{ stiffness, damping }
    readonly property var follow: ({ stiffness: 900, damping: 50 })
    readonly property var settle: ({ stiffness: 280, damping: 22 })
    readonly property var soft: ({ stiffness: 260, damping: 24 })
    readonly property var lead: ({ stiffness: 620, damping: 36 })
    readonly property var trail: ({ stiffness: 190, damping: 19 })
    readonly property var pop: ({ stiffness: 520, damping: 16 })
    readonly property var fade: ({ stiffness: 420, damping: 32 })
}
