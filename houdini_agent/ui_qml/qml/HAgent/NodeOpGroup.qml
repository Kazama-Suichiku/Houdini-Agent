import QtQuick
import QtQuick.Layouts
import HAgent

// Claude-Code-style collapsible group of Houdini scene operations:
//   - Collapsed by default into ONE crisp 38px summary row (+N created · ~M modified · -K deleted)
//     with right-aligned inline "全部保留 / 全部撤销" controls
//   - Expands smoothly into a hairline-divided compact list with individual Keep/Undo + clickable paths
Item {
    id: ng
    property var block: ({})
    property var ops: (block && block.ops) ? block.ops : []
    property bool collapsed: true
    property var resolvedMap: ({})   // opId -> "kept" | "reverted"

    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }

    function summaryCounts() {
        var added = 0, mod = 0, del = 0, pending = 0
        for (var i = 0; i < ops.length; i++) {
            var op = ops[i] || {}
            var b = "" + (op.badge || "")
            if (b.charAt(0) === "+") added++
            else if (b.charAt(0) === "-") del++
            else mod++
            var oid = op.opId || ("" + i)
            if (!resolvedMap[oid]) pending++
        }
        return { added: added, mod: mod, del: del, pending: pending, total: ops.length }
    }
    property var counts: summaryCounts()
    onOpsChanged: counts = summaryCounts()

    function markOp(oid, kind) {
        var m = Object.assign({}, resolvedMap)
        m[oid] = kind
        resolvedMap = m
        counts = summaryCounts()
    }
    function resolveGroup(kind) {
        var m = Object.assign({}, resolvedMap)
        for (var i = 0; i < ops.length; i++) {
            var op = ops[i] || {}
            var oid = op.opId || ("" + i)
            if (m[oid]) continue
            if (controller && op.opId) {
                var ok = (kind === "kept") ? controller.keepNodeOp(op.opId) : controller.undoNodeOp(op.opId)
                if (ok) m[oid] = kind
            } else {
                m[oid] = kind
            }
        }
        resolvedMap = m
        counts = summaryCounts()
    }

    Connections {
        target: controller
        ignoreUnknownSignals: true
        function onBatchResolved(kind) {
            var m = Object.assign({}, ng.resolvedMap)
            for (var i = 0; i < ng.ops.length; i++) {
                var op = ng.ops[i] || {}
                var oid = op.opId || ("" + i)
                if (!m[oid]) m[oid] = kind
            }
            ng.resolvedMap = m
            ng.counts = ng.summaryCounts()
        }
    }

    implicitHeight: card.height

    Rectangle {
        id: card
        width: parent.width
        height: inner.implicitHeight
        radius: Theme.radMd
        color: Theme.panel
        border.width: 1
        border.color: Theme.borderSoft
        clip: true

        Column {
            id: inner
            width: parent.width

            // ---- Collapsible Summary Header (38px) ----
            Rectangle {
                width: parent.width
                height: Math.round(38 * Theme.scale)
                color: hdrMa.containsMouse ? Theme.surface : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }

                MouseArea {
                    id: hdrMa
                    anchors.fill: parent
                    anchors.rightMargin: actRow.visible ? (actRow.width + 16) : 0
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: ng.collapsed = !ng.collapsed
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12; anchors.rightMargin: 10
                    spacing: 7

                    // Color-coded compact count pills (+ / ~ / -)
                    Rectangle {
                        visible: ng.counts.added > 0
                        Layout.preferredHeight: 20; Layout.preferredWidth: addT.implicitWidth + 10; radius: 6
                        color: Theme.okSoft
                        Text { id: addT; anchors.centerIn: parent; text: "+" + ng.counts.added; color: Theme.ok; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro }
                    }
                    Rectangle {
                        visible: ng.counts.mod > 0
                        Layout.preferredHeight: 20; Layout.preferredWidth: modT.implicitWidth + 10; radius: 6
                        color: Theme.warnSoft
                        Text { id: modT; anchors.centerIn: parent; text: "~" + ng.counts.mod; color: Theme.warn; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro }
                    }
                    Rectangle {
                        visible: ng.counts.del > 0
                        Layout.preferredHeight: 20; Layout.preferredWidth: delT.implicitWidth + 10; radius: 6
                        color: Qt.rgba(0.87, 0.45, 0.45, 0.13)
                        Text { id: delT; anchors.centerIn: parent; text: "-" + ng.counts.del; color: Theme.err; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: ng.counts.total + ng.loc(" 项场景变更")
                        color: Theme.textBright
                        font.family: Theme.fontBody; font.pixelSize: Theme.fXs; font.weight: Font.Medium
                        elide: Text.ElideRight
                    }

                    // Inline Keep All / Undo All (only while pending ops exist in this group)
                    Row {
                        id: actRow
                        visible: ng.counts.pending > 0
                        spacing: 5
                        Pill { label: ng.loc("全部保留"); onClicked: ng.resolveGroup("kept") }
                        Pill { label: ng.loc("全部撤销"); onClicked: ng.resolveGroup("reverted") }
                    }
                    Text {
                        visible: ng.counts.pending === 0 && ng.counts.total > 0
                        text: ng.loc("✓ 已处理")
                        color: Theme.ok; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                    }

                    // Pure vector rotating chevron
                    Item {
                        Layout.preferredWidth: 12; Layout.preferredHeight: 12
                        rotation: ng.collapsed ? 0 : 90
                        Behavior on rotation { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
                        Rectangle { x: 3; y: 3; width: 5.5; height: 1.2; radius: 0.6; rotation: 45; antialiasing: true; color: Theme.textMute }
                        Rectangle { x: 3; y: 6.5; width: 5.5; height: 1.2; radius: 0.6; rotation: -45; antialiasing: true; color: Theme.textMute }
                    }
                }
            }

            // ---- Expanded Compact List of Operations ----
            Column {
                visible: !ng.collapsed
                width: parent.width

                Repeater {
                    model: ng.ops
                    delegate: Rectangle {
                        id: opRow
                        required property int index
                        required property var modelData
                        property string oid: modelData.opId || ("" + index)
                        property string st: ng.resolvedMap[oid] || ""
                        property bool hasDiff: modelData && (modelData.old !== undefined || modelData.new !== undefined)
                        property string sign: ("" + (modelData.badge || "+")).charAt(0)

                        width: parent.width
                        height: opCol.implicitHeight + 14
                        color: "transparent"

                        Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: Theme.borderSoft }

                        ColumnLayout {
                            id: opCol
                            anchors.left: parent.left; anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.leftMargin: 12; anchors.rightMargin: 10
                            spacing: 3

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 7

                                Rectangle {
                                    Layout.preferredHeight: 18; Layout.preferredWidth: bdg.implicitWidth + 10; radius: 5
                                    color: opRow.sign === "-" ? Qt.rgba(0.87, 0.45, 0.45, 0.13)
                                         : opRow.sign === "~" ? Theme.warnSoft : Theme.okSoft
                                    Text {
                                        id: bdg; anchors.centerIn: parent; text: opRow.modelData.badge || "+1"
                                        color: opRow.sign === "-" ? Theme.err : opRow.sign === "~" ? Theme.warn : Theme.ok
                                        font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                                    }
                                }

                                Text {
                                    text: opRow.modelData.text || ""
                                    color: Theme.text; font.family: opRow.hasDiff ? Theme.fontMono : Theme.fontBody
                                    font.pixelSize: Theme.fXs
                                    elide: Text.ElideRight
                                    Layout.maximumWidth: 160
                                }

                                Rectangle {
                                    visible: opRow.hasDiff
                                    Layout.preferredHeight: 17; Layout.preferredWidth: Math.min(96, oldLbl.implicitWidth + 10); radius: 4
                                    color: Qt.rgba(0.87, 0.45, 0.45, 0.12)
                                    Text { id: oldLbl; anchors.centerIn: parent; width: parent.width - 8; elide: Text.ElideRight; horizontalAlignment: Text.AlignHCenter
                                           text: opRow.modelData.old || ""; color: Theme.err; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro }
                                }
                                Text { visible: opRow.hasDiff; text: "→"; color: Theme.textMute; font.pixelSize: Theme.fMicro }
                                Rectangle {
                                    visible: opRow.hasDiff
                                    Layout.preferredHeight: 17; Layout.preferredWidth: Math.min(96, newLbl.implicitWidth + 10); radius: 4
                                    color: Theme.okSoft
                                    Text { id: newLbl; anchors.centerIn: parent; width: parent.width - 8; elide: Text.ElideRight; horizontalAlignment: Text.AlignHCenter
                                           text: opRow.modelData.new || ""; color: Theme.ok; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro }
                                }

                                Item { Layout.fillWidth: true }

                                Row {
                                    visible: opRow.st === ""
                                    spacing: 5
                                    Pill {
                                        label: "Keep"
                                        onClicked: {
                                            if (!controller || (opRow.modelData.opId && controller.keepNodeOp(opRow.modelData.opId)))
                                                ng.markOp(opRow.oid, "kept")
                                        }
                                    }
                                    Pill {
                                        label: "Undo"
                                        onClicked: {
                                            if (!controller || (opRow.modelData.opId && controller.undoNodeOp(opRow.modelData.opId)))
                                                ng.markOp(opRow.oid, "reverted")
                                        }
                                    }
                                }
                                Text {
                                    visible: opRow.st !== ""
                                    text: opRow.st === "kept" ? "✓ Kept" : "↩ Undone"
                                    color: opRow.st === "kept" ? Theme.ok : Theme.textMute
                                    font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                                }
                            }

                            Text {
                                visible: !!(opRow.modelData.paths && opRow.modelData.paths.length > 0)
                                Layout.fillWidth: true
                                text: opRow.modelData.paths || ""
                                color: Theme.textMute
                                font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                                elide: Text.ElideMiddle
                                MouseArea {
                                    anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        if (controller && opRow.modelData.paths) {
                                            var first = ("" + opRow.modelData.paths).split(" · ")[0]
                                            if (first) controller.focusNode(first)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
