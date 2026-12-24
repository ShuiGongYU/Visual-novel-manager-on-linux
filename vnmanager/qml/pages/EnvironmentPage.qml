import QtQuick
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 运行环境页：将容器与运行器合并为同一顶栏入口，按平台能力自动隐藏分段
Item {
    id: root
    objectName: "environmentPage"

    property var navModel: NavigationModel
    property Item backdropSource: null
    property Item overlayParent: null
    property int topContentInset: Theme.controlHeightLg + Theme.spaceMd + Theme.floatInset * 2 + Theme.spaceSm
    property int bottomContentInset: Theme.dockHeight + Theme.floatInset * 3

    readonly property bool _supportsPrefixes: Boolean(AppSettings.features.prefixes)
    readonly property bool _supportsRunners: Boolean(AppSettings.features.runners)
    readonly property bool _showTabs: _supportsPrefixes && _supportsRunners
    readonly property string activeTab: {
        if (_supportsPrefixes && !_supportsRunners)
            return "prefixes"
        if (!_supportsPrefixes && _supportsRunners)
            return "runners"
        return WindowController.environmentTab === "runners" ? "runners" : "prefixes"
    }
    readonly property int _childTopInset: root.topContentInset
        + (root._showTabs ? envSegmented.height + Theme.spaceMd : 0)

    SpringValue {
        id: tabFade
        preset: Motion.fade
        settleOnLoad: true
        target: 1.0
        readonly property string tabKey: root.activeTab
        onTabKeyChanged: snap(0.0)
    }

    Item {
        id: contentLayer
        anchors.fill: parent
        opacity: tabFade.value

        PrefixesPage {
            id: prefixesView
            anchors.fill: parent
            visible: root._supportsPrefixes && root.activeTab === "prefixes"
            navModel: root.navModel
            backdropSource: root.backdropSource
            overlayParent: root.overlayParent
            topContentInset: root._childTopInset
            bottomContentInset: root.bottomContentInset
        }

        RunnersPage {
            id: runnersView
            anchors.fill: parent
            visible: root._supportsRunners && root.activeTab === "runners"
            navModel: root.navModel
            backdropSource: root.backdropSource
            overlayParent: root.overlayParent
            topContentInset: root._childTopInset
            bottomContentInset: root.bottomContentInset
        }
    }

    LSegmented {
        id: envSegmented
        objectName: "environmentSegmented"
        x: Theme.contentInset
        y: root.topContentInset
        z: 5
        visible: root._showTabs
        sourceItem: contentLayer
        floating: true
        model: [qsTr("Prefixes"), qsTr("Runners")]
        currentIndex: root.activeTab === "runners" ? 1 : 0
        onActivated: function(idx) {
            WindowController.environmentTab = (idx === 1 ? "runners" : "prefixes")
        }
    }
}
