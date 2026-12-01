# houdini_agent/ui — desktop UI host

Qt side of the desktop UI. The visible interface is the web front end in
`houdini_agent/ui_web` (React + TypeScript, built to one `dist/index.html`);
this package hosts it and owns all application logic.

| File | Role |
|------|------|
| `controller.py`, `controller_shared.py`, `mixins/` | `Controller` — UI state (Qt properties), actions (slots) and events (signals); `ChatModel` / `BlockModel` hold the transcript |
| `agent_session.py`, `bridge_session.py` | Agent backend per session (in-process in Houdini / via the TCP bridge in the standalone app) |
| `web_bridge.py` | Reflective QWebChannel bridge: Controller properties, slots and signals plus streamed transcript rows → page |
| `web_host.py` | `create_view()` → `QWebEngineView` loading `ui_web/dist/index.html` (`HAGENT_WEB_DEV` = Vite dev server URL) |
| `app.py` | Entry inside Houdini (`main.show_tool()` / `launcher.show_tool()`) |
| `external_app.py` | Standalone app: frameless window (`WindowBridge`), tray, global quick-window hotkey, Houdini launch/connect |
| `quick_window.py` | Ctrl+Shift+Space floating prompt bar (page route `#quick`) |
| `houdini_picker.py` | Houdini version chooser dialog (page route `#picker`) |

Protocol between the page and Python, build commands and front-end
conventions: `houdini_agent/ui_web/PROTOCOL.md`.

Sessions are saved under `qml_sessions/` in the cache directory (folder name
kept so existing chat history keeps loading).
