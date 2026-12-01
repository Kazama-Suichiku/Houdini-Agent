import QtQuick
import QtQuick.Controls
import HAgent

// Code block with header actions; body is pre-highlighted rich text.
// Long lines don't wrap (code semantics) — a horizontal Flickable lets you
// drag/scroll sideways to reach the clipped end instead of losing it.
Item {
    id: cb
    property var block: ({})
    property string copyLabel: "Copy"
    implicitHeight: box.height

    Rectangle {
        id: box
        width: parent.width
        height: inner.implicitHeight
        color: Theme.codeBg
        border.color: Theme.borderSoft
        border.width: 1
        radius: Theme.radMd
        clip: true

        Column {
            id: inner
            width: parent.width

            Item {
                width: parent.width
                height: Math.round(32 * Theme.scale)
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.borderSoft }
                Text {
                    anchors.left: parent.left; anchors.leftMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    text: (cb.block.lang || "code").toLowerCase()
                    color: Theme.textMute
                    font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                }
                Row {
                    anchors.right: parent.right; anchors.rightMargin: 10
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 6
                    Pill { label: cb.copyLabel; onClicked: { if (!controller || (cb.block.code && controller.copyToClipboard(cb.block.code))) { cb.copyLabel = "✓ " + (controller ? controller.tr("已复制") : "Copied"); if (controller) controller.showToast(controller.tr("已复制到剪贴板")); copyReset.restart() } } }
                    Pill { label: "Artifact"; onClicked: if (controller && cb.block.code) controller.openArtifact((cb.block.lang || "code") + " snippet", cb.block.lang || "vex", cb.block.code) }
                    Pill { label: "＋ Wrangle"; accent: true
                        onClicked: if (controller && cb.block.code) controller.createWrangle(cb.block.code) }
                }
            }

            // Horizontal pan for overlong lines; wheel maps dy→dx so a plain
            // mouse wheel also reaches the clipped end.
            Flickable {
                id: hscroll
                width: parent.width
                height: codeTxt.implicitHeight + codeTxt.topPadding + codeTxt.bottomPadding
                contentWidth: codeTxt.implicitWidth + codeTxt.leftPadding + codeTxt.rightPadding
                contentHeight: height
                interactive: contentWidth > width
                boundsBehavior: Flickable.StopAtBounds
                clip: true

                Text {
                    id: codeTxt
                    width: Math.max(hscroll.width, codeTxt.implicitWidth + codeTxt.leftPadding + codeTxt.rightPadding)
                    leftPadding: 13; rightPadding: 13; topPadding: 12; bottomPadding: 12
                    textFormat: Text.RichText
                    // Python 侧 _highlight 输出语义 class（syn-com/kw/fn/attr/num/str），
                    // 这里按当前主题的 syn* 色板着色——高亮色随主题切换（此前是
                    // 写死的深底浅色调，Daylight 下关键字近白、在浅色代码底上隐形）。
                    text: {
                        var raw = cb.block.html || ""
                        if (!raw) return ""
                        var map = {
                            "syn-com": Theme.synCom, "syn-kw": Theme.synKw,
                            "syn-fn": Theme.synFn, "syn-attr": Theme.synAttr,
                            "syn-num": Theme.synNum, "syn-str": Theme.synStr
                        }
                        for (var k in map)
                            raw = raw.split("class='" + k + "'").join("style='color:" + map[k] + "'")
                        return raw
                    }
                    font.family: Theme.fontMono
                    font.pixelSize: Theme.fXs
                    color: Theme.text
                    lineHeight: 1.6
                    wrapMode: Text.NoWrap
                }

                WheelHandler {
                    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                    onWheel: function(e) {
                        var dy = (e.pixelDelta && e.pixelDelta.y !== 0)
                                 ? e.pixelDelta.y
                                 : (e.angleDelta.y / 120.0) * 96
                        // Shift+wheel scrolls vertically (host Flickable's job);
                        // plain wheel pans horizontally inside the code card.
                        if (hscroll.contentWidth <= hscroll.width || e.modifiers & Qt.ShiftModifier) {
                            e.accepted = false
                            return
                        }
                        var max = hscroll.contentWidth - hscroll.width
                        hscroll.contentX = Math.max(0, Math.min(max, hscroll.contentX - dy))
                        e.accepted = true
                    }
                }
            }
        }
    }

    Timer { id: copyReset; interval: 1200; onTriggered: cb.copyLabel = "Copy" }
}
