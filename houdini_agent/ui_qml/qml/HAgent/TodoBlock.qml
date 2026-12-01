import QtQuick
import QtQuick.Layouts
import HAgent

// Claude-style collapsible Todo checklist (auto-collapses cleanly when all items are done).
Item {
    id: tb
    property var block: ({})
    property var items: (block && block.items) ? block.items : []
    function doneCount() {
        var c = 0
        for (var i = 0; i < items.length; i++) if (items[i] && items[i].status === "done") c++
        return c
    }
    readonly property int done: doneCount()
    readonly property bool allDone: items.length > 0 && done === items.length
    property bool userToggled: false
    property bool collapsed: allDone
    onAllDoneChanged: { if (!userToggled) collapsed = allDone }

    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }
    implicitHeight: box.height

    Rectangle {
        id: box
        width: parent.width
        height: inner.implicitHeight
        color: Theme.panel
        border.color: Theme.borderSoft
        border.width: 1
        radius: Theme.radMd
        clip: true

        Column {
            id: inner
            width: parent.width

            Rectangle {
                width: parent.width
                height: Math.round(34 * Theme.scale)
                color: hdrMa.containsMouse ? Theme.surface : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12; anchors.rightMargin: 12
                    spacing: 8
                    Text {
                        text: tb.allDone ? "✓" : "◐"
                        color: tb.allDone ? Theme.ok : Theme.accent
                        font.family: Theme.fontMono; font.pixelSize: Theme.fXs
                    }
                    Text {
                        Layout.fillWidth: true
                        text: tb.loc("任务清单") + " · " + tb.done + "/" + tb.items.length
                        color: tb.allDone ? Theme.textMute : Theme.textBright
                        font.family: Theme.fontBody; font.pixelSize: Theme.fXs; font.weight: Font.Medium
                    }
                    Item {
                        Layout.preferredWidth: 12; Layout.preferredHeight: 12
                        rotation: tb.collapsed ? 0 : 90
                        Behavior on rotation { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
                        Rectangle { x: 3; y: 3; width: 5.5; height: 1.2; radius: 0.6; rotation: 45; antialiasing: true; color: Theme.textMute }
                        Rectangle { x: 3; y: 6.5; width: 5.5; height: 1.2; radius: 0.6; rotation: -45; antialiasing: true; color: Theme.textMute }
                    }
                }
                MouseArea {
                    id: hdrMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { tb.userToggled = true; tb.collapsed = !tb.collapsed }
                }
            }

            Column {
                visible: !tb.collapsed
                width: parent.width
                bottomPadding: 10
                topPadding: 6
                spacing: 6

                Rectangle { width: parent.width; height: 1; color: Theme.borderSoft }

                Repeater {
                    model: tb.items
                    delegate: Row {
                        required property var modelData
                        width: parent.width - 24
                        x: 12
                        spacing: 8
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 14
                            text: modelData.status === "done" ? "✓"
                                : modelData.status === "in_progress" ? "◐"
                                : modelData.status === "error" ? "✗" : "○"
                            color: modelData.status === "done" ? Theme.ok
                                 : modelData.status === "in_progress" ? Theme.accent
                                 : modelData.status === "error" ? Theme.err : Theme.textMute
                            font.family: Theme.fontMono; font.pixelSize: Theme.fXs
                        }
                        Text {
                            width: parent.width - 22
                            text: modelData.text || ""
                            color: modelData.status === "done" ? Theme.textMute : Theme.text
                            font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                            wrapMode: Text.Wrap
                        }
                    }
                }
            }
        }
    }
}
