import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0
import "dialogs"

// 独立设置窗口：顶部浮动玻璃分段栏切换设置子页，窗口级面板与提示框统一挂在画布上
ApplicationWindow {
    id: settingsWin

    width: 920
    height: 620
    minimumWidth: 840
    minimumHeight: 480
    visible: true
    title: qsTr("Settings")
    color: Theme.windowBackground

    readonly property int _toolbarHeight: Theme.controlHeightLg + Theme.spaceMd
    property int _activeSlot: 0
    property bool _initialized: false

    function notify(titleText, messageText) {
        noticeDialog.show(titleText, messageText)
    }

    function _configureLoadedPage(item) {
        if (!item)
            return
        if ("backdropSource" in item)
            item.backdropSource = settingsBackdrop
        if ("dialogBackground" in item)
            item.dialogBackground = settingsCanvas
        if ("overlayParent" in item)
            item.overlayParent = settingsCanvas
        if ("topContentInset" in item)
            item.topContentInset = settingsWin._toolbarHeight + Theme.floatInset * 2 + Theme.spaceMd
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

    // 关闭前让输入框失焦，触发未提交文本的写盘
    onClosing: {
        if (activeFocusItem)
            activeFocusItem.focus = false
    }

    Item {
        id: settingsCanvas
        anchors.fill: parent

        Item {
            id: settingsBackdrop
            anchors.fill: parent

            LAmbientBackdrop {
                objectName: "settingsAmbientBackdrop"
                anchors.fill: parent
            }

            Item {
                anchors.fill: parent
                anchors.leftMargin: Theme.contentInset
                anchors.rightMargin: Theme.contentInset
                anchors.bottomMargin: Theme.contentInset

                CrossFade {
                    id: pageFade
                    anchors.fill: parent
                    currentIndex: settingsWin._activeSlot

                    Loader {
                        id: slot0
                        anchors.fill: parent
                        onLoaded: settingsWin._configureLoadedPage(item)
                    }

                    Loader {
                        id: slot1
                        anchors.fill: parent
                        onLoaded: settingsWin._configureLoadedPage(item)
                    }
                }
            }
        }

        LGlass {
            id: settingsToolbar
            level: "regular"
            radius: Theme.radiusPanel
            sourceItem: settingsBackdrop
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.floatInset
            height: settingsWin._toolbarHeight

            LWindowDragArea {
                anchors.fill: parent
                targetWindow: settingsWin
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.spaceMd
                anchors.rightMargin: Theme.spaceMd
                spacing: Theme.spaceSm

                Item {
                    Layout.fillWidth: true
                }

                LSegmented {
                    id: settingsSegmented
                    objectName: "settingsSegmented"
                    compact: settingsToolbar.width < 920
                    model: SettingsNavigationModel.segmentedItems
                    currentIndex: Math.max(0, SettingsNavigationModel.currentIndex)
                    onActivated: function(idx) {
                        var item = model[idx]
                        if (item && item.pageId)
                            SettingsNavigationModel.activate(item.pageId)
                    }
                }

                Item {
                    Layout.fillWidth: true
                }

                LWindowControls {
                    targetWindow: settingsWin
                    showDivider: false
                }
            }
        }

        EnvVarManagerSheet {
            id: envVarManagerSheet
            owner: "settings"
            parent: settingsCanvas
            sourceItem: settingsBackdrop
        }

        GdriveLoginSheet {
            id: gdriveLoginSheet
            parent: settingsCanvas
            sourceItem: settingsBackdrop
        }

        NoticeDialog {
            id: noticeDialog
            objectName: "settingsNoticeDialog"
            parent: settingsCanvas
            backgroundItem: settingsCanvas
        }
    }

    Connections {
        target: SettingsNavigationModel
        function onCurrentPageIdChanged() {
            settingsWin._syncPage()
        }
    }

    Connections {
        target: AppSettings
        function onErrorOccurred(title, text) {
            settingsWin.notify(title, text)
        }
        function onInfoRequested(title, text) {
            settingsWin.notify(title, text)
        }
    }

    Connections {
        target: GdriveAuth
        function onErrorOccurred(title, text) {
            settingsWin.notify(title, text)
        }
        function onLoggedIn() {
            settingsWin.notify(qsTr("Connected"), qsTr("Successfully signed in to Google Drive."))
        }
    }

    Connections {
        target: LibrarySources
        function onErrorOccurred(title, text) {
            if (settingsWin.active)
                settingsWin.notify(title, text)
        }
    }

    Connections {
        target: ScanResult
        function onErrorOccurred(title, text) {
            if (settingsWin.active)
                settingsWin.notify(title, text)
        }
    }

    Component.onCompleted: _syncPage()
}
