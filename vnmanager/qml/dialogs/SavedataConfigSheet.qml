import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 存档源配置面板：支持按文件夹（含排除文件）与按指定文件两种模式
LSheet {
    id: root
    objectName: "savedataConfigSheet"

    // 需提供 validateExclusions(folder, urls) 的后端，确认后经 accepted 交回结果配置
    property var backend: null
    property int modeIndex: 0
    property var folders: []
    property var files: []
    property int selectedFolderIndex: -1
    property int selectedExclusionIndex: -1
    property int selectedFileIndex: -1
    property var _prevFileGroups: []
    property string _initialDir: ""
    property string _invalidFileMsg: ""

    signal accepted(var config)

    title: qsTr("Configure Savedata Sources")
    sheetWidth: Theme.space3xl * 21

    function _urlToPath(urlVal) {
        var raw = decodeURIComponent(String(urlVal || ""))
        if (raw.indexOf("file://") === 0)
            return raw.slice(7)
        return raw
    }

    function _newId() {
        var chars = "0123456789abcdef"
        var out = ""
        for (var i = 0; i < 32; i++)
            out += chars.charAt(Math.floor(Math.random() * chars.length))
        return out
    }

    function _parentDir(pathStr) {
        var idx = pathStr.lastIndexOf("/")
        return idx > 0 ? pathStr.slice(0, idx) : "/"
    }

    function _baseName(pathStr) {
        var idx = pathStr.lastIndexOf("/")
        return idx >= 0 ? pathStr.slice(idx + 1) : pathStr
    }

    function _currentExclusions() {
        if (selectedFolderIndex < 0 || selectedFolderIndex >= folders.length)
            return []
        return folders[selectedFolderIndex].excluded || []
    }

    function openWithConfig(cfg, initialDir) {
        var data = cfg || {}
        _initialDir = String(initialDir || "")
        modeIndex = data.mode === "files" ? 1 : 0

        var loadedFolders = []
        var rawFolders = data.folders || []
        for (var i = 0; i < rawFolders.length; i++) {
            var f = rawFolders[i]
            loadedFolders.push({
                path: String(f.path || ""),
                excluded: (f.excluded || []).slice(),
                source_id: String(f.source_id || (i === 0 ? "primary" : _newId()))
            })
        }
        folders = loadedFolders
        selectedFolderIndex = loadedFolders.length > 0 ? 0 : -1
        selectedExclusionIndex = -1

        var loadedFiles = []
        var rawGroups = data.file_groups || []
        _prevFileGroups = rawGroups
        for (var g = 0; g < rawGroups.length; g++) {
            var grp = rawGroups[g]
            var grpRoot = String(grp.root || "")
            var rels = grp.files || []
            for (var k = 0; k < rels.length; k++) {
                var full = grpRoot.endsWith("/") ? (grpRoot + rels[k]) : (grpRoot + "/" + rels[k])
                loadedFiles.push(full)
            }
        }
        files = loadedFiles
        selectedFileIndex = -1
        open()
    }

    function addFolderPath(pathStr) {
        var clean = String(pathStr || "").trim()
        if (!clean)
            return
        for (var i = 0; i < folders.length; i++) {
            if (folders[i].path === clean)
                return
        }
        var next = folders.slice()
        next.push({
            path: clean,
            excluded: [],
            source_id: next.length === 0 ? "primary" : _newId()
        })
        folders = next
        selectedFolderIndex = next.length - 1
        selectedExclusionIndex = -1
    }

    function removeSelectedFolder() {
        if (selectedFolderIndex < 0 || selectedFolderIndex >= folders.length)
            return
        var next = folders.slice()
        next.splice(selectedFolderIndex, 1)
        folders = next
        if (next.length === 0)
            selectedFolderIndex = -1
        else if (selectedFolderIndex >= next.length)
            selectedFolderIndex = next.length - 1
        selectedExclusionIndex = -1
    }

    function addExclusionUrls(urls) {
        if (selectedFolderIndex < 0 || selectedFolderIndex >= folders.length)
            return
        var targetFolder = folders[selectedFolderIndex]
        var res = backend.validateExclusions(targetFolder.path, urls || [])
        if (!res.ok) {
            _invalidFileMsg = res.error || qsTr("Excluded files must be inside the selected folder.")
            invalidFileDialog.open()
            return
        }
        var merged = (targetFolder.excluded || []).slice()
        var incoming = res.files || []
        for (var i = 0; i < incoming.length; i++) {
            if (merged.indexOf(incoming[i]) === -1)
                merged.push(incoming[i])
        }
        merged.sort()
        var next = folders.slice()
        next[selectedFolderIndex] = {
            path: targetFolder.path,
            excluded: merged,
            source_id: targetFolder.source_id
        }
        folders = next
        selectedExclusionIndex = -1
    }

    function removeSelectedExclusion() {
        if (selectedFolderIndex < 0 || selectedFolderIndex >= folders.length)
            return
        var target = folders[selectedFolderIndex]
        var excl = (target.excluded || []).slice()
        if (selectedExclusionIndex < 0 || selectedExclusionIndex >= excl.length)
            return
        excl.splice(selectedExclusionIndex, 1)
        var next = folders.slice()
        next[selectedFolderIndex] = {
            path: target.path,
            excluded: excl,
            source_id: target.source_id
        }
        folders = next
        selectedExclusionIndex = -1
    }

    function addFileUrls(urls) {
        var next = files.slice()
        for (var i = 0; i < (urls || []).length; i++) {
            var p = _urlToPath(urls[i])
            if (p && next.indexOf(p) === -1)
                next.push(p)
        }
        files = next
    }

    function removeSelectedFile() {
        if (selectedFileIndex < 0 || selectedFileIndex >= files.length)
            return
        var next = files.slice()
        next.splice(selectedFileIndex, 1)
        files = next
        selectedFileIndex = -1
    }

    function buildResultConfig() {
        if (modeIndex === 0) {
            return {
                version: 1,
                mode: "folders",
                folders: folders.slice(),
                file_groups: []
            }
        }
        var prevIds = {}
        for (var i = 0; i < _prevFileGroups.length; i++) {
            var pg = _prevFileGroups[i]
            prevIds[String(pg.root || "")] = String(pg.source_id || "primary")
        }
        var grouped = {}
        var rootOrder = []
        for (var j = 0; j < files.length; j++) {
            var fpath = files[j]
            var dir = _parentDir(fpath)
            var name = _baseName(fpath)
            if (!grouped[dir]) {
                grouped[dir] = []
                rootOrder.push(dir)
            }
            if (grouped[dir].indexOf(name) === -1)
                grouped[dir].push(name)
        }
        var groups = []
        for (var g = 0; g < rootOrder.length; g++) {
            var r = rootOrder[g]
            var fList = grouped[r].slice().sort()
            var sid = prevIds[r] !== undefined ? prevIds[r] : (g === 0 ? "primary" : _newId())
            groups.push({ root: r, files: fList, source_id: sid })
        }
        return {
            version: 1,
            mode: "files",
            folders: [],
            file_groups: groups
        }
    }

    LSegmented {
        id: modeSegmented
        objectName: "savedataModeSegmented"
        Layout.alignment: Qt.AlignHCenter
        model: [qsTr("Folders"), qsTr("Specific Files")]
        currentIndex: root.modeIndex
        onActivated: function(idx) {
            root.modeIndex = idx
        }
    }

    // 按文件夹模式
    CrossFade {
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.space3xl * 8
        currentIndex: root.modeIndex

        RowLayout {
            anchors.fill: parent
            spacing: Theme.spaceMd

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: Theme.spaceSm

                Text {
                    text: qsTr("Savedata Folders")
                    font: Theme.headline
                    color: Theme.label
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: Theme.radiusCard
                    color: Theme.secondaryFill
                    border.width: Theme.borderWidth
                    border.color: Theme.separator

                    ListView {
                        id: folderListView
                        // 避免隐形高亮项空转重绘
                        highlightResizeDuration: 0
                        objectName: "savedataFolderList"
                        anchors.fill: parent
                        anchors.margins: Theme.spaceXs
                        clip: true
                        model: root.folders
                        ScrollBar.vertical: LScrollBar {}

                        delegate: Item {
                            required property var modelData
                            required property int index

                            width: ListView.view.width
                            height: Theme.controlHeightMd

                            Rectangle {
                                anchors.fill: parent
                                radius: Theme.radiusSmall
                                color: root.selectedFolderIndex === index ? Theme.accent : Qt.rgba(0, 0, 0, 0)
                            }

                            Text {
                                anchors.fill: parent
                                anchors.leftMargin: Theme.spaceSm
                                anchors.rightMargin: Theme.spaceSm
                                verticalAlignment: Text.AlignVCenter
                                text: qsTr("%1 (%2 excluded)")
                                    .arg(String(modelData.path || ""))
                                    .arg((modelData.excluded || []).length)
                                font: Theme.callout
                                color: root.selectedFolderIndex === index ? Theme.accentOn : Theme.label
                                elide: Text.ElideMiddle
                            }

                            MouseArea {
                                anchors.fill: parent
                                onClicked: {
                                    root.selectedFolderIndex = index
                                    root.selectedExclusionIndex = -1
                                }
                            }
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceSm

                    LButton {
                        objectName: "addFolderButton"
                        variant: "bordered"
                        iconName: "plus"
                        text: qsTr("Add Folder")
                        onClicked: folderDialog.open()
                    }

                    LButton {
                        objectName: "removeFolderButton"
                        variant: "bordered"
                        text: qsTr("Remove Folder")
                        enabled: root.selectedFolderIndex >= 0
                        onClicked: root.removeSelectedFolder()
                    }
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: Theme.spaceSm

                Text {
                    text: qsTr("Excluded Files for Selected Folder")
                    font: Theme.headline
                    color: Theme.label
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: Theme.radiusCard
                    color: Theme.secondaryFill
                    border.width: Theme.borderWidth
                    border.color: Theme.separator

                    ListView {
                        id: excludedListView
                        // 避免隐形高亮项空转重绘
                        highlightResizeDuration: 0
                        objectName: "savedataExcludedList"
                        anchors.fill: parent
                        anchors.margins: Theme.spaceXs
                        clip: true
                        model: root.selectedFolderIndex >= 0 && root.selectedFolderIndex < root.folders.length
                            ? (root.folders[root.selectedFolderIndex].excluded || [])
                            : []
                        ScrollBar.vertical: LScrollBar {}

                        delegate: Item {
                            required property string modelData
                            required property int index

                            width: ListView.view.width
                            height: Theme.controlHeightMd

                            Rectangle {
                                anchors.fill: parent
                                radius: Theme.radiusSmall
                                color: root.selectedExclusionIndex === index ? Theme.accent : Qt.rgba(0, 0, 0, 0)
                            }

                            Text {
                                anchors.fill: parent
                                anchors.leftMargin: Theme.spaceSm
                                anchors.rightMargin: Theme.spaceSm
                                verticalAlignment: Text.AlignVCenter
                                text: modelData
                                font: Theme.callout
                                color: root.selectedExclusionIndex === index ? Theme.accentOn : Theme.label
                                elide: Text.ElideMiddle
                            }

                            MouseArea {
                                anchors.fill: parent
                                onClicked: root.selectedExclusionIndex = index
                            }
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceSm

                    LButton {
                        objectName: "addExclusionButton"
                        variant: "bordered"
                        iconName: "plus"
                        text: qsTr("Add Excluded Files")
                        enabled: root.selectedFolderIndex >= 0
                        onClicked: exclusionFileDialog.open()
                    }

                    LButton {
                        objectName: "removeExclusionButton"
                        variant: "bordered"
                        text: qsTr("Remove Exclusion")
                        enabled: root.selectedExclusionIndex >= 0
                        onClicked: root.removeSelectedExclusion()
                    }
                }
            }
        }

        // 按指定文件模式
        ColumnLayout {
            anchors.fill: parent
            spacing: Theme.spaceSm

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: Theme.radiusCard
                color: Theme.secondaryFill
                border.width: Theme.borderWidth
                border.color: Theme.separator

                ListView {
                    id: fileListView
                    // 避免隐形高亮项空转重绘
                    highlightResizeDuration: 0
                    objectName: "savedataFileList"
                    anchors.fill: parent
                    anchors.margins: Theme.spaceXs
                    clip: true
                    model: root.files
                    ScrollBar.vertical: LScrollBar {}

                    delegate: Item {
                        required property string modelData
                        required property int index

                        width: ListView.view.width
                        height: Theme.controlHeightMd

                        Rectangle {
                            anchors.fill: parent
                            radius: Theme.radiusSmall
                            color: root.selectedFileIndex === index ? Theme.accent : Qt.rgba(0, 0, 0, 0)
                        }

                        Text {
                            anchors.fill: parent
                            anchors.leftMargin: Theme.spaceSm
                            anchors.rightMargin: Theme.spaceSm
                            verticalAlignment: Text.AlignVCenter
                            text: modelData
                            font: Theme.callout
                            color: root.selectedFileIndex === index ? Theme.accentOn : Theme.label
                            elide: Text.ElideMiddle
                        }

                        MouseArea {
                            anchors.fill: parent
                            onClicked: root.selectedFileIndex = index
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                LButton {
                    objectName: "addFilesButton"
                    variant: "bordered"
                    iconName: "plus"
                    text: qsTr("Add Files")
                    onClicked: filesDialog.open()
                }

                LButton {
                    objectName: "removeFilesButton"
                    variant: "bordered"
                    text: qsTr("Remove")
                    enabled: root.selectedFileIndex >= 0
                    onClicked: root.removeSelectedFile()
                }
            }
        }
    }

    footerData: [
        Item { Layout.fillWidth: true },
        LButton {
            objectName: "cancelSavedataConfigButton"
            variant: "bordered"
            text: qsTr("Cancel")
            onClicked: root.close()
        },
        LButton {
            objectName: "saveSavedataConfigButton"
            variant: "prominent"
            text: qsTr("Save")
            onClicked: {
                root.accepted(root.buildResultConfig())
                root.close()
            }
        }
    ]

    FolderDialog {
        id: folderDialog
        title: qsTr("Select Savedata Folder")
        currentFolder: root._initialDir !== "" ? ("file://" + root._initialDir) : ""
        onAccepted: root.addFolderPath(root._urlToPath(selectedFolder))
    }

    FileDialog {
        id: exclusionFileDialog
        title: qsTr("Select Files to Exclude")
        fileMode: FileDialog.OpenFiles
        currentFolder: (root.selectedFolderIndex >= 0 && root.selectedFolderIndex < root.folders.length)
            ? ("file://" + root.folders[root.selectedFolderIndex].path)
            : ""
        onAccepted: root.addExclusionUrls(selectedFiles)
    }

    FileDialog {
        id: filesDialog
        title: qsTr("Select Savedata Files")
        fileMode: FileDialog.OpenFiles
        currentFolder: root._initialDir !== "" ? ("file://" + root._initialDir) : ""
        onAccepted: root.addFileUrls(selectedFiles)
    }

    LDialog {
        id: invalidFileDialog
        objectName: "savedataInvalidFileDialog"
        parent: root.parent
        sourceItem: root.sourceItem
        title: qsTr("Invalid File")

        ColumnLayout {
            width: invalidFileDialog.availableWidth
            spacing: Theme.spaceMd

            Text {
                Layout.fillWidth: true
                text: root._invalidFileMsg
                font: Theme.body
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                LButton {
                    variant: "prominent"
                    text: qsTr("OK")
                    onClicked: invalidFileDialog.accept()
                }
            }
        }
    }
}
