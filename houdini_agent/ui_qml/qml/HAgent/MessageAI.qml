import QtQuick
import QtQuick.Layouts
import HAgent

// AI response — left rule + stacked blocks. Blocks come from a per-message
// QAbstractListModel (msg.bm) so only changed rows update (no full rebuild).
Item {
    id: root
    property var msg: ({})
    property int rowIndex: -1
    property int rated: (msg && msg.rated !== undefined) ? msg.rated : 0   // 0=none, 1=up, -1=down (persisted on the row)

    // 悬停信息条内容（Claude Desktop 的时间戳+统计）：相对时间 + 本轮耗时/工具数/tokens
    readonly property string hoverInfo: {
        var parts = []
        var d = (msg && msg.duration_s) || 0
        if (d > 0) parts.push(d.toFixed(1) + "s")
        var tc = (msg && msg.tool_calls) || 0
        if (tc > 0) parts.push(tc + " tools")
        var tk = (msg && msg.turn_tokens) || 0
        if (tk > 1000) parts.push((tk / 1000).toFixed(1) + "k tok")
        else if (tk > 0) parts.push(tk + " tok")
        var ts = (msg && msg.ts) || 0
        if (ts > 0 && parts.length === 0) parts.push(relTime(ts))
        return parts.join(" · ")
    }
    function relTime(ts) {
        var diff = Math.max(0, Date.now() / 1000 - ts)
        if (diff < 60) return Math.max(1, Math.round(diff)) + "s"
        if (diff < 3600) return Math.round(diff / 60) + "m"
        if (diff < 86400) return Math.round(diff / 3600) + "h"
        return Math.round(diff / 86400) + "d"
    }
    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }
    implicitHeight: bodyRow.implicitHeight

    HoverHandler { id: aiHover }

    RowLayout {
        id: bodyRow
        width: parent.width
        spacing: 0

        Rectangle {
            visible: false
            Layout.fillHeight: true
            Layout.preferredWidth: 0
            color: "transparent"
        }

        ColumnLayout {
            id: col
            Layout.fillWidth: true
            Layout.leftMargin: 0
            spacing: 8   // Claude ReAct rhythm: thinking→tool→nodeop cards sit close together

            // empty-state generating indicator
            RowLayout {
                visible: rep.count === 0
                spacing: 8
                Rectangle {
                    width: 7; height: 7; radius: 4; color: Theme.accent
                    SequentialAnimation on opacity {
                        running: rep.count === 0; loops: Animation.Infinite
                        NumberAnimation { to: 0.3; duration: 600 }
                        NumberAnimation { to: 1.0; duration: 600 }
                    }
                }
                Text { text: "Thinking…"; color: Theme.textDim; font.family: Theme.fontBody; font.pixelSize: Theme.fSm }
            }

            Repeater {
                id: rep
                model: root.msg ? root.msg.bm : null
                delegate: Loader {
                    id: bl
                    required property var block
                    property bool shown: block.kind !== "thinking" || !controller || controller.showThinking
                    Layout.fillWidth: true
                    visible: shown
                    active: shown
                    sourceComponent: block.kind === "thinking" ? cThink
                                   : block.kind === "thinking_group" ? cThinkGroup
                                   : block.kind === "exec"     ? cExec
                                   : block.kind === "nodeop"   ? cNode
                                   : block.kind === "nodeop_group" ? cNodeGroup
                                   : block.kind === "code"     ? cCode
                                   : block.kind === "confirm"  ? cConfirm
                                   : block.kind === "askq"     ? cAskq
                                   : block.kind === "image"    ? cImage
                                   : block.kind === "todo"     ? cTodo
                                   : block.kind === "shell"    ? cShell
                                   : block.kind === "codepreview" ? cPrev
                                   : block.kind === "planstream" ? cPlanS
                                   : block.kind === "meshy"    ? cMeshy
                                   : block.kind === "compaction" ? cCompact
                                   : block.kind === "queued"   ? cQueued
                                   : cProse
                    Component { id: cThink; ThinkingBlock { block: bl.block; width: bl.width } }
                    Component { id: cThinkGroup; ThinkingGroupCard { block: bl.block; width: bl.width } }
                    Component { id: cExec;  ExecBlock     { block: bl.block; width: bl.width } }
                    Component { id: cNode;  NodeOpRow     { block: bl.block; width: bl.width } }
                    Component { id: cNodeGroup; NodeOpGroup { block: bl.block; width: bl.width } }
                    Component { id: cCode;  CodeBlock     { block: bl.block; width: bl.width } }
                    Component { id: cProse; ProseBlock    { block: bl.block; width: bl.width } }
                    Component { id: cConfirm; ConfirmCard { block: bl.block; width: bl.width } }
                    Component { id: cAskq;  AskQuestionCard { block: bl.block; width: bl.width } }
                    Component { id: cImage; ImageBlock { block: bl.block; width: bl.width } }
                    Component { id: cTodo;  TodoBlock { block: bl.block; width: bl.width } }
                    Component { id: cShell; ShellBlock { block: bl.block; width: bl.width } }
                    Component { id: cPrev;  CodePreviewBlock { block: bl.block; width: bl.width } }
                    Component { id: cPlanS; PlanStreamBlock { block: bl.block; width: bl.width } }
                    Component { id: cMeshy; MeshyCard { block: bl.block; width: bl.width } }
                    Component {
                        id: cQueued
                        // steer 排队/注入/撤回三态卡：Claude-Desktop 式安静的引用条。
                        // 高度计算用 Column 包裹（RowLayout 的 implicitHeight 不会
                        // 被 fillHeight 子项撑大——长正文曾溢出卡片边界）。
                        Rectangle {
                            width: bl.width
                            // implicitHeight 才是布局系统（Loader/Column）消费的属性；
                            // 只写 height 会被外层 Loader 的 size 推送覆盖（曾经把卡片
            // 高度压成 47 造成正文溢出边框）。
                            implicitHeight: qRowCol.implicitHeight + 20
                            height: implicitHeight
                            radius: Theme.radSm
                            color: Theme.surface
                            border.width: 1
                            border.color: qState === -2 ? Theme.borderSoft
                                        : qState === 0 ? Theme.accentLine : Theme.border
                            opacity: qState === -2 ? 0.55 : 1.0
                            clip: true

                            readonly property int qState: bl.block.pos   // -2 撤回 / -1 待注入 / 0 已注入
                            readonly property string stateLabel: qState === -2 ? (controller ? controller.tr("已撤回") : "已撤回")
                                                               : qState === -1 ? (controller ? controller.tr("待注入 · 下一次迭代边界生效") : "待注入")
                                                               : (controller ? controller.tr("已注入 · 模型已看到") : "已注入")
                            readonly property color stateColor: qState === -2 ? Theme.textMute
                                                               : qState === -1 ? Theme.warn
                                                               : Theme.ok

                            Row {
                                id: qRow
                                anchors.left: parent.left; anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: 10
                                spacing: 10

                                Rectangle {
                                    width: 3
                                    height: qRowCol.implicitHeight
                                    radius: 1.5
                                    color: qRow.stateColor
                                    opacity: 0.7
                                }
                                Column {
                                    id: qRowCol
                                    width: qRow.width - 13 - 10
                                    spacing: 4
                                    RowLayout {
                                        width: parent.width
                                        spacing: 6
                                        Text {
                                            text: qRow.stateLabel
                                            color: qRow.stateColor
                                            font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                                        }
                                        Item { Layout.fillWidth: true }
                                        // 待注入（且未撤回）时可撤回——迭代边界还没到，模型还没看到
                                        Text {
                                            visible: qRow.qState === -1
                                            text: controller ? controller.tr("撤回") : "撤回"
                                            color: Theme.textMute
                                            font.family: Theme.fontBody; font.pixelSize: Theme.fMicro
                                            MouseArea {
                                                anchors.fill: parent; anchors.margins: -6
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: if (controller) controller.recallSteer(bl.block.text)
                                            }
                                        }
                                    }
                                    Text {
                                        id: qBody
                                        width: parent.width
                                        text: bl.block.text || ""
                                        wrapMode: Text.Wrap
                                        color: qRow.qState === -2 ? Theme.textMute : Theme.textDim
                                        font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                                    }
                                }
                            }
                            // 高度链：qBody.implicitHeight → qRowCol(Column).implicitHeight
                            // → Rectangle.height（Column 宽度固定，wrap 高度正确聚合）
                            readonly property int qBodyCol: qRowCol.implicitHeight
                        }
                    }
                    Component { id: cCompact
                        RowLayout {
                            width: bl.width
                            spacing: 8
                            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderSoft }
                            Rectangle {
                                color: Theme.surface
                                border.color: Theme.border
                                border.width: 1
                                radius: Theme.radSm
                                implicitHeight: Math.round(22 * Theme.scale)
                                implicitWidth: cmpTxt.implicitWidth + 16
                                Text {
                                    id: cmpTxt
                                    anchors.centerIn: parent
                                    text: "COMPACTED  " + (bl.block.label || "")
                                    color: Theme.textDim
                                    font.family: Theme.fontMono
                                    font.pixelSize: Theme.fMicro
                                }
                            }
                            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderSoft }
                        }
                    }
                }
            }

            // Quiet hover action strip (Copy / Regenerate / Continue / Fork / Thumbs Up & Down -> reward_engine)
            // Claude Desktop style: 16px vector icon buttons.
            Row {
                Layout.fillWidth: true
                spacing: 4
                visible: rep.count > 0 && root.rowIndex >= 0 && !(controller && controller.running)
                opacity: (aiHover.hovered || root.rated !== 0) ? 1.0 : 0.0
                height: visible ? 26 : 0
                Behavior on opacity { NumberAnimation { duration: 120 } }

                ActionIconButton {
                    glyph: "copy"; tip: root.loc("复制")
                    onActivated: if (controller) controller.copyMessageMarkdown(root.rowIndex)
                }
                ActionIconButton {
                    glyph: "retry"; tip: root.loc("重新生成")
                    onActivated: if (controller) controller.regenerateFromRow(root.rowIndex)
                }
                ActionIconButton {
                    glyph: "forward"; tip: root.loc("继续")
                    onActivated: if (controller) controller.continueResponse()
                }
                ActionIconButton {
                    glyph: "edit"; tip: root.loc("分叉")
                    onActivated: if (controller) controller.forkFromRow(root.rowIndex)
                }
                ActionIconButton {
                    id: btnUp
                    glyph: "up"; tip: "+1"
                    opacity: root.rated === 1 ? 1.0 : 0.62
                    onActivated: { root.rated = 1; if (controller) controller.rateMessage(root.rowIndex, true) }
                }
                ActionIconButton {
                    id: btnDown
                    glyph: "down"; tip: "-1"
                    opacity: root.rated === -1 ? 1.0 : 0.62
                    onActivated: { root.rated = -1; if (controller) controller.rateMessage(root.rowIndex, false) }
                }
                // 时间/统计信息（Claude Desktop 悬停信息条样式）：耗时 · 工具数 · tokens · 相对时间
                Text {
                    Layout.alignment: Qt.AlignVCenter
                    visible: root.hoverInfo.length > 0
                    text: root.hoverInfo
                    color: Theme.textMute
                    font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                }
            }
        }
    }
}
