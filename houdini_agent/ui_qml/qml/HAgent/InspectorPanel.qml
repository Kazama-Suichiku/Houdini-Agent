import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import HAgent

// Claude-Desktop-style right Inspector panel:
//   - 环境 (Houdini instance, .hip workspace folder, real-time Cook & Memory toggles, live scene path)
//   - 上下文 (percentage + pill progress bar + 1-click smart compact)
//   - 连接器 (Houdini Bridge, Meshy 3D, Rules/Skills/Plugins summary)
//   - 后台任务与变更 (live Agent / Meshy background tasks, completed/failed counts, pending Houdini ops)
Rectangle {
    id: insp
    color: Theme.bg
    signal requestClose()

    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }

    property var st: controller ? controller.inspectorState() : ({})
    function refresh() {
        if (controller) insp.st = controller.inspectorState()
    }
    Component.onCompleted: refresh()

    Connections {
        target: controller
        ignoreUnknownSignals: true
        function onHoudiniInstancesChanged() { insp.refresh() }
        function onSceneChanged() { insp.refresh() }
        function onTokensChanged() { insp.refresh() }
        function onRunningChanged() { insp.refresh() }
        function onStatusChanged() { insp.refresh() }
        function onPendingOpsChanged() { insp.refresh() }
        function onMeshyAccountChanged() { insp.refresh() }
        function onManagementChanged() { insp.refresh() }
        function onBgTasksChanged() { insp.refresh() }
        function onSessionsChanged() { insp.refresh() }
        function onCookRealtimeChanged() { insp.refresh() }
        function onMemoryChanged() { insp.refresh() }
    }

    // Left subtle hairline border (matches Claude Desktop right pane seam)
    Rectangle {
        anchors.top: parent.top; anchors.bottom: parent.bottom; anchors.left: parent.left
        width: 1; color: Theme.borderSoft
    }

    // Reusable Claude-Desktop-style sleek toggle switch (30x17, crisp white thumb)
    component ToggleSwitch: Rectangle {
        id: sw
        property bool checked: false
        signal toggled(bool value)
        width: 30; height: 17; radius: 8.5
        color: checked ? Theme.info : Theme.surface2
        border.width: checked ? 0 : 1
        border.color: Theme.border
        Behavior on color { ColorAnimation { duration: 140 } }

        Rectangle {
            width: 13; height: 13; radius: 6.5
            anchors.verticalCenter: parent.verticalCenter
            x: sw.checked ? (parent.width - width - 2) : 2
            color: "#ffffff"
            border.width: sw.checked ? 0 : 1
            border.color: Theme.borderSoft
            Behavior on x { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
        }
        MouseArea {
            anchors.fill: parent; cursorShape: Qt.PointingHandCursor
            onClicked: sw.toggled(!sw.checked)
        }
    }

    // Main scrollable body
    Flickable {
        anchors.fill: parent
        anchors.leftMargin: 1
        contentWidth: width
        contentHeight: col.implicitHeight + 28
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: SmartScrollBar { }

        ColumnLayout {
            id: col
            anchors.left: parent.left; anchors.right: parent.right
            anchors.top: parent.top
            anchors.leftMargin: 16; anchors.rightMargin: 14; anchors.topMargin: 12
            spacing: 0

            // ============================================================
            // SECTION 1: 环境 (Environment)
            // ============================================================
            Text {
                text: insp.loc("环境")
                color: Theme.textMute
                font.family: Theme.fontBody; font.pixelSize: Theme.fXs; font.weight: Font.Medium
                Layout.bottomMargin: 8
            }

            // Row 1: Active Houdini instance + Settings gear
            Rectangle {
                id: envRow
                Layout.fillWidth: true; Layout.preferredHeight: 32; radius: Theme.radSm
                color: envMa.containsMouse ? Theme.surface : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }

                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 4; anchors.rightMargin: 4; spacing: 9
                    // Vector monitor icon
                    Item {
                        Layout.preferredWidth: 16; Layout.preferredHeight: 16
                        Rectangle {
                            x: 1; y: 2; width: 14; height: 10; radius: 2
                            color: "transparent"; border.width: 1.2
                            border.color: (insp.st.houdiniConnected) ? Theme.ok : Theme.textDim
                        }
                        Rectangle {
                            x: 5; y: 13; width: 6; height: 1.3; radius: 0.6
                            color: (insp.st.houdiniConnected) ? Theme.ok : Theme.textDim
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: (insp.st.instanceLabel && insp.st.instanceLabel.length > 0)
                              ? insp.st.instanceLabel
                              : (insp.st.houdiniConnected ? "Houdini" : insp.loc("未连接 Houdini"))
                        color: insp.st.houdiniConnected ? Theme.textBright : Theme.textDim
                        font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                        elide: Text.ElideRight
                    }
                    // Settings gear button
                    Rectangle {
                        width: 24; height: 24; radius: 6
                        color: gearMa.containsMouse ? Theme.surface2 : "transparent"
                        Item {
                            anchors.centerIn: parent; width: 13; height: 13
                            Rectangle {
                                anchors.centerIn: parent; width: 9; height: 9; radius: 4.5
                                color: "transparent"; border.width: 1.3
                                border.color: gearMa.containsMouse ? Theme.textBright : Theme.textMute
                            }
                            Rectangle {
                                anchors.centerIn: parent; width: 3; height: 3; radius: 1.5
                                color: gearMa.containsMouse ? Theme.textBright : Theme.textMute
                            }
                        }
                        MouseArea {
                            id: gearMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: if (controller) controller.openSettingsDialog()
                        }
                    }
                }
                MouseArea {
                    id: envMa; anchors.fill: parent; anchors.rightMargin: 28
                    hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (!controller) return
                        instMenu.items = controller.houdiniInstanceItems()
                        var p = envRow.mapToItem(insp, 0, envRow.height + 4)
                        instMenu.x = Math.max(8, Math.min(p.x, insp.width - instMenu.menuWidth - 8))
                        instMenu.y = p.y
                        instMenu.open()
                    }
                }
            }

            // Row 2: Workspace / .hip folder (click opens in Explorer)
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: 32; radius: Theme.radSm
                color: dirMa.containsMouse ? Theme.surface : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }

                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 4; anchors.rightMargin: 4; spacing: 9
                    // Vector folder icon
                    Item {
                        Layout.preferredWidth: 16; Layout.preferredHeight: 16
                        Rectangle {
                            x: 1; y: 3; width: 6; height: 3; radius: 1
                            color: "transparent"; border.width: 1.2; border.color: Theme.textDim
                        }
                        Rectangle {
                            x: 1; y: 5; width: 14; height: 9; radius: 2
                            color: Theme.bg; border.width: 1.2; border.color: Theme.textDim
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: {
                            var d = insp.st.hipDir || ""
                            var n = insp.st.hipName || ""
                            if (n && d) return n + " · " + d
                            if (d) return d
                            return insp.st.scenePath || "/obj"
                        }
                        color: Theme.text
                        font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                        elide: Text.ElideMiddle
                    }
                }
                MouseArea {
                    id: dirMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: if (controller) controller.openHipFolder()
                }
            }

            // Row 3: Active scene path & selection (borderless Claude-style clean row)
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: 30; radius: Theme.radSm
                color: sceneMa.containsMouse ? Theme.surface : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 4; anchors.rightMargin: 4; spacing: 9
                    // Vector node-graph icon
                    Item {
                        Layout.preferredWidth: 16; Layout.preferredHeight: 16
                        Rectangle { x: 2; y: 3; width: 5; height: 5; radius: 1.5; color: "transparent"; border.width: 1.2; border.color: Theme.textDim }
                        Rectangle { x: 9; y: 8; width: 5; height: 5; radius: 1.5; color: "transparent"; border.width: 1.2; border.color: Theme.textDim }
                        Rectangle { x: 6.5; y: 5.5; width: 3.5; height: 1.1; color: Theme.textDim }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: (insp.st.scenePath || "/obj") + (insp.st.sceneSelection ? (" · " + insp.st.sceneSelection) : "")
                        color: Theme.textDim
                        font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                        elide: Text.ElideRight
                    }
                    Rectangle {
                        width: 22; height: 22; radius: 5
                        color: refMa.containsMouse ? Theme.surface2 : "transparent"
                        Text { anchors.centerIn: parent; text: "↻"; color: refMa.containsMouse ? Theme.textBright : Theme.textMute; font.pixelSize: Theme.fXs }
                        MouseArea {
                            id: refMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: if (controller) controller.refreshContext()
                        }
                    }
                }
                MouseArea {
                    id: sceneMa; anchors.fill: parent; anchors.rightMargin: 24
                    hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: if (controller) controller.refreshContext()
                }
            }

            // Row 4: Real-time Cook toggle (Claude Remote Control switch pattern)
            RowLayout {
                Layout.fillWidth: true; Layout.preferredHeight: 32; Layout.leftMargin: 4; Layout.rightMargin: 4
                spacing: 9
                Item {
                    Layout.preferredWidth: 16; Layout.preferredHeight: 16
                    Rectangle {
                        anchors.centerIn: parent; width: 12; height: 12; radius: 6
                        color: "transparent"; border.width: 1.2; border.color: Theme.textDim
                    }
                    Rectangle {
                        anchors.centerIn: parent; width: 4; height: 4; radius: 2
                        color: (controller && controller.cookRealtime) ? Theme.accent : Theme.textMute
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: insp.loc("实时 Cook 视口")
                    color: Theme.text; font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                }
                ToggleSwitch {
                    checked: controller ? controller.cookRealtime : true
                    onToggled: function(v) { if (controller) controller.setCookRealtime(v) }
                }
            }

            // Row 5: Long-term Memory toggle
            RowLayout {
                Layout.fillWidth: true; Layout.preferredHeight: 32; Layout.leftMargin: 4; Layout.rightMargin: 4
                spacing: 9
                Item {
                    Layout.preferredWidth: 16; Layout.preferredHeight: 16
                    Rectangle {
                        x: 2; y: 2; width: 12; height: 12; radius: 3
                        color: "transparent"; border.width: 1.2; border.color: Theme.textDim
                        Rectangle { x: 3; y: 3.5; width: 6; height: 1.1; color: Theme.textDim }
                        Rectangle { x: 3; y: 6.5; width: 4; height: 1.1; color: Theme.textDim }
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: insp.loc("长期记忆")
                    color: Theme.text; font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                }
                ToggleSwitch {
                    checked: controller ? controller.memoryEnabled : false
                    onToggled: function(v) { if (controller) controller.setMemoryEnabled(v) }
                }
            }

            // Divider
            Rectangle { Layout.fillWidth: true; Layout.topMargin: 10; Layout.bottomMargin: 12; height: 1; color: Theme.borderSoft }

            // ============================================================
            // SECTION 2: 上下文 (Context — exact Claude Desktop blue pill gauge)
            // ============================================================
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: 30; radius: Theme.radSm
                color: ctxRowMa.containsMouse ? Theme.surface : "transparent"
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 4; anchors.rightMargin: 4; spacing: 8
                    Text {
                        text: insp.loc("上下文") + "  ›"
                        color: Theme.textDim
                        font.family: Theme.fontBody; font.pixelSize: Theme.fXs; font.weight: Font.Medium
                    }
                    Item { Layout.fillWidth: true }
                    Text {
                        property int pctInt: Math.round((insp.st.ctxPct || 0) * 100)
                        text: pctInt + "%"
                        color: pctInt >= 85 ? Theme.err : (pctInt >= 65 ? Theme.warn : Theme.textDim)
                        font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                    }
                    // Claude-Desktop exact blue mini capsule gauge
                    Rectangle {
                        width: 26; height: 7; radius: 3.5
                        color: Theme.surface2
                        Rectangle {
                            width: Math.max(pct > 0.005 ? 4 : 0, Math.round(parent.width * pct))
                            height: parent.height; radius: 3.5
                            property real pct: Math.max(0, Math.min(1, insp.st.ctxPct || 0))
                            color: pct > 0.85 ? Theme.err : (pct > 0.65 ? Theme.warn : Theme.info)
                            Behavior on width { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
                        }
                    }
                }
                MouseArea {
                    id: ctxRowMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: if (controller) controller.menuAction("tokens")
                }
            }

            // Subtle compact trigger (clean borderless row)
            RowLayout {
                Layout.fillWidth: true; Layout.topMargin: 2; Layout.leftMargin: 4; Layout.rightMargin: 4
                spacing: 6
                Text {
                    Layout.fillWidth: true
                    text: (insp.st.ctxText || "0 / 200k") + " ctx"
                    color: Theme.textMute; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                    elide: Text.ElideRight
                }
                Rectangle {
                    height: 20; width: cmpTxt.implicitWidth + 10; radius: 5
                    color: cmpMa.containsMouse ? Theme.surface2 : "transparent"
                    Text {
                        id: cmpTxt; anchors.centerIn: parent
                        text: insp.loc("压缩")
                        color: cmpMa.containsMouse ? Theme.textBright : Theme.textMute
                        font.family: Theme.fontBody; font.pixelSize: Theme.fMicro
                    }
                    MouseArea {
                        id: cmpMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: if (controller) controller.menuAction("optimize")
                    }
                }
            }

            // Divider
            Rectangle { Layout.fillWidth: true; Layout.topMargin: 12; Layout.bottomMargin: 12; height: 1; color: Theme.borderSoft }

            // ============================================================
            // SECTION 3: 连接器 (Connectors)
            // ============================================================
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: 28; radius: Theme.radSm
                color: connHdrMa.containsMouse ? Theme.surface : "transparent"
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 4; anchors.rightMargin: 4; spacing: 6
                    Text {
                        text: insp.loc("连接器") + "  ›"
                        color: Theme.textDim
                        font.family: Theme.fontBody; font.pixelSize: Theme.fXs; font.weight: Font.Medium
                    }
                    Item { Layout.fillWidth: true }
                    Text {
                        text: insp.loc("已连接 ") + (insp.st.connectorCount || 0) + insp.loc(" 个")
                        color: Theme.textMute; font.family: Theme.fontBody; font.pixelSize: Theme.fMicro
                    }
                }
                MouseArea {
                    id: connHdrMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: if (controller) controller.menuAction("plugins")
                }
            }

            // Compact connector status items
            ColumnLayout {
                Layout.fillWidth: true; Layout.topMargin: 4; spacing: 2

                // Houdini Bridge
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 28; radius: Theme.radSm
                    color: c1Ma.containsMouse ? Theme.surface : "transparent"
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 6; anchors.rightMargin: 6; spacing: 8
                        Rectangle { width: 6; height: 6; radius: 3; color: insp.st.houdiniConnected ? Theme.ok : Theme.textMute }
                        Text { Layout.fillWidth: true; text: "Houdini Bridge"; color: Theme.text; font.family: Theme.fontBody; font.pixelSize: Theme.fXs }
                        Text {
                            text: insp.st.houdiniConnected ? insp.loc("在线") : insp.loc("离线")
                            color: insp.st.houdiniConnected ? Theme.ok : Theme.textMute
                            font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                        }
                    }
                    MouseArea {
                        id: c1Ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (!controller) return
                            if (insp.st.houdiniConnected) controller.refreshContext()
                            else controller.requestOpenHoudini()
                        }
                    }
                }

                // Meshy 3D
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 28; radius: Theme.radSm
                    color: c2Ma.containsMouse ? Theme.surface : "transparent"
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 6; anchors.rightMargin: 6; spacing: 8
                        Rectangle { width: 6; height: 6; radius: 3; color: insp.st.meshyConnected ? Theme.meshy : Theme.textMute }
                        Text { Layout.fillWidth: true; text: "Meshy 3D"; color: Theme.text; font.family: Theme.fontBody; font.pixelSize: Theme.fXs }
                        Text {
                            text: insp.st.meshyConnected
                                  ? (insp.st.meshyBalance >= 0 ? (insp.st.meshyBalance + " cr") : insp.loc("已连接"))
                                  : insp.loc("未登录")
                            color: insp.st.meshyConnected ? Theme.textDim : Theme.textMute
                            font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                        }
                    }
                    MouseArea {
                        id: c2Ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: if (controller) controller.toggleLibrary()
                    }
                }

                // Rules · Skills · Plugins
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 28; radius: Theme.radSm
                    color: c3Ma.containsMouse ? Theme.surface : "transparent"
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 6; anchors.rightMargin: 6; spacing: 8
                        Rectangle { width: 6; height: 6; radius: 3; color: ((insp.st.rulesCount || 0) + (insp.st.pluginsCount || 0)) > 0 ? Theme.accent : Theme.textMute }
                        Text { Layout.fillWidth: true; text: insp.loc("规则 · 技能 · 插件"); color: Theme.text; font.family: Theme.fontBody; font.pixelSize: Theme.fXs }
                        Text {
                            text: (insp.st.rulesCount || 0) + "/" + (insp.st.skillsCount || 0) + "/" + (insp.st.pluginsCount || 0)
                            color: Theme.textMute; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                        }
                    }
                    MouseArea {
                        id: c3Ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: if (controller) controller.menuAction("rules")
                    }
                }
            }

            // Divider
            Rectangle { Layout.fillWidth: true; Layout.topMargin: 12; Layout.bottomMargin: 12; height: 1; color: Theme.borderSoft }

            // ============================================================
            // SECTION 4: 后台任务与场景变更 (Background Tasks & Ops)
            // ============================================================
            Text {
                text: insp.loc("后台任务")
                color: Theme.textMute
                font.family: Theme.fontBody; font.pixelSize: Theme.fXs; font.weight: Font.Medium
                Layout.bottomMargin: 8
            }

            // Active Agent execution row (with Stop square button like Claude Desktop)
            Rectangle {
                visible: !!(controller && controller.running)
                Layout.fillWidth: true; Layout.preferredHeight: visible ? 34 : 0
                Layout.bottomMargin: visible ? 6 : 0
                radius: Theme.radSm
                color: Theme.surface
                border.width: 1; border.color: Theme.accentLine
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 8
                    Rectangle {
                        width: 7; height: 7; radius: 3.5; color: Theme.accent
                        SequentialAnimation on opacity {
                            running: !!(controller && controller.running); loops: Animation.Infinite
                            NumberAnimation { to: 0.25; duration: 600 }
                            NumberAnimation { to: 1.0; duration: 600 }
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: (controller && controller.statusPhase.length > 0) ? controller.statusPhase : insp.loc("Agent 执行中…")
                        color: Theme.textBright; font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                        elide: Text.ElideRight
                    }
                    // Stop square icon
                    Rectangle {
                        width: 20; height: 20; radius: 5
                        color: stopMa.containsMouse ? Theme.surface2 : "transparent"
                        Rectangle { anchors.centerIn: parent; width: 8; height: 8; radius: 1.5; color: Theme.textBright }
                        MouseArea {
                            id: stopMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: if (controller) controller.stop()
                        }
                    }
                }
            }

            // Active background Meshy 3D tasks
            Repeater {
                model: insp.st.bgRunning || []
                delegate: Rectangle {
                    required property var modelData
                    Layout.fillWidth: true; Layout.preferredHeight: 40; Layout.bottomMargin: 6
                    radius: Theme.radSm; color: Theme.surface
                    border.width: 1; border.color: Theme.borderSoft
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 7; spacing: 4
                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                Layout.fillWidth: true
                                text: modelData.label || "Meshy"
                                color: Theme.textBright; font.family: Theme.fontBody; font.pixelSize: Theme.fMicro
                                elide: Text.ElideRight
                            }
                            Text {
                                text: (modelData.progress || 0) + "%"
                                color: Theme.accent; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                            }
                        }
                        Rectangle {
                            Layout.fillWidth: true; height: 3; radius: 1.5; color: Theme.surface2
                            Rectangle {
                                width: Math.round(parent.width * Math.max(0, Math.min(1, (modelData.progress || 0) / 100.0)))
                                height: parent.height; radius: 1.5; color: Theme.accent
                            }
                        }
                    }
                }
            }

            // Pending Houdini scene operations (Diff / Review card)
            Rectangle {
                visible: (insp.st.pendingOps || 0) > 0
                Layout.fillWidth: true
                Layout.preferredHeight: visible ? opsCol.implicitHeight + 16 : 0
                Layout.bottomMargin: visible ? 8 : 0
                radius: Theme.radMd
                color: Theme.surface
                border.width: 1; border.color: Theme.accentLine
                ColumnLayout {
                    id: opsCol
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                    anchors.margins: 8; spacing: 8
                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            Layout.fillWidth: true
                            text: (insp.st.pendingOps || 0) + insp.loc(" 个场景变更待确认")
                            color: Theme.textBright; font.family: Theme.fontBody; font.pixelSize: Theme.fXs; font.weight: Font.Medium
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 6
                        Pill { Layout.fillWidth: true; label: insp.loc("全部撤销"); onClicked: if (controller) controller.undoAll() }
                        Pill { Layout.fillWidth: true; label: insp.loc("全部保留"); accent: true; onClicked: if (controller) controller.keepAll() }
                    }
                }
            }

            // Completed / Failed background summary (exact Claude Desktop pattern)
            RowLayout {
                Layout.fillWidth: true; Layout.leftMargin: 4; Layout.rightMargin: 4; Layout.topMargin: 2
                spacing: 8
                visible: ((insp.st.bgDone || 0) > 0) || (!(controller && controller.running) && (insp.st.bgRunning || []).length === 0 && (insp.st.pendingOps || 0) === 0)
                Text {
                    Layout.fillWidth: true
                    text: (insp.st.bgDone || 0) > 0
                          ? ((insp.st.bgDone || 0) + insp.loc(" 个已结束"))
                          : insp.loc("当前无后台任务")
                    color: Theme.textMute; font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                }
                Text {
                    visible: (insp.st.bgFail || 0) > 0
                    text: (insp.st.bgFail || 0) + insp.loc(" 个失败")
                    color: Theme.err; font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                }
            }
        }
    }

    MenuPopup {
        id: instMenu
        menuWidth: 244
        onPicked: function(val) { if (controller) controller.selectHoudiniInstance(val) }
    }
}
