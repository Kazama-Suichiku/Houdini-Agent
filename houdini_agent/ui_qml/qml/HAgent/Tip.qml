pragma Singleton
import QtQuick

// Global hover-tip state. TipHost (instantiated once in Main.qml) renders the
// card at the window root so it is never clipped or overdrawn by siblings.
// Behavior mirrors Claude Desktop (Radix Tooltip): 550ms hover delay, card
// floats above the control, one tip at a time (the cursor is exclusive).
//
// Usage on any MouseArea / hover source:
//   onContainsMouseChanged:
//       containsMouse ? Tip.show(pinMa, "窗口置顶", "悬浮于 Houdini 上方")
//                     : Tip.hide()
QtObject {
    id: root

    // Item the card points at; nulled automatically if the anchor is destroyed
    property var anchor: null
    property string title: ""
    property string detail: ""
    property bool shown: false

    function show(item, heading, body) {
        if (!item)
            return
        anchor = item
        title = heading || ""
        detail = body || ""
        delayTimer.restart()
    }

    function hide() {
        delayTimer.stop()
        shown = false
    }

    // Radix Tooltip default delayDuration
    property Timer _delay: Timer {
        id: delayTimer
        interval: 550
        onTriggered: root.shown = true
    }
}
