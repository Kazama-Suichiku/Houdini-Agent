---
name: unity-debug
description: Diagnose Unity problems — where logs are (console, Editor.log, agent log, player log, crash dumps), compile errors and Safe Mode, license and package-resolution errors, missing scripts, NullReference / MissingReference exceptions, shader and import errors, and a checklist when the Houdini Agent bridge does not connect. Use when a Unity operation fails, the editor crashes, or unity_* tools cannot reach Unity.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_unity: "2022.3"
---

# Unity debugging

## Where the evidence is
| Source | What / how |
|---|---|
| `unity_read_console(level="error"\|"warning", after_seq=, filter=)` | Console messages since the bridge loaded (kept across domain reloads). Pass the previous `last_seq` to see only new ones. |
| `unity_compile` | Current script compile errors / warnings with file and line. `compilation_failed` also appears in `unity_read_console`. |
| Editor log | `unity_status` → `editor_log` (Windows `%LOCALAPPDATA%\Unity\Editor\Editor.log`; previous session `Editor-prev.log`). Editors launched by the app log to `<project>/Logs/HoudiniAgent-Editor.log` instead. Works when the bridge is down. |
| Player log (builds) | Windows `%USERPROFILE%\AppData\LocalLow\<Company>\<Product>\Player.log` |
| Crashes | Windows `%LOCALAPPDATA%\Temp\Unity\Editor\Crashes\Crash_<date>\` (`Editor.log`, `crash.dmp`, `error.log`) |

Logs are large: `grep_files` with `output_mode="content"` for `error|Exception|Failed|Crash` and read around the hit with `read_file(offset=...)`. Count repeated messages before chasing one; go after the one matching the symptom.

## Common problems
- **Compile errors** — nothing new loads until they are fixed (`unity-scripting` error table). Fix every error, then `unity_compile` again.
- **Safe Mode / bridge not loading at startup** — when scripts fail to compile while the project opens, Unity offers Safe Mode and the bridge may not load, so `unity_*` tools cannot connect. Read the errors from the editor log, fix the `.cs` files directly with `read_file` / `edit_file`, then ask the user to focus the Unity window (it recompiles on focus) or to exit Safe Mode; check `unity_status`.
- **License** — `No valid Unity Editor license` / sign-in errors in the log: the user must sign in to Unity Hub and activate a license; the agent cannot.
- **Package resolution** — "An error occurred while resolving packages" / missing package errors: inspect `<project>/Packages/manifest.json` (requested packages and versions, scoped registries) and `packages-lock.json` (resolved). Typical causes: version not available for this editor, offline with a non-cached package, broken git URL, invalid JSON. Ask before editing the manifest; after a fix, focus Unity or `unity_compile` to re-resolve.
- **Missing scripts** — `unity_get_object` lists `(Missing Script)`: the script was deleted, renamed (file ≠ class), or its assembly failed to compile. Fix compilation first; otherwise remove with `GameObjectUtility.RemoveMonoBehavioursWithMissingScript(go)` (wrap with `Undo.RegisterCompleteObjectUndo(go, ...)`), with the user's agreement.
- **NullReferenceException** — stack trace gives script and line: unassigned serialized field (check with `unity_get_object(components=[...])`), `GetComponent` returning null, `Camera.main` without a `MainCamera` tag, or order of `Awake` / `Start` across objects.
- **MissingReferenceException** — the object was destroyed but a reference is still used (often after scene reload or `Destroy`); compare with `== null` (Unity's overloaded check), not `?.` / `??`.
- **UnassignedReferenceException** — a public / serialized field never assigned in the Inspector.
- **Shader errors** — pink objects; `unity_read_console(filter="Shader")`; shader not supported by the active pipeline (`unity-materials`), Shader Graph errors, or a missing package.
- **Import errors** — `unity_read_console(level="warning", filter=<file name>)` after import; FBX warnings about units, degenerate triangles, too many bones; texture import failures for unsupported formats. `unity_get_asset` shows the resulting import settings.

## Bridge not connecting — checklist
1. `unity_status`: is an editor running for the project, connected, or `reloading` (compiling — wait)?
2. Package present: `<project>/Packages/com.houdiniagent.unity/package.json`. Missing or old `bridge_rev` → `unity_setup(action="install", project=...)` with the user's consent, then the user focuses Unity.
3. Compile errors in the project (editor log) — the bridge assembly also needs a successful compile after install / update.
4. Houdini Agent data folder exists (Windows `%LOCALAPPDATA%\HoudiniAgent`, or `HAGENT_STATE_DIR`): the bridge starts nothing without it. It registers `unity_bridges/<pid>.json` there.
5. Ports: the bridge listens on `127.0.0.1:45400-45419`; if all are taken the log says so. The editor log contains `[Houdini Agent] Unity bridge listening on 127.0.0.1:<port>` when it started.
6. Several editors: `unity_setup(action="select", port=...)`.
7. Same project open twice is impossible; an unconnected editor already holding the project must get the package (step 2), not a second launch.

## Rules
- Quote the exact error line and its source (log path, line) to the user.
- Never edit or delete `Library/` contents to "fix" things without asking; deleting `Library` forces a full reimport (can take hours on big projects).
- Do not kill or restart the editor yourself; ask the user.
