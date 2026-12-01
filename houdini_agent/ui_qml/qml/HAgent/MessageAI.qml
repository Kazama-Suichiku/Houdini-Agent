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
                        // 排队/插队回显：虚线左边条 + 引用文本，Claude Code 风格
                        Rectangle {
                            width: bl.width
                            height: qRow.implicitHeight + 14
                            radius: Theme.radSm
                            color: "transparent"
                            border.width: 1
                            border.color: Theme.borderSoft
                            RowLayout {
                                id: qRow
                                anchors.left: parent.left; anchors.right: parent.right
                                anchors.margins: 7
                                spacing: 8
                                Rectangle { width: 8; height: 8; radius: 4; color: Theme.accent; opacity: 0.5 }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 1
                                    Text {
                                        text: bl.block.pos > 0 ? (controller ? controller.tr("排队 #%1").arg(bl.block.pos) : "排队")
                                                              : (controller ? controller.tr("已注入（下一次迭代生效）") : "已注入")
                                        color: Theme.accent; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: bl.block.text || ""
                                        wrapMode: Text.Wrap
                                        color: Theme.textDim; font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                                    }
                                }
                            }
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
            }
        }
    }
}
