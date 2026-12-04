# Instruction files: HOUDINI_AGENT.md

Write standing rules for the agent in HOUDINI_AGENT.md, such as naming conventions, units, renderer and folder layout, and they are included in every conversation automatically.

## User and project files

| Level | Applies to | File |
|-------|------------|------|
| User | Every scene | `%LOCALAPPDATA%\HoudiniAgent\HOUDINI_AGENT.md` |
| Project | Only the current project's scenes | `HOUDINI_AGENT.md` in the project folder |

The project folder comes from the current .hip: starting at the .hip's folder, the app looks upward for a folder containing `.git`, `HOUDINI_AGENT.md` or `.houdini_agent`; if none is found, the .hip's own folder is used.

## Edit in the app

1. Press `Ctrl+,`, choose "Memory", and switch to the "Instruction files" tab.
2. Click "Edit user file" or "Edit project file". If the file doesn't exist yet, a commented template is created first. The project file needs a saved .hip.
3. Edit it in the app's editor window and click "Save" or press `Ctrl+S`. To use your own editor, click "Open in external editor".

The "Instruction files" tab lists every instruction file currently loaded; click "View / edit" on any of them to open it.

## What to write

Short, clear rules that stay true over time, for example:

```
# Project conventions
- Units: meters, Y up
- Renderer: Karma XPU
- Node names: lower case with underscores; output nodes start with OUT_
- Write caches to $HIP/cache/, never to the desktop
```

One-off requests belong in the chat; personal habits can also go into [Long-term memory](help:memory).

## When it takes effect

Instruction files are loaded into every conversation, whether long-term memory is on or off. If you change a file mid-conversation, the change applies from your next message. They are re-read after the context is compacted, so nothing is lost.

## Advanced

- Import other files: write `@relative/path` (for example `@docs/naming.md`) to load that .md as well. Paths are relative to the file that contains them, nested up to 4 levels. An `@` inside a code block is not an import.
- Comments: anything inside `<!-- -->` is not sent to the agent, handy for notes to humans.
- More files: at user level, every .md in `%LOCALAPPDATA%\HoudiniAgent\rules\` is read too. At project level, the app walks from the drive root down to the .hip's folder and reads `HOUDINI_AGENT.md`, `.houdini_agent\HOUDINI_AGENT.md`, `HOUDINI_AGENT.local.md` and `.houdini_agent\rules\*.md` at each level; files closer to the .hip are read later.
- If there is no HOUDINI_AGENT.md anywhere along that path, `AGENTS.md` files are read instead.
- Anything beyond 40,000 characters in a single file is cut off.

## Let the agent write it

Type `/init` and the agent studies the current scene (network layout, main nodes, output settings, external paths), writes it up as project notes and saves them, so later conversations include them. You can add extra requests after the command.
