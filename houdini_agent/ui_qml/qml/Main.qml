import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import HAgent

// Root of the Houdini Agent panel (Mono Editorial).
// `controller` and `chatModel` are injected as context properties from Python.
Rectangle {
    id: root
    color: Theme.bg
    implicitWidth: 1180
    implicitHeight: 780

    readonly property bool isFrameless: (typeof windowHost !== "undefined" && windowHost !== null && windowHost.frameless)
    readonly property bool isMaximized: (isFrameless && windowHost.maximized)
    readonly property bool wideMode: root.width >= 700            // Claude: narrowViewportMaxWidth = 700
    readonly property bool inspectorWideMode: root.width >= 1020  // 3-pane desktop workbench threshold
    property bool sidebarDockedOpen: true
    property bool sidebarDrawerOpen: false
    readonly property bool sidebarVisible: wideMode ? sidebarDockedOpen : false

    property bool inspectorDockedOpen: true
    property bool inspectorDrawerOpen: false
    property string rightPaneMode: "inspector"   // "inspector" | "artifact"
    readonly property bool inspectorDocked: inspectorWideMode && inspectorDockedOpen
    readonly property bool inspectorVisible: inspectorWideMode ? inspectorDockedOpen : inspectorDrawerOpen

    // In-conversation Find (Ctrl+F)
    property bool findOpen: false
    property var findHits: []
    property int findIdx: -1

    function toggleSidebar() {
        if (wideMode) sidebarDockedOpen = !sidebarDockedOpen
        else sidebarDrawerOpen = !sidebarDrawerOpen
    }
    function toggleInspector() {
        if (inspectorWideMode) {
            if (inspectorDockedOpen && rightPaneMode === "artifact") {
                rightPaneMode = "inspector"
            } else {
                rightPaneMode = "inspector"
                inspectorDockedOpen = !inspectorDockedOpen
            }
        } else {
            rightPaneMode = "inspector"
            inspectorDrawerOpen = !inspectorDrawerOpen
        }
    }
    function showArtifactPane() {
        rightPaneMode = "artifact"
        if (inspectorWideMode) inspectorDockedOpen = true
        else inspectorDrawerOpen = true
    }
    function openFindBar() {
        findOpen = true
        Qt.callLater(function() { findInput.forceActiveFocus(); findInput.selectAll() })
    }
    function closeFindBar() {
        findOpen = false
        findHits = []
        findIdx = -1
        chatView.highlightedRow = -1
    }
    function runFind(q) {
        if (!controller || !q || q.trim().length === 0) {
            findHits = []; findIdx = -1; chatView.highlightedRow = -1; return
        }
        findHits = controller.findInChat(q)
        if (findHits.length > 0) {
            findIdx = 0
            chatView.scrollToRow(findHits[0].row)
        } else {
            findIdx = -1
            chatView.highlightedRow = -1
        }
    }
    function stepFind(delta) {
        if (!findHits || findHits.length === 0) return
        findIdx = (findIdx + delta + findHits.length) % findHits.length
        chatView.scrollToRow(findHits[findIdx].row)
    }

    Shortcut {
        sequence: StandardKey.Find
        onActivated: root.openFindBar()
    }
    Shortcut {
        sequence: "Ctrl+K"
        onActivated: commandPalette.openPalette()
    }

    // 外观状态（字号 / 主题 / 强调色 / 字体方案 / 密度）驱动 Theme 单例换肤
    function applyAppearance() {
        if (!controller) return
        Theme.scale = controller.fontScale
        Theme.mode = controller.appTheme
        Theme.accentKey = controller.accentKey
        Theme.typeKey = controller.fontFamilyKey
        Theme.densityKey = controller.densityKey
        if (isFrameless && windowHost.setDarkMode) {
            windowHost.setDarkMode(!Theme.light)
        }
    }
    Component.onCompleted: applyAppearance()
    Connections {
        target: controller
        ignoreUnknownSignals: true
        function onFontScaleChanged() { if (controller) Theme.scale = controller.fontScale }
        function onAppearanceChanged() { root.applyAppearance() }
        function onSessionsChanged() { if (root.findOpen) root.runFind(findInput.text) }
        function onArtifactOpenRequested() { root.showArtifactPane() }
        function onPaletteUiAction(act) {
            if (act === "toggle_find") { if (root.findOpen) root.closeFindBar(); else root.openFindBar() }
            else if (act === "open_artifacts") root.showArtifactPane()
            else if (act === "open_watch") watchPanel.open()
            else if (act === "toggle_pin" && root.isFrameless && windowHost.togglePinOnTop) windowHost.togglePinOnTop()
            else if (act === "toggle_mini" && root.isFrameless && windowHost.toggleMiniMode) windowHost.toggleMiniMode()
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // ---- Column 1: Wide-mode docked Claude-style left sidebar (full window height) ----
        SessionSidebar {
            visible: root.wideMode && root.sidebarDockedOpen
            Layout.fillHeight: true
            Layout.preferredWidth: visible ? Math.round(268 * Math.min(1.15, Math.max(0.9, Theme.scale))) : 0
            onToggleSidebar: root.toggleSidebar()
            onOpenArtifacts: root.showArtifactPane()
            onOpenWatch: watchPanel.open()
            onOpenProjects: projectDialog.open()
            onRequestClose: {}
        }

        // ---- Right Workspace: Unified top Header (so — ☐ × is ALWAYS at true top-right) + [Center | Inspector/Artifact] ----
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            Header {
                Layout.fillWidth: true
                sidebarVisible: root.sidebarVisible
                inspectorVisible: root.inspectorVisible
                findOpen: root.findOpen
                onToggleSidebar: root.toggleSidebar()
                onToggleInspector: root.toggleInspector()
                onToggleFind: { if (root.findOpen) root.closeFindBar(); else root.openFindBar() }
                onOpenPalette: commandPalette.openPalette()
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 0

                // ---- Column 2: Main conversation surface ----
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: 0

                    // Show whisper-thin ContextBar only when right Inspector is not docked open
                    ContextBar {
                        Layout.fillWidth: true
                        visible: !root.inspectorDocked && hasScene
                    }

                    // ---- Ctrl+F In-Conversation Find bar ----
                    Rectangle {
                        visible: root.findOpen
                        Layout.fillWidth: true
                        implicitHeight: visible ? 38 : 0
                        color: Theme.panel
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.borderSoft }
                        RowLayout {
                            width: Math.max(240, Math.min(parent.width - 28, 760))
                            anchors.centerIn: parent
                            spacing: 8
                            TextField {
                                id: findInput
                                Layout.fillWidth: true
                                placeholderText: controller ? controller.tr("在当前会话中查找…") : "在当前会话中查找…"
                                placeholderTextColor: Theme.textMute
                                color: Theme.textBright
                                font.family: Theme.fontBody; font.pixelSize: Theme.fSm
                                background: null
                                onTextChanged: root.runFind(text)
                                Keys.onReturnPressed: function(e) {
                                    root.stepFind((e.modifiers & Qt.ShiftModifier) ? -1 : 1)
                                }
                                Keys.onEscapePressed: root.closeFindBar()
                            }
                            Text {
                                visible: findInput.text.length > 0
                                text: root.findHits.length > 0 ? ((root.findIdx + 1) + " / " + root.findHits.length) : "0 / 0"
                                color: root.findHits.length > 0 ? Theme.textDim : Theme.err
                                font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                            }
                            Rectangle {
                                width: 24; height: 24; radius: 6
                                color: fPrevMa.containsMouse ? Theme.surface2 : "transparent"
                                Text { anchors.centerIn: parent; text: "↑"; color: Theme.textDim; font.pixelSize: Theme.fXs }
                                MouseArea { id: fPrevMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.stepFind(-1) }
                            }
                            Rectangle {
                                width: 24; height: 24; radius: 6
                                color: fNextMa.containsMouse ? Theme.surface2 : "transparent"
                                Text { anchors.centerIn: parent; text: "↓"; color: Theme.textDim; font.pixelSize: Theme.fXs }
                                MouseArea { id: fNextMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.stepFind(1) }
                            }
                            Rectangle {
                                width: 24; height: 24; radius: 6
                                color: fClsMa.containsMouse ? Theme.surface2 : "transparent"
                                Text { anchors.centerIn: parent; text: "✕"; color: Theme.textMute; font.pixelSize: Theme.fXs }
                                MouseArea { id: fClsMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.closeFindBar() }
                            }
                        }
                    }

                    ChatView {
                        id: chatView
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                    }

                    // 更新提示横幅（圆角卡片式，紧贴悬浮输入框上方）
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.leftMargin: 14; Layout.rightMargin: 14; Layout.bottomMargin: visible ? 6 : 0
                        visible: controller && controller.updateText.length > 0
                        implicitHeight: visible ? 34 : 0
                        radius: Theme.radMd
                        color: Theme.accentSoft
                        border.width: 1; border.color: Theme.accentLine
                        Row {
                            anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 10; spacing: 10
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width - updateBtn.width - 52
                                text: controller ? controller.updateText : ""
                                color: Theme.accent; font.family: Theme.fontBody; font.pixelSize: Theme.fXs
                                elide: Text.ElideRight
                            }
                            Rectangle {
                                id: updateBtn
                                anchors.verticalCenter: parent.verticalCenter
                                visible: controller && (controller.updateState === "available" || controller.updateState === "staged")
                                width: visible ? updateBtnLabel.implicitWidth + 22 : 0
                                height: 22; radius: 11
                                color: "transparent"; border.width: 1; border.color: Theme.accent
                                Text { id: updateBtnLabel; anchors.centerIn: parent
                                       text: (controller && controller.updateState === "staged") ? controller.tr("立即重启") : (controller ? controller.tr("立即更新") : "立即更新")
                                       color: Theme.accent; font.family: Theme.fontBody; font.pixelSize: Theme.fXs }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                    onClicked: if (controller) controller.startUpdate() }
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                visible: !controller || (controller.updateState !== "downloading"
                                                         && controller.updateState !== "installing")
                                text: "✕"; color: Theme.textMute; font.pixelSize: Theme.fSm
                                MouseArea { anchors.fill: parent; anchors.margins: -6; cursorShape: Qt.PointingHandCursor
                                    onClicked: if (controller) controller.dismissUpdate() }
                            }
                        }
                    }

                    Composer { Layout.fillWidth: true }
                }

                // ---- Column 3: Wide-mode docked Right Pane (Inspector OR Artifact Studio!) ----
                InspectorPanel {
                    visible: root.inspectorDocked && root.rightPaneMode === "inspector"
                    Layout.fillHeight: true
                    Layout.preferredWidth: visible ? Math.round(268 * Math.min(1.15, Math.max(0.9, Theme.scale))) : 0
                    onRequestClose: root.inspectorDockedOpen = false
                }
                ArtifactPanel {
                    visible: root.inspectorDocked && root.rightPaneMode === "artifact"
                    Layout.fillHeight: true
                    Layout.preferredWidth: visible ? Math.round(380 * Math.min(1.15, Math.max(0.9, Theme.scale))) : 0
                    onRequestClose: root.rightPaneMode = "inspector"
                }
            }
        }
    }

    // ---- Narrow-mode slide-over right Inspector / Artifact drawer ----
    Item {
        id: inspOverlay
        anchors.fill: parent
        z: 84
        property bool open: !root.inspectorWideMode && root.inspectorDrawerOpen
        visible: open || inspScrim.opacity > 0.001

        Rectangle {
            id: inspScrim
            anchors.fill: parent
            color: Qt.rgba(0.04, 0.04, 0.05, 0.45)
            opacity: inspOverlay.open ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
            MouseArea { anchors.fill: parent; onClicked: root.inspectorDrawerOpen = false }
        }

        Item {
            width: Math.min(root.rightPaneMode === "artifact" ? 380 : 284, inspOverlay.width * 0.88)
            height: parent.height
            x: inspOverlay.open ? (inspOverlay.width - width) : (inspOverlay.width + 2)
            Behavior on x { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
            InspectorPanel {
                anchors.fill: parent
                visible: root.rightPaneMode === "inspector"
                onRequestClose: root.inspectorDrawerOpen = false
            }
            ArtifactPanel {
                anchors.fill: parent
                visible: root.rightPaneMode === "artifact"
                onRequestClose: root.inspectorDrawerOpen = false
            }
        }
    }

    // ---- Narrow-mode slide-over SessionSidebar drawer ----
    Item {
        id: sbOverlay
        anchors.fill: parent
        z: 85
        property bool open: !root.wideMode && root.sidebarDrawerOpen
        visible: open || sbScrim.opacity > 0.001

        Rectangle {
            id: sbScrim
            anchors.fill: parent
            color: Qt.rgba(0.04, 0.04, 0.05, 0.50)
            opacity: sbOverlay.open ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
            MouseArea { anchors.fill: parent; onClicked: root.sidebarDrawerOpen = false }
        }

        SessionSidebar {
            width: Math.min(300, sbOverlay.width * 0.84)
            height: parent.height
            x: sbOverlay.open ? 0 : -width - 2
            Behavior on x { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
            onToggleSidebar: root.sidebarDrawerOpen = false
            onOpenArtifacts: { root.sidebarDrawerOpen = false; root.showArtifactPane() }
            onOpenWatch: { root.sidebarDrawerOpen = false; watchPanel.open() }
            onOpenProjects: { root.sidebarDrawerOpen = false; projectDialog.open() }
            onRequestClose: root.sidebarDrawerOpen = false
        }
    }

    // Subtle 1px outer border for frameless desktop window definition
    Rectangle {
        anchors.fill: parent
        z: 200
        visible: root.isFrameless && !root.isMaximized
        color: "transparent"
        border.width: 1
        border.color: Theme.border
    }

    // Meshy 资产库浮层抽屉：向内叠在聊天之上；未被面板覆盖处用半透明磨砂遮罩盖住，点遮罩关闭。
    Item {
        id: libOverlay
        anchors.fill: parent
        z: 90
        property bool open: controller ? controller.libraryOpen : false
        visible: open || scrim.opacity > 0.001

        // 磨砂遮罩：半透明盖住未被面板覆盖的区域，点击关闭
        Rectangle {
            id: scrim
            anchors.fill: parent
            color: Qt.rgba(0.05, 0.05, 0.06, 0.55)
            opacity: libOverlay.open ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
            MouseArea {
                anchors.fill: parent
                onClicked: if (controller) controller.setLibraryOpen(false)
            }
        }

        // 抽屉面板：从左侧滑入，叠在聊天上方（严格 clip 防止任何子元素溢出）
        Rectangle {
            id: libDrawer
            width: Math.min(420, libOverlay.width * 0.90)
            height: parent.height
            color: Theme.bg
            clip: true
            x: libOverlay.open ? 0 : -width - 2
            Behavior on x { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
            LibraryContent { anchors.fill: parent; anchors.rightMargin: 1 }
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.border }
        }
        // 右缘投影（放在 libDrawer 外面以免被 clip 裁掉）
        Rectangle {
            anchors.left: libDrawer.right; width: 14; height: parent.height
            visible: libDrawer.x + libDrawer.width > 0
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: Qt.rgba(0, 0, 0, 0.18) }
                GradientStop { position: 1.0; color: "transparent" }
            }
        }
    }

    // transient toast
    Rectangle {
        id: toast
        z: 100
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom; anchors.bottomMargin: 96
        visible: opacity > 0
        opacity: 0
        width: toastText.implicitWidth + 26
        height: toastText.implicitHeight + 16
        color: Theme.surface2
        border.color: Theme.border; border.width: 1; radius: Theme.radSm
        Behavior on opacity { NumberAnimation { duration: 200 } }
        Text {
            id: toastText
            anchors.centerIn: parent
            color: Theme.textBright
            font.family: Theme.fontBody; font.pixelSize: Theme.fSm
        }
        Timer { id: toastTimer; interval: 2200; onTriggered: toast.opacity = 0 }
        Connections {
            target: controller
            ignoreUnknownSignals: true
            function onToast(msg) { toastText.text = msg; toast.opacity = 1; toastTimer.restart() }
        }
    }

    FontPopup { id: fontPopup }
    TokenPopup { id: tokenPopup }
    ActionDialog { id: actionDialog }
    SubscriptionDialog { id: subscriptionDialog }
    ManagementPanel { id: managementPanel }
    SettingsWindow { id: settingsWindow }
    TemplateLibrary { id: templateLibrary }
    CommandPalette { id: commandPalette }
    WatchPanel { id: watchPanel }
    ProjectDialog { id: projectDialog }
    TipHost { id: tipHost }          // Claude-style hover tips, drawn at window root

    Connections {
        target: controller
        ignoreUnknownSignals: true
        function onOpenSettingsDialog() { settingsWindow.open() }
        function onOpenTemplates() { templateLibrary.open() }
        function onOpenFontDialog() { fontPopup.open() }
        function onOpenTokenDialog() { tokenPopup.st = controller.tokenStats(); tokenPopup.open() }
        function onOpenInfoDialog(title, body) { actionDialog.openInfo(title, body) }
        function onOpenUpdateDialog(title, body) { actionDialog.openUpdate(title, body) }
        function onOpenSubscriptionDialog() { subscriptionDialog.show() }
        function onOpenApiKeyDialog(provider) { actionDialog.openApi(provider) }
        function onOpenCustomProviderDialog(url, key, model, anthropic, contextLimit, supportsVision) { actionDialog.openCustom(url, key, model, anthropic, contextLimit, supportsVision) }
        function onOpenConfirmDialog(title, body, token) { actionDialog.openConfirm(title, body, token) }
        function onOpenRulesDialog() { managementPanel.openRules() }
        function onOpenPluginsDialog() { managementPanel.openPlugins() }
        function onOpenMemoryDialog() { managementPanel.openMemory() }
        function onManagementChanged() { managementPanel.refresh() }
    }
}
