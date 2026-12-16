import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import lvnm.app 1.0

// LVNM 主窗口外壳：浮动玻璃侧栏、浮动工具栏、跨页面交叉淡化区与退出同步确认
ApplicationWindow {
    id: root

    minimumWidth: 960
    minimumHeight: 600
    width: 1200
    height: 800
    visible: true
    title: "LVNM"
    color: Theme.windowBackground

    readonly property int _sidebarWidth: Theme.space3xl * 7
    readonly property int _toolbarHeight: Theme.controlHeightLg + Theme.spaceMd
    readonly property alias toast: globalToast

    property int _normalWidth: 1200
    property int _normalHeight: 800
    property int _activeSlot: 0
    property bool _initialized: false

    function showToast(text, kind, duration) {
        globalToast.show(text, kind, duration)
    }

    function openSettings() {
        if (!settingsLoader.active) {
            settingsLoader.active = true
        } else if (settingsLoader.item) {
            settingsLoader.item.show()
            settingsLoader.item.raise()
            settingsLoader.item.requestActivate()
        }
    }

    function _closeSettingsWindow() {
        if (settingsLoader.item)
            settingsLoader.item.close()
        settingsLoader.active = false
    }

    function _syncPage() {
        var src = NavigationModel.currentSource
        if (!src || src.toString() === "")
            return
        if (!_initialized) {
            _initialized = true
            slot0.setSource(src, { navModel: NavigationModel })
            return
        }
        var nextSlot = 1 - _activeSlot
        var targetLoader = nextSlot === 0 ? slot0 : slot1
        targetLoader.setSource(src, { navModel: NavigationModel })
        _activeSlot = nextSlot
    }

    onWidthChanged: {
        if (visibility === Window.Windowed && width >= minimumWidth)
            _normalWidth = width
    }

    onHeightChanged: {
        if (visibility === Window.Windowed && height >= minimumHeight)
            _normalHeight = height
    }

    onClosing: function(close) {
        if (WindowController.forceClose) {
            LegacyBridge.close_all()
            root._closeSettingsWindow()
            close.accepted = true
            return
        }

        WindowController.saveGeometry(
            root._normalWidth,
            root._normalHeight,
            root.visibility === Window.Maximized
        )

        if (WindowController.hasRunningCritical()) {
            close.accepted = false
            syncConfirmDialog.open()
            return
        }

        LegacyBridge.close_all()
        root._closeSettingsWindow()
        close.accepted = true
    }

    Shortcut {
        sequence: "Ctrl+F"
        onActivated: searchField.forceActiveFocus()
    }

    Shortcut {
        sequence: "Ctrl+,"
        onActivated: root.openSettings()
    }

    Loader {
        id: settingsLoader
        active: false
        source: Qt.resolvedUrl("SettingsWindow.qml")
    }

    Connections {
        target: settingsLoader.item
        function onClosing() {
            Qt.callLater(function() {
                settingsLoader.active = false
            })
        }
    }

    Connections {
        target: NavigationModel
        function onCurrentPageIdChanged() {
            root._syncPage()
        }
    }

    Connections {
        target: WindowController
        function onCriticalThreadsFinished() {
            if (syncWaitDialog.opened)
                syncWaitDialog.close()
            WindowController.forceClose = true
            root.close()
        }
    }

    Item {
        id: mainCanvas
        anchors.fill: parent

        Item {
            id: backdropHost
            anchors.fill: parent

            Item {
                anchors.fill: parent
                anchors.leftMargin: root._sidebarWidth + Theme.floatInset * 2 + Theme.contentInset
                anchors.topMargin: root._toolbarHeight + Theme.floatInset * 2 + Theme.contentInset
                anchors.rightMargin: Theme.contentInset
                anchors.bottomMargin: Theme.contentInset

                CrossFade {
                    id: pageFade
                    anchors.fill: parent
                    currentIndex: root._activeSlot

                    Loader {
                        id: slot0
                        anchors.fill: parent
                    }

                    Loader {
                        id: slot1
                        anchors.fill: parent
                    }
                }
            }
        }

        // 左侧浮动玻璃侧栏
        LGlass {
            id: floatingSidebar
            level: "thick"
            radius: Theme.radiusPanel
            sourceItem: backdropHost
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.margins: Theme.floatInset
            width: root._sidebarWidth

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Theme.spaceMd
                spacing: Theme.spaceMd

                Text {
                    Layout.leftMargin: Theme.spaceMd
                    Layout.topMargin: Theme.spaceXs
                    text: "LVNM"
                    font: Theme.title1
                    color: Theme.label
                }

                LNavRail {
                    id: navRail
                    objectName: "navRail"
                    Layout.fillWidth: true
                    model: NavigationModel.navRailItems
                    currentIndex: Math.max(0, NavigationModel.currentNavRailIndex)
                    onActivated: function(idx) {
                        var item = model[idx]
                        if (item && item.pageId)
                            NavigationModel.activate(item.pageId)
                    }
                }

                Item {
                    Layout.fillHeight: true
                }
            }
        }

        // 顶部浮动玻璃工具栏
        LGlass {
            id: floatingToolbar
            level: "regular"
            radius: Theme.radiusPanel
            sourceItem: backdropHost
            anchors.left: floatingSidebar.right
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.floatInset
            height: root._toolbarHeight

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.spaceLg
                anchors.rightMargin: Theme.spaceMd
                spacing: Theme.spaceMd

                Text {
                    objectName: "pageTitleText"
                    text: NavigationModel.currentTitle
                    font: Theme.title2
                    color: Theme.label
                    elide: Text.ElideRight
                }

                Item {
                    Layout.fillWidth: true
                }

                LTextField {
                    id: searchField
                    objectName: "searchField"
                    Layout.preferredWidth: Theme.space3xl * 7
                    leadingIcon: "search"
                    placeholderText: qsTr("Search...")
                }

                LIconButton {
                    id: settingsBtn
                    objectName: "settingsButton"
                    iconName: "settings"
                    tooltipText: qsTr("Settings")
                    onClicked: root.openSettings()
                }
            }
        }

        LToast {
            id: globalToast
            objectName: "globalToast"
            parent: mainCanvas
            sourceItem: backdropHost
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: Theme.spaceXl
            z: 10
        }
    }

    // 关键同步线程未结束时的退出确认框
    LDialog {
        id: syncConfirmDialog
        objectName: "syncConfirmDialog"
        parent: mainCanvas
        backgroundItem: mainCanvas
        implicitWidth: Math.max(Theme.space3xl * 13, syncConfirmButtons.implicitWidth + leftPadding + rightPadding)
        title: qsTr("Cloud Sync in Progress")

        ColumnLayout {
            width: syncConfirmDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Google Drive sync is still running. Do you want to wait for it to finish before exiting?")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            RowLayout {
                id: syncConfirmButtons
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                LButton {
                    objectName: "forceQuitButton"
                    variant: "bordered"
                    destructive: true
                    text: qsTr("Force quit")
                    onClicked: {
                        syncConfirmDialog.close()
                        WindowController.forceClose = true
                        root.close()
                    }
                }

                Item {
                    Layout.fillWidth: true
                }

                LButton {
                    objectName: "cancelQuitButton"
                    variant: "bordered"
                    text: qsTr("Cancel")
                    onClicked: syncConfirmDialog.reject()
                }

                LButton {
                    objectName: "waitSyncButton"
                    variant: "prominent"
                    text: qsTr("Wait for sync")
                    onClicked: {
                        syncConfirmDialog.close()
                        syncWaitDialog.open()
                        WindowController.waitForCritical()
                    }
                }
            }
        }
    }

    // 等待关键线程结束的不可取消进度弹窗
    LDialog {
        id: syncWaitDialog
        objectName: "syncWaitDialog"
        parent: mainCanvas
        sourceItem: mainCanvas
        closePolicy: Popup.NoAutoClose
        implicitWidth: Theme.space3xl * 13
        title: qsTr("Cloud Sync")

        ColumnLayout {
            width: syncWaitDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: qsTr("Waiting for Google Drive sync to finish...")
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LProgressBar {
                Layout.fillWidth: true
                indeterminate: true
            }
        }
    }

    Component.onCompleted: {
        var geom = WindowController.restoreGeometry()
        if (geom) {
            if (geom.width > 0)
                root.width = Math.max(root.minimumWidth, geom.width)
            if (geom.height > 0)
                root.height = Math.max(root.minimumHeight, geom.height)
            root._normalWidth = root.width
            root._normalHeight = root.height
            if (geom.maximized)
                root.visibility = Window.Maximized
        }
        _syncPage()
    }
}
