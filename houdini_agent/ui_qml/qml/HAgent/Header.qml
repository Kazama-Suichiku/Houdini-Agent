import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import HAgent

// Unified frameless Claude-Desktop-style top bar:
// [◫] [+] [Session Title ▾]  ---- draggable title area ----  [● H21.0 · hip ▾] [M ▾] [···]  [—  ☐  ✕]
Rectangle {
    id: header
    color: "transparent"
    implicitHeight: 42

    property bool sidebarVisible: false
    property bool inspectorVisible: false
    property bool findOpen: false
    signal toggleSidebar()
    signal toggleInspector()
    signal toggleFind()
    signal openPalette()

    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }

    property var sessionList: controller ? controller.sessionItems() : []
    Connections {
        target: controller
        ignoreUnknownSignals: true
        function onSessionsChanged() { header.sessionList = controller.sessionItems() }
    }

    function activeSessionTitle() {
        for (var i = 0; i < sessionList.length; i++) {
            if (sessionList[i].active) return sessionList[i].title || loc("新对话")
        }
        return sessionList.length ? (sessionList[0].title || loc("新对话")) : "Houdini Agent"
    }

    function menuX(item, menuW) {
        var p = item.mapToItem(header, 0, 0)
        return Math.max(6, Math.min(p.x + item.width - menuW, header.width - menuW - 6))
    }
    function menuY(item) {
        var p = item.mapToItem(header, 0, 0)
        return p.y + item.height + 4
    }

    readonly property bool isFrameless: (typeof windowHost !== "undefined" && windowHost !== null && windowHost.frameless)

    // Subtle bottom hairline
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.borderSoft }

    // Full-bar native drag & double-click maximize (sits behind interactive buttons)
    MouseArea {
        anchors.fill: parent
        onPressed: if (header.isFrameless) windowHost.startDrag()
        onDoubleClicked: if (header.isFrameless) windowHost.toggleMaximize()
    }

    // ---------- Unified Single-Row Layout (guarantees ZERO overlap at any width down to 360px) ----------
    RowLayout {
        id: barRow
        anchors.fill: parent
        anchors.leftMargin: 10
        anchors.rightMargin: header.isFrameless ? 6 : 10
        spacing: 4

        // Sidebar toggle (pure vector icon — identical to Claude Desktop's sidebar icon)
        Rectangle {
            visible: !header.sidebarVisible
            Layout.preferredWidth: 28; Layout.preferredHeight: 28; radius: Theme.radSm
            color: sbMa.containsMouse ? Theme.surface2 : "transparent"
            Behavior on color { ColorAnimation { duration: 100 } }
            Rectangle {
                anchors.centerIn: parent
                width: 15; height: 12; radius: 2.5; color: "transparent"
                border.width: 1.2; border.color: sbMa.containsMouse ? Theme.textBright : Theme.textDim
                Rectangle {
                    x: 4.5; y: 1; width: 1.2; height: parent.height - 2
                    color: sbMa.containsMouse ? Theme.textBright : Theme.textDim
                }
            }
            MouseArea {
                id: sbMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: header.toggleSidebar()
            }
        }

        // Quick New Chat button (when sidebar is collapsed)
        Rectangle {
            visible: !header.sidebarVisible
            Layout.preferredWidth: 28; Layout.preferredHeight: 28; radius: Theme.radSm
            color: newMa.containsMouse ? Theme.surface2 : "transparent"
            Behavior on color { ColorAnimation { duration: 100 } }
            Text { anchors.centerIn: parent; text: "+"; color: newMa.containsMouse ? Theme.textBright : Theme.textDim; font.pixelSize: Theme.fLg }
            MouseArea {
                id: newMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: if (controller) controller.newSession()
            }
        }

        // Active session title dropdown (cleanly shrinks & elides on narrow widths, NEVER overlaps right controls)
        Rectangle {
            id: sessBtn
            Layout.preferredHeight: 28
            Layout.fillWidth: true
            Layout.minimumWidth: 44
            Layout.maximumWidth: Math.min(360, sessRow.implicitWidth + 16)
            radius: Theme.radSm
            clip: true
            color: sessMa.containsMouse ? Theme.surface : "transparent"
            Behavior on color { ColorAnimation { duration: 100 } }

            RowLayout {
                id: sessRow
                anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 5
                Text {
                    Layout.fillWidth: true
                    text: header.activeSessionTitle()
                    color: Theme.textBright
                    font.family: Theme.fontBody; font.pixelSize: Theme.fSm; font.weight: Font.Medium
                    elide: Text.ElideRight
                }
                Text { text: "▾"; color: Theme.textMute; font.pixelSize: Theme.fMicro }
            }
            MouseArea {
                id: sessMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: {
                    sessPopup.x = Math.max(8, sessBtn.mapToItem(header, 0, 0).x)
                    sessPopup.y = header.menuY(sessBtn)
                    sessPopup.open()
                }
            }
        }

        // Empty draggable spacer
        Item { Layout.fillWidth: true; Layout.minimumWidth: 4 }

        // Compact Houdini multi-instance pill (only when wide enough & right Inspector is hidden)
        Rectangle {
            id: instPill
            visible: header.width >= 560 && !header.inspectorVisible && controller && controller.activeInstanceLabel.length > 0
            Layout.preferredHeight: 26
            Layout.preferredWidth: Math.min(Math.round(170 * Theme.scale), instRow.implicitWidth + 14)
            radius: Theme.radSm
            color: instMa.containsMouse ? Theme.surface2 : Theme.surface
            border.width: 1
            border.color: (controller && controller.houdiniInstanceCount > 1) ? Theme.accentLine : Theme.borderSoft
            Behavior on color { ColorAnimation { duration: 100 } }

            RowLayout {
                id: instRow
                anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 6; spacing: 5
                Rectangle {
                    width: 6; height: 6; radius: 3
                    color: (controller && controller.houdiniConnected) ? Theme.ok : Theme.textMute
                }
                Text {
                    Layout.fillWidth: true
                    text: controller ? controller.activeInstanceLabel : ""
                    color: (controller && controller.houdiniConnected) ? Theme.textBright : Theme.textMute
                    font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                    elide: Text.ElideMiddle
                }
                Rectangle {
                    visible: controller && controller.houdiniInstanceCount > 1
                    Layout.preferredHeight: 14; Layout.preferredWidth: cntTxt.implicitWidth + 7; radius: 7
                    color: Theme.accentSoft
                    Text {
                        id: cntTxt; anchors.centerIn: parent
                        text: controller ? ("" + controller.houdiniInstanceCount) : ""
                        color: Theme.accent; font.family: Theme.fontMono; font.pixelSize: 9
                    }
                }
                Text { text: "▾"; color: Theme.textMute; font.pixelSize: Theme.fMicro }
            }
            MouseArea {
                id: instMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: {
                    if (!controller) return
                    instMenu.items = controller.houdiniInstanceItems()
                    instMenu.x = header.menuX(instPill, instMenu.menuWidth)
                    instMenu.y = header.menuY(instPill)
                    instMenu.open()
                }
            }
        }

        // Command Palette trigger (Ctrl+K — shown when width allows)
        Rectangle {
            visible: header.width >= 480
            Layout.preferredHeight: 24; Layout.preferredWidth: palRow.implicitWidth + 10; radius: 6
            color: palMa.containsMouse ? Theme.surface2 : Theme.surface
            border.width: 1; border.color: Theme.borderSoft
            RowLayout {
                id: palRow; anchors.centerIn: parent; spacing: 3
                Text { text: "Ctrl+K"; color: palMa.containsMouse ? Theme.textBright : Theme.textMute; font.family: Theme.fontMono; font.pixelSize: 10 }
            }
            MouseArea {
                id: palMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: header.openPalette()
                onContainsMouseChanged: containsMouse ? Tip.show(palMa, header.loc("命令面板 (Ctrl+K)"))
                                                      : Tip.hide()
            }
        }

        // In-conversation Find button (Ctrl+F — matches Claude Desktop toolbar)
        Rectangle {
            Layout.preferredWidth: 28; Layout.preferredHeight: 28; radius: Theme.radSm
            color: (header.findOpen || findMa.containsMouse) ? Theme.surface2 : "transparent"
            Behavior on color { ColorAnimation { duration: 100 } }
            Item {
                anchors.centerIn: parent; width: 13; height: 13
                Rectangle {
                    x: 1; y: 1; width: 8.5; height: 8.5; radius: 4.25; color: "transparent"
                    border.width: 1.25; border.color: (header.findOpen || findMa.containsMouse) ? Theme.textBright : Theme.textDim
                }
                Rectangle {
                    x: 8.2; y: 8.8; width: 4.5; height: 1.25; radius: 0.6; rotation: 45; antialiasing: true
                    color: (header.findOpen || findMa.containsMouse) ? Theme.textBright : Theme.textDim
                }
            }
            MouseArea {
                id: findMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: header.toggleFind()
                onContainsMouseChanged: containsMouse ? Tip.show(findMa, header.loc("会话内查找 (Ctrl+F)"))
                                                      : Tip.hide()
            }
        }

        // Pending scene ops / diff review button (± — Claude Desktop style)
        Rectangle {
            visible: controller && controller.pendingOps > 0
            Layout.preferredHeight: 26
            Layout.preferredWidth: opsRow.implicitWidth + 12
            radius: Theme.radSm
            color: opsMa.containsMouse ? Theme.surface2 : Theme.accentSoft
            border.width: 1; border.color: Theme.accentLine
            RowLayout {
                id: opsRow; anchors.centerIn: parent; spacing: 4
                Text { text: "±"; color: Theme.accent; font.family: Theme.fontMono; font.pixelSize: Theme.fXs; font.weight: Font.Bold }
                Text { text: controller ? ("" + controller.pendingOps) : ""; color: Theme.accent; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro }
            }
            MouseArea {
                id: opsMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: if (!header.inspectorVisible) header.toggleInspector()
                onContainsMouseChanged: containsMouse ? Tip.show(opsMa, header.loc("待确认的场景变更"))
                                                      : Tip.hide()
            }
        }

        // Meshy quick menu button
        Rectangle {
            id: meshyBtn
            Layout.preferredHeight: 28; Layout.preferredWidth: mrow.implicitWidth + 10
            radius: Theme.radSm
            color: mma.containsMouse ? Theme.surface2 : "transparent"
            Behavior on color { ColorAnimation { duration: 100 } }
            RowLayout {
                id: mrow; anchors.centerIn: parent; spacing: 3
                Image {
                    source: "meshy-logo.svg"
                    sourceSize.width: 28; sourceSize.height: 28
                    Layout.preferredWidth: 15; Layout.preferredHeight: 15
                    fillMode: Image.PreserveAspectFit
                }
                Text { text: "▾"; color: Theme.textMute; font.pixelSize: Theme.fMicro }
            }
            MouseArea {
                id: mma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: {
                    if (controller) meshyMenu.items = controller.meshyMenuItems()
                    meshyMenu.x = header.menuX(meshyBtn, meshyMenu.menuWidth)
                    meshyMenu.y = header.menuY(meshyBtn)
                    meshyMenu.open()
                }
            }
        }

        // Overflow menu (···)
        Rectangle {
            id: morePill
            Layout.preferredWidth: 28; Layout.preferredHeight: 28; radius: Theme.radSm
            color: moreMa.containsMouse ? Theme.surface2 : "transparent"
            Behavior on color { ColorAnimation { duration: 100 } }
            Text { anchors.centerIn: parent; text: "···"; color: moreMa.containsMouse ? Theme.textBright : Theme.textDim; font.pixelSize: Theme.fSm }
            MouseArea {
                id: moreMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: {
                    if (controller) moreMenu.items = controller.overflowItems()
                    moreMenu.x = header.menuX(morePill, moreMenu.menuWidth)
                    moreMenu.y = header.menuY(morePill)
                    moreMenu.open()
                }
            }
        }

        // Always-on-Top Pin & Mini Side-Dock (standalone frameless desktop mode)
        Rectangle {
            objectName: "hdrPinBtn"
            // 阈值看【窗口】宽度而不是 Header 自身：Inspector 开着时 Header 被压窄，
            // 按 header.width 判断会让 pin/mini 在宽窗口下"神秘消失"（被遮挡隐藏）。
            visible: header.isFrameless && header.Window.width >= 460
            property bool pinned: !!(header.isFrameless && windowHost.pinnedOnTop)
            Layout.preferredWidth: 28; Layout.preferredHeight: 28; radius: Theme.radSm
            color: pinned ? Theme.accentSoft : (pinMa.containsMouse ? Theme.surface2 : "transparent")
            // Vector pushpin icon
            Item {
                anchors.centerIn: parent; width: 13; height: 13
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter; y: 1.5
                    width: 6; height: 5; radius: 1.5; color: "transparent"
                    border.width: 1.2; border.color: parent.parent.pinned ? Theme.accent : (pinMa.containsMouse ? Theme.textBright : Theme.textDim)
                }
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter; y: 6.5
                    width: 9; height: 1.2; radius: 0.6
                    color: parent.parent.pinned ? Theme.accent : (pinMa.containsMouse ? Theme.textBright : Theme.textDim)
                }
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter; y: 7.5
                    width: 1.2; height: 4.5
                    color: parent.parent.pinned ? Theme.accent : (pinMa.containsMouse ? Theme.textBright : Theme.textDim)
                }
            }
            MouseArea {
                id: pinMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: if (header.isFrameless && windowHost.togglePinOnTop) windowHost.togglePinOnTop()
                onContainsMouseChanged: containsMouse
                    ? Tip.show(pinMa, parent.pinned ? header.loc("取消窗口置顶")
                                                     : header.loc("窗口置顶（悬浮于 Houdini 上方）"))
                    : Tip.hide()
            }
        }

        Rectangle {
            objectName: "hdrMiniBtn"
            visible: header.isFrameless && header.Window.width >= 500
            property bool mini: !!(header.isFrameless && windowHost.miniMode)
            Layout.preferredWidth: 28; Layout.preferredHeight: 28; radius: Theme.radSm
            color: mini ? Theme.accentSoft : (miniMa.containsMouse ? Theme.surface2 : "transparent")
            // Vector side-dock icon
            Rectangle {
                anchors.centerIn: parent; width: 14; height: 11; radius: 2; color: "transparent"
                border.width: 1.2; border.color: parent.mini ? Theme.accent : (miniMa.containsMouse ? Theme.textBright : Theme.textDim)
                Rectangle {
                    anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: parent.bottom; anchors.margins: 1.5
                    width: 4; radius: 1
                    color: parent.parent.mini ? Theme.accent : (miniMa.containsMouse ? Theme.textBright : Theme.textDim)
                }
            }
            MouseArea {
                id: miniMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: if (header.isFrameless && windowHost.toggleMiniMode) windowHost.toggleMiniMode()
                onContainsMouseChanged: containsMouse
                    ? Tip.show(miniMa, parent.mini ? header.loc("恢复完整三栏窗口")
                                                   : header.loc("迷你侧边停靠模式"))
                    : Tip.hide()
            }
        }

        // Right Inspector toggle button (pure vector right-sidebar icon — matches Claude Desktop)
        Rectangle {
            Layout.preferredWidth: 28; Layout.preferredHeight: 28; radius: Theme.radSm
            color: (header.inspectorVisible || inspBtnMa.containsMouse) ? Theme.surface2 : "transparent"
            Behavior on color { ColorAnimation { duration: 100 } }
            Rectangle {
                anchors.centerIn: parent
                width: 15; height: 12; radius: 2.5; color: "transparent"
                border.width: 1.2
                border.color: (header.inspectorVisible || inspBtnMa.containsMouse) ? Theme.textBright : Theme.textDim
                Rectangle {
                    x: parent.width - 5.7; y: 1; width: 1.2; height: parent.height - 2
                    color: (header.inspectorVisible || inspBtnMa.containsMouse) ? Theme.textBright : Theme.textDim
                }
            }
            MouseArea {
                id: inspBtnMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: header.toggleInspector()
                onContainsMouseChanged: containsMouse ? Tip.show(inspBtnMa, header.loc("环境与任务面板"))
                                                      : Tip.hide()
            }
        }

        // Subtle separator before native window buttons
        Rectangle {
            visible: header.isFrameless
            Layout.preferredWidth: 1; Layout.preferredHeight: 14
            Layout.leftMargin: 3; Layout.rightMargin: 3
            color: Theme.borderSoft
        }

        // Native-feel Windows 11 window controls (minimize / maximize / close)
        Row {
            visible: header.isFrameless
            spacing: 2

            Rectangle {
                width: 32; height: 28; radius: 7
                color: minMa.containsMouse ? Theme.surface2 : "transparent"
                Rectangle { anchors.centerIn: parent; width: 10; height: 1; color: minMa.containsMouse ? Theme.textBright : Theme.textDim }
                MouseArea {
                    id: minMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: if (header.isFrameless) windowHost.minimize()
                }
            }

            Rectangle {
                width: 32; height: 28; radius: 7
                color: maxMa.containsMouse ? Theme.surface2 : "transparent"
                Rectangle {
                    anchors.centerIn: parent
                    width: 9; height: 9; radius: 1.5; color: "transparent"
                    border.width: 1.1; border.color: maxMa.containsMouse ? Theme.textBright : Theme.textDim
                }
                MouseArea {
                    id: maxMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: if (header.isFrameless) windowHost.toggleMaximize()
                }
            }

            Rectangle {
                width: 32; height: 28; radius: 7
                color: clsMa.containsMouse ? "#c42b1c" : "transparent"
                Item {
                    anchors.centerIn: parent; width: 10; height: 10
                    Rectangle {
                        anchors.centerIn: parent; width: 11; height: 1.2; radius: 0.6
                        rotation: 45; antialiasing: true
                        color: clsMa.containsMouse ? "#ffffff" : Theme.textDim
                    }
                    Rectangle {
                        anchors.centerIn: parent; width: 11; height: 1.2; radius: 0.6
                        rotation: -45; antialiasing: true
                        color: clsMa.containsMouse ? "#ffffff" : Theme.textDim
                    }
                }
                MouseArea {
                    id: clsMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: if (header.isFrameless) windowHost.closeWindow()
                }
            }
        }
    }

    // ---------- Quick Session Switcher Popup ----------
    Popup {
        id: sessPopup
        width: Math.min(300, header.width - 20)
        padding: 6
        modal: false; focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { color: Theme.panel; border.color: Theme.border; border.width: 1; radius: Theme.radMd }
        contentItem: ColumnLayout {
            spacing: 2
            ListView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(260, contentHeight)
                clip: true; spacing: 2
                model: header.sessionList
                delegate: Rectangle {
                    required property int index
                    required property var modelData
                    width: ListView.view.width
                    height: Math.round(32 * Theme.scale)
                    radius: Theme.radSm
                    color: modelData.active ? Theme.surface2 : (spMa.containsMouse ? Theme.surface : "transparent")
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 8; spacing: 6
                        Text {
                            Layout.fillWidth: true
                            text: modelData.title || header.loc("新对话")
                            color: modelData.active ? Theme.textBright : Theme.textDim
                            font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                            elide: Text.ElideRight
                        }
                        Text {
                            text: modelData.time || ""
                            color: Theme.textMute; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                        }
                    }
                    MouseArea {
                        id: spMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: { if (controller) controller.switchSession(modelData.idx !== undefined ? modelData.idx : index); sessPopup.close() }
                    }
                }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderSoft }
            RowLayout {
                Layout.fillWidth: true; spacing: 4
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 30; radius: Theme.radSm
                    color: forkPopMa.containsMouse ? Theme.surface2 : "transparent"
                    Text {
                        anchors.centerIn: parent
                        text: header.loc("分叉当前会话")
                        color: Theme.textDim; font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                    }
                    MouseArea {
                        id: forkPopMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: { if (controller) controller.forkSession(-1); sessPopup.close() }
                    }
                }
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 30; radius: Theme.radSm
                    color: newPopMa.containsMouse ? Theme.surface2 : "transparent"
                    Text {
                        anchors.centerIn: parent
                        text: "+ " + header.loc("新建会话")
                        color: Theme.accent; font.family: Theme.fontBody; font.pixelSize: Theme.fXs; font.weight: Font.Medium
                    }
                    MouseArea {
                        id: newPopMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: { if (controller) controller.newSession(); sessPopup.close() }
                    }
                }
            }
        }
    }

    MenuPopup {
        id: instMenu
        menuWidth: 265
        onPicked: function(val) { if (controller) controller.selectHoudiniInstance(val) }
    }
    MenuPopup {
        id: meshyMenu
        checkable: false
        menuWidth: 230
        onPicked: function(val) {
            if (!controller) return
            if (val === "library") controller.toggleLibrary()
            else if (val === "account") controller.openMeshyLogin()
            else controller.openMeshy(val)
        }
    }
    MenuPopup {
        id: moreMenu
        checkable: false
        menuWidth: 220
        onPicked: function(val) { if (controller) controller.menuAction(val) }
    }
}
