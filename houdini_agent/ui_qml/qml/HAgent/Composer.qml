import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import HAgent

// Claude-Desktop-style floating rounded card composer:
//   [ Floating Card (radius 16) ]
//     - Attached image thumbnails (if any)
//     - Auto-growing prompt TextArea
//     - Bottom toolbar: [+] [Agent/Ask/Plan ▾] [Think]   ...   [Model ▾] [Effort ▾] [○ ctx] [↑]
Rectangle {
    id: composer
    color: "transparent"
    implicitHeight: col.implicitHeight + 18

    property var modes: ["Agent", "Ask", "Plan"]
    property int modeIndex: 0
    property real ctxPct: 0.0

    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }
    function refreshCtxPct() {
        if (!controller) return
        var st = controller.tokenStats()
        if (st && typeof st.ctx_pct === "number") composer.ctxPct = Math.max(0, Math.min(1, st.ctx_pct))
    }

    property var imgUris: controller ? controller.pendingImageUris() : []
    property var queued: controller ? controller.queuedPrompts() : []
    Component.onCompleted: refreshCtxPct()

    Connections {
        target: controller
        ignoreUnknownSignals: true
        function onImagesChanged() { composer.imgUris = controller.pendingImageUris() }
        function onQueueChanged() { composer.queued = controller.queuedPrompts() }
        function onTokensChanged() { composer.refreshCtxPct() }
        function onSessionsChanged() { composer.refreshCtxPct() }
        function onPrefillComposer(t) {
            if (controller && controller.setMode("Agent")) composer.modeIndex = 0
            inputArea.text = t
            inputArea.cursorPosition = inputArea.text.length
            inputArea.forceActiveFocus()
        }
    }

    // Map popup coordinates upward above the composer card
    function popupAboveX(item, menuW) {
        var p = item.mapToItem(composer, 0, 0)
        return Math.max(8, Math.min(p.x + item.width - menuW, composer.width - menuW - 8))
    }
    function popupAboveY(item, menuH) {
        var p = item.mapToItem(composer, 0, 0)
        return p.y - menuH - 6
    }

    ColumnLayout {
        id: col
        width: Math.max(240, Math.min(parent.width - 28, 768))
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: 6
        spacing: 7

        // ---- batch undo / keep bar (soft rounded pill card) ----
        Rectangle {
            Layout.fillWidth: true
            visible: controller && controller.pendingOps > 0
            implicitHeight: visible ? Math.round(32 * Theme.scale) : 0
            color: Theme.panel
            border.color: Theme.border; border.width: 1; radius: Theme.radMd
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12; anchors.rightMargin: 8
                spacing: 8
                Text {
                    Layout.fillWidth: true
                    text: (controller ? controller.pendingOps : 0) + composer.loc(" 个操作待确认")
                    color: Theme.textDim; font.family: Theme.fontMono; font.pixelSize: Theme.fXs
                }
                Pill { label: composer.loc("全部撤销"); onClicked: if (controller) controller.undoAll() }
                Pill { label: composer.loc("全部保留"); accent: true; onClicked: if (controller) controller.keepAll() }
            }
        }

        // ---- queued prompts while running (Claude Code Queue & Steer) ----
        ColumnLayout {
            Layout.fillWidth: true
            visible: composer.queued.length > 0
            spacing: 4
            Repeater {
                model: composer.queued
                delegate: Rectangle {
                    required property int index
                    required property string modelData
                    Layout.fillWidth: true
                    implicitHeight: 30
                    radius: Theme.radSm
                    color: Theme.panel
                    border.width: 1; border.color: Theme.borderSoft
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 8; spacing: 8
                        Text { text: composer.loc("排队 #") + (index + 1); color: Theme.accent; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro }
                        Text { Layout.fillWidth: true; text: modelData; color: Theme.textDim; font.family: Theme.fontBody; font.pixelSize: Theme.fXs; elide: Text.ElideRight }
                        Pill { label: composer.loc("插队"); onClicked: if (controller) controller.steerQueuedPrompt(index) }
                        Text {
                            text: "✕"; color: Theme.textMute; font.pixelSize: Theme.fXs
                            MouseArea { anchors.fill: parent; anchors.margins: -4; cursorShape: Qt.PointingHandCursor; onClicked: if (controller) controller.removeQueuedPrompt(index) }
                        }
                    }
                }
            }
        }

        // ---- run status ----
        StatusBar { Layout.fillWidth: true }

        // ---- Claude-Desktop floating rounded composer card ----
        Rectangle {
            id: card
            Layout.fillWidth: true
            implicitHeight: cardCol.implicitHeight + 16
            radius: Theme.radLg
            color: Theme.panel
            border.width: 1
            border.color: dropArea.containsDrag ? Theme.accent
                        : inputArea.activeFocus ? Theme.accentLine
                        : Theme.border
            Behavior on border.color { ColorAnimation { duration: 140 } }

            DropArea {
                id: dropArea
                anchors.fill: parent
                onDropped: function(drop) {
                    if (drop.hasUrls && controller) {
                        for (var i = 0; i < drop.urls.length; i++) controller.attachImage("" + drop.urls[i])
                        drop.accept()
                    }
                }
            }

            ColumnLayout {
                id: cardCol
                anchors.left: parent.left; anchors.right: parent.right
                anchors.top: parent.top
                anchors.leftMargin: 12; anchors.rightMargin: 10; anchors.topMargin: 10
                spacing: 8

                // ---- image thumbnails inside card ----
                Flow {
                    Layout.fillWidth: true
                    visible: composer.imgUris.length > 0
                    spacing: 6
                    Repeater {
                        model: composer.imgUris
                        delegate: Rectangle {
                            required property int index
                            required property string modelData
                            width: Math.round(48 * Theme.scale); height: Math.round(48 * Theme.scale)
                            color: Theme.codeBg; border.color: Theme.border; border.width: 1; radius: Theme.radSm
                            clip: true
                            Image { anchors.fill: parent; anchors.margins: 1; source: modelData; fillMode: Image.PreserveAspectCrop; clip: true }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                onClicked: { fullImg.src = modelData; fullImg.open() } }
                            Rectangle {
                                anchors.top: parent.top; anchors.right: parent.right; anchors.margins: 2
                                width: 16; height: 16; radius: 8; color: Theme.bg; border.color: Theme.border; border.width: 1
                                Text { anchors.centerIn: parent; text: "✕"; color: Theme.textMute; font.pixelSize: 9 }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                    onClicked: if (controller) controller.removeImage(index) }
                            }
                        }
                    }
                }

                // ---- prompt TextArea ----
                Flickable {
                    id: inputFlick
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(Math.round(160 * Theme.scale), Math.max(Math.round(28 * Theme.scale), inputArea.implicitHeight + 4))
                    contentWidth: width
                    contentHeight: inputArea.implicitHeight
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds

                    TextArea {
                        id: inputArea
                        width: inputFlick.width
                        wrapMode: TextArea.Wrap
                        padding: 2
                        placeholderText: {
                            var m = composer.modes[composer.modeIndex]
                            return m === "Ask" ? composer.loc("问一个关于场景的问题…  (只读模式)")
                                 : m === "Plan" ? composer.loc("描述目标，先生成可确认的执行计划…")
                                 : composer.loc("描述你想在场景里做的事…  (Enter 发送)")
                        }
                        color: Theme.text
                        placeholderTextColor: Theme.textMute
                        font.family: Theme.fontBody
                        font.pixelSize: Theme.fBody
                        background: null
                        Keys.onReturnPressed: function(e) {
                            if (completer.opened && completer.items.length > 0) {
                                composer.applyCompletion(completer.items[0].text); e.accepted = true; return
                            }
                            if (e.modifiers & Qt.ShiftModifier) { e.accepted = false; return }
                            if (e.modifiers & Qt.ControlModifier) {
                                // Ctrl+Enter = 显式排队（OpenCode 的 queue 语义）：
                                // 等当前轮完全结束、作为独立 turn 逐条执行。
                                // 普通 Enter 在运行中默认 steer（下一迭代边界注入）。
                                e.accepted = true
                                if (controller && controller.running) composer.submitQueued()
                                else composer.submit()
                                return
                            }
                            e.accepted = true
                            composer.submit()
                        }
                        Keys.onPressed: function(e) {
                            if ((e.modifiers & Qt.ControlModifier) && e.key === Qt.Key_V) {
                                if (controller) controller.pasteImage()
                            } else if (e.key === Qt.Key_Escape) {
                                completer.close()
                            }
                        }
                        onTextChanged: composer.updateCompleter(text, cursorPosition)
                    }
                }

                // ---- bottom control bar inside floating card (Claude Desktop style) ----
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 5

                    // + Attach image
                    Rectangle {
                        width: 28; height: 28; radius: 8
                        color: addImgMa.containsMouse ? Theme.surface2 : "transparent"
                        Text {
                            anchors.centerIn: parent
                            text: "+"
                            color: (controller && controller.imageCount > 0) ? Theme.accent : Theme.textDim
                            font.pixelSize: Theme.fLg
                        }
                        MouseArea {
                            id: addImgMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: imgDialog.open()
                        }
                    }

                    // Mode selector (sleek borderless Claude chip).
                    // Non-Agent modes highlight like Claude Desktop: the chip gets
                    // the soft accent fill so the active mode is always visible.
                    Rectangle {
                        id: modeBtn
                        property bool alt: composer.modeIndex !== 0
                        Layout.preferredHeight: 26
                        Layout.preferredWidth: modeRow.implicitWidth + 12
                        radius: 7
                        color: alt ? Theme.accentSoft
                                   : (modeMa.containsMouse ? Theme.surface2 : "transparent")
                        border.width: alt ? 1 : 0
                        border.color: Theme.accentLine
                        Behavior on color { ColorAnimation { duration: 100 } }
                        RowLayout {
                            id: modeRow; anchors.centerIn: parent; spacing: 4
                            Text {
                                text: composer.modes[composer.modeIndex]
                                color: modeBtn.alt ? Theme.accent
                                                   : (modeMa.containsMouse ? Theme.textBright : Theme.textDim)
                                font.family: Theme.fontBody; font.pixelSize: Theme.fXs; font.weight: Font.Medium
                            }
                            Text { text: "▾"; color: modeBtn.alt ? Theme.accent : Theme.textMute; font.pixelSize: 9 }
                        }
                        MouseArea {
                            id: modeMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                modeMenu.items = [
                                    { label: "Agent", val: "Agent", checked: composer.modeIndex === 0 },
                                    { label: "Ask",   val: "Ask",   checked: composer.modeIndex === 1 },
                                    { label: "Plan",  val: "Plan",  checked: composer.modeIndex === 2 },
                                ]
                                modeMenu.x = Math.max(8, modeBtn.mapToItem(composer, 0, 0).x)
                                modeMenu.y = composer.popupAboveY(modeBtn, 114)
                                modeMenu.open()
                            }
                        }
                    }

                    // Think toggle chip (quiet borderless chip)
                    Rectangle {
                        id: thinkBtn
                        property bool on: controller ? controller.showThinking : true
                        Layout.preferredHeight: 26
                        Layout.preferredWidth: thinkTxt.implicitWidth + 12
                        radius: 7
                        color: on ? Theme.accentSoft : (thinkMa.containsMouse ? Theme.surface2 : "transparent")
                        Text {
                            id: thinkTxt; anchors.centerIn: parent
                            text: "Think"
                            color: thinkBtn.on ? Theme.accent : Theme.textMute
                            font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                        }
                        MouseArea {
                            id: thinkMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: if (controller) controller.setThink(!controller.showThinking)
                        }
                    }

                    Item { Layout.fillWidth: true }

                    // Voice dictation microphone icon (exact Claude Desktop position — triggers Win+H)
                    Rectangle {
                        width: 28; height: 28; radius: 14
                        color: micMa.containsMouse ? Theme.surface2 : "transparent"
                        Behavior on color { ColorAnimation { duration: 100 } }
                        // Crisp vector microphone icon
                        Item {
                            anchors.centerIn: parent; width: 14; height: 15
                            Rectangle {
                                anchors.horizontalCenter: parent.horizontalCenter; y: 1
                                width: 5.5; height: 8.5; radius: 2.75
                                color: "transparent"; border.width: 1.3
                                border.color: micMa.containsMouse ? Theme.textBright : Theme.textDim
                            }
                            Rectangle {
                                anchors.horizontalCenter: parent.horizontalCenter; y: 6.5
                                width: 9.5; height: 5; radius: 4.5
                                color: "transparent"; border.width: 1.2
                                border.color: micMa.containsMouse ? Theme.textBright : Theme.textDim
                                Rectangle { anchors.top: parent.top; width: parent.width; height: 2.5; color: micMa.containsMouse ? Theme.surface2 : Theme.panel }
                            }
                            Rectangle {
                                anchors.horizontalCenter: parent.horizontalCenter; y: 11.2
                                width: 1.3; height: 2.5; color: micMa.containsMouse ? Theme.textBright : Theme.textDim
                            }
                            Rectangle {
                                anchors.horizontalCenter: parent.horizontalCenter; y: 13.5
                                width: 5.5; height: 1.2; radius: 0.6; color: micMa.containsMouse ? Theme.textBright : Theme.textDim
                            }
                        }
                        MouseArea {
                            id: micMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                inputArea.forceActiveFocus()
                                if (controller) controller.triggerVoiceDictation()
                            }
                            onContainsMouseChanged: containsMouse ? Tip.show(micMa, composer.loc("语音听写 (Windows Win+H)"))
                                                                  : Tip.hide()
                        }
                    }

                    // Rounded Send / Stop button (Claude terracotta circle)
                    Rectangle {
                        id: sendBtn
                        width: 30; height: 30; radius: 15
                        // busy=运行中（可点停止）；stopping=停止已请求未生效（按钮变灰禁点，
                        // 让用户知道"按过了"，而不是不知道有没有按上）
                        property bool busy: controller ? controller.running : false
                        property bool stopping: controller ? controller.stopping : false
                        color: stopping ? Theme.surface2 : (busy ? Theme.surface2 : Theme.accent)
                        border.width: busy || stopping ? 1 : 0
                        border.color: Theme.accentLine
                        opacity: stopping ? 0.55 : 1.0
                        Text {
                            anchors.centerIn: parent
                            visible: !sendBtn.busy
                            text: "↑"; color: "#ffffff"; font.pixelSize: Theme.fMd; font.weight: Font.Bold
                        }
                        Rectangle {
                            visible: sendBtn.busy && !sendBtn.stopping
                            anchors.centerIn: parent
                            width: 10; height: 10; radius: 2
                            color: Theme.accent
                        }
                        // 停止过渡态：转圈点（表示"正在停下，请稍候"）
                        SequentialAnimation on rotation {
                            running: sendBtn.stopping; loops: Animation.Infinite
                            NumberAnimation { to: 360; duration: 900 }
                        }
                        Rectangle {
                            visible: sendBtn.stopping
                            anchors.centerIn: parent
                            width: 12; height: 12; radius: 6; color: "transparent"
                            border.width: 2; border.color: Theme.textMute
                            Rectangle {
                                anchors.top: parent.top; anchors.horizontalCenter: parent.horizontalCenter
                                width: 3; height: 3; radius: 1.5; color: Theme.textMute
                            }
                        }
                        MouseArea {
                            anchors.fill: parent; cursorShape: sendBtn.stopping ? Qt.ArrowCursor : Qt.PointingHandCursor
                            enabled: !sendBtn.stopping
                            onClicked: { if (controller && controller.running) controller.stop(); else composer.submit() }
                        }
                    }
                }
            }
        }

        // ---- Claude-Desktop-style quiet bar BELOW floating card:
        //      [attachments]  ...  [Provider ▾] [Model ▾] [Effort ▾] [跳过权限确认 / 执行前确认] [○ ctx] ----
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 6; Layout.rightMargin: 6
            spacing: 6

            Text {
                visible: controller && controller.imageCount > 0
                text: controller ? ("已附 " + controller.imageCount + " 图 ✕") : ""
                color: Theme.accent; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                    onClicked: if (controller) controller.clearImages() }
            }

            Item { Layout.fillWidth: true }

            // Provider selector
            Rectangle {
                id: provBtn
                visible: composer.width >= 480
                Layout.preferredHeight: 24
                Layout.preferredWidth: Math.min(110, provRow.implicitWidth + 10)
                radius: 6
                color: provMa.containsMouse ? Theme.surface2 : "transparent"
                RowLayout {
                    id: provRow; anchors.fill: parent; anchors.leftMargin: 5; anchors.rightMargin: 5; spacing: 3
                    Text {
                        Layout.fillWidth: true
                        text: controller ? (controller.lang, controller.providerLabel) : "Provider"
                        color: Theme.textMute
                        font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                        elide: Text.ElideRight
                    }
                    Text { text: "▾"; color: Theme.textMute; font.pixelSize: 9 }
                }
                MouseArea {
                    id: provMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (!controller) return
                        provMenu.items = controller.providerItems()
                        provMenu.x = composer.popupAboveX(provBtn, provMenu.menuWidth)
                        provMenu.y = composer.popupAboveY(provBtn, Math.min(340, provMenu.items.length * 32 + 24))
                        provMenu.open()
                    }
                }
            }

            // Model selector
            Rectangle {
                id: modelBtn
                Layout.preferredHeight: 24
                Layout.maximumWidth: Math.max(95, composer.width * 0.34)
                Layout.preferredWidth: Math.min(Layout.maximumWidth, mdlRow.implicitWidth + 12)
                radius: 6
                color: mdlMa.containsMouse ? Theme.surface2 : "transparent"
                RowLayout {
                    id: mdlRow; anchors.fill: parent; anchors.leftMargin: 6; anchors.rightMargin: 5; spacing: 3
                    Text {
                        Layout.fillWidth: true
                        text: controller ? controller.model : "Model"
                        color: Theme.text
                        font.family: Theme.fontBody; font.pixelSize: Theme.fXs; font.weight: Font.Medium
                        elide: Text.ElideRight
                    }
                    Text { text: "▾"; color: Theme.textMute; font.pixelSize: 9 }
                }
                MouseArea {
                    id: mdlMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (!controller) return
                        modelMenu.items = controller.modelItems()
                        modelMenu.x = composer.popupAboveX(modelBtn, modelMenu.menuWidth)
                        modelMenu.y = composer.popupAboveY(modelBtn, Math.min(360, modelMenu.items.length * 32 + 24))
                        modelMenu.open()
                    }
                }
            }

            // Reasoning effort selector
            Rectangle {
                id: effortBtn
                visible: !!controller && controller.reasoningEffort.length > 0
                Layout.preferredHeight: 24
                Layout.preferredWidth: effRow.implicitWidth + 10
                radius: 6
                color: effMa.containsMouse ? Theme.surface2 : "transparent"
                RowLayout {
                    id: effRow; anchors.centerIn: parent; spacing: 2
                    Text {
                        text: controller ? controller.reasoningEffortLabel : ""
                        color: Theme.textDim; font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                    }
                    Text { text: "▾"; color: Theme.textMute; font.pixelSize: 9 }
                }
                MouseArea {
                    id: effMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (!controller) return
                        effortMenu.items = controller.effortItems()
                        effortMenu.x = composer.popupAboveX(effortBtn, effortMenu.menuWidth)
                        effortMenu.y = composer.popupAboveY(effortBtn, Math.min(240, effortMenu.items.length * 32 + 24))
                        effortMenu.open()
                    }
                }
            }

            // Permission mode toggle (exact Claude Desktop "跳过权限确认" / "执行前确认" control!)
            Rectangle {
                id: permBtn
                visible: composer.width >= 380
                property bool askBeforeRun: !!(controller && controller.confirmMode)
                Layout.preferredHeight: 24
                Layout.preferredWidth: permTxt.implicitWidth + 12
                radius: 6
                color: permMa.containsMouse ? Theme.surface2 : (askBeforeRun ? Theme.accentSoft : "transparent")
                Text {
                    id: permTxt; anchors.centerIn: parent
                    text: permBtn.askBeforeRun ? composer.loc("执行前确认") : composer.loc("跳过权限确认")
                    color: permBtn.askBeforeRun ? Theme.accent : Theme.textMute
                    font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                }
                MouseArea {
                    id: permMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: if (controller) controller.setConfirmMode(!controller.confirmMode)
                    onContainsMouseChanged: containsMouse
                        ? Tip.show(permMa, permBtn.askBeforeRun
                            ? composer.loc("执行前确认")
                            : composer.loc("跳过权限确认"),
                            permBtn.askBeforeRun
                            ? composer.loc("修改 Houdini 场景前会先询问确认（点击切换）")
                            : composer.loc("自动执行场景工具（点击开启执行前确认）"))
                        : Tip.hide()
                }
            }

            // Circular context gauge (click opens Token Analytics)
            Item {
                id: ctxRing
                width: 22; height: 22
                Canvas {
                    id: ringCanvas
                    anchors.centerIn: parent
                    width: 15; height: 15
                    property real pct: composer.ctxPct
                    property color trackCol: Theme.border
                    property color fillCol: pct > 0.85 ? Theme.err : (pct > 0.65 ? Theme.warn : Theme.info)
                    onPctChanged: requestPaint()
                    onTrackColChanged: requestPaint()
                    onFillColChanged: requestPaint()
                    onPaint: {
                        var ctx = getContext("2d")
                        ctx.reset()
                        var cx = width / 2, cy = height / 2, r = 5.5
                        ctx.lineWidth = 2
                        ctx.strokeStyle = trackCol
                        ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.stroke()
                        if (pct > 0.005) {
                            ctx.strokeStyle = fillCol
                            ctx.beginPath()
                            ctx.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * Math.min(1, pct))
                            ctx.stroke()
                        }
                    }
                }
                MouseArea {
                    id: ctxMa
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: if (controller) controller.menuAction("tokens")
                    onContainsMouseChanged: containsMouse
                        ? Tip.show(ctxMa, controller ? (controller.ctxText + " ctx · " + controller.tokenText) : "")
                        : Tip.hide()
                }
            }
        }
    }

    function submit() {
        var t = inputArea.text
        if (t.trim().length === 0) return
        completer.close()
        if (!controller || controller.send(t)) inputArea.text = ""
    }

    function submitQueued() {
        var t = inputArea.text
        if (t.trim().length === 0) return
        completer.close()
        if (controller) { controller.enqueuePrompt(t); inputArea.text = "" }
    }

    function updateCompleter(text, pos) {
        var before = text.substring(0, pos)
        var m = before.match(/([@/])([^\s@/]*)$/)
        if (!m) { completer.close(); return }
        var trig = m[1], pref = m[2].toLowerCase()
        var list = []
        if (trig === "@") {
            var nodes = controller ? controller.nodePaths() : []
            for (var i = 0; i < nodes.length; i++)
                if (nodes[i].toLowerCase().indexOf(pref) >= 0) { list.push({text: nodes[i], sub: ""}); if (list.length >= 20) break }
        } else {
            var cmds = controller ? controller.slashCommands() : []
            for (var j = 0; j < cmds.length; j++)
                if (pref === "" || cmds[j].cmd.indexOf("/" + pref) === 0) list.push({text: cmds[j].cmd, sub: cmds[j].desc})
        }
        if (list.length === 0) { completer.close(); return }
        completer.trig = trig
        completer.tokenStart = pos - m[2].length - 1
        completer.items = list
        completer.open()
    }

    function applyCompletion(val) {
        var text = inputArea.text, start = completer.tokenStart, end = inputArea.cursorPosition
        if (completer.trig === "/") {
            inputArea.text = text.substring(0, start) + text.substring(end)
            completer.close()
            if (controller) controller.runSlash(val)
            return
        }
        inputArea.text = text.substring(0, start) + val + " " + text.substring(end)
        inputArea.cursorPosition = start + val.length + 1
        completer.close()
    }

    // ---- Popups ----
    MenuPopup {
        id: modeMenu; menuWidth: 130
        onPicked: function(val) {
            var idx = composer.modes.indexOf(val)
            if (idx >= 0 && (!controller || controller.setMode(val))) composer.modeIndex = idx
        }
    }
    MenuPopup {
        id: provMenu; menuWidth: 230
        onPicked: function(val) { if (controller) controller.setProvider(val) }
    }
    MenuPopup {
        id: modelMenu; menuWidth: 270
        onPicked: function(val) { if (controller) controller.setModel(val) }
    }
    MenuPopup {
        id: effortMenu; menuWidth: 185
        onPicked: function(val) { if (controller) controller.setReasoningEffort(val) }
    }

    Popup {
        id: completer
        property var items: []
        property string trig: "@"
        property int tokenStart: 0
        x: 14
        y: card.y - Math.min(200, items.length * 28 + 12) - 4
        width: composer.width - 28
        padding: 4
        modal: false
        focus: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle { color: Theme.panel; border.color: Theme.border; border.width: 1; radius: Theme.radMd }
        contentItem: ListView {
            implicitHeight: Math.min(192, contentHeight)
            clip: true
            model: completer.items
            delegate: Rectangle {
                required property var modelData
                width: ListView.view.width; height: 28; radius: Theme.radSm
                color: cMa.containsMouse ? Theme.surface2 : "transparent"
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 8
                    Text { text: modelData.text; color: Theme.accent; font.family: Theme.fontMono; font.pixelSize: Theme.fXs }
                    Text { Layout.fillWidth: true; text: modelData.sub; color: Theme.textMute; font.family: Theme.fontBody; font.pixelSize: Theme.fXs; elide: Text.ElideRight }
                }
                MouseArea { id: cMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: composer.applyCompletion(modelData.text) }
            }
        }
    }

    FileDialog {
        id: imgDialog
        title: composer.loc("选择图片")
        nameFilters: ["Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif)"]
        onAccepted: if (controller) controller.attachImage("" + selectedFile)
    }

    Popup {
        id: fullImg
        property string src: ""
        parent: Overlay.overlay
        anchors.centerIn: parent
        padding: 8
        modal: true
        closePolicy: Popup.CloseOnPressOutside | Popup.CloseOnEscape
        background: Rectangle { color: Theme.panel; border.color: Theme.border; border.width: 1; radius: Theme.radMd }
        contentItem: Image {
            source: fullImg.src
            fillMode: Image.PreserveAspectFit
            sourceSize.width: 1200
            width: Math.min(720, (Overlay.overlay ? Overlay.overlay.width : 800) - 80)
            height: Math.min(540, (Overlay.overlay ? Overlay.overlay.height : 600) - 80)
        }
    }
}
