import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import HAgent

// Claude-Desktop-style right-side Artifact Studio:
//   - Lists all VEX / Python / code artifacts from the current session
//   - Live editable code editor + Copy + Save as Template + 1-click Push to Houdini Wrangle
Rectangle {
    id: art
    color: Theme.bg
    signal requestClose()

    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }

    property var items: []
    property string currentTitle: ""
    property string currentLang: "vex"

    function reload(keepText) {
        if (!controller) return
        art.items = controller.artifactItems()
        var act = controller.activeArtifact()
        if (!keepText && act && act.code !== undefined) {
            art.currentTitle = act.title || (act.lang ? act.lang.toUpperCase() : "Artifact")
            art.currentLang = act.lang || "vex"
            editor.text = act.code || ""
        }
    }
    Component.onCompleted: reload(false)

    Connections {
        target: controller
        ignoreUnknownSignals: true
        function onArtifactsChanged() { art.reload(false) }
        function onSessionsChanged() { art.reload(false) }
    }

    Rectangle {
        anchors.top: parent.top; anchors.bottom: parent.bottom; anchors.left: parent.left
        width: 1; color: Theme.borderSoft
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 1
        spacing: 0

        // ---- Header ----
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            Layout.leftMargin: 14; Layout.rightMargin: 10
            spacing: 8
            Text {
                Layout.fillWidth: true
                text: art.currentTitle.length > 0 ? art.currentTitle : art.loc("Artifacts 产物面板")
                color: Theme.textBright
                font.family: Theme.fontDisplay; font.pixelSize: Theme.fSm; font.weight: Font.DemiBold
                elide: Text.ElideRight
            }
            Rectangle {
                visible: art.currentLang.length > 0
                Layout.preferredHeight: 20; Layout.preferredWidth: langLbl.implicitWidth + 10; radius: 5
                color: Theme.surface2
                Text { id: langLbl; anchors.centerIn: parent; text: art.currentLang; color: Theme.textDim; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro }
            }
            Rectangle {
                width: 26; height: 26; radius: Theme.radSm
                color: clsMa.containsMouse ? Theme.surface2 : "transparent"
                Item {
                    anchors.centerIn: parent; width: 10; height: 10
                    Rectangle { anchors.centerIn: parent; width: 11; height: 1.2; radius: 0.6; rotation: 45; antialiasing: true; color: clsMa.containsMouse ? Theme.textBright : Theme.textMute }
                    Rectangle { anchors.centerIn: parent; width: 11; height: 1.2; radius: 0.6; rotation: -45; antialiasing: true; color: clsMa.containsMouse ? Theme.textBright : Theme.textMute }
                }
                MouseArea {
                    id: clsMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: art.requestClose()
                }
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderSoft }

        // ---- Artifact picker strip (when session has multiple artifacts) ----
        Flickable {
            visible: art.items.length > 1
            Layout.fillWidth: true
            Layout.preferredHeight: visible ? 36 : 0
            contentWidth: pillRow.implicitWidth + 20
            clip: true
            Row {
                id: pillRow
                anchors.verticalCenter: parent.verticalCenter
                x: 10; spacing: 6
                Repeater {
                    model: art.items
                    delegate: Rectangle {
                        required property var modelData
                        property bool sel: modelData.code === editor.text
                        height: 24; width: Math.min(140, pLbl.implicitWidth + 16); radius: 6
                        color: sel ? Theme.accentSoft : (pMa.containsMouse ? Theme.surface2 : Theme.surface)
                        border.width: 1; border.color: sel ? Theme.accentLine : Theme.borderSoft
                        Text {
                            id: pLbl; anchors.centerIn: parent; width: parent.width - 12
                            text: modelData.title || modelData.lang
                            color: sel ? Theme.accent : Theme.textDim
                            font.family: Theme.fontBody; font.pixelSize: Theme.fMicro
                            elide: Text.ElideRight; horizontalAlignment: Text.AlignHCenter
                        }
                        MouseArea {
                            id: pMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                art.currentTitle = modelData.title || "Artifact"
                                art.currentLang = modelData.lang || "vex"
                                editor.text = modelData.code || ""
                            }
                        }
                    }
                }
            }
        }

        Rectangle { visible: art.items.length > 1; Layout.fillWidth: true; height: 1; color: Theme.borderSoft }

        // ---- Live Editable Code Editor (or clean empty state) ----
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Text {
                visible: editor.text.length === 0
                anchors.centerIn: parent
                width: parent.width - 40
                text: art.loc("点击任意代码块上的「Artifact」即可在此实时编辑、保存为模板或一键推入 Houdini Wrangle。")
                color: Theme.textMute
                font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; lineHeight: 1.5
            }

            Flickable {
                anchors.fill: parent
                anchors.margins: 10
                visible: editor.text.length > 0
                contentWidth: width
                contentHeight: Math.max(height, editor.implicitHeight + 24)
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: SmartScrollBar { }

                TextArea {
                    id: editor
                    width: parent.width
                    wrapMode: TextArea.Wrap
                    color: Theme.textBright
                    selectionColor: Theme.accentSoft
                    selectedTextColor: Theme.textBright
                    font.family: Theme.fontMono
                    font.pixelSize: Theme.fXs
                    background: Rectangle { color: Theme.codeBg; radius: Theme.radMd; border.width: 1; border.color: Theme.borderSoft }
                    padding: 12
                }
            }
        }

        // ---- Action Footer ----
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderSoft }
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 46
            Layout.leftMargin: 12; Layout.rightMargin: 12
            spacing: 6

            Pill {
                label: art.loc("复制")
                onClicked: if (controller && editor.text.length > 0) { controller.copyToClipboard(editor.text); controller.showToast(art.loc("已复制代码")) }
            }
            Pill {
                label: art.loc("存为模板")
                onClicked: if (controller && editor.text.length > 0) controller.saveArtifactAsTemplate(art.currentTitle || "VEX Snippet", editor.text, art.currentLang)
            }
            Item { Layout.fillWidth: true }
            Pill {
                label: art.loc("+ 写入 Wrangle")
                accent: true
                onClicked: if (controller && editor.text.length > 0) controller.createWrangle(editor.text)
            }
        }
    }
}
