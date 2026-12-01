import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import HAgent

// Context-window popover (Claude Desktop parity). Anchored design:
//   row 1: "上下文窗口" + "used / limit (pct%)" + expand chevron
//   row 2: segmented color bar (messages/tools/system/skills/memory/buffer/free)
//   rows:  dot legends, token count + pct columns right-aligned
//   rows:  dimmed expandable counts (MCP tools / memory files / custom agents)
//   row:   "N until auto-compact" + [压缩会话] button
Popup {
    id: tp
    property var st: ({})
    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }
    function fmtK(n) {
        n = Math.round(Number(n || 0))
        if (n >= 1000) return (n / 1000).toFixed(1) + "k"
        return "" + n
    }
    function fmt(n) {
        n = Math.round(Number(n || 0))
        if (n >= 1000) return (n / 1000).toFixed(1) + "k"
        return "" + n
    }
    function raw(n) { return Math.round(Number(n || 0)).toLocaleString(Qt.locale(), "f", 0) }
    function clamp01(n) { return Math.max(0, Math.min(1, n || 0)) }
    function pctText(n) {
        var p = clamp01(n) * 100
        if (p > 0 && p < 1) return p.toFixed(1) + "%"
        return Math.round(p) + "%"
    }

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(560, parent ? parent.width - 32 : 560)
    padding: 16
    modal: true
    closePolicy: Popup.CloseOnPressOutside | Popup.CloseOnEscape
    background: Rectangle {
        color: Theme.panel
        border.color: Theme.border
        border.width: 1
        radius: Theme.radMd
    }

    // ---- context breakdown rows (color order matches Claude's popover) ----
    property var bdRows: [
        { k: loc("消息"),         v: st.bd_messages || 0, c: "#4f9cf0" },
        { k: loc("MCP 工具"),     v: st.bd_tools || 0,    c: "#e5724c" },
        { k: loc("系统提示词"),   v: st.bd_system || 0,   c: "#3fa778" },
        { k: loc("Skills"),      v: st.bd_skills || 0,    c: "#d9a53c" },
        { k: loc("记忆文件"),     v: st.bd_memory || 0,   c: "#5b79c9" },
        { k: loc("自动压缩缓冲"), v: st.bd_buffer || 0,   c: "#6b6b6b" },
        { k: loc("可用空间"),     v: st.bd_free || 0,     c: "#9a9a9a" }
    ]
    property var subRows: [
        { k: loc("MCP 工具"),       v: st.bd_tools_n || 0 },
        { k: loc("Skills"),        v: st.bd_skills_n || 0 },
        { k: loc("记忆文件"),       v: st.bd_memory_n || 0 },
        { k: loc("自定义智能体"),   v: st.bd_agents_n || 0 }
    ]

    contentItem: ColumnLayout {
        spacing: 0

        // ---- header row: label + usage + chevron ----
        RowLayout {
            Layout.fillWidth: true
            Text {
                text: tp.loc("上下文窗口")
                color: Theme.textDim
                font.family: Theme.fontBody; font.pixelSize: Theme.fSm
            }
            Item { Layout.fillWidth: true }
            // 与下方分项/色条同一口径（分项加总）；最近一次 API 真实计量
            // 若存在则以小字副行展示，两套数字不再互相打架。
            ColumnLayout {
                spacing: 0
                Text {
                    Layout.alignment: Qt.AlignRight
                    text: tp.fmt(tp.st.ctx_used) + " / " + tp.fmt(tp.st.ctx_limit)
                          + " (" + tp.pctText(tp.st.ctx_pct) + ")"
                    color: Theme.text
                    font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                }
                Text {
                    Layout.alignment: Qt.AlignRight
                    visible: (tp.st.ctx_actual || 0) > 0
                    text: tp.loc("最近请求实际") + " " + tp.fmt(tp.st.ctx_actual)
                    color: Theme.textMute
                    font.family: Theme.fontBody; font.pixelSize: Theme.fMicro
                }
            }
        }
        Item { Layout.preferredHeight: 10 }

        // ---- segmented bar ----
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 5
            radius: 2.5
            color: Theme.surface2
            clip: true
            Row {
                anchors.fill: parent
                Repeater {
                    model: tp.bdRows
                    delegate: Rectangle {
                        required property var modelData
                        property real frac: modelData.v > 0
                            ? modelData.v / Math.max(1, tp.st.ctx_limit) : 0
                        width: parent.width * frac
                        height: parent.height
                        color: modelData.c
                    }
                }
            }
        }

        Item { Layout.preferredHeight: 14 }

        // ---- legends: dot + label ... tokens + pct ----
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 9
            Repeater {
                model: tp.bdRows
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 8
                    Rectangle {
                        Layout.preferredWidth: 8; Layout.preferredHeight: 8
                        radius: 2
                        color: modelData.c
                        opacity: modelData.v > 0 ? 1 : 0.45
                    }
                    Text {
                        Layout.fillWidth: true
                        text: modelData.k
                        color: modelData.v > 0 ? Theme.text : Theme.textMute
                        font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                    }
                    Text {
                        text: tp.fmt(modelData.v)
                        color: modelData.v > 0 ? Theme.textDim : Theme.textMute
                        font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                    }
                    Text {
                        Layout.preferredWidth: 52
                        text: tp.pctText(tp.clamp01((modelData.v || 0) / Math.max(1, tp.st.ctx_limit)))
                        color: modelData.v > 0 ? Theme.textDim : Theme.textMute
                        font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                        horizontalAlignment: Text.AlignRight
                    }
}
            }
        }

        Item { Layout.preferredHeight: 12 }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderSoft }
        Item { Layout.preferredHeight: 10 }

        // ---- expandable counts (dimmed, chevron rows) ----
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 8
            Repeater {
                model: tp.subRows
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 8
                    Text {
                        text: "›"
                        color: Theme.textMute
                        font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                    }
                    Text {
                        Layout.fillWidth: true
                        text: modelData.k
                        color: Theme.textMute
                        font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                    }
                    Text {
                        text: tp.raw(modelData.v)
                        color: Theme.textMute
                        font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                    }
                }
            }
        }

        Item { Layout.preferredHeight: 12 }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderSoft }
        Item { Layout.preferredHeight: 12 }

        // ---- footer: until auto-compact + compact button ----
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Text {
                Layout.fillWidth: true
                text: tp.fmt(Number(tp.st.until_compact) || 0) + " " + tp.loc("后自动压缩")
                color: Theme.text
                font.family: Theme.fontBody; font.pixelSize: Theme.fSm
            }
            Rectangle {
                radius: Theme.radSm
                color: compMa.containsMouse ? Theme.surface2 : Theme.surface
                border.width: 1; border.color: Theme.border
                height: 30
                width: compTxt.implicitWidth + 20
                Text {
                    id: compTxt
                    anchors.centerIn: parent
                    text: tp.loc("压缩会话")
                    color: Theme.textBright
                    font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                }
                MouseArea {
                    id: compMa
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        tp.close()
                        if (controller) controller.menuAction("compress")
                    }
                }
            }
        }
    }
}