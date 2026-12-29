# Call tools directly without the AI
<!-- related: cli-print, cli-reference, connect-houdini, houdini-offline -->

A few `hagent` subcommands skip the AI: read skills, and call the same tools the agent uses in Houdini, Unreal Engine, Unity and Blender. They use no model quota and print JSON, which makes them a good fit for scripts, pipelines, and other agents such as Claude Code and Codex.

## Subcommands at a glance

| Command | What it does |
|---------|--------------|
| `hagent mcp [--app <app>]` | Runs as an MCP server for other agents |
| `hagent instances` | Lists online Houdini instances and connected Unreal, Unity and Blender (JSON) |
| `hagent skills` | Lists every skill with its description |
| `hagent skill <name> [file]` | Prints a skill, or one of its reference files |
| `hagent context` | Current Houdini scene context: .hip, selected nodes, network path (JSON) |
| `hagent tools [--app <app>]` | Lists tools with their descriptions; `--app` is `houdini`, `unreal`, `unity`, `blender`, or `general` for Meshy, memory and the rest |
| `hagent tools <tool name>` | Shows one tool's full description and parameters (JSON Schema) |
| `hagent tool <tool name> '<JSON arguments>'` | Calls one tool directly |
| `hagent py "<code>"` | Runs Python in Houdini, the same as calling `execute_python` |

## Use it from Claude Code, Codex and other agents

`hagent mcp` is an MCP server that offers all of this to another agent, which keeps using its own model. Add it once:

```bash
claude mcp add --scope user hagent -- hagent mcp     # Claude Code
codex mcp add hagent -- hagent mcp                   # Codex
```

For other clients, use this configuration:

```json
{"mcpServers": {"hagent": {"command": "hagent", "args": ["mcp"]}}}
```

The other agent then gets every skill, the tools for all four apps, Meshy, checkpoints, background jobs, subagents, memory, and the connectors you installed in Houdini Agent. Screenshots come back as images it can see.

- Disabled apps aren't listed; turn them on or off on the **Plugins** page. To offer only some apps, add `--app`, which can be repeated: `hagent mcp --app houdini --app blender`.
- File and web tools aren't listed because these agents have their own.
- When background work finishes, its result is attached to the next tool result.
- Codex stops a tool call after a time limit. For long renders and Meshy generation, set `tool_timeout_sec = 1800` under `[mcp_servers.hagent]` in `~/.codex/config.toml`.
- Subagents use the model you set up in Houdini Agent.
- Publishing or posting to the community still needs your confirmation in the desktop app.

For how each app gets connected, see [Unreal](help:unreal), [Unity](help:unity) and [Blender](help:blender).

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
> These subcommands skip confirmation before actions and don't create undoable change cards. `hagent py` and tools that modify the scene change it directly, so save your work first. `hagent tool` doesn't save automatic scene checkpoints or run background jobs; `hagent mcp` does both.

## If it can't connect

Run `hagent instances` first to see whether the app is online. If Houdini isn't listed, Houdini hasn't loaded the Houdini Agent connection plugin; see [Fix a Houdini connection problem](help:houdini-offline).
