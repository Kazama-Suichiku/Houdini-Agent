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
  run_skill("houdini-python-common")).

## Security blacklist (python)

Rejected BEFORE execution (case-insensitive): `os.remove`, `os.unlink`,
`os.rmdir`, `shutil.rmtree/move/copy/copytree`, `os.system`, `subprocess`,
`__import__`, `open(..., "w"/"a"/"x"/"+")`, `pathlib.…write_text/
write_bytes/unlink`, `hou.exit`, `hou.hipFile.clear/save/load`.
A blocked call returns a ⛔ message: the code did NOT run. Do not rewrite it
to get around the rule (another spelling, another tool, a shell one-liner).
Use the tool the message names instead — files: `write_file` / `edit_file`;
external commands: `execute_shell`; saving: `save_hip`; scene rollback:
`restore_checkpoint` — and keep going with the rest of the task.

## execute_shell

- Runs in the desktop app process (never on Houdini's main thread), via
  shell=True on Windows (cmd-style strings; PowerShell syntax only if you call
  powershell explicitly). `$HFS/bin` of the connected Houdini version is on
  PATH (hython, husk, hbatch) and HIP / HIPFILE / HIPNAME are set.
- Default cwd = the current .hip folder; pass `cwd` for others (must exist).
- Foreground timeout: default 60s, max 600s; on expiry the process tree is
  killed. Longer jobs: `run_in_background=true` → returns a job_id at once;
  the result arrives as a new message when it finishes (don't poll;
  `get_background_job` only to peek at progress, `stop_background_job` to kill).
- On failure the output tail + exit code is in `error` — read it before
  retrying. Output is decoded as UTF-8, falling back to the system code page.
- Destructive shell patterns are blacklisted (rm -rf style, recursive
  Remove-Item/del /s, format, registry edits, shutdown…).

## Output size / truncation

- Tool results are truncated (result ~20k chars, errors ~4k) before the
  model sees them; large listings should be paginated by the tool itself
  (doc/network tools do) or summarized in your script (print top-N + count).
- Long shell output keeps the head and tail; the full output is in the log
  file named in the result — use `read_file` / `grep_files` on it.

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
