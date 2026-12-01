import QtQuick
import QtQuick.Layouts
import HAgent

// Claude-Code-style chronological ReAct thinking step:
//   - Collapsed: clean rounded hairline row showing the ACTUAL single-line preview of the thought
//     (e.g. "先检查 height layer，再用 volume wrangle 雕刻河道…   2.1s  ›")
//   - Expanded: smoothly opens inline with full prose and downward chevron (⌄)
Item {
    id: tb
    property var block: ({})
    property bool collapsed: true
    readonly property bool streaming: !!(block && block.dur === "…")
    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }
    function previewLine() {
        if (block && block.preview && block.preview.length > 0) return block.preview
        var raw = (block && block.text) ? ("" + block.text) : ""
        var lines = raw.split(/\r?\n/)
        for (var i = 0; i < lines.length; i++) {
            var s = lines[i].replace(/^[#*\-•>\s]+/, "").replace(/\*\*/g, "").replace(/`/g, "").trim()
            if (s.length > 0) return s
        }
        return loc("思考过程")
    }
    implicitHeight: card.height

    Rectangle {
        id: card
        width: parent.width
        height: inner.implicitHeight
        radius: 10
        color: Theme.panel
        border.width: 1
        border.color: Theme.borderSoft
        clip: true

        Column {
            id: inner
            width: parent.width

            // ---- Collapsed / Header Row (exact Claude Code single-line preview) ----
            Rectangle {
                width: parent.width
                height: Math.round(36 * Theme.scale)
                color: headMa.containsMouse ? Theme.surface : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12; anchors.rightMargin: 12
                    spacing: 8

                    // Pulsing dot while actively streaming this ReAct thinking step
                    Rectangle {
                        visible: tb.streaming
                        width: 6; height: 6; radius: 3
                        color: Theme.accent
                        SequentialAnimation on opacity {
                            running: tb.streaming; loops: Animation.Infinite
                            NumberAnimation { to: 0.25; duration: 550 }
                            NumberAnimation { to: 1.0; duration: 550 }
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: tb.collapsed ? tb.previewLine() : (tb.loc("思考过程") + (tb.block && tb.block.dur && !tb.streaming ? (" · " + tb.block.dur) : ""))
                        color: tb.collapsed ? Theme.textDim : Theme.textMute
                        font.family: Theme.fontBody
                        font.pixelSize: Theme.fXs
                        elide: Text.ElideRight
                    }

                    Text {
                        visible: tb.collapsed && !!(tb.block && tb.block.dur && !tb.streaming)
                        text: (tb.block && tb.block.dur) ? tb.block.dur : ""
                        color: Theme.textMute
                        font.family: Theme.fontMono
                        font.pixelSize: Theme.fMicro
                    }

                    // Pure vector chevron (> collapsed, v expanded)
                    Item {
                        Layout.preferredWidth: 12; Layout.preferredHeight: 12
                        rotation: tb.collapsed ? 0 : 90
                        Behavior on rotation { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
                        Rectangle { x: 3; y: 3; width: 5.5; height: 1.2; radius: 0.6; rotation: 45; antialiasing: true; color: Theme.textMute }
                        Rectangle { x: 3; y: 6.5; width: 5.5; height: 1.2; radius: 0.6; rotation: -45; antialiasing: true; color: Theme.textMute }
                    }
                }

                MouseArea {
                    id: headMa
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: tb.collapsed = !tb.collapsed
                }
            }

            // ---- Expanded full thinking prose ----
            Text {
                visible: !tb.collapsed
                width: parent.width
                leftPadding: 14; rightPadding: 14; topPadding: 2; bottomPadding: 12
                textFormat: (tb.block && tb.block.html) ? Text.StyledText : Text.PlainText
                text: (tb.block && (tb.block.html || tb.block.text)) ? (tb.block.html || tb.block.text) : ""
                wrapMode: Text.Wrap
                color: Theme.textDim
                font.family: Theme.fontBody
                font.pixelSize: Theme.fSm
                lineHeight: 1.62
            }
        }
    }
}
