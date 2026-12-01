import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import HAgent

// User message — Claude-Desktop soft rounded bubble + hover action bar (Copy / Edit & Resend / Fork / Rewind).
Item {
    id: root
    property var msg: ({})
    property int rowIndex: -1
    property var images: (msg && msg.images) ? msg.images : []
    property bool editing: false
    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }
    implicitHeight: col.height

    HoverHandler { id: rowHover }

    Column {
        id: col
        anchors.right: parent.right
        width: parent.width
        spacing: 5

        // attached image thumbnails (right-aligned, wraps for multiple)
        Flow {
            anchors.right: parent.right
            width: Math.min(parent.width * 0.86, 320)
            layoutDirection: Qt.RightToLeft
            spacing: 6
            visible: root.images.length > 0
            Repeater {
                model: root.images
                delegate: Rectangle {
                    required property var modelData
                    width: 76; height: 76
                    color: Theme.codeBg
                    border.color: Theme.userBorder; border.width: 1
                    radius: Theme.radSm
                    clip: true
                    Image {
                        anchors.fill: parent; anchors.margins: 1
                        source: "" + modelData
                        fillMode: Image.PreserveAspectCrop
                        asynchronous: true
                        sourceSize: Qt.size(160, 160)
                    }
                }
            }
        }

        // Normal text bubble (Claude CDS: message-bubble radius = radius+4px,
        // alpha fill, NO border — the fill alone separates it from the page)
        Rectangle {
            id: bubble
            anchors.right: parent.right
            visible: !root.editing && txt.text.length > 0
            width: Math.min(parent.width * 0.75, txt.implicitWidth + 32)
            height: txt.implicitHeight + 20
            color: Theme.surface2
            radius: 18

            TextEdit {
                id: txt
                anchors.left: parent.left; anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.leftMargin: 16; anchors.rightMargin: 16
                text: root.msg && root.msg.text ? root.msg.text : ""
                readOnly: true
                selectByMouse: true
                wrapMode: TextEdit.Wrap
                color: Theme.userFg
                selectionColor: Theme.accentSoft
                selectedTextColor: Theme.textBright
                font.family: Theme.fontBody
                font.pixelSize: Theme.fs(15)
            }
        }

        // Inline edit box (Edit & Resend — Claude Desktop style)
        Rectangle {
            visible: root.editing
            anchors.right: parent.right
            width: Math.min(parent.width, 620)
            height: editCol.implicitHeight + 18
            color: Theme.panel
            border.color: Theme.accentLine
            border.width: 1
            radius: Theme.radMd

            ColumnLayout {
                id: editCol
                anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                anchors.margins: 9
                spacing: 8
                TextArea {
                    id: editArea
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(160, Math.max(44, implicitHeight + 8))
                    wrapMode: TextArea.Wrap
                    color: Theme.textBright
                    font.family: Theme.fontBody; font.pixelSize: Theme.fBody
                    background: null
                    Keys.onEscapePressed: root.editing = false
                }
                RowLayout {
                    Layout.fillWidth: true; spacing: 6
                    Item { Layout.fillWidth: true }
                    Pill { label: root.loc("取消"); onClicked: root.editing = false }
                    Pill {
                        label: root.loc("保存并重发"); accent: true
                        onClicked: {
                            root.editing = false
                            if (controller && root.rowIndex >= 0) controller.editAndResend(root.rowIndex, editArea.text)
                        }
                    }
                }
            }
        }

        // Quiet hover action strip (Copy / Edit & Resend / Fork / Checkpoint Rewind)
        // Claude Desktop: small icon buttons, not text pills.
        Row {
            anchors.right: parent.right
            spacing: 4
            visible: !root.editing && root.rowIndex >= 0
            opacity: rowHover.hovered ? 1.0 : 0.0
            height: 26
            Behavior on opacity { NumberAnimation { duration: 120 } }

            ActionIconButton {
                glyph: "copy"; tip: root.loc("复制")
                onActivated: if (controller) controller.copyMessageMarkdown(root.rowIndex)
            }
            ActionIconButton {
                glyph: "edit"; tip: root.loc("编辑")
                onActivated: {
                    editArea.text = txt.text
                    root.editing = true
                    Qt.callLater(function() { editArea.forceActiveFocus(); editArea.cursorPosition = editArea.text.length })
                }
            }
            ActionIconButton {
                glyph: "forward"; tip: root.loc("分叉")
                onActivated: if (controller) controller.forkFromRow(root.rowIndex)
            }
            ActionIconButton {
                glyph: "rewind"; tip: root.loc("回退")
                onActivated: if (controller) controller.rewindToRow(root.rowIndex, true)
            }
            // 相对时间戳（Claude Desktop 悬停信息条）
            Text {
                Layout.alignment: Qt.AlignVCenter
                visible: (root.msg && root.msg.ts) ? true : false
                text: {
                    var ts = root.msg ? root.msg.ts : 0
                    var diff = Math.max(0, Date.now() / 1000 - ts)
                    var t
                    if (diff < 60) t = Math.max(1, Math.round(diff)) + "s"
                    else if (diff < 3600) t = Math.round(diff / 60) + "m"
                    else if (diff < 86400) t = Math.round(diff / 3600) + "h"
                    else t = Math.round(diff / 86400) + "d"
                    return t
                }
                color: Theme.textMute
                font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
            }
        }
    }
}
