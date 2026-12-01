import QtQuick
import HAgent

// Markdown/rich-text answer paragraph — selectable (drag to select, Ctrl+C).
TextEdit {
    id: prose
    property var block: ({})
    textFormat: TextEdit.RichText
    text: (block && block.html) ? block.html : ""
    readOnly: true
    selectByMouse: true
    persistentSelection: true
    wrapMode: TextEdit.Wrap
    color: Theme.textBright
    selectionColor: Theme.accentSoft
    selectedTextColor: Theme.textBright
    font.family: Theme.fontBody
    font.pixelSize: Theme.fs(15)  // Claude --cds-font-size-prose = .9375rem
    onLinkActivated: function(link) { if (controller) controller.focusNode(link) }
}
