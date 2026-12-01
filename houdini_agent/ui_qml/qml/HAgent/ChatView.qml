import QtQuick
import QtQuick.Controls
import HAgent

// Scrollable conversation. Top-level rows: user | ai | plan.
// Root is a plain Item ON PURPOSE: Qt silently reparents items declared inside
// a Flickable onto its contentItem. The old in-Flickable middle-drag MouseArea
// scrolled along with the content, so its mouse position mixed with contentY
// and panning ran away; the floating ↓ button also drifted with the content.
// Overlays here (middle-drag panner, ↓ button) stay glued to the viewport.
Item {
    id: chatRoot

    // ---- public API used by Main.qml (Ctrl+F find bar) ----
    property int highlightedRow: -1
    function scrollToRow(rowIdx) { view.scrollToRow(rowIdx) }

    Flickable {
        id: view
        anchors.fill: parent
        clip: true
        contentWidth: width
        contentHeight: Math.max(height, rows.y + rows.implicitHeight + 18)
        boundsBehavior: Flickable.StopAtBounds
        boundsMovement: Flickable.StopAtBounds
        pixelAligned: false
        flickDeceleration: 3600
        maximumFlickVelocity: 7200

        // Keep every message instantiated instead of virtualizing variable-height
        // rows. This avoids scrollbar thumb jumps while dragging across mixed
        // user/AI/plan message heights.
        property bool stick: true

        // ---- Resize thawing: continuous width updates while dragging the window
        // edge would re-wrap every RichText message (prose TextEdits, tables,
        // code blocks) each frame - that was the "window resize is unusable"
        // lag on long sessions. During the drag the column keeps its frozen
        // width (only the window chrome animates); 160ms after the last width
        // change messages re-flow once to the new width.
        property real liveWidth: width
        property bool _resizeTimerArmed: false
        onWidthChanged: {
            if (!_resizeTimerArmed) {
                _resizeTimerArmed = true
                freezeTimer.restart()
            } else {
                freezeTimer.restart()
            }
        }
        Timer {
            id: freezeTimer
            interval: 160
            onTriggered: {
                view.liveWidth = view.width
                view._resizeTimerArmed = false
            }
        }
        Component.onCompleted: liveWidth = width
        function nearBottom() {
            return contentHeight <= height || (contentY >= contentHeight - height - 48)
        }
        function bottomY() {
            return Math.max(0, contentHeight - height)
        }
        function scrollToEndIfSticky() {
            if (stick && !vbar.pressed) contentY = bottomY()
        }
        function scrollToRow(rowIdx) {
            if (rowIdx < 0 || rowIdx >= rep.count) return
            view.stick = false
            chatRoot.highlightedRow = rowIdx
            var item = rep.itemAt(rowIdx)
            if (item) {
                var targetY = Math.max(0, rows.y + item.y - 48)
                view.contentY = Math.min(view.bottomY(), targetY)
            }
        }
        readonly property int highlightedRow: chatRoot.highlightedRow
        onHeightChanged: Qt.callLater(scrollToEndIfSticky)
        onContentHeightChanged: Qt.callLater(scrollToEndIfSticky)
        onMovementStarted: stick = false
        // 打开 / 切换会话（模型重置）时回到底部并保持贴底：较早的消息是分帧异步创建的，
        // 会陆续插到上方，贴底才能让视图稳定停在最新消息处。
        Connections {
            target: chatModel
            function onModelReset() {
                view.stick = true
                Qt.callLater(view.scrollToEndIfSticky)
            }
        }
        onMovementEnded: stick = nearBottom()
        onFlickEnded: stick = nearBottom()

        // Smooth wheel scrolling (works reliably even over selectable TextEdit / CodeBlock)
        WheelHandler {
            orientation: Qt.Vertical
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onWheel: function(e) {
                if (view.contentHeight <= view.height) return
                var dy = (e.pixelDelta && e.pixelDelta.y !== 0)
                         ? e.pixelDelta.y
                         : (e.angleDelta.y / 120.0) * 96
                var nextY = Math.max(0, Math.min(view.bottomY(), view.contentY - dy))
                view.stick = (nextY >= view.bottomY() - 32)
                view.contentY = nextY
                e.accepted = true
            }
        }

        Column {
            id: rows
            // 冻结宽度（liveWidth）：拖动 resize 期间不重排消息，停顿 160ms 后一次到位
            width: Math.max(240, Math.min(view.liveWidth - 36, 768))   // Claude: 48rem chat column
            x: Math.round((view.width - width) / 2)
            y: 20
            spacing: 22

            // 空会话起手式（仅在没有任何消息时显示）
            EmptyState {
                width: rows.width
                visible: rep.count === 0
                height: visible ? implicitHeight : 0
            }

            Repeater {
                id: rep
                model: chatModel
                delegate: Loader {
                    id: ld
                    required property string rtype
                    required property var payload
                    required property int index
                    // 打开长会话时，较早的消息在后续帧里分批创建（最近几条仍同步出现），
                    // 避免一次性同步实例化全部历史把界面冻住近一秒。
                    asynchronous: index < rep.count - 6
                    width: rows.width
                    height: item ? item.implicitHeight : 0
                    // 每条消息独立成一个渲染批次根：流式更新最后一条消息时，
                    // 只重建这一条的几何，不连带重建全部历史文字（长会话卡顿主因）。
                    clip: true
                    // 视口外（上下各留一屏余量）的消息不参与渲染：opacity 为 0 的子树
                    // 会被渲染器整棵跳过，且不影响 Column 布局与高度。
                    readonly property real topInContent: rows.y + y
                    opacity: (topInContent + height >= view.contentY - view.height
                              && topInContent <= view.contentY + 2 * view.height) ? 1 : 0
                    sourceComponent: rtype === "user" ? cUser
                                   : rtype === "plan" ? cPlan
                                   : cAi
                    Component { id: cUser; MessageUser { msg: ld.payload; rowIndex: ld.index; width: ld.width } }
                    Component { id: cAi;   MessageAI  { msg: ld.payload; rowIndex: ld.index; width: ld.width } }
                    Component { id: cPlan; PlanCard   { plan: ld.payload; width: ld.width } }

                    // Subtle highlight frame for Ctrl+F search match
                    Rectangle {
                        anchors.fill: parent
                        anchors.margins: -4
                        z: 20
                        visible: chatRoot.highlightedRow === ld.index
                        color: Theme.accentSoft
                        opacity: 0.25
                        radius: Theme.radSm
                        border.width: 1; border.color: Theme.accentLine
                    }
                }
                onCountChanged: Qt.callLater(view.scrollToEndIfSticky)
            }
        }

        ScrollBar.vertical: SmartScrollBar {
            id: vbar
            onPressedChanged: {
                if (pressed) view.stick = false
                else view.stick = view.nearBottom()
            }
        }
    }

    // Chrome-style middle-button autoscroll: press & HOLD the middle button to
    // set an anchor — the page then keeps scrolling by itself in the direction
    // the mouse sits relative to that anchor (further away = faster, ~8px dead
    // zone), with no further mouse movement needed. Release to stop; a second
    // middle press or the wheel cancels it. Only Qt.MiddleButton is accepted,
    // so left-click text selection, links and buttons pass straight through.
    MouseArea {
        id: midScroll
        anchors.fill: parent
        z: 50
        acceptedButtons: Qt.MiddleButton
        // Qt.ScrollAllCursor = Windows "pan in any direction" cursor — the
        // same one Chromium/Claude Desktop shows during native autoscroll.
        cursorShape: autoActive ? Qt.ScrollAllCursor : Qt.ArrowCursor

        property bool autoActive: false
        property real anchorX: 0
        property real anchorY: 0
        property real lastY: 0

        onPressed: function(e) {
            e.accepted = true
            if (autoActive) { cancelAutoscroll(); return }   // second middle press = off (Chrome)
            if (view.contentHeight <= view.height) return
            autoActive = true
            anchorX = e.x; anchorY = e.y; lastY = e.y
            view.stick = false
            autoscroll.restart()
        }
        onPositionChanged: function(e) {
            if (!autoActive) return
            lastY = e.y          // Timer keeps scrolling even when the mouse holds still
            e.accepted = true
        }
        onReleased: function(e) {
            if (autoActive) { cancelAutoscroll() }
            e.accepted = true
        }
        onCanceled: cancelAutoscroll()

        function cancelAutoscroll() {
            autoActive = false
            autoscroll.stop()
            view.stick = view.nearBottom()
        }

        // Velocity engine: each tick, scroll by f(lastY - anchorY).
        Timer {
            id: autoscroll
            interval: 16; repeat: true; running: false
            onTriggered: {
                if (!midScroll.autoActive) { autoscroll.stop(); return }
                var off = midScroll.lastY - midScroll.anchorY
                var eff = Math.max(0, Math.abs(off) - 10)          // dead zone
                var v = Math.min(46, eff * 0.18)                    // px per tick (~2900 px/s max)
                var next = view.contentY + (off > 0 ? v : -v)       // mouse below anchor -> scroll down
                view.contentY = Math.max(0, Math.min(view.bottomY(), next))
            }
        }
    }

    // While autoscroll is active, any LEFT click cancels it (Chromium behavior).
    // The catcher sits above the content but below the anchor dot / jump button,
    // and only exists while the mode is on, so normal clicking is untouched.
    MouseArea {
        id: autoCancelCatch
        z: 52
        anchors.fill: parent
        visible: midScroll.autoActive
        enabled: midScroll.autoActive
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: function(e) { midScroll.cancelAutoscroll(); e.accepted = true }
        onWheel: function(e) { midScroll.cancelAutoscroll(); e.accepted = false }
    }

    // Chrome autoscroll anchor indicator (fixed to the viewport, not the content)
    Rectangle {
        id: scrollDot
        z: 55
        visible: midScroll.autoActive
        x: midScroll.anchorX - width / 2
        y: midScroll.anchorY - height / 2
        width: 26; height: 26; radius: 13
        color: Theme.panel
        border.width: 1; border.color: Theme.border
        opacity: 0.92
        Text {
            anchors.centerIn: parent
            text: "↕"
            color: Theme.textBright
            font.pixelSize: Theme.fSm
        }
    }

    // Claude-Desktop floating "Scroll to bottom ↓" circular button when scrolled up
    Rectangle {
        id: jumpBtn
        z: 60
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 12
        width: 32; height: 32; radius: 16
        property bool showBtn: !view.stick && view.contentHeight > view.height + 100
        visible: opacity > 0.01
        opacity: showBtn ? 1.0 : 0.0
        Behavior on opacity { NumberAnimation { duration: 150 } }
        color: jumpMa.containsMouse ? Theme.surface2 : Theme.panel
        border.width: 1; border.color: Theme.border
        Text {
            anchors.centerIn: parent
            text: "↓"
            color: Theme.textBright
            font.pixelSize: Theme.fSm; font.weight: Font.Medium
        }
        MouseArea {
            id: jumpMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
            onClicked: {
                view.stick = true
                view.contentY = view.bottomY()
            }
        }
    }
}
