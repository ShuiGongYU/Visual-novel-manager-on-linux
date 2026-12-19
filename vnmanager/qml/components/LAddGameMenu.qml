import QtQuick
import QtQuick.Controls.Basic
import theme 1.0
import vnmanager.app 1.0

// 「添加游戏」入口菜单：从文件夹批量导入或手动添加单个游戏
LMenu {
    objectName: "addGameMenu"

    LMenuItem {
        objectName: "addGameFromFolderItem"
        iconName: "folder"
        text: qsTr("Add Game Library…")
        onTriggered: ImportCenter.openAddLibrary()
    }

    LMenuItem {
        objectName: "addGameManuallyItem"
        iconName: "plus"
        text: qsTr("Add Manually…")
        onTriggered: GameEditor.startCreate()
    }
}
