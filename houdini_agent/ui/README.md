# houdini_agent/ui — desktop UI host

Qt side of the desktop UI. The visible interface is the web front end in
`houdini_agent/ui_web` (React + TypeScript, built to one `dist/index.html`);
this package hosts it and owns all application logic.

| File | Role |
|------|------|
| `controller.py`, `controller_shared.py`, `mixins/` | `Controller` — UI state (Qt properties), actions (slots) and events (signals); `ChatModel` / `BlockModel` hold the transcript |
| `agent_session.py`, `bridge_session.py` | Agent backend per session; Houdini tools run over the TCP bridge |
| `session_runtime.py` | Per-session run state, so several chats run at once (see below) |
| `web_bridge.py` | Reflective QWebChannel bridge: Controller properties, slots and signals plus streamed transcript rows → page |
| `web_host.py` | `create_view()` → `QWebEngineView` loading `ui_web/dist/index.html` (`HAGENT_WEB_DEV` = Vite dev server URL) |
| `external_app.py` | Standalone app: frameless window (`WindowBridge`), tray, global quick-window hotkey, Houdini launch/connect |
| `quick_window.py` | Ctrl+Shift+Space floating prompt bar (page route `#quick`) |
| `houdini_picker.py` | Houdini version chooser dialog (page route `#picker`) |

Protocol between the page and Python, build commands and front-end
conventions: `houdini_agent/ui_web/PROTOCOL.md`.

Sessions are saved under `qml_sessions/` in the cache directory (folder name
kept so existing chat history keeps loading).

## Several chats running at once

Each chat that is shown or still running has a `SessionRuntime`: its own agent
backend (AI client + history), transcript rows, stop flag, queued messages, plan
state and usage record. The `Controller` fields listed in
`session_runtime.RUN_ATTRS` are proxies onto the *current* runtime:

- a run's worker thread sets its runtime in a ContextVar; threads started during
  the run inherit it (`install_thread_context`);
- worker → main-thread signals (`Controller._ROUTED_SIGNALS`) are `RoutedSignal`s
  that carry the runtime they were emitted from;
- everything else on the main thread (page calls, timers, property reads) sees
  the foreground runtime — the chat on screen.

Switching chats while one runs moves its runtime to the background with its rows
(the same `BlockModel`s) in a private `ChatModel`; switching back puts them on
screen again. A background run that finishes is saved, marked `unread` in
`sessionItems()`, announced with a toast, and its runtime is released. Stop
stops only the chat on screen.

Houdini Bridge requests from all chats are queued per Houdini instance in
`bridge/lanes.py` (the bridge serves one request at a time), so a second chat
waits instead of getting `busy`. When two running chats target the same `.hip`,
the model is told at turn start and in the result of its first scene edit.
