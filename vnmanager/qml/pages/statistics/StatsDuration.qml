import QtQuick
import theme 1.0
import components 1.0

// 大号滚动时长：不足 1 小时只显示分钟
Row {
    id: root

    property int hours: 0
    property int minutes: 0

    spacing: Theme.spaceXs

    component UnitText: Text {
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Theme.spaceXs
        font: Theme.headline
        color: Theme.label
    }

    LRollingNumber {
        visible: root.hours > 0
        text: String(root.hours)
        font: Theme.largeTitle
        color: Theme.label
        cellHeight: Theme.statsHeroDigitHeight
    }

    UnitText {
        visible: root.hours > 0
        text: qsTr("hr")
    }

    LRollingNumber {
        text: String(root.minutes)
        font: Theme.largeTitle
        color: Theme.label
        cellHeight: Theme.statsHeroDigitHeight
    }

    UnitText {
        text: qsTr("min")
    }
}
