import QtQuick
import HAgent

// Renders the Tip singleton's card at the window root (z above all content).
// Position: centered above the anchor, clamped into the window. Colors are the
// CDS tooltip tokens: light theme = gray-900 bg / gray-0 fg (black card),
// dark themes = gray-800 bg / gray-50 fg.
Item {
    id: host

    anchors.fill: parent
    visible: Tip.shown && Tip.anchor
    z: 1000

    // re-evaluate geometry while the card shows (layout shifts, scroll)
    onVisibleChanged: if (visible) host.reposition()
    Connections {
        target: Tip
        function onShownChanged() { if (Tip.shown) host.reposition() }
        function onAnchorChanged() { if (Tip.shown) host.reposition() }
    }

    function reposition() {
        var a = Tip.anchor
        if (!a) {
            host.visible = false
            return
        }
        var m = a.mapToItem(host, 0, 0)
        card.width = Math.min(Math.max(titleL.implicitWidth, detailL.implicitWidth) + 24,
                              Math.max(120, host.width - 24))
        card.height = tipCol.implicitHeight + 20
        card.x = Math.max(6, Math.min(m.x + a.width / 2 - card.width / 2,
                                      host.width - card.width - 6))
        card.y = m.y - card.height - 7
    }

    // hover-out watchdog: if the cursor is not over the anchor (it cannot be
    // over the card — it has no interactive children), close it.
    // Driven by the same mouse-position poll the autoscroll engine uses.
    Timer {
        running: host.visible
        interval: 900
        onTriggered: {
            var a = Tip.anchor
            if (!a)
                return
            var m = a.mapToItem(host, 0, 0)
            if (m.y < -a.height || m.y > host.height) { Tip.hide() }   // anchor scrolled away
        }
    }

    Rectangle {
        id: card
        color: Theme.light ? "#0b0b0b" : "#20201f"            // --cds-tooltip-bg
        radius: 9
        border.width: 1
        border.color: Theme.light ? Qt.rgba(1, 1, 1, 0.12)
                                  : Qt.rgba(1, 1, 1, 0.10)
        opacity: host.visible ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 120 } }

        Column {
            id: tipCol
            anchors.centerIn: parent
            spacing: 3

            Text {
                id: titleL
                visible: text.length > 0
                text: Tip.title
                color: Theme.light ? "#ffffff" : "#f0efec"    // --cds-tooltip-fg
                font.family: Theme.fontBody
                font.pixelSize: Theme.fXs
                font.weight: Font.DemiBold
                horizontalAlignment: Text.AlignHCenter
            }
            Text {
                id: detailL
                visible: text.length > 0
                text: Tip.detail
                width: Math.min(implicitWidth, 260)
                color: Theme.light ? Qt.rgba(1, 1, 1, 0.62)
                                   : Qt.rgba(1, 1, 1, 0.62)
                font.family: Theme.fontBody
                font.pixelSize: Theme.fMicro
                wrapMode: Text.WordWrap
                horizontalAlignment: Tip.title.length > 0 ? Text.AlignHCenter
                                                          : Text.AlignLeft
            }
        }
    }
}