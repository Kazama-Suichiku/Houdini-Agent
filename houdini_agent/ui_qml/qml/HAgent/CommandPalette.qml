import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import HAgent

// Claude / Spotlight-style Ctrl+K Command Palette:
// Fuzzy searches Commands, Sessions, Models, and Live Houdini Scene Nodes with keyboard nav.
Popup {
    id: pal
    parent: Overlay.overlay
    x: parent ? Math.round((parent.width - width) / 2) : 0
    y: parent ? Math.round(Math.max(48, parent.height * 0.14)) : 60
    width: parent ? Math.min(540, parent.width - 32) : 500
    padding: 0
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }

    property var items: []
    property int currentIndex: 0

    function openPalette() {
        searchField.text = ""
        refresh("")
        open()
        Qt.callLater(function() { searchField.forceActiveFocus() })
    }
    function refresh(q) {
        items = controller ? controller.commandPaletteItems(q || "") : []
        currentIndex = items.length > 0 ? 0 : -1
    }
    function activate(idx) {
        if (idx < 0 || idx >= items.length) return
        var it = items[idx]
        close()
        if (controller) controller.runPaletteItem(it.kind, it.val)
    }

    Overlay.modal: Rectangle { color: Qt.rgba(0.03, 0.03, 0.04, 0.45) }

    background: Rectangle {
        color: Theme.panel
        border.color: Theme.border
        border.width: 1
        radius: Theme.radLg
    }

    contentItem: ColumnLayout {
        spacing: 0

        // Search input header
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 46
            Layout.leftMargin: 14; Layout.rightMargin: 14
            spacing: 10

            // Magnifier icon
            Item {
                Layout.preferredWidth: 15; Layout.preferredHeight: 15
                Rectangle { x: 1; y: 1; width: 9; height: 9; radius: 4.5; color: "transparent"; border.width: 1.3; border.color: Theme.textMute }
                Rectangle { x: 8.8; y: 9.4; width: 4.5; height: 1.3; radius: 0.6; rotation: 45; antialiasing: true; color: Theme.textMute }
            }

            TextField {
                id: searchField
                Layout.fillWidth: true
                placeholderText: pal.loc("搜索命令、会话、模型或 Houdini 节点路径…")
                placeholderTextColor: Theme.textMute
                color: Theme.textBright
                font.family: Theme.fontBody; font.pixelSize: Theme.fMd
                background: null
                onTextChanged: pal.refresh(text)
                Keys.onDownPressed: if (pal.items.length > 0) pal.currentIndex = (pal.currentIndex + 1) % pal.items.length
                Keys.onUpPressed: if (pal.items.length > 0) pal.currentIndex = (pal.currentIndex - 1 + pal.items.length) % pal.items.length
                Keys.onReturnPressed: pal.activate(pal.currentIndex)
                Keys.onEnterPressed: pal.activate(pal.currentIndex)
                Keys.onEscapePressed: pal.close()
            }

            Rectangle {
                Layout.preferredHeight: 20; Layout.preferredWidth: escLbl.implicitWidth + 10; radius: 5
                color: Theme.surface2
                Text { id: escLbl; anchors.centerIn: parent; text: "ESC"; color: Theme.textMute; font.family: Theme.fontMono; font.pixelSize: 10 }
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderSoft }

        // Results list
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(340, Math.max(60, contentHeight + 12))
            topMargin: 6; bottomMargin: 6
            clip: true
            model: pal.items
            currentIndex: pal.currentIndex
            ScrollBar.vertical: SmartScrollBar { }

            delegate: Rectangle {
                required property int index
                required property var modelData
                width: list.width - 12
                x: 6
                height: 38
                radius: Theme.radSm
                color: (index === pal.currentIndex) ? Theme.surface2 : (rMa.containsMouse ? Theme.surface : "transparent")

                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 10
                    Text {
                        text: modelData.title || ""
                        color: Theme.textBright
                        font.family: modelData.kind === "node" ? Theme.fontMono : Theme.fontBody
                        font.pixelSize: Theme.fSm
                        elide: Text.ElideRight
                        Layout.maximumWidth: list.width * 0.56
                    }
                    Text {
                        Layout.fillWidth: true
                        text: modelData.sub || ""
                        color: Theme.textMute
                        font.family: Theme.fontBody; font.pixelSize: Theme.fMicro
                        elide: Text.ElideRight
                    }
                    Rectangle {
                        Layout.preferredHeight: 19; Layout.preferredWidth: tagT.implicitWidth + 10; radius: 5
                        color: modelData.kind === "node" ? Theme.accentSoft : Theme.surface
                        Text {
                            id: tagT; anchors.centerIn: parent
                            text: modelData.tag || ""
                            color: modelData.kind === "node" ? Theme.accent : Theme.textMute
                            font.family: Theme.fontMono; font.pixelSize: 10
                        }
                    }
                }
                MouseArea {
                    id: rMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: pal.currentIndex = index
                    onClicked: pal.activate(index)
                }
            }
        }
    }
}
