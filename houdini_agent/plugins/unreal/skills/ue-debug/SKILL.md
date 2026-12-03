---
name: ue-debug
description: Find where a UE problem comes from at engine-source level — read the project log and crash reports, map an error, warning, ensure or assert to the exact engine C++ that produced it (grep the local Engine/Source), and decide whether it is an engine limitation, wrong usage, or bad asset data. Use when a UE operation fails, crashes, misbehaves, uses too much memory, or the user asks why the engine does something.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# UE debugging from engine source

`ue_status` → `result.debug` gives everything this needs, and works even when UE is not running (after a crash):

| key | what |
|---|---|
| `logs_dir` | `<Project>/Saved/Logs`. `<Project>.log` is the current / last session; `<Project>-backup-<time>.log` are earlier sessions (one per editor start). |
| `recent_crashes` | newest first. Each dir has `CrashContext.runtime-xml` (error message, call stack), the session log, and a minidump. |
| `engine_source` | the installed engine's `Engine/Source` (launcher installs ship the full `.cpp`). Empty = no source installed. |
| `editor_symbols` | whether editor debug symbols (`.pdb`) are installed. Without them crash call stacks are only `module + offset`. |

## Workflow

1. **Get the exact text.** Read the end of the log with `read_file` (it can be tens of MB: use `grep_files` with `output_mode='content'` on the log for `Error|Warning|Fatal|Assertion|Ensure` first), or the `<ErrorMessage>` in `CrashContext.runtime-xml`.
2. **Count before you chase.** One repeated warning can be 100k lines. Group by message (`output_mode='count'` per pattern) and go after the one that matches the symptom, not the loudest.
3. **Map to source.**
   - `ensure` / `check` / `Assertion failed` messages carry `[File:D:\build\++UE5\Sync\Engine\Source\...\X.cpp] [Line: N]`. Replace the build prefix with `engine_source` and `read_file` around line N (`offset=N-40`). This works without symbols.
   - Log lines: grep `engine_source` for a distinctive literal piece of the message (the `TEXT("...")` part, not the values that were formatted in). Narrow with `glob='*.cpp'` and, when you know the area, a module sub-folder (`Editor/UnrealEd`, `Runtime/Landscape`, `Runtime/Engine`…). The whole engine source (~42k files) greps in a few seconds.
   - Category `LogFoo:` → grep `DEFINE_LOG_CATEGORY(LogFoo` to find the module.
   - A behaviour (not an error): grep the Python-exposed function's C++ name (`set_editor_property` → `SetEditorProperty`, `MaterialEditingLibrary.recompile_material` → `UMaterialEditingLibrary::RecompileMaterial`) and read the implementation.
4. **Read enough.** Follow the function the line is in, its callers (grep the function name), and any config it reads (`GConfig->Get…(TEXT("Section"), TEXT("Key")` → the `.ini`). Settings that look like limits may never be enforced: confirm the value is actually used, not just stored.
5. **Conclude with evidence.** State file:line and what the code does, then which of these it is:
   - engine limitation / bug → work around it (other API, batch smaller, different asset setup); don't keep retrying.
   - wrong usage → fix the call.
   - bad data (asset, material, mesh) → fix the data.

## Crashes

- `ErrorMessage` with `[File:…] [Line: …]` → step 3 directly.
- Only `module + offset` frames (`editor_symbols` false): the module name still narrows the area (`UnrealEditor_D3D12RHI` = GPU / driver / out of video memory; `UnrealEditor_Landscape` = landscape). Read the session log tail in the crash dir — the last lines before the crash usually name the operation. Tell the user that installing "Editor symbols for debugging" for this engine version in the Epic launcher gives full call stacks.
- Out-of-memory crashes leave `Ran out of memory` / `OutOfMemory` in the log; compare with `LogMemory` lines.

## Rules

- Engine source and logs are read-only: never edit files under `engine_source` or the project's `Saved` folder.
- Quote the source you rely on (a few lines with file:line) so the user can check it.
- Match the source to the running engine version (`engine_source` already is); don't reason from another engine version's code.
