# Houdini Agent Web UI — architecture & protocol

The desktop UI is a React + TypeScript app (`src/`) built by Vite into one
self-contained file, `dist/index.html`, which `houdini_agent/ui/web_host.py`
loads in a `QWebEngineView` (standalone app and inside Houdini alike).
All application logic stays in Python (`Controller` + mixins); the page is a view.

## Build & run

```
cd houdini_agent/ui_web
npm install
npm run dev        # browser at http://localhost:5173 with mock data (src/dev/fixture.ts)
npm run typecheck
npm run build      # writes dist/index.html, which the app loads (not committed; build_installer.ps1 builds it)
```

Live against the real app: start it with `HAGENT_WEB_DEV=http://localhost:5173`
and the view loads the Vite dev server (hot reload) instead of `dist/`.

## Bridge (`ui/web_bridge.py` ⇄ `src/bridge.ts`)

QWebChannel object `hagent`, fully reflective — nothing is wired per feature.

| Direction | What |
|-----------|------|
| page → Python | `call(method, ...args)` → any `@Slot` on `Controller`; `callWindow(method, ...args)` → the frameless window host (standalone only). Returns a Promise of the slot's return value. Non-slot names are refused. |
| page ← Python | `snapshot()` once at start: `{controller: {prop: value}, window, methods, rows}` |
| event `state` | `{target, values}` — Controller/window Qt properties re-read when their notify signal fires |
| event `signal` | `{target, name, args}` — every other public Controller signal (`toast`, `openSettingsDialog`, `sessionsChanged`, …) |
| event `rows` | full transcript (session switch, row removal) |
| event `row` | `{row, count}` — one row changed/added (streaming is coalesced to ~30 fps) |

Row: `{index, rid, type: "user"|"ai"|"plan", payload, blocks}`. `rid` identifies the row and never repeats within one app run; use it (not `index`) as the list key. For `ai` rows the
per-message BlockModel is flattened into `blocks`; each block is the dict the
Controller builds (`kind` = thinking, thinking_group, exec, prose, code,
codepreview, todo, nodeop, nodeop_group, image, concept, meshy, confirm, askq,
compaction, steer, …). Renderers live in `src/components/transcript/`;
the Python that builds each kind is in `houdini_agent/ui/controller.py` and `mixins/`.

## Front-end conventions

- State: `useApp` (zustand) — `useCtl("prop")`, `useWin("prop")`, `useApp(s => s.rows)`.
- Signals: `useSignal("toast", fn)`.
- Cross-component UI events (no backend): `emitLocal("ui:open-dialog", {name, ...})`,
  `emitLocal("ui:open-panel", {name, ...})`, listened to with `onEvent`.
- Text: Chinese first, English via `t(lang, "中文", "English")` (`useLang()`).
- Shared primitives only from `components/ui` (Tooltip on every icon button,
  Menu/Popover, Dialog, Switch, Button, Spinner, pushToast).
- Design tokens only from `styles/theme.css` (CSS variables); no hard-coded colors.
- One folder per area; each area owns its CSS file next to its components.

## Page routes

| Hash | Host | Component |
|------|------|-----------|
| (none) | `ui/external_app.py` | `App` — main window |
| `#quick` | `ui/quick_window.py` (extra target `quick`) | `quick/QuickWindow` |
| `#picker` | `ui/houdini_picker.py` (controller target = picker bridge) | `picker/HoudiniPicker` |
