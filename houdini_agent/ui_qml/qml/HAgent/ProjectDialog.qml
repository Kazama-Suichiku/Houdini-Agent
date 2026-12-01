import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import HAgent

// Projects / .hip Workspace Binding + Config & Template Bundle Export/Import modal
Popup {
    id: pd
    parent: Overlay.overlay
    x: parent ? Math.round((parent.width - width) / 2) : 0
    y: parent ? Math.round((parent.height - height) / 2) : 40
    width: parent ? Math.min(560, parent.width - 32) : 540
    height: parent ? Math.min(580, parent.height - 48) : 520
    padding: 0
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    function loc(s) { return controller ? (controller.lang, controller.tr(s)) : s }

    property var projects: []
    property string editId: ""
    function reload() { projects = controller ? controller.projectItems() : [] }
    onOpened: reload()

    Connections {
        target: controller
        ignoreUnknownSignals: true
        function onProjectsChanged() { pd.reload() }
    }

    Overlay.modal: Rectangle { color: Qt.rgba(0.03, 0.03, 0.04, 0.45) }
    background: Rectangle { color: Theme.panel; border.color: Theme.border; border.width: 1; radius: Theme.radLg }

    FileDialog {
        id: exportDlg
        title: pd.loc("导出配置与模板包 (.json)")
        fileMode: FileDialog.SaveFile
        nameFilters: ["JSON bundle (*.json)"]
        onAccepted: if (controller) controller.exportConfigBundle("" + selectedFile)
    }
    FileDialog {
        id: importDlg
        title: pd.loc("导入配置与模板包 (.json)")
        fileMode: FileDialog.OpenFile
        nameFilters: ["JSON bundle (*.json)"]
        onAccepted: if (controller) controller.importConfigBundle("" + selectedFile)
    }

    contentItem: ColumnLayout {
        spacing: 0

        // Header
        RowLayout {
            Layout.fillWidth: true; Layout.preferredHeight: 48
            Layout.leftMargin: 18; Layout.rightMargin: 14
            Text {
                Layout.fillWidth: true
                text: pd.loc("项目工作区与配置包")
                color: Theme.textBright; font.family: Theme.fontDisplay; font.pixelSize: Theme.fMd; font.weight: Font.DemiBold
            }
            Pill { label: pd.loc("导出配置包"); onClicked: exportDlg.open() }
            Pill { label: pd.loc("导入配置包"); onClicked: importDlg.open() }
            Rectangle {
                width: 28; height: 28; radius: Theme.radSm
                color: clsMa.containsMouse ? Theme.surface2 : "transparent"
                Item {
                    anchors.centerIn: parent; width: 10; height: 10
                    Rectangle { anchors.centerIn: parent; width: 11; height: 1.2; radius: 0.6; rotation: 45; antialiasing: true; color: Theme.textDim }
                    Rectangle { anchors.centerIn: parent; width: 11; height: 1.2; radius: 0.6; rotation: -45; antialiasing: true; color: Theme.textDim }
                }
                MouseArea { id: clsMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: pd.close() }
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderSoft }

        // Project creation / edit form
        ColumnLayout {
            Layout.fillWidth: true; Layout.margins: 16; spacing: 8
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Rectangle {
                    Layout.preferredWidth: 180; Layout.preferredHeight: 32; radius: Theme.radSm
                    color: Theme.bg; border.width: 1; border.color: pName.activeFocus ? Theme.accentLine : Theme.borderSoft
                    TextField {
                        id: pName; anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8
                        placeholderText: pd.loc("项目名（如：Forest Shot010）")
                        placeholderTextColor: Theme.textMute; color: Theme.textBright
                        font.family: Theme.fontBody; font.pixelSize: Theme.fXs; background: null
                    }
                }
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 32; radius: Theme.radSm
                    color: Theme.bg; border.width: 1; border.color: pDir.activeFocus ? Theme.accentLine : Theme.borderSoft
                    TextField {
                        id: pDir; anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8
                        placeholderText: pd.loc("绑定 .hip 工程目录（可选，自动匹配）")
                        placeholderTextColor: Theme.textMute; color: Theme.textBright
                        font.family: Theme.fontMono; font.pixelSize: Theme.fXs; background: null
                    }
                }
            }
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: 68; radius: Theme.radSm
                color: Theme.bg; border.width: 1; border.color: pIns.activeFocus ? Theme.accentLine : Theme.borderSoft
                TextArea {
                    id: pIns; anchors.fill: parent; padding: 8
                    placeholderText: pd.loc("该项目专属规范（自动注入提示词，如：渲染器 Karma XPU、米制单位、命名规范…）")
                    placeholderTextColor: Theme.textMute; color: Theme.textBright
                    wrapMode: TextArea.Wrap; font.family: Theme.fontBody; font.pixelSize: Theme.fXs; background: null
                }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Text {
                    Layout.fillWidth: true
                    text: pd.loc("配置包导出不含任何 API Key，可安全分享给团队。")
                    color: Theme.textMute; font.family: Theme.fontBody; font.pixelSize: Theme.fMicro
                }
                Pill {
                    visible: pd.editId.length > 0
                    label: pd.loc("清空表单")
                    onClicked: { pd.editId = ""; pName.text = ""; pDir.text = ""; pIns.text = "" }
                }
                Pill {
                    label: pd.editId.length > 0 ? pd.loc("更新项目") : pd.loc("+ 保存项目")
                    accent: true
                    onClicked: {
                        if (!controller || pName.text.trim().length === 0) return
                        controller.saveProject(pd.editId, pName.text.trim(), pDir.text.trim(), pIns.text.trim())
                        pd.editId = ""; pName.text = ""; pDir.text = ""; pIns.text = ""
                    }
                }
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderSoft }

        // Bound projects list
        ListView {
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true; spacing: 8
            topMargin: 12; bottomMargin: 12
            model: pd.projects
            ScrollBar.vertical: SmartScrollBar { }

            Text {
                visible: pd.projects.length === 0
                anchors.centerIn: parent
                text: pd.loc("暂无绑定项目——添加后切换到对应 .hip 自动生效")
                color: Theme.textMute; font.family: Theme.fontBody; font.pixelSize: Theme.fXs
            }

            delegate: Rectangle {
                required property var modelData
                width: ListView.view.width - 32
                x: 16
                height: 64
                radius: Theme.radMd
                color: modelData.active ? Theme.accentSoft : Theme.surface
                border.width: 1; border.color: modelData.active ? Theme.accentLine : Theme.borderSoft

                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 10; spacing: 8
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 2
                        RowLayout {
                            spacing: 6
                            Text { text: modelData.name; color: Theme.textBright; font.family: Theme.fontBody; font.pixelSize: Theme.fSm; font.weight: Font.Medium }
                            Text { visible: modelData.active; text: pd.loc("当前生效"); color: Theme.accent; font.family: Theme.fontMono; font.pixelSize: Theme.fMicro }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: (modelData.root_dir || pd.loc("手动切换")) + (modelData.instructions ? (" · " + modelData.instructions) : "")
                            color: Theme.textMute; font.family: Theme.fontBody; font.pixelSize: Theme.fMicro; elide: Text.ElideRight
                        }
                    }
                    Pill {
                        label: modelData.active ? pd.loc("取消激活") : pd.loc("启用")
                        onClicked: if (controller) controller.selectProject(modelData.active ? "" : modelData.id)
                    }
                    Pill {
                        label: pd.loc("编辑")
                        onClicked: {
                            pd.editId = modelData.id
                            pName.text = modelData.name || ""
                            pDir.text = modelData.root_dir || ""
                            pIns.text = modelData.instructions || ""
                        }
                    }
                    Rectangle {
                        width: 24; height: 24; radius: 6
                        color: dMa.containsMouse ? Qt.rgba(0.85, 0.3, 0.3, 0.14) : "transparent"
                        TrashIcon { anchors.centerIn: parent; size: 12; color: dMa.containsMouse ? Theme.err : Theme.textMute }
                        MouseArea { id: dMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: if (controller) controller.deleteProject(modelData.id) }
                    }
                }
            }
        }
    }
}
