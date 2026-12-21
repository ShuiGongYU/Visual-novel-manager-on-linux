import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "../dialogs"

// 主窗口内设置页：顶部内嵌分段切换子页，内容区可滚至顶部浮动栏与底部 Dock 下方
Item {
    id: root
    objectName: "settingsPage"

    property var navModel: NavigationModel
    property Item backdropSource: null
    property Item dialogBackground: null
    property Item overlayParent: null
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
    property int bottomContentInset: Theme.dockHeight + Theme.floatInset * 3

    property int _activeSlot: 0
    property bool _initialized: false

    readonly property Item _effectiveOverlayParent: overlayParent ? overlayParent : root
    readonly property Item _effectiveBackdrop: backdropSource ? backdropSource : root
    readonly property Item _effectiveDialogBg: dialogBackground ? dialogBackground : root

    function notify(titleText, messageText) {
        noticeDialog.show(titleText, messageText)
    }

    function _configureLoadedPage(item) {
        if (!item)
            return
        if ("backdropSource" in item)
            item.backdropSource = root._effectiveBackdrop
        if ("dialogBackground" in item)
            item.dialogBackground = root._effectiveDialogBg
        if ("overlayParent" in item)
            item.overlayParent = root._effectiveOverlayParent
        if ("topContentInset" in item)
            item.topContentInset = root.topContentInset + segmentedBar.height + Theme.spaceMd
        if ("bottomContentInset" in item)
            item.bottomContentInset = root.bottomContentInset
    }

    function _syncPage() {
        var src = SettingsNavigationModel.currentSource
        if (!src || src.toString() === "")
            return
        if (!_initialized) {
            _initialized = true
            slot0.setSource(src, { navModel: SettingsNavigationModel })
            return
        }
        var nextSlot = 1 - _activeSlot
        var targetLoader = nextSlot === 0 ? slot0 : slot1
        targetLoader.setSource(src, { navModel: SettingsNavigationModel })
        _activeSlot = nextSlot
    }

    onTopContentInsetChanged: {
        _configureLoadedPage(slot0.item)
        _configureLoadedPage(slot1.item)
    }

    onBottomContentInsetChanged: {
        _configureLoadedPage(slot0.item)
        _configureLoadedPage(slot1.item)
    }

    onBackdropSourceChanged: {
        _configureLoadedPage(slot0.item)
        _configureLoadedPage(slot1.item)
    }

    onVisibleChanged: {
        if (!visible && root.Window.window && root.Window.window.activeFocusItem)
            root.Window.window.activeFocusItem.focus = false
    }

    // 子页铺满整页，通过 topContentInset/bottomContentInset 穿透顶部玻璃栏与底部 Dock
    CrossFade {
        id: pageFade
        anchors.fill: parent
        anchors.leftMargin: Theme.contentInset
        anchors.rightMargin: Theme.contentInset
        currentIndex: root._activeSlot

        Loader {
            id: slot0
            anchors.fill: parent
            onLoaded: root._configureLoadedPage(item)
        }

        Loader {
            id: slot1
            anchors.fill: parent
            onLoaded: root._configureLoadedPage(item)
        }
    }

    // 内嵌分段栏：位于顶栏下方，避免浅色玻璃叠浅色玻璃
    RowLayout {
        id: segmentedBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.topMargin: root.topContentInset
        anchors.leftMargin: Theme.contentInset
        anchors.rightMargin: Theme.contentInset
        height: settingsSegmented.implicitHeight
        z: 5

        Item { Layout.fillWidth: true }

        LSegmented {
            id: settingsSegmented
            objectName: "settingsSegmented"
            compact: segmentedBar.width < 920
            model: SettingsNavigationModel.segmentedItems
            currentIndex: Math.max(0, SettingsNavigationModel.currentIndex)
            onActivated: function(idx) {
                var item = model[idx]
                if (item && item.pageId)
                    SettingsNavigationModel.activate(item.pageId)
            }
        }

        Item { Layout.fillWidth: true }
    }

    GdriveLoginSheet {
        id: gdriveLoginSheet
        parent: root._effectiveOverlayParent
        sourceItem: root._effectiveBackdrop
    }

    NoticeDialog {
        id: noticeDialog
        objectName: "settingsNoticeDialog"
        parent: root._effectiveOverlayParent
        backgroundItem: root._effectiveDialogBg
    }

    Connections {
        target: SettingsNavigationModel
        function onCurrentPageIdChanged() {
            root._syncPage()
        }
    }

    Connections {
        target: AppSettings
        function onErrorOccurred(title, text) {
            root.notify(title, text)
        }
        function onInfoRequested(title, text) {
            root.notify(title, text)
        }
    }

    Connections {
        target: GdriveAuth
        function onErrorOccurred(title, text) {
            root.notify(title, text)
        }
        function onLoggedIn() {
            root.notify(qsTr("Connected"), qsTr("Successfully signed in to Google Drive."))
        }
    }

    Component.onCompleted: _syncPage()
}
