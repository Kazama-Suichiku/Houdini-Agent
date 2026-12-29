# Call tools directly without the AI
<!-- related: cli-print, cli-reference, connect-houdini, houdini-offline -->

A few `hagent` subcommands skip the AI: read skills, and call the same tools the agent uses in Houdini, Unreal Engine, Unity and Blender. They use no model quota and print JSON, which makes them a good fit for scripts, pipelines, and other agents such as Claude Code and Codex.

## Subcommands at a glance

| Command | What it does |
|---------|--------------|
| `hagent instances` | Lists online Houdini instances and connected Unreal, Unity and Blender (JSON) |
| `hagent skills` | Lists every skill with its description |
| `hagent skill <name> [file]` | Prints a skill, or one of its reference files |
| `hagent context` | Current Houdini scene context: .hip, selected nodes, network path (JSON) |
| `hagent tools [--app <app>]` | Lists tools with their descriptions; `--app` is `houdini`, `unreal`, `unity` or `blender` |
| `hagent tools <tool name>` | Shows one tool's full description and parameters (JSON Schema) |
| `hagent tool <tool name> '<JSON arguments>'` | Calls one tool directly |
| `hagent py "<code>"` | Runs Python in Houdini, the same as calling `execute_python` |

## Use it from Claude Code, Codex and other agents

Any agent that can run shell commands can work this way with its own model. Add this to your project's `CLAUDE.md` or `AGENTS.md`:

```markdown
Use the `hagent` CLI to work in Houdini, Unreal Engine, Unity and Blender.
- `hagent instances` shows what is connected.
- Before a task, find a matching skill with `hagent skills` and read it with `hagent skill <name>`.
- `hagent tools --app <houdini|unreal|unity|blender>` lists tools; `hagent tools <tool>` shows its parameters.
- Call a tool with `hagent tool <tool> @args.json`, where args.json holds the arguments as a JSON object.
- Where a skill says `run_skill`, use `hagent skill <name> [file]`.
```

Only enabled apps are listed; turn them on or off on the **Plugins** page. For how each app gets connected, see [Unreal](help:unreal), [Unity](help:unity) and [Blender](help:blender).

## See what is online

```powershell
hagent instances
```

There's one entry per instance, with its `app` and `port`. Houdini entries also show whether it's `online`, the process ID `pid`, the Houdini version `houdini`, and the current scene `hip`.

## Call a tool

1. Find the tool name with `hagent tools`, and its parameters with `hagent tools <tool name>`. Tools for Unreal, Unity and Blender start with `ue_`, `unity_` and `blender_`.
2. Pass the arguments as a JSON object:

```powershell
hagent tool get_network_structure '{"network_path": "/obj"}'
```

For long arguments, put them in a file and pass it with `@file`:

```powershell
hagent tool execute_python @args.json
```

Tools that take a screenshot save it to a file and return the path in `images`.

## Run Python in Houdini

```powershell
hagent py "print(hou.hipFile.path())"
hagent py @fix_paths.py
```

The code runs inside Houdini, so `hou` is available directly. `@file` reads the code from a file.

## Choose an instance and a timeout

`context`, `tool` and `py` accept two options:

| Option | What it does |
|--------|--------------|
| `--port <port>` | Which instance to use (see `hagent instances` for ports); defaults to the most recently started one |
| `--timeout <seconds>` | Timeout for a single request, 180 seconds by default |

```powershell
hagent py "print(len(hou.node('/obj').children()))" --port 45173 --timeout 30
```

## Exit codes

| Exit code | Meaning |
|-----------|---------|
| `0` | Success |
| `1` | Couldn't reach the app, or the request failed (the error goes to standard error) |
| `2` | The tool reported a failure, including when Unreal, Unity or Blender isn't connected |

> [!WARNING]
> These subcommands skip confirmation before actions and don't create undoable change cards. `hagent py` and tools that modify the scene change it directly, so save your work first. Automatic scene checkpoints in Blender aren't made either, and background rendering isn't available.

## If it can't connect

Run `hagent instances` first to see whether the app is online. If Houdini isn't listed, Houdini hasn't loaded the Houdini Agent connection plugin; see [Fix a Houdini connection problem](help:houdini-offline).
