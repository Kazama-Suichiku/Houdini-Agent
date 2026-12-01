import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import HAgent

// Claude-Desktop-style global floating Quick Window (summoned via Ctrl+Shift+Space over Houdini):
//   - Translucent rounded card synced with user Theme
//   - Displays live Houdini scene context chip + instant prompt input + Send / Esc
Rectangle {
    id: qw
    color: Theme.panel
    border.color: Theme.border
    border.width: 1
    radius: Theme.radLg
    clip: true

    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }

    function syncTheme() {
        if (!controller) return
        Theme.mode = controller.appTheme
        Theme.accentKey = controller.accentKey
        Theme.typeKey = controller.fontFamilyKey
        Theme.scale = controller.fontScale
    }
    Component.onCompleted: syncTheme()

    Connections {
        target: controller
        ignoreUnknownSignals: true
        function onAppearanceChanged() { qw.syncTheme() }
    }
    Connections {
        target: quickHost
        ignoreUnknownSignals: true
        function onFocusRequested() {
            qw.syncTheme()
            promptIn.forceActiveFocus()
            promptIn.selectAll()
        }
    }

    function submit() {
        var t = promptIn.text.trim()
        if (!t) return
        promptIn.text = ""
        if (quickHost) quickHost.submitPrompt(t, showMainChk.checked)
    }

    Shortcut { sequence: "Escape"; onActivated: if (quickHost) quickHost.dismiss() }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 16; anchors.rightMargin: 14
        anchors.topMargin: 10; anchors.bottomMargin: 10
        spacing: 6

        // Top context & drag bar
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            MouseArea {
                Layout.fillWidth: true; Layout.preferredHeight: 20
                onPressed: if (quickHost) quickHost.beginMove()
                RowLayout {
                    anchors.fill: parent; spacing: 6
                    Rectangle { width: 7; height: 7; radius: 3.5; color: (controller && controller.houdiniConnected) ? Theme.ok : Theme.textMute }
                    Text {
                        text: "Houdini Agent"
                        color: Theme.textBright; font.family: Theme.fontDisplay; font.pixelSize: Theme.fXs; font.weight: Font.DemiBold
                    }
                    Text {
                        Layout.fillWidth: true
                        text: controller ? (controller.scenePath + (controller.sceneSelection ? (" · " + controller.sceneSelection) : "")) : "/obj"
                        color: Theme.textMute; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro
                        elide: Text.ElideMiddle
                    }
                }
            }
            // Toggle whether to raise main window on submit
            Rectangle {
                id: showMainChk
                property bool checked: true
                Layout.preferredHeight: 20; Layout.preferredWidth: smTxt.implicitWidth + 12; radius: 5
                color: checked ? Theme.accentSoft : Theme.surface
                Text { id: smTxt; anchors.centerIn: parent; text: qw.loc("发送后唤起主窗"); color: showMainChk.checked ? Theme.accent : Theme.textMute; font.family: Theme.fontBody; font.pixelSize: 10 }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: showMainChk.checked = !showMainChk.checked }
            }
            Text {
                text: "ESC"; color: Theme.textMute; font.family: Theme.fontMono; font.pixelSize: 10
                MouseArea { anchors.fill: parent; anchors.margins: -4; cursorShape: Qt.PointingHandCursor; onClicked: if (quickHost) quickHost.dismiss() }
            }
        }

        // Main prompt input row
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            TextField {
                id: promptIn
                Layout.fillWidth: true
                placeholderText: qw.loc("快速向 Houdini Agent 下指令… (Enter 发送，Esc 关闭)")
                placeholderTextColor: Theme.textMute
                color: Theme.textBright
                font.family: Theme.fontBody; font.pixelSize: Theme.fMd
                background: null
                Keys.onReturnPressed: qw.submit()
                Keys.onEnterPressed: qw.submit()
                Keys.onEscapePressed: if (quickHost) quickHost.dismiss()
            }
            Rectangle {
                width: 32; height: 32; radius: 16
                color: Theme.accent
                Text { anchors.centerIn: parent; text: "↑"; color: "#ffffff"; font.pixelSize: Theme.fMd; font.weight: Font.Bold }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: qw.submit() }
            }
        }
    }
}
