import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import lvnm.app 1.0

// 独立设置窗口：顶部浮动玻璃分段栏切换设置子页
ApplicationWindow {
    id: settingsWin

    width: 820
    height: 600
    minimumWidth: 720
    minimumHeight: 480
    visible: true
    title: qsTr("Settings")
    color: Theme.windowBackground

    readonly property int _toolbarHeight: Theme.controlHeightLg + Theme.spaceMd
    property int _activeSlot: 0
    property bool _initialized: false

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

    Item {
        id: settingsBackdrop
        anchors.fill: parent

        Item {
            anchors.fill: parent
            anchors.topMargin: settingsWin._toolbarHeight + Theme.floatInset * 2 + Theme.contentInset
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
                }

                Loader {
                    id: slot1
                    anchors.fill: parent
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

        LSegmented {
            id: settingsSegmented
            objectName: "settingsSegmented"
            anchors.centerIn: parent
            model: SettingsNavigationModel.segmentedItems
            currentIndex: Math.max(0, SettingsNavigationModel.currentIndex)
            onActivated: function(idx) {
                var item = model[idx]
                if (item && item.pageId)
                    SettingsNavigationModel.activate(item.pageId)
            }
        }
    }

    Connections {
        target: SettingsNavigationModel
        function onCurrentPageIdChanged() {
            settingsWin._syncPage()
        }
    }

    Component.onCompleted: _syncPage()
}
