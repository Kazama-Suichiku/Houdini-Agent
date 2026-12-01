# Houdini Agent — QML / Qt Quick UI (Mono Editorial)

The Houdini Agent frontend: a QML view + a thin Python bridge. The backend
(AIClient / tools / memory / plan) is reached through one `Controller` seam.

## Run

Standalone live preview (no Houdini needed, uses mock conversation):
```
cd <repo root>            # C:\Users\Administrator\Desktop\Houdini-Agent
python -m houdini_agent.ui_qml.preview
```

Headless validation (loads QML offscreen, non-zero exit on QML error):
```
python -m houdini_agent.ui_qml.preview --selftest
```

Render to PNG (real fonts via software raster):
```
set QT_QPA_PLATFORM=windows
set QT_QUICK_BACKEND=software
python -m houdini_agent.ui_qml.preview --capture out.png
```
A reference render lives at `design-preview/qml_editorial_reference.png`.

## Layout

```
ui_qml/
  qml/
    Main.qml                  root: Header / SessionTabs / ContextBar / ChatView / Composer
    HAgent/
      qmldir                  module manifest (lists every component + Theme singleton)
      Theme.qml               *** single source of truth for all design tokens ***
      Pill.qml  MenuPopup.qml  reusable primitives (chip/toggle/tab, dropdown)
      Header.qml  SessionTabs.qml  ContextBar.qml  Composer.qml
      ChatView.qml            ListView; delegate dispatch by row type (user/ai/plan)
      MessageUser.qml  MessageAI.qml
      ThinkingBlock.qml  ExecBlock.qml  NodeOpRow.qml  CodeBlock.qml  ProseBlock.qml
      PlanCard.qml
  controller.py               ChatModel (QAbstractListModel) + Controller (QObject bridge)
  host.py                     create_view() -> QQuickWidget (embed in Houdini PySide tree)
  preview.py                  standalone launcher + mock data + selftest/capture
  fonts/                      (drop Fraunces / Newsreader / Space Mono / Noto Serif SC TTFs here)
```

## Design tokens

Everything visual is in `Theme.qml` (colors, syntax palette, square radii,
font families, scale-aware sizes). Re-theming = editing one file. `Theme.scale`
drives font zoom. This mirrors the chosen "Mono Editorial" web direction 1:1.

## Data model (ChatModel rows)

Each row: `{ "type": "user"|"ai"|"plan", "payload": {...} }`
- user  → `{ text }`
- ai    → `{ blocks: [...] }` where each block is one of:
  - `{ kind:"thinking", dur, text }`
  - `{ kind:"exec", label, tools:[{state:"ok"|"warn"|"run", name, arg, time, detail}] }`
  - `{ kind:"nodeop", badge, text, paths }`
  - `{ kind:"code", lang, html }`   (html = pre-highlighted rich text)
  - `{ kind:"prose", html }`
- plan  → `{ title, badge, steps:[{label,state,detail}], dag:[{name,kind}] }`

Streaming = mutate the last row's payload + `ChatModel.update_payload(row, payload)`.

## Houdini integration

```python
from houdini_agent.ui_qml.host import create_view
view = create_view(parent=some_qwidget)   # returns a QQuickWidget
layout.addWidget(view)
```
`create_view` registers font fallbacks, injects `controller` + `chatModel` as
context properties, and loads `Main.qml`. Targets PySide6 (Qt6); falls back to
PySide2 imports for Houdini <= 20.5.

## How it works

- **Controller ⇄ session.** `Controller` (Qt, `controller.py` + `mixins/`) owns UI
  state; `AgentSession` / `BridgeAgentSession` (`agent_session.py`,
  `bridge_session.py`) own the AIClient, history, tools and system context. A turn
  runs `AIClient.agent_loop_auto` on a worker thread; callbacks stream content,
  thinking, tool calls/results and compaction events back as Qt signals.
- **Tool execution.** `Controller._tool_executor` is the single entry: hooks.json
  `PreToolUse` → confirm gate (`CONFIRM_TOOLS` + app_tools confirm sets; writes inside
  memory dirs are exempt) → scene checkpoint before the first scene-changing tool of
  the turn → `core/app_tools` (file / shell / background / subagent / MCP / plugin /
  memory / Houdini-extra tools) → bridge (standalone app) or the Qt main thread
  (embedded in Houdini). `hou.*` only ever runs on Houdini's main thread.
- **Node operations.** Scene-changing tools run inside a `hou.undos` group; the
  target network is snapshotted before/after and each change becomes a NodeOpRow
  (`+N` / `-N` / `~`) with Keep/Undo.
- **Turn end.** `on_turn_end` (`mixins/plan_mixin.py`) runs Stop hooks and nudges the
  model when plan steps or todos are unfinished or it only announced the next step;
  truncated outputs are resumed inside the loop (`core/turn_guard.py`).
- **Plan mode.** Planning runs read-only tools + `ask_question` / `create_plan`; the
  PlanCard can be edited, revised, confirmed or rejected; execution adds
  `update_plan_step`, which drives step states live.
- **Context.** Instruction files and the `MEMORY.md` indexes are part of the system
  context (`AgentSession.context_block`, re-read every turn); doc RAG and recalled
  memories are attached to the turn's user message only, so the prompt cache stays
  stable. Low-frequency tools are deferred behind `tool_search`.
- **Background work.** Background shell jobs, `run_rop`, background subagents and
  Meshy jobs report back through `_enqueue_bg_feedback`; when the agent is idle the
  report starts a new turn.
- **Sessions.** Each session keeps its rows + history; saved under `qml_sessions/`
  (manifest.json + session_<id>.json) after each turn and restored at startup.
- **Steer & queue.** While running, Enter injects a message at the next iteration
  boundary (it can be withdrawn until then); Ctrl+Enter queues a new turn.
- **Settings / management.** Settings pages (general, model & provider, appearance,
  sessions, rules, plugins, memory) are QML (`ManagementContent.qml` and friends)
  backed by `mixins/management_mixin.py`.
