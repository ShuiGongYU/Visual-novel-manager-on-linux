import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0

// 数据表格：基于 TableView + HorizontalHeaderView，支持行选中、斑马纹与列排序信号
Control {
    id: root

    property alias model: tableView.model
    property int selectedRow: -1
    property int sortColumn: -1
    property int sortOrder: Qt.AscendingOrder
    property bool alternatingRows: true
    property bool transparentBackground: false
    property var columnWidthProvider: null
    property int rowHeight: Theme.controlHeightMd
    // 列表中的列用 cellComponent 渲染控件；实例需声明 row / column / rowModel 属性
    property Component cellComponent: null
    property var cellColumns: []
    // 不滚动、展开全部行时需要的高度
    readonly property real fullHeight: headerView.implicitHeight + tableView.rows * rowHeight

    signal sortRequested(int column, int order)
    signal rowClicked(int row)
    signal rowDoubleClicked(int row)
    signal rowContextMenuRequested(int row, real x, real y)

    implicitWidth: Theme.space3xl * 14
    implicitHeight: Theme.space3xl * 8

    background: Rectangle {
        visible: !root.transparentBackground
        radius: Theme.radiusCard
        color: Theme.contentBackground
        border.width: Theme.borderWidth
        border.color: Theme.separator
    }

    contentItem: ColumnLayout {
        spacing: 0

        HorizontalHeaderView {
            id: headerView
            Layout.fillWidth: true
            implicitHeight: Theme.controlHeightMd
            syncView: tableView
            clip: true

            delegate: Rectangle {
                required property int index
                required property var display

                readonly property bool isSorted: root.sortColumn === index

                implicitHeight: Theme.controlHeightMd
                implicitWidth: Math.max(Theme.space3xl * 3, headerRow.implicitWidth + Theme.spaceMd * 2)
                color: headerMouse.containsMouse ? Theme.hoverFill : Theme.secondaryFill

                Rectangle {
                    anchors.bottom: parent.bottom
                    anchors.left: parent.left
                    anchors.right: parent.right
                    height: Theme.borderWidth
                    color: Theme.separator
                }

                RowLayout {
                    id: headerRow
                    anchors.fill: parent
                    anchors.leftMargin: Theme.spaceMd
                    anchors.rightMargin: Theme.spaceMd
                    spacing: Theme.spaceXs

                    Text {
                        Layout.fillWidth: true
                        text: display !== undefined ? String(display) : ""
                        font: Theme.headline
                        color: Theme.secondaryLabel
                        elide: Text.ElideRight
                    }

                    LIcon {
                        visible: isSorted
                        name: "chevron-down"
                        size: Theme.iconSm - Theme.borderWidth * 2
                        rotation: root.sortOrder === Qt.AscendingOrder ? 180 : 0
                        color: Theme.accent
                    }
                }

                MouseArea {
                    id: headerMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        var nextOrder = (root.sortColumn === index && root.sortOrder === Qt.AscendingOrder)
                            ? Qt.DescendingOrder
                            : Qt.AscendingOrder
                        root.sortColumn = index
                        root.sortOrder = nextOrder
                        root.sortRequested(index, nextOrder)
                    }
                }
            }
        }

        TableView {
            id: tableView
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            columnSpacing: 0
            rowSpacing: 0
            boundsBehavior: Flickable.StopAtBounds
            columnWidthProvider: root.columnWidthProvider
                ? root.columnWidthProvider
                : function(col) {
                    var cols = Math.max(1, tableView.columns)
                    return Math.max(Theme.space3xl * 3, tableView.width / cols)
                }

            ScrollBar.vertical: LScrollBar {}
            ScrollBar.horizontal: LScrollBar {}

            delegate: Rectangle {
                id: cellRoot

                required property int row
                required property int column
                required property var display
                required property var model

                readonly property bool isSelected: root.selectedRow === row
                readonly property bool hasCell: root.cellComponent !== null && root.cellColumns.indexOf(column) >= 0

                implicitHeight: root.rowHeight
                implicitWidth: Theme.space3xl * 3
                color: {
                    if (isSelected)
                        return Window.active ? Theme.accentSubtle : Theme.fill
                    if (root.alternatingRows && row % 2 === 1)
                        return root.transparentBackground ? Theme.tableAltRow : Theme.secondaryFill
                    return "transparent"
                }

                Rectangle {
                    visible: !root.alternatingRows
                    anchors.bottom: parent.bottom
                    anchors.left: parent.left
                    anchors.right: parent.right
                    height: Theme.borderWidth
                    color: Theme.separator
                }

                Text {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.spaceMd
                    anchors.rightMargin: Theme.spaceMd
                    visible: !cellRoot.hasCell
                    text: display !== undefined ? String(display) : ""
                    font: Theme.body
                    color: Theme.label
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }

                MouseArea {
                    anchors.fill: parent
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onClicked: function(mouse) {
                        root.selectedRow = row
                        root.rowClicked(row)
                        if (mouse.button === Qt.RightButton) {
                            var pt = mapToItem(root, mouse.x, mouse.y)
                            root.rowContextMenuRequested(row, pt.x, pt.y)
                        }
                    }
                    onDoubleClicked: function(mouse) {
                        if (mouse.button === Qt.LeftButton) {
                            root.selectedRow = row
                            root.rowDoubleClicked(row)
                        }
                    }
                }

                Loader {
                    id: cellLoader
                    anchors.fill: parent
                    anchors.leftMargin: Theme.spaceMd
                    anchors.rightMargin: Theme.spaceMd
                    active: cellRoot.hasCell
                    sourceComponent: root.cellComponent
                }

                Binding {
                    target: cellLoader.item
                    property: "row"
                    value: cellRoot.row
                    when: cellLoader.status === Loader.Ready
                }

                Binding {
                    target: cellLoader.item
                    property: "column"
                    value: cellRoot.column
                    when: cellLoader.status === Loader.Ready
                }

                Binding {
                    target: cellLoader.item
                    property: "rowModel"
                    value: cellRoot.model
                    when: cellLoader.status === Loader.Ready
                }
            }
        }
    }
}
