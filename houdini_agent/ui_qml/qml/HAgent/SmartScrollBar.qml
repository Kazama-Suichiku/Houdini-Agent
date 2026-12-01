import QtQuick
import QtQuick.Controls.Basic
import HAgent

// Claude-Desktop-style slim auto-hiding scrollbar:
// completely hidden when content fits (size >= 0.995) and fades out softly when idle.
ScrollBar {
    id: bar
    property bool verticalBar: orientation === Qt.Vertical
    property int thickness: Math.max(5, Math.round(5 * Theme.scale))
    property int minLength: Math.max(30, Math.round(30 * Theme.scale))
    policy: ScrollBar.AsNeeded
    visible: size < 0.995
    interactive: visible
    hoverEnabled: true
    minimumSize: 0.06
    padding: 1

    contentItem: Rectangle {
        implicitWidth: bar.verticalBar ? bar.thickness : bar.minLength
        implicitHeight: bar.verticalBar ? bar.minLength : bar.thickness
        radius: Math.min(width, height) / 2
        color: bar.pressed ? Theme.textDim : Theme.textMute
        opacity: bar.pressed ? 0.72 : bar.hovered ? 0.55 : bar.active ? 0.35 : 0.0
        Behavior on opacity { NumberAnimation { duration: 180 } }
    }
    background: Rectangle {
        implicitWidth: bar.verticalBar ? bar.thickness + 2 : bar.minLength
        implicitHeight: bar.verticalBar ? bar.minLength : bar.thickness + 2
        color: "transparent"
    }
}
