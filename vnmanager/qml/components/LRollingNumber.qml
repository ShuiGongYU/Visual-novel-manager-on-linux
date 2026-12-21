import QtQuick
import theme 1.0

// 逐位滚动数字文本：数字字符 0-9 以弹簧无回弹纵向滚动，非数字字符保持静态
Item {
    id: root

    property string text: ""
    property color color: Theme.accent
    property font font: Theme.numeric
    property int cellHeight: Theme.digitRollHeight

    implicitWidth: charsRow.implicitWidth
    implicitHeight: cellHeight

    Row {
        id: charsRow
        anchors.verticalCenter: parent.verticalCenter
        spacing: 0

        Repeater {
            model: root.text.length

            delegate: Item {
                required property int index
                readonly property string ch: index < root.text.length ? root.text.charAt(index) : ""
                readonly property int digitVal: (ch >= "0" && ch <= "9") ? (ch.charCodeAt(0) - 48) : -1
                readonly property bool isDigit: digitVal >= 0

                width: glyphMetrics.advanceWidth(isDigit ? "0" : ch)
                height: root.cellHeight
                clip: true

                FontMetrics {
                    id: glyphMetrics
                    font: root.font
                }

                SpringValue {
                    id: digitSpring
                    preset: Motion.standard
                    value: isDigit ? digitVal : 0
                    target: isDigit ? digitVal : 0
                }

                Column {
                    visible: isDigit
                    y: -digitSpring.value * root.cellHeight

                    Repeater {
                        model: 10
                        delegate: Text {
                            required property int index
                            width: glyphMetrics.advanceWidth("0")
                            height: root.cellHeight
                            verticalAlignment: Text.AlignVCenter
                            horizontalAlignment: Text.AlignHCenter
                            text: String(index)
                            font: root.font
                            color: root.color
                        }
                    }
                }

                Text {
                    visible: !isDigit
                    anchors.verticalCenter: parent.verticalCenter
                    text: ch
                    font: root.font
                    color: root.color
                }
            }
        }
    }
}
