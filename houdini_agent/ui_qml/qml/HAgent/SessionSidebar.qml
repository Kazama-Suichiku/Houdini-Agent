import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import HAgent

// Claude-Desktop-style collapsible left sidebar:
//   - Top utility bar: [collapse] [< back] [> forward]  ...  [brand emblem]
//   - Primary nav: + 新建, 搜索, 模板库, Meshy 资产库, 自定义 (规则/插件/记忆/设置)
//   - Collapsible 最近使用 tree: pinned + parent/fork nesting + hover ··· menu (Rename/Fork/Pin/Export/Delete)
//   - Bottom account/engine footer bar
Rectangle {
    id: sidebar
    color: Theme.panelDeep       // Claude: sidebar (surface-1 #151515) is LIGHTER than canvas (#0b0b0b)
    signal requestClose()
    signal toggleSidebar()
    signal openArtifacts()
    signal openWatch()
    signal openProjects()

    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }

    property var items: controller ? controller.sessionItems() : []
    property string filterText: ""
    property bool searchVisible: false
    property bool recentsExpanded: true
    property int menuTargetIdx: -1
    property string menuTargetTitle: ""
    property bool menuTargetPinned: false

    Connections {
        target: controller
        ignoreUnknownSignals: true
        function onSessionsChanged() { sidebar.items = controller.sessionItems() }
    }

    function filtered() {
        var out = [], q = filterText.trim().toLowerCase()
        for (var i = 0; i < items.length; i++) {
            var it = items[i]
            if (q.length === 0 || (it.title || "").toLowerCase().indexOf(q) >= 0) {
                out.push(it)
            }
        }
        return out
    }

    // Right hairline border
    Rectangle {
        anchors.top: parent.top; anchors.bottom: parent.bottom; anchors.right: parent.right
        width: 1; color: Theme.borderSoft
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.rightMargin: 1
        spacing: 0

        // ---- Top draggable utility bar (aligned with 42px Header, matches Claude Desktop [< >]) ----
        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: 42

            MouseArea {
                anchors.fill: parent
                onPressed: if (typeof windowHost !== "undefined" && windowHost) windowHost.startDrag()
                onDoubleClicked: if (typeof windowHost !== "undefined" && windowHost) windowHost.toggleMaximize()
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10; anchors.rightMargin: 10
                spacing: 2

                // Collapse sidebar icon
                Rectangle {
                    width: 28; height: 28; radius: Theme.radSm
                    color: colMa.containsMouse ? Theme.surface2 : "transparent"
                    Rectangle {
                        anchors.centerIn: parent
                        width: 15; height: 12; radius: 2.5; color: "transparent"
                        border.width: 1.2; border.color: colMa.containsMouse ? Theme.textBright : Theme.textDim
                        Rectangle {
                            x: 4.5; y: 1; width: 1.2; height: parent.height - 2
                            color: colMa.containsMouse ? Theme.textBright : Theme.textDim
                        }
                    }
                    MouseArea {
                        id: colMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: sidebar.toggleSidebar()
                    }
                }

                // Back (<) session history navigation (pure vector chevron)
                Rectangle {
                    width: 26; height: 28; radius: Theme.radSm
                    property bool can: !!(controller && controller.canGoBack)
                    property color ic: (can && backMa.containsMouse) ? Theme.textBright : Theme.textDim
                    color: (can && backMa.containsMouse) ? Theme.surface2 : "transparent"
                    opacity: can ? 1.0 : 0.35
                    Item {
                        anchors.centerIn: parent; width: 10; height: 10
                        Rectangle { x: 2; y: 2.6; width: 6; height: 1.3; radius: 0.6; rotation: -45; antialiasing: true; color: parent.parent.ic }
                        Rectangle { x: 2; y: 6.1; width: 6; height: 1.3; radius: 0.6; rotation: 45; antialiasing: true; color: parent.parent.ic }
                    }
                    MouseArea {
                        id: backMa; anchors.fill: parent; hoverEnabled: true
                        cursorShape: parent.can ? Qt.PointingHandCursor : Qt.ArrowCursor
                        onClicked: if (parent.can && controller) controller.navSessionBack()
                    }
                }

                // Forward (>) session history navigation (pure vector chevron)
                Rectangle {
                    width: 26; height: 28; radius: Theme.radSm
                    property bool can: !!(controller && controller.canGoForward)
                    property color ic: (can && fwdMa.containsMouse) ? Theme.textBright : Theme.textDim
                    color: (can && fwdMa.containsMouse) ? Theme.surface2 : "transparent"
                    opacity: can ? 1.0 : 0.35
                    Item {
                        anchors.centerIn: parent; width: 10; height: 10
                        Rectangle { x: 2; y: 2.6; width: 6; height: 1.3; radius: 0.6; rotation: 45; antialiasing: true; color: parent.parent.ic }
                        Rectangle { x: 2; y: 6.1; width: 6; height: 1.3; radius: 0.6; rotation: -45; antialiasing: true; color: parent.parent.ic }
                    }
                    MouseArea {
                        id: fwdMa; anchors.fill: parent; hoverEnabled: true
                        cursorShape: parent.can ? Qt.PointingHandCursor : Qt.ArrowCursor
                        onClicked: if (parent.can && controller) controller.navSessionForward()
                    }
                }

                Item { Layout.fillWidth: true }

                // Subtle brand chip (clean, compact)
                RowLayout {
                    spacing: 6
                    Rectangle {
                        width: 18; height: 18; radius: 5; color: Theme.accent
                        Rectangle {
                            anchors.centerIn: parent; width: 7; height: 7; radius: 1.2
                            rotation: 45; antialiasing: true
                            color: "transparent"; border.width: 1.4; border.color: "#ffffff"
                        }
                    }
                    Text {
                        text: "Houdini"
                        color: Theme.textDim
                        font.family: Theme.fontDisplay; font.pixelSize: Theme.fXs; font.weight: Font.Medium
                    }
                }
            }
        }

        // ---- Primary nav actions (exact Claude Desktop vertical rhythm) ----
        ColumnLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 10; Layout.rightMargin: 10; Layout.topMargin: 4
            spacing: 2

            // + 新建
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: Math.round(33 * Theme.scale)
                radius: Theme.radSm
                color: newMa.containsMouse ? Theme.surface2 : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 10
                    Item {
                        Layout.preferredWidth: 15; Layout.preferredHeight: 15
                        Rectangle { anchors.centerIn: parent; width: 11; height: 1.4; radius: 0.7; color: Theme.textBright }
                        Rectangle { anchors.centerIn: parent; width: 1.4; height: 11; radius: 0.7; color: Theme.textBright }
                    }
                    Text { Layout.fillWidth: true; text: sidebar.loc("新建会话"); color: Theme.textBright; font.family: Theme.fontBody; font.pixelSize: Theme.fSm }
                }
                MouseArea {
                    id: newMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { if (controller) controller.newSession(); sidebar.requestClose() }
                }
            }

            // 搜索 (toggles inline search bar, like Claude Desktop's 搜索 row)
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: Math.round(32 * Theme.scale)
                radius: Theme.radSm
                color: (sidebar.searchVisible || srchBtnMa.containsMouse) ? Theme.surface2 : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 10
                    Item {
                        Layout.preferredWidth: 15; Layout.preferredHeight: 15
                        Rectangle {
                            x: 1.5; y: 1.5; width: 9; height: 9; radius: 4.5; color: "transparent"
                            border.width: 1.25; border.color: srchBtnMa.containsMouse ? Theme.textBright : Theme.textDim
                        }
                        Rectangle {
                            x: 9; y: 9.5; width: 4.5; height: 1.25; radius: 0.6; rotation: 45; antialiasing: true
                            color: srchBtnMa.containsMouse ? Theme.textBright : Theme.textDim
                        }
                    }
                    Text { Layout.fillWidth: true; text: sidebar.loc("搜索"); color: Theme.text; font.family: Theme.fontBody; font.pixelSize: Theme.fSm }
                }
                MouseArea {
                    id: srchBtnMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        sidebar.searchVisible = !sidebar.searchVisible
                        if (sidebar.searchVisible) Qt.callLater(function() { searchInput.forceActiveFocus() })
                        else searchInput.text = ""
                    }
                }
            }

            // Inline Search input (slides open when 搜索 clicked)
            Rectangle {
                visible: sidebar.searchVisible || searchInput.text.length > 0
                Layout.fillWidth: true; Layout.preferredHeight: visible ? Math.round(30 * Theme.scale) : 0
                Layout.topMargin: visible ? 2 : 0; Layout.bottomMargin: visible ? 4 : 0
                radius: Theme.radSm
                color: Theme.bg
                border.width: 1
                border.color: searchInput.activeFocus ? Theme.accentLine : Theme.borderSoft
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 9; anchors.rightMargin: 8; spacing: 6
                    TextField {
                        id: searchInput
                        Layout.fillWidth: true
                        placeholderText: sidebar.loc("筛选历史会话…")
                        placeholderTextColor: Theme.textMute
                        color: Theme.textBright
                        font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                        background: null
                        onTextChanged: sidebar.filterText = text
                        Keys.onEscapePressed: { text = ""; sidebar.searchVisible = false }
                    }
                    Text {
                        visible: searchInput.text.length > 0
                        text: "✕"; color: Theme.textMute; font.pixelSize: Theme.fMicro
                        MouseArea { anchors.fill: parent; anchors.margins: -4; cursorShape: Qt.PointingHandCursor; onClicked: searchInput.text = "" }
                    }
                }
            }

            // Artifacts 产物面板 (exact Claude Desktop nav item)
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: Math.round(31 * Theme.scale)
                radius: Theme.radSm
                color: artMa.containsMouse ? Theme.surface2 : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 10
                    Item {
                        Layout.preferredWidth: 15; Layout.preferredHeight: 15
                        Rectangle { x: 1.5; y: 1.5; width: 9; height: 9; radius: 2; color: "transparent"; border.width: 1.15; border.color: artMa.containsMouse ? Theme.textBright : Theme.textDim }
                        Rectangle { x: 4.5; y: 4.5; width: 9; height: 9; radius: 2; color: Theme.panelDeep; border.width: 1.15; border.color: artMa.containsMouse ? Theme.textBright : Theme.textDim }
                    }
                    Text { Layout.fillWidth: true; text: "Artifacts"; color: Theme.text; font.family: Theme.fontBody; font.pixelSize: Theme.fSm }
                }
                MouseArea {
                    id: artMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { sidebar.openArtifacts(); sidebar.requestClose() }
                }
            }

            // 值班 (Scheduled / Watch tasks — exact Claude Desktop nav item)
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: Math.round(31 * Theme.scale)
                radius: Theme.radSm
                color: watMa.containsMouse ? Theme.surface2 : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 10
                    // Minimal vector bell icon
                    Item {
                        Layout.preferredWidth: 15; Layout.preferredHeight: 15
                        Rectangle {
                            anchors.horizontalCenter: parent.horizontalCenter; y: 2
                            width: 9; height: 9; radius: 4.5; color: "transparent"
                            border.width: 1.2; border.color: watMa.containsMouse ? Theme.textBright : Theme.textDim
                        }
                        Rectangle {
                            anchors.horizontalCenter: parent.horizontalCenter; y: 10
                            width: 12; height: 1.3; radius: 0.6; color: watMa.containsMouse ? Theme.textBright : Theme.textDim
                        }
                        Rectangle {
                            anchors.horizontalCenter: parent.horizontalCenter; y: 12
                            width: 3; height: 2; radius: 1; color: watMa.containsMouse ? Theme.textBright : Theme.textDim
                        }
                    }
                    Text { Layout.fillWidth: true; text: sidebar.loc("值班"); color: Theme.text; font.family: Theme.fontBody; font.pixelSize: Theme.fSm }
                }
                MouseArea {
                    id: watMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { sidebar.openWatch(); sidebar.requestClose() }
                }
            }

            // 模板库 (2x2 vector grid icon)
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: Math.round(32 * Theme.scale)
                radius: Theme.radSm
                color: tplMa.containsMouse ? Theme.surface2 : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 10
                    Grid {
                        columns: 2; spacing: 2; Layout.alignment: Qt.AlignVCenter
                        Repeater {
                            model: 4
                            Rectangle {
                                width: 5.5; height: 5.5; radius: 1.3; color: "transparent"
                                border.width: 1.15; border.color: tplMa.containsMouse ? Theme.textBright : Theme.textDim
                            }
                        }
                    }
                    Text { Layout.fillWidth: true; text: sidebar.loc("模板库"); color: Theme.text; font.family: Theme.fontBody; font.pixelSize: Theme.fSm }
                }
                MouseArea {
                    id: tplMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { if (controller) controller.openTemplateLibrary(); sidebar.requestClose() }
                }
            }

            // Meshy 3D 资产库
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: Math.round(32 * Theme.scale)
                radius: Theme.radSm
                color: libMa.containsMouse ? Theme.surface2 : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 10
                    Image {
                        source: "meshy-logo.svg"
                        sourceSize.width: 24; sourceSize.height: 24
                        Layout.preferredWidth: 15; Layout.preferredHeight: 15
                        fillMode: Image.PreserveAspectFit
                    }
                    Text { Layout.fillWidth: true; text: sidebar.loc("Meshy 资产库"); color: Theme.text; font.family: Theme.fontBody; font.pixelSize: Theme.fSm }
                }
                MouseArea {
                    id: libMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { sidebar.requestClose(); if (controller) controller.toggleLibrary() }
                }
            }

            // 自定义 (Rules / Plugins / Memory / Settings — aligns with Claude Desktop's 自定义)
            Rectangle {
                id: customBtn
                Layout.fillWidth: true; Layout.preferredHeight: Math.round(32 * Theme.scale)
                radius: Theme.radSm
                color: custMa.containsMouse ? Theme.surface2 : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 10
                    // Minimal vector sliders icon
                    Column {
                        Layout.alignment: Qt.AlignVCenter; spacing: 3.5
                        Repeater {
                            model: [0.3, 0.72, 0.45]
                            Item {
                                required property real modelData
                                width: 14; height: 3
                                Rectangle { anchors.verticalCenter: parent.verticalCenter; width: parent.width; height: 1.1; color: custMa.containsMouse ? Theme.textBright : Theme.textDim }
                                Rectangle {
                                    x: Math.round((parent.width - width) * modelData)
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 3.5; height: 3.5; radius: 1.8
                                    color: custMa.containsMouse ? Theme.textBright : Theme.textDim
                                }
                            }
                        }
                    }
                    Text { Layout.fillWidth: true; text: sidebar.loc("自定义"); color: Theme.text; font.family: Theme.fontBody; font.pixelSize: Theme.fSm }
                }
                MouseArea {
                    id: custMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        customMenu.items = [
                            { label: sidebar.loc("项目工作区与配置包…"), val: "projects_dialog" },
                            { sep: true },
                            { label: sidebar.loc("自定义规则 (Rules)"), val: "rules" },
                            { label: sidebar.loc("插件与工具 (Plugins)"), val: "plugins" },
                            { label: sidebar.loc("长期记忆库 (Memory)"), val: "memory_mgr" },
                            { sep: true },
                            { label: sidebar.loc("全局设置…"), val: "settings" },
                        ]
                        var p = customBtn.mapToItem(sidebar, 0, customBtn.height + 4)
                        customMenu.x = Math.max(8, p.x)
                        customMenu.y = Math.min(p.y, sidebar.height - 190)
                        customMenu.open()
                    }
                }
            }
        }

        // ---- Collapsible 最近使用 header ----
        Rectangle {
            Layout.fillWidth: true
            Layout.leftMargin: 10; Layout.rightMargin: 10; Layout.topMargin: 14; Layout.bottomMargin: 4
            Layout.preferredHeight: 24; radius: 6
            color: recMa.containsMouse ? Theme.surface : "transparent"
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 6; anchors.rightMargin: 6; spacing: 5
                Text {
                    text: sidebar.loc("最近使用")
                    color: Theme.textMute
                    font.family: Theme.fontBody; font.pixelSize: Theme.fMicro; font.weight: Font.Medium
                }
                Text {
                    text: sidebar.recentsExpanded ? "▾" : "▸"
                    color: Theme.textMute; font.pixelSize: Theme.fMicro
                }
                Item { Layout.fillWidth: true }
                Text {
                    text: "" + sidebar.items.length
                    color: Theme.textMute; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                }
            }
            MouseArea {
                id: recMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: sidebar.recentsExpanded = !sidebar.recentsExpanded
            }
        }

        // ---- Scrollable recent sessions (supports pinned + fork tree indentation + ··· menu) ----
        ListView {
            id: sessList
            visible: sidebar.recentsExpanded
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 8; Layout.rightMargin: 8
            clip: true
            spacing: 2
            model: sidebar.filtered()
            ScrollBar.vertical: SmartScrollBar { }

            delegate: Rectangle {
                id: sessRow
                required property var modelData
                width: sessList.width
                height: Math.round(33 * Theme.scale)
                radius: Theme.radSm
                color: modelData.active ? Theme.surface2 : (rowMa.containsMouse ? Theme.surface : "transparent")
                Behavior on color { ColorAnimation { duration: 100 } }

                MouseArea {
                    id: rowMa; anchors.fill: parent; hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (controller) controller.switchSession(modelData.idx)
                        sidebar.requestClose()
                    }
                }

                // Subtle vertical tree guide for forked child sessions
                Rectangle {
                    visible: (modelData.depth || 0) > 0
                    x: 11; y: 4; width: 1; height: parent.height - 8
                    color: Theme.border
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 10 + (modelData.depth || 0) * 14
                    anchors.rightMargin: 6
                    spacing: 6

                    // Pinned dot accent
                    Rectangle {
                        visible: !!modelData.pinned
                        width: 5; height: 5; radius: 2.5
                        color: Theme.accent
                    }

                    Text {
                        Layout.fillWidth: true
                        text: modelData.title || sidebar.loc("新对话")
                        color: modelData.active ? Theme.textBright : Theme.text
                        font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                        font.weight: modelData.active ? Font.Medium : Font.Normal
                        elide: Text.ElideRight
                    }

                    // Hover / active ··· session action menu button (Claude Desktop exact UX)
                    Rectangle {
                        id: actBtn
                        visible: modelData.active || rowMa.containsMouse || actMa.containsMouse
                        width: 24; height: 24; radius: 6
                        color: actMa.containsMouse ? Theme.surface2 : "transparent"
                        Text {
                            anchors.centerIn: parent
                            text: "···"
                            color: actMa.containsMouse ? Theme.textBright : Theme.textMute
                            font.pixelSize: Theme.fSm
                        }
                        MouseArea {
                            id: actMa; anchors.fill: parent; hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                sidebar.menuTargetIdx = modelData.idx
                                sidebar.menuTargetTitle = modelData.title || ""
                                sidebar.menuTargetPinned = !!modelData.pinned
                                var items = [
                                    { label: sidebar.loc("重命名…"), val: "rename" },
                                    { label: sidebar.loc("分叉会话 (Fork)"), val: "fork" },
                                    { label: modelData.pinned ? sidebar.loc("取消置顶") : sidebar.loc("置顶会话"), val: "pin" },
                                    { label: sidebar.loc("导出对话"), val: "export" },
                                ]
                                if (sidebar.items.length > 1) {
                                    items.push({ sep: true })
                                    items.push({ label: sidebar.loc("删除会话"), val: "delete" })
                                }
                                sessActionMenu.items = items
                                var p = actBtn.mapToItem(sidebar, 0, actBtn.height + 2)
                                sessActionMenu.x = Math.max(8, Math.min(p.x - sessActionMenu.menuWidth + actBtn.width, sidebar.width - sessActionMenu.menuWidth - 8))
                                sessActionMenu.y = Math.min(p.y, sidebar.height - 210)
                                sessActionMenu.open()
                            }
                        }
                    }
                }
            }
        }

        Item { visible: !sidebar.recentsExpanded; Layout.fillHeight: true }

        // ---- Bottom Claude-style profile & engine footer ----
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderSoft }
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.round(54 * Theme.scale)
            color: footMa.containsMouse ? Theme.surface : "transparent"
            Behavior on color { ColorAnimation { duration: 100 } }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12; anchors.rightMargin: 12
                spacing: 10

                // Circular avatar badge (mirrors Claude Desktop's bottom-left circular avatar)
                Rectangle {
                    width: 26; height: 26; radius: 13
                    color: Theme.accent
                    Text {
                        anchors.centerIn: parent
                        text: "H"
                        color: "#ffffff"
                        font.family: Theme.fontDisplay; font.pixelSize: Theme.fXs; font.weight: Font.DemiBold
                    }
                    // Live Houdini status dot at bottom-right of avatar
                    Rectangle {
                        anchors.right: parent.right; anchors.bottom: parent.bottom
                        width: 8; height: 8; radius: 4
                        color: (controller && controller.houdiniConnected) ? Theme.ok : Theme.textMute
                        border.width: 1.5; border.color: Theme.panelDeep
                    }
                }

                Column {
                    Layout.fillWidth: true
                    spacing: 1
                    Text {
                        width: parent.width
                        text: controller ? (controller.providerLabel + " · v" + controller.appVersion) : "Houdini Agent"
                        color: Theme.textBright
                        font.family: Theme.fontBody; font.pixelSize: Theme.fXs; font.weight: Font.Medium
                        elide: Text.ElideRight
                    }
                    Text {
                        width: parent.width
                        text: (controller && controller.activeInstanceLabel.length > 0)
                              ? controller.activeInstanceLabel
                              : sidebar.loc("未连接 Houdini")
                        color: Theme.textMute
                        font.family: Theme.fontMono; font.pixelSize: Math.max(10, Theme.fMicro - 1)
                        elide: Text.ElideRight
                    }
                }

                // Pure vector down-chevron
                Item {
                    Layout.preferredWidth: 10; Layout.preferredHeight: 10
                    Rectangle { x: 0.8; y: 4.5; width: 5.5; height: 1.2; radius: 0.6; rotation: 45; antialiasing: true; color: Theme.textMute }
                    Rectangle { x: 4.0; y: 4.5; width: 5.5; height: 1.2; radius: 0.6; rotation: -45; antialiasing: true; color: Theme.textMute }
                }
            }

            MouseArea {
                id: footMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: { if (controller) controller.openSettingsDialog(); sidebar.requestClose() }
            }
        }
    }

    // ---- Session ··· Context Menu ----
    MenuPopup {
        id: sessActionMenu
        menuWidth: 184
        onPicked: function(val) {
            if (!controller) return
            if (val === "rename") {
                renameInput.text = sidebar.menuTargetTitle
                renamePopup.open()
                Qt.callLater(function() { renameInput.selectAll(); renameInput.forceActiveFocus() })
            } else if (val === "fork") {
                controller.forkSession(sidebar.menuTargetIdx)
                sidebar.requestClose()
            } else if (val === "pin") {
                controller.togglePinSession(sidebar.menuTargetIdx)
            } else if (val === "export") {
                controller.switchSession(sidebar.menuTargetIdx)
                controller.menuAction("export")
            } else if (val === "delete") {
                controller.deleteSession(sidebar.menuTargetIdx)
            }
        }
    }

    // ---- 自定义 (Customizations) Submenu ----
    MenuPopup {
        id: customMenu
        menuWidth: 204
        onPicked: function(val) {
            if (val === "projects_dialog") sidebar.openProjects()
            else if (controller) controller.menuAction(val)
            sidebar.requestClose()
        }
    }

    // ---- Inline Rename Dialog ----
    Popup {
        id: renamePopup
        x: 12; y: Math.max(60, (sidebar.height - height) / 2)
        width: sidebar.width - 24
        padding: 12
        modal: true; focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { color: Theme.panel; border.color: Theme.border; border.width: 1; radius: Theme.radMd }
        contentItem: ColumnLayout {
            spacing: 10
            Text {
                text: sidebar.loc("重命名会话")
                color: Theme.textBright; font.family: Theme.fontBody; font.pixelSize: Theme.fSm; font.weight: Font.Medium
            }
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: 32; radius: Theme.radSm
                color: Theme.bg; border.width: 1
                border.color: renameInput.activeFocus ? Theme.accentLine : Theme.border
                TextField {
                    id: renameInput
                    anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8
                    color: Theme.textBright; font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                    background: null
                    Keys.onReturnPressed: {
                        if (controller && text.trim().length > 0) controller.renameSession(sidebar.menuTargetIdx, text.trim())
                        renamePopup.close()
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 6
                Item { Layout.fillWidth: true }
                Pill { label: sidebar.loc("取消"); onClicked: renamePopup.close() }
                Pill {
                    label: sidebar.loc("保存"); accent: true
                    onClicked: {
                        if (controller && renameInput.text.trim().length > 0) controller.renameSession(sidebar.menuTargetIdx, renameInput.text.trim())
                        renamePopup.close()
                    }
                }
            }
        }
    }
}
