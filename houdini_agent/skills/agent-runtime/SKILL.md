---
name: agent-runtime
description: This app's own tool execution contract — execute_python namespace/collision/error semantics, security blacklist patterns, execute_shell pipe/timeout/encoding behavior, output truncation, and retry etiquette. Use when a python/shell tool call failed oddly, output got truncated, or before writing long-running scripts.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: Houdini Agent desktop app tool layer
---

# Agent Tool Runtime Contract (project reference)

Not SideFX docs — this documents how THIS app executes `execute_python` /
`execute_shell`, so failures can be diagnosed without guessing.

## execute_python

- **Single namespace**: module-level vars and `def`s share one namespace —
  a function defined in the same call CAN see module-level variables
  (older separate-exec-locals behavior is fixed). Long scripts behave like
  a normal module.
- Syntax errors are detected statically BEFORE execution (compile step) —
  you get ONE clean SyntaxError, not a fake double traceback.
- Parameter collisions: passing an argument named `tool_name`/`self` to a
  tool errors per-call and returns `{"success": false}` — the whole agent
  turn no longer dies (executor wraps every call).
- Return style: print() for inspection; the last expression's value is NOT
  auto-returned — build an explicit dict/print for structured output.
- Guard `hou.node(path)` for None before ANY use (see
  skill:houdini-python-common).

## Security blacklist (python)

Rejected BEFORE execution (case-insensitive): `os.remove`, `os.unlink`,
`os.rmdir`, `shutil.rmtree/move/copy/copytree`, `os.system`, `subprocess`,
`__import__`, `open(..., "w"/"a"/"x"/"+")`, `pathlib.…write_text/
write_bytes/unlink`, `hou.exit`, `hou.hipFile.clear/save/load`.
Blocked calls return a ⛔ message telling you to do it manually in Houdini's
Python Shell — do NOT retry the same code; split the task (e.g. write files
via execute_shell where allowed, or ask the user).

## execute_shell

- Runs via shell=True on Windows (cmd-style strings; PowerShell-specific
  syntax like `$env:` works only if powershell is invoked explicitly).
- **Pipes are drained continuously** — large outputs (>64KB, e.g. pip) no
  longer force a zero-output timeout; output is captured from worker
  threads.
- Timeout: process tree is killed (`taskkill /F /T`) on expiry; the error
  includes the command and elapsed time. On failure the FULL output
  (stdout+stderr+exit code) is in `error` — read it before retrying.
- UTF-8 enforced (`PYTHONIOENCODING=utf-8`); decode errors are replaced.
- Default cwd = repo root; pass `cwd` for other dirs (must exist).
- Destructive shell patterns are blacklisted (rm -rf style, Remove-Item
  -Recurse on roots, etc.).

## Output size / truncation

- Tool results are truncated (result ~20k chars, errors ~4k) before the
  model sees them; large listings should be paginated by the tool itself
  (doc/network tools do) or summarized in your script (print top-N + count).
- Shell output is NOT paginated — pipe through `Select-Object -First N` /
  `head` for big logs.

## Retry etiquette (enforced by the runtime)

- Identical tool+args failures are counted; after N failures the runtime
  poisons the signature and hard-blocks repeats — change args or approach,
  don't loop.
- "Stop repeating" hard block kicks in after several consecutive identical
  calls even on success — background jobs deliver results automatically as
  new messages; don't poll.
- Scene-mutating tools clear scene-query caches immediately — stale reads
  after a write won't happen, but re-query rather than caching in your head.

## Background jobs (Meshy etc.)

- Tools that accept background delivery return
  `{"background": true, "op": "<8-char id>"}` immediately; completion arrives
  as a new agent message — `meshy_task_status(op=…)` only for user-initiated
  queries. Never poll in a loop.
