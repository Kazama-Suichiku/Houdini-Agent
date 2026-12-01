import QtQuick
import HAgent

// Claude-Desktop-style quiet icon button for message hover strips:
// 16px vector glyph (Canvas-drawn paths) inside a 26px round hover target,
// muted gray -> bright on hover. Pure QtQuick, no image assets.
Item {
    id: root
    property string glyph: "copy"   // copy | edit | retry | forward | up | down | rewind
    property string tip: ""
    signal activated()
    width: 26; height: 26
    opacity: ma.containsMouse ? 1.0 : 0.62
    Behavior on opacity { NumberAnimation { duration: 120 } }

    Rectangle {
        anchors.fill: parent
        radius: 7
        color: ma.containsMouse ? Theme.surface2 : "transparent"
    }

    function ink() { return ma.containsMouse ? Theme.textBright : Theme.textMute }

    Canvas {
        id: cv
        anchors.centerIn: parent
        width: 16; height: 16
        antialiasing: true
        onPaint: {
            var ctx = getContext("2d")
            ctx.reset()
            ctx.lineWidth = 1.5
            ctx.lineCap = "round"
            ctx.lineJoin = "round"
            ctx.strokeStyle = root.ink()
            ctx.fillStyle = root.ink()
            var g = root.glyph
            if (g === "copy") {
                // back sheet (offset rect) + front sheet
                ctx.beginPath(); ctx.roundRect(5.2, 1.2, 9.2, 10.6, 2); ctx.stroke()
                ctx.beginPath(); ctx.roundRect(1.6, 4.2, 9.2, 10.6, 2)
                ctx.fillStyle = Qt.rgba(0, 0, 0, 0)  // transparent fill keeps back sheet visible
                ctx.stroke()
            } else if (g === "edit") {
                // pencil: diagonal shaft + underline
                ctx.beginPath(); ctx.moveTo(10.6, 1.8); ctx.lineTo(14.2, 5.4); ctx.stroke()
                ctx.beginPath(); ctx.moveTo(3.0, 12.9); ctx.lineTo(12.9, 3.0); ctx.stroke()
                ctx.beginPath(); ctx.moveTo(1.6, 14.4); ctx.lineTo(14.4, 14.4); ctx.stroke()
            } else if (g === "retry") {
                // circular arrow: 300° arc + arrowhead
                ctx.beginPath(); ctx.arc(8, 8, 5.6, -0.5, 4.6); ctx.stroke()
                ctx.beginPath(); ctx.moveTo(12.1, 1.4); ctx.lineTo(13.4, 5.0); ctx.lineTo(9.7, 4.4); ctx.closePath(); ctx.fill()
            } else if (g === "forward") {
                // double chevron right (continue)
                ctx.beginPath(); ctx.moveTo(2.2, 2.4); ctx.lineTo(7.6, 8); ctx.lineTo(2.2, 13.6); ctx.stroke()
                ctx.beginPath(); ctx.moveTo(8.4, 2.4); ctx.lineTo(13.8, 8); ctx.lineTo(8.4, 13.6); ctx.stroke()
            } else if (g === "rewind") {
                // clock: circle + hands
                ctx.beginPath(); ctx.arc(8, 8, 6, 0, 6.2832); ctx.stroke()
                ctx.beginPath(); ctx.moveTo(8, 4.4); ctx.lineTo(8, 8); ctx.lineTo(11, 9.6); ctx.stroke()
            } else if (g === "up" || g === "down") {
                var flip = (g === "down")
                ctx.save()
                ctx.translate(8, 8)
                ctx.rotate(flip ? Math.PI : 0)
                ctx.translate(-8, -8)
                // thumb: palm bar + stub
                ctx.beginPath(); ctx.roundRect(2.2, 7.4, 8.2, 6.2, 2); ctx.stroke()
                ctx.beginPath(); ctx.roundRect(5.4, 1.8, 2.6, 5.0, 1.3); ctx.stroke()
                ctx.restore()
            }
        }
    }

    Connections {
        target: ma
        function onContainsMouseChanged() { cv.requestPaint() }
    }

    MouseArea {
        id: ma
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: root.activated()
        onContainsMouseChanged:
            containsMouse ? (root.tip.length > 0 && Tip.show(ma, root.tip)) : Tip.hide()
    }
}
