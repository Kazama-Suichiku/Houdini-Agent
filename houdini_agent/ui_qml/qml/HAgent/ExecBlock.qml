import QtQuick
import QtQuick.Layouts
import HAgent

// Claude-Desktop-style collapsible tool execution group:
//   - Quiet borderless inline disclosure row (human-readable mixed case, zero shouting uppercase)
//   - Expands into a clean indented timeline with a delicate 2px left rail
Item {
    id: eb
    property var block: ({})
    property bool collapsed: true
    property var tools: (block && block.tools) ? block.tools : []
    property var shells: (block && block.shells) ? block.shells : []
    property bool anyRunning: {
        for (var i = 0; i < tools.length; i++) if (tools[i].state === "run") return true
        return false
    }
    property bool anyWarn: {
        for (var i = 0; i < tools.length; i++) if (tools[i].state === "warn") return true
        return false
    }
    function shellOut(s) {
        if (!s) return ""
        return (s.error && s.error.length) ? s.error : (s.output || "")
    }
    implicitHeight: inner.implicitHeight

    Column {
        id: inner
        width: parent.width
        spacing: 4

        // Quiet inline disclosure trigger (matches ThinkingBlock visual language)
        Rectangle {
            id: head
            width: Math.min(parent.width, headRow.implicitWidth + 18)
            height: Math.round(28 * Theme.scale)
            radius: Theme.radSm
            color: headMa.containsMouse ? Theme.surface : "transparent"
            Behavior on color { ColorAnimation { duration: 100 } }

            RowLayout {
                id: headRow
                anchors.fill: parent
                anchors.leftMargin: 6; anchors.rightMargin: 8
                spacing: 7

                // Subtle status indicator
                Rectangle {
                    width: 6; height: 6; radius: 3
                    color: eb.anyRunning ? Theme.accent : eb.anyWarn ? Theme.warn : Theme.ok
                    SequentialAnimation on opacity {
                        running: eb.anyRunning; loops: Animation.Infinite
                        NumberAnimation { to: 0.25; duration: 550 }
                        NumberAnimation { to: 1.0; duration: 550 }
                    }
                }

                Text {
                    Layout.maximumWidth: Math.max(120, eb.width - 54)
                    elide: Text.ElideRight
                    text: (eb.block.label || "执行工具中…") + (eb.shells.length > 0 ? (" · " + eb.shells.length + " shell") : "")
                    color: headMa.containsMouse ? Theme.textBright : Theme.textDim
                    font.family: Theme.fontBody
                    font.pixelSize: Theme.fXs
                    font.weight: Font.Medium
                }

                // Pure vector rotating chevron
                Item {
                    Layout.preferredWidth: 10; Layout.preferredHeight: 10
                    rotation: eb.collapsed ? 0 : 90
                    Behavior on rotation { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
                    Rectangle { x: 2.5; y: 2.3; width: 5.5; height: 1.2; radius: 0.6; rotation: 45; antialiasing: true; color: Theme.textMute }
                    Rectangle { x: 2.5; y: 5.8; width: 5.5; height: 1.2; radius: 0.6; rotation: -45; antialiasing: true; color: Theme.textMute }
                }
            }

            MouseArea {
                id: headMa
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: eb.collapsed = !eb.collapsed
            }
        }

        // Expanded tool timeline with delicate 2px left rail
        Item {
            visible: !eb.collapsed
            width: parent.width
            implicitHeight: visible ? expandedCol.implicitHeight + 4 : 0

            Rectangle {
                x: 8; y: 2
                width: 2; height: parent.height - 4; radius: 1
                color: Theme.borderSoft
            }

            Column {
                id: expandedCol
                anchors.left: parent.left; anchors.right: parent.right
                anchors.leftMargin: 18
                spacing: 2

                Repeater {
                    model: eb.tools
                    delegate: Item {
                        id: toolRow
                        required property var modelData
                        property bool open: false
                        property bool hasDetail: modelData.detail && modelData.detail.length > 0
                        width: parent.width
                        height: line.height + (open && hasDetail ? detail.height + 4 : 0)

                        Rectangle {
                            id: line
                            width: parent.width
                            height: Math.round(28 * Theme.scale)
                            radius: 6
                            color: (toolRow.hasDetail && tMa.containsMouse) ? Theme.surface : "transparent"
                            Text {
                                id: toolState
                                anchors.left: parent.left; anchors.leftMargin: 6
                                anchors.verticalCenter: parent.verticalCenter
                                // Claude style: quiet glyphs — check for done, dot for running, ! only on real warnings
                                text: modelData.state === "warn" ? "!"
                                    : modelData.state === "run" ? "●"
                                    : modelData.state === "think" ? "✦"
                                    : "✓"
                                color: modelData.state === "warn" ? Theme.warn
                                    : modelData.state === "run" ? Theme.accent
                                    : modelData.state === "think" ? Theme.accent
                                    : Theme.textMute
                                font.pixelSize: modelData.state === "run" ? Theme.fMicro : Theme.fXs
                                width: 14; horizontalAlignment: Text.AlignHCenter
                            }
                            Text {
                                id: toolName
                                anchors.left: toolState.right; anchors.leftMargin: 6
                                anchors.verticalCenter: parent.verticalCenter
                                width: Math.min(Math.round(150 * Theme.scale), Math.max(76, line.width * 0.35))
                                text: modelData.name || ""
                                elide: Text.ElideRight
                                color: Theme.text; font.family: Theme.fontMono; font.pixelSize: Theme.fXs
                            }
                            Text {
                                anchors.left: toolName.right; anchors.leftMargin: 8
                                anchors.right: toolTime.left; anchors.rightMargin: 8
                                anchors.verticalCenter: parent.verticalCenter
                                text: modelData.arg || ""
                                elide: Text.ElideRight
                                color: Theme.textMute; font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                            }
                            Text {
                                id: toolTime
                                anchors.right: parent.right; anchors.rightMargin: 6
                                anchors.verticalCenter: parent.verticalCenter
                                width: Math.round(42 * Theme.scale)
                                horizontalAlignment: Text.AlignRight
                                elide: Text.ElideRight
                                text: modelData.time || ""
                                color: Theme.textMute; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                            }
                            MouseArea {
                                id: tMa
                                anchors.fill: parent
                                hoverEnabled: true
                                enabled: toolRow.hasDetail
                                cursorShape: toolRow.hasDetail ? Qt.PointingHandCursor : Qt.ArrowCursor
                                onClicked: toolRow.open = !toolRow.open
                            }
                        }
                        Text {
                            id: detail
                            visible: toolRow.open && toolRow.hasDetail
                            anchors.top: line.bottom
                            width: parent.width
                            leftPadding: 34; rightPadding: 13; bottomPadding: 9
                            text: modelData.detail || ""
                            wrapMode: Text.Wrap
                            color: Theme.textMute; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                            lineHeight: 1.5
                        }
                    }
                }
                Rectangle {
                    visible: eb.shells.length > 0
                    width: parent.width
                    height: 1
                    color: Theme.border
                }
                Column {
                    visible: eb.shells.length > 0
                    width: parent.width
                    Repeater {
                        model: eb.shells
                        delegate: Item {
                            id: shellRow
                            required property var modelData
                            property bool open: false
                            property string out: eb.shellOut(modelData)
                            property bool isPy: modelData.shellKind === "execute_python"
                            width: parent.width
                            height: shellHead.height + (open ? shellBody.implicitHeight : 0)

                            Item {
                                id: shellHead
                                width: parent.width
                                height: Math.round(28 * Theme.scale)
                                Text {
                                    id: shellKind
                                    anchors.left: parent.left; anchors.leftMargin: 6
                                    anchors.verticalCenter: parent.verticalCenter
                                    // Claude style: quiet mono label, no colored bar
                                    text: shellRow.isPy ? "PY" : "SH"
                                    color: Theme.textMute
                                    font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                                    width: 22
                                }
                                Text {
                                    id: shellTitle
                                    anchors.left: shellKind.right; anchors.leftMargin: 8
                                    anchors.right: shellMeta.left; anchors.rightMargin: 8
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: shellRow.isPy ? "Python shell" : "System shell"
                                    elide: Text.ElideRight
                                    color: Theme.text
                                    font.family: Theme.fontMono; font.pixelSize: Theme.fXs
                                }
                                Text {
                                    id: shellMeta
                                    anchors.right: parent.right; anchors.rightMargin: 32
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: Math.round(76 * Theme.scale)
                                    horizontalAlignment: Text.AlignRight
                                    elide: Text.ElideRight
                                    text: (modelData.success ? "✓" : "✗") + (shellRow.out.length > 0 ? (" · " + shellRow.out.split("\n").length + " lines") : "")
                                    color: modelData.success ? Theme.ok : Theme.err
                                    font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                                }
                                Text {
                                    anchors.right: parent.right; anchors.rightMargin: 13
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: shellRow.open ? "▾" : "▸"
                                    color: Theme.textMute; font.pixelSize: Theme.fMicro
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: shellRow.open = !shellRow.open
                                }
                            }

                            Column {
                                id: shellBody
                                visible: shellRow.open
                                anchors.top: shellHead.bottom
                                width: parent.width
                                Text {
                                    width: parent.width
                                    leftPadding: 34; rightPadding: 13; topPadding: 6; bottomPadding: 4
                                    text: modelData.code || ""
                                    color: Theme.text
                                    font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                                    wrapMode: Text.Wrap
                                }
                                Rectangle { visible: shellRow.out.length > 0; width: parent.width; height: 1; color: Theme.border }
                                Text {
                                    visible: shellRow.out.length > 0
                                    width: parent.width
                                    leftPadding: 34; rightPadding: 13; topPadding: 6; bottomPadding: 9
                                    text: shellRow.out
                                    color: modelData.success ? Theme.textMute : Theme.err
                                    font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                                    wrapMode: Text.Wrap
                                    lineHeight: 1.4
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
