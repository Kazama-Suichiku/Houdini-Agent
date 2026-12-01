import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import HAgent

// Claude-Desktop-style "值班" (Scheduled / Watch Tasks) manager modal:
// Create, toggle, run immediately, or delete recurring Houdini/Meshy/Prompt checks.
Popup {
    id: wp
    parent: Overlay.overlay
    x: parent ? Math.round((parent.width - width) / 2) : 0
    y: parent ? Math.round((parent.height - height) / 2) : 40
    width: parent ? Math.min(540, parent.width - 32) : 520
    height: parent ? Math.min(560, parent.height - 48) : 500
    padding: 0
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }

    property var tasks: []
    property string selectedKind: "houdini_health"
    function reload() { tasks = controller ? controller.watchItems() : [] }
    onOpened: reload()

    Connections {
        target: controller
        ignoreUnknownSignals: true
        function onWatchTasksChanged() { wp.reload() }
    }

    Overlay.modal: Rectangle { color: Qt.rgba(0.03, 0.03, 0.04, 0.45) }
    background: Rectangle { color: Theme.panel; border.color: Theme.border; border.width: 1; radius: Theme.radLg }

    contentItem: ColumnLayout {
        spacing: 0

        // Header
        RowLayout {
            Layout.fillWidth: true; Layout.preferredHeight: 48
            Layout.leftMargin: 18; Layout.rightMargin: 14
            Text {
                Layout.fillWidth: true
                text: wp.loc("值班 · 定时监控任务")
                color: Theme.textBright; font.family: Theme.fontDisplay; font.pixelSize: Theme.fMd; font.weight: Font.DemiBold
            }
            Rectangle {
                width: 28; height: 28; radius: Theme.radSm
                color: clsMa.containsMouse ? Theme.surface2 : "transparent"
                Item {
                    anchors.centerIn: parent; width: 10; height: 10
                    Rectangle { anchors.centerIn: parent; width: 11; height: 1.2; radius: 0.6; rotation: 45; antialiasing: true; color: Theme.textDim }
                    Rectangle { anchors.centerIn: parent; width: 11; height: 1.2; radius: 0.6; rotation: -45; antialiasing: true; color: Theme.textDim }
                }
                MouseArea { id: clsMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: wp.close() }
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderSoft }

        // New task form
        ColumnLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            spacing: 8

            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 32; radius: Theme.radSm
                    color: Theme.bg; border.width: 1; border.color: nameIn.activeFocus ? Theme.accentLine : Theme.borderSoft
                    TextField {
                        id: nameIn; anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8
                        placeholderText: wp.loc("任务名称（如：每 10 分钟检查 Houdini 连接）")
                        placeholderTextColor: Theme.textMute; color: Theme.textBright
                        font.family: Theme.fontBody; font.pixelSize: Theme.fXs; background: null
                    }
                }
                Rectangle {
                    Layout.preferredWidth: 74; Layout.preferredHeight: 32; radius: Theme.radSm
                    color: Theme.bg; border.width: 1; border.color: Theme.borderSoft
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 6; spacing: 2
                        TextField {
                            id: intIn; Layout.fillWidth: true; text: "10"
                            color: Theme.textBright; font.family: Theme.fontMono; font.pixelSize: Theme.fXs; background: null
                            validator: IntValidator { bottom: 1; top: 1440 }
                        }
                        Text { text: "m"; color: Theme.textMute; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro }
                    }
                }
            }

            // Kind selector chips
            RowLayout {
                Layout.fillWidth: true; spacing: 6
                Repeater {
                    model: [
                        { k: "houdini_health", lbl: wp.loc("Houdini 场景巡检") },
                        { k: "meshy_watch",    lbl: wp.loc("Meshy 任务监听") },
                        { k: "prompt",         lbl: wp.loc("定时发送 Prompt") },
                    ]
                    delegate: Rectangle {
                        required property var modelData
                        property bool sel: wp.selectedKind === modelData.k
                        Layout.preferredHeight: 26; Layout.preferredWidth: kLbl.implicitWidth + 16; radius: 6
                        color: sel ? Theme.accentSoft : Theme.surface
                        border.width: 1; border.color: sel ? Theme.accentLine : Theme.borderSoft
                        Text { id: kLbl; anchors.centerIn: parent; text: modelData.lbl; color: sel ? Theme.accent : Theme.textDim; font.family: Theme.fontBody; font.pixelSize: Theme.fMicro }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: wp.selectedKind = modelData.k }
                    }
                }
                Item { Layout.fillWidth: true }
                Pill {
                    label: wp.loc("+ 添加")
                    accent: true
                    onClicked: {
                        if (!controller || nameIn.text.trim().length === 0) return
                        controller.addWatchTask(nameIn.text.trim(), parseInt(intIn.text) || 10, wp.selectedKind, promptIn.text.trim())
                        nameIn.text = ""
                        promptIn.text = ""
                    }
                }
            }

            Rectangle {
                visible: wp.selectedKind === "prompt"
                Layout.fillWidth: true; Layout.preferredHeight: visible ? 32 : 0; radius: Theme.radSm
                color: Theme.bg; border.width: 1; border.color: promptIn.activeFocus ? Theme.accentLine : Theme.borderSoft
                TextField {
                    id: promptIn; anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8
                    placeholderText: wp.loc("到点后自动发给 Agent 的指令…")
                    placeholderTextColor: Theme.textMute; color: Theme.textBright
                    font.family: Theme.fontBody; font.pixelSize: Theme.fXs; background: null
                }
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderSoft }

        // Existing tasks list
        ListView {
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true; spacing: 8
            topMargin: 12; bottomMargin: 12
            model: wp.tasks
            ScrollBar.vertical: SmartScrollBar { }

            Text {
                visible: wp.tasks.length === 0
                anchors.centerIn: parent
                text: wp.loc("暂无值班任务——可在上方添加定时巡检或提醒")
                color: Theme.textMute; font.family: Theme.fontBody; font.pixelSize: Theme.fXs
            }

            delegate: Rectangle {
                required property var modelData
                width: ListView.view.width - 32
                x: 16
                height: 62
                radius: Theme.radMd
                color: Theme.surface
                border.width: 1; border.color: Theme.borderSoft

                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 10; spacing: 10
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 3
                        RowLayout {
                            spacing: 6
                            Text { text: modelData.name; color: Theme.textBright; font.family: Theme.fontBody; font.pixelSize: Theme.fSm; font.weight: Font.Medium; elide: Text.ElideRight }
                            Text { text: "每 " + modelData.interval_min + "m"; color: Theme.accent; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: (modelData.last_status || "") + " · " + (modelData.last_run_text || "")
                            color: Theme.textMute; font.family: Theme.fontBody; font.pixelSize: Theme.fMicro
                            elide: Text.ElideRight
                        }
                    }
                    Pill { label: wp.loc("立即跑"); onClicked: if (controller) controller.runWatchTaskNow(modelData.id) }
                    Pill {
                        label: modelData.enabled ? wp.loc("暂停") : wp.loc("启用")
                        onClicked: if (controller) controller.toggleWatchTask(modelData.id, !modelData.enabled)
                    }
                    Rectangle {
                        width: 24; height: 24; radius: 6
                        color: delMa.containsMouse ? Qt.rgba(0.85, 0.3, 0.3, 0.14) : "transparent"
                        TrashIcon { anchors.centerIn: parent; size: 12; color: delMa.containsMouse ? Theme.err : Theme.textMute }
                        MouseArea { id: delMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: if (controller) controller.deleteWatchTask(modelData.id) }
                    }
                }
            }
        }
    }
}
