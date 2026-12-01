import QtQuick
import QtQuick.Layouts
import HAgent

// Claude-style grouped thinking card: ALL ReAct thinking steps of one AI
// reply collapse into a single card. Collapsed = one clean header line
// ("思考过程 · N 段 · X.Xs  ›"); expanded = each step listed with its own
// duration and full prose. One click folds/unfolds the whole group.
Item {
    id: tg
    property var block: ({})
    property bool collapsed: (block && block.collapsed !== undefined) ? !!block.collapsed : true
    readonly property var steps: (block && block.steps) ? block.steps : []
    readonly property int segN: steps.length
    readonly property string totalDur: (block && block.total_dur) ? block.total_dur : ""
    readonly property bool streaming: totalDur.indexOf("…") >= 0
    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }

    implicitHeight: card.height
    // persist toggle across re-pushes of the block dict
    onCollapsedChanged: if (block && block.collapsed !== collapsed) block.collapsed = collapsed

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

            // ---- Header (single line, like Claude's "Thought for Xs") ----
            Rectangle {
                width: parent.width
                height: Math.round(36 * Theme.scale)
                color: headMa.containsMouse ? Theme.surface : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12; anchors.rightMargin: 12
                    spacing: 8

                    // Pulsing dot while any step is streaming
                    Rectangle {
                        visible: tg.streaming
                        width: 6; height: 6; radius: 3
                        color: Theme.accent
                        SequentialAnimation on opacity {
                            running: tg.streaming; loops: Animation.Infinite
                            NumberAnimation { to: 0.25; duration: 550 }
                            NumberAnimation { to: 1.0; duration: 550 }
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: {
                            var base = tg.loc("思考过程")
                            if (tg.collapsed) {
                                // Claude: 折叠态单段显示首段实际内容预览，多段显示计数
                                if (tg.segN === 1 && tg.steps[0] && tg.steps[0].preview)
                                    return tg.steps[0].preview
                                var parts = [base]
                                if (tg.segN > 1) parts.push(tg.segN + " " + tg.loc("段"))
                                if (tg.totalDur) parts.push(tg.totalDur)
                                return parts.join(" · ")
                            }
                            return base + ((tg.totalDur && !tg.streaming) ? (" · " + tg.totalDur) : "")
                        }
                        color: tg.collapsed ? Theme.textDim : Theme.textMute
                        font.family: Theme.fontBody
                        font.pixelSize: Theme.fXs
                        elide: Text.ElideRight
                    }

                    Text {
                        visible: tg.collapsed && tg.totalDur !== "" && !tg.streaming
                        text: tg.totalDur
                        color: Theme.textMute
                        font.family: Theme.fontMono
                        font.pixelSize: Theme.fMicro
                    }

                    // Pure vector chevron (> collapsed, v expanded)
                    Item {
                        Layout.preferredWidth: 12; Layout.preferredHeight: 12
                        rotation: tg.collapsed ? 0 : 90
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
                    onClicked: {
                        tg.collapsed = !tg.collapsed
                        // var 属性对 Python dict 的就地修改不可靠——经 controller Slot
                        // 显式写回，折叠状态才能跨 re-push/保存持久。
                        controller.setThinkGroupCollapsed(tg.block, tg.collapsed)
                    }
                }
            }

            // ---- Expanded: one section per ReAct thinking step ----
            Repeater {
                model: tg.collapsed ? 0 : tg.steps
                delegate: Column {
                    width: parent.width
                    required property var modelData
                    required property int index

                    // step separator (not before the first one)
                    Rectangle {
                        visible: index > 0
                        width: parent.width - 28
                        x: 14
                        height: 1
                        color: Theme.borderSoft
                    }

                    RowLayout {
                        width: parent.width
                        anchors.leftMargin: 14; anchors.rightMargin: 14
                        spacing: 8

                        Text {
                            text: (index + 1) + " / " + tg.segN
                            color: Theme.textMute
                            font.family: Theme.fontMono
                            font.pixelSize: Theme.fMicro
                        }
                        Text {
                            Layout.fillWidth: true
                            text: (modelData.preview
                                   ? modelData.preview
                                   : tg.loc("思考过程")) + ((modelData.dur && modelData.dur !== "…") ? (" · " + modelData.dur) : "")
                            color: Theme.textMute
                            font.family: Theme.fontBody
                            font.pixelSize: Theme.fXs
                            elide: Text.ElideRight
                        }
                    }

                    Text {
                        x: 14
                        width: parent.width - 28
                        textFormat: (modelData.html) ? Text.StyledText : Text.PlainText
                        text: (modelData.html || modelData.text || "")
                        wrapMode: Text.Wrap
                        color: Theme.textDim
                        font.family: Theme.fontBody
                        font.pixelSize: Theme.fSm
                        lineHeight: 1.62
                        bottomPadding: 10
                    }
                }
            }
        }
    }
}
