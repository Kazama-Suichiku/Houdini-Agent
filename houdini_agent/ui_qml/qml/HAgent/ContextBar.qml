import QtQuick
import QtQuick.Layouts
import HAgent

// Whisper-thin scene path & selection strip (multi-instance switcher now lives in the unified Header).
Rectangle {
    id: ctx
    color: "transparent"
    readonly property bool hasScene: controller && (controller.houdiniConnected || controller.activeInstanceLabel.length === 0)
    visible: hasScene
    implicitHeight: visible ? Math.round(26 * Theme.scale) : 0

    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.borderSoft }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 16; anchors.rightMargin: 14
        spacing: 7

        Text {
            text: controller ? controller.scenePath : "/obj"
            color: Theme.accent
            font.family: Theme.fontMono
            font.pixelSize: Theme.fMicro
            elide: Text.ElideLeft
            Layout.maximumWidth: Math.round(160 * Theme.scale)
        }
        Text { text: "·"; color: Theme.textMute; font.pixelSize: Theme.fMicro }
        Text {
            Layout.fillWidth: true
            text: controller ? controller.sceneSelection : ""
            color: Theme.textMute
            font.family: Theme.fontBody
            font.pixelSize: Theme.fMicro
            elide: Text.ElideRight
        }
        Text {
            text: "↻"
            color: refreshMa.containsMouse ? Theme.text : Theme.textMute
            font.pixelSize: Theme.fXs
            MouseArea {
                id: refreshMa
                anchors.fill: parent; anchors.margins: -6
                hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: if (controller) controller.refreshContext()
            }
        }
    }
}
