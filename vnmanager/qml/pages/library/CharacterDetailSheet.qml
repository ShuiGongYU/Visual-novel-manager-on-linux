import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import theme 1.0
import components 1.0
import vnmanager.app 1.0

// 角色详情弹层：头像与模糊状态随 assetRevision 实时更新，简介默认隐藏剧透
LSheet {
    id: root
    objectName: "characterDetailSheet"

    property var characterData: ({})
    readonly property string charId: String((characterData && characterData.id) || "")
    readonly property string imgUrl: String((characterData && characterData.imageUrl) || "")
    readonly property string localImgPath: String((characterData && characterData.localImagePath) || "")
    readonly property bool imgSensitive: Boolean(characterData && characterData.sensitive)
    readonly property var imgState: {
        var _rev = GameDetail.assetRevision
        return GameDetail.imageState(root.imgUrl, root.localImgPath, root.imgSensitive, "characters")
    }
    readonly property bool hasSpoiler: Boolean(characterData && characterData.hasSpoiler)
    property int _spoilerRev: 0
    readonly property bool spoilerShown: {
        var _s = root._spoilerRev
        return GameDetail.isCharacterSpoilerRevealed(root.charId)
    }
    readonly property string displayDesc: root.spoilerShown
        ? String((characterData && characterData.descriptionFull) || "")
        : String((characterData && characterData.description) || "")

    title: String((characterData && characterData.name) || qsTr("Character"))
    sheetWidth: Math.min(parent ? parent.width - Theme.space2xl * 2 : Theme.space3xl * 17, Theme.space3xl * 17)

    Connections {
        target: GameDetail
        function onSpoilersChanged() { root._spoilerRev += 1 }
    }

    function openCharacter(data) {
        characterData = data || ({})
        open()
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.spaceLg

        Rectangle {
            Layout.preferredWidth: 120
            Layout.preferredHeight: 160
            Layout.alignment: Qt.AlignTop
            radius: Theme.radiusCard
            color: Theme.secondaryFill

            Text {
                anchors.centerIn: parent
                visible: charImg.status !== Image.Ready
                text: String((root.characterData && root.characterData.name) || "?").charAt(0).toUpperCase()
                font: Theme.largeTitle
                color: Theme.secondaryLabel
            }

            LRoundedImage {
                id: charImg
                anchors.fill: parent
                blurred: Boolean(root.imgState && root.imgState.blurred)
                source: String((root.imgState && root.imgState.localUrl) || "")
                radius: Theme.radiusCard
                fillMode: Image.PreserveAspectCrop
                verticalAlignment: Image.AlignTop
                asynchronous: true
            }

            Rectangle {
                anchors.fill: parent
                radius: Theme.radiusCard
                visible: Boolean(root.imgState && root.imgState.blurred) && charImg.status === Image.Ready
                color: Qt.rgba(0, 0, 0, 0.35)

                Text {
                    anchors.centerIn: parent
                    width: parent.width - Theme.spaceSm * 2
                    text: qsTr("Click to reveal")
                    font: Theme.footnote
                    color: Theme.textOnMedia
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                }

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: GameDetail.revealImage(root.imgUrl)
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            spacing: Theme.spaceSm

            Text {
                Layout.fillWidth: true
                visible: String((root.characterData && root.characterData.originalName) || "") !== ""
                text: String((root.characterData && root.characterData.originalName) || "")
                textFormat: Text.PlainText
                font: Theme.callout
                color: Theme.secondaryLabel
                wrapMode: Text.WordWrap
            }

            LBadge {
                visible: String((root.characterData && root.characterData.role) || "") !== ""
                text: String((root.characterData && root.characterData.role) || "")
                variant: "accent"
            }

            GridLayout {
                Layout.fillWidth: true
                columns: 2
                rowSpacing: Theme.spaceXs
                columnSpacing: Theme.spaceMd

                Text {
                    visible: String((root.characterData && root.characterData.birthday) || "") !== ""
                    text: qsTr("Birthday")
                    font: Theme.footnote
                    color: Theme.secondaryLabel
                }
                Text {
                    visible: String((root.characterData && root.characterData.birthday) || "") !== ""
                    text: String((root.characterData && root.characterData.birthday) || "")
                    textFormat: Text.PlainText
                    font: Theme.callout
                    color: Theme.label
                }

                Text {
                    visible: String((root.characterData && root.characterData.bloodType) || "") !== ""
                    text: qsTr("Blood Type")
                    font: Theme.footnote
                    color: Theme.secondaryLabel
                }
                Text {
                    visible: String((root.characterData && root.characterData.bloodType) || "") !== ""
                    text: String((root.characterData && root.characterData.bloodType) || "")
                    textFormat: Text.PlainText
                    font: Theme.callout
                    color: Theme.label
                }

                Text {
                    visible: Number((root.characterData && root.characterData.height) || 0) > 0
                    text: qsTr("Height")
                    font: Theme.footnote
                    color: Theme.secondaryLabel
                }
                Text {
                    visible: Number((root.characterData && root.characterData.height) || 0) > 0
                    text: Number((root.characterData && root.characterData.height) || 0) + " cm"
                    font: Theme.callout
                    color: Theme.label
                }

                Text {
                    visible: Number((root.characterData && root.characterData.weight) || 0) > 0
                    text: qsTr("Weight")
                    font: Theme.footnote
                    color: Theme.secondaryLabel
                }
                Text {
                    visible: Number((root.characterData && root.characterData.weight) || 0) > 0
                    text: Number((root.characterData && root.characterData.weight) || 0) + " kg"
                    font: Theme.callout
                    color: Theme.label
                }

                Text {
                    visible: String((root.characterData && root.characterData.measurements) || "") !== ""
                    text: qsTr("Measurements")
                    font: Theme.footnote
                    color: Theme.secondaryLabel
                }
                Text {
                    visible: String((root.characterData && root.characterData.measurements) || "") !== ""
                    text: String((root.characterData && root.characterData.measurements) || "")
                    textFormat: Text.PlainText
                    font: Theme.callout
                    color: Theme.label
                }

                Text {
                    visible: String((root.characterData && root.characterData.voiceActorsText) || "") !== ""
                    text: qsTr("Voice Actor")
                    font: Theme.footnote
                    color: Theme.secondaryLabel
                }
                Text {
                    Layout.fillWidth: true
                    visible: String((root.characterData && root.characterData.voiceActorsText) || "") !== ""
                    text: String((root.characterData && root.characterData.voiceActorsText) || "")
                    textFormat: Text.PlainText
                    font: Theme.callout
                    color: Theme.label
                    wrapMode: Text.WordWrap
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        visible: root.hasSpoiler

        Item { Layout.fillWidth: true }

        LButton {
            objectName: "characterSpoilerToggle"
            variant: "plain"
            leftPadding: Theme.spaceSm
            rightPadding: Theme.spaceSm
            Layout.rightMargin: -Theme.spaceSm
            text: root.spoilerShown ? qsTr("Hide Spoilers") : qsTr("Show Spoilers")
            onClicked: GameDetail.setCharacterSpoilerRevealed(root.charId, !root.spoilerShown)
        }
    }

    Flickable {
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(descText.implicitHeight + Theme.spaceSm * 2, 200)
        visible: root.displayDesc !== "" || root.hasSpoiler
        clip: true
        contentWidth: width
        contentHeight: descText.implicitHeight + Theme.spaceSm * 2
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: LScrollBar {}

        Text {
            id: descText
            width: parent.width
            text: root.displayDesc !== ""
                ? root.displayDesc
                : qsTr("Description is hidden because it contains spoilers.")
            textFormat: Text.PlainText
            font: Theme.body
            color: Theme.label
            wrapMode: Text.WordWrap
        }
    }

    footerData: [
        Item { Layout.fillWidth: true },
        LButton {
            variant: "bordered"
            text: qsTr("Close")
            onClicked: root.close()
        }
    ]
}
