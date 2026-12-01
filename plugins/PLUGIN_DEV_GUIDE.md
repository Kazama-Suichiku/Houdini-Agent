# Houdini Agent Plugin Development Guide

## Quick Start

1. Create a `.py` file in this `plugins/` directory (files starting with `_` are ignored)
2. Define a `PLUGIN_INFO` dict and a `register(ctx)` function
3. Restart Houdini Agent, or click "Reload" in Settings › Plugins and start a new chat

Plugins are loaded and run inside the desktop app process (not inside Houdini).
To touch the Houdini scene from a plugin tool, return instructions for the agent
or keep the work to files/network; scene edits belong to the agent's own tools.

## Plugin File Structure

```python
PLUGIN_INFO = {
    "name": "My Plugin",
    "version": "1.0.0",
    "author": "Your Name",
    "description": "What it does",
    "settings": [
        {"key": "my_option", "type": "bool", "label": "Enable Feature", "default": True},
    ],
}

def register(ctx):
    ctx.log("My Plugin loaded!")
```

## PluginContext API

### Event Hooks

`ctx.on(event_name, callback, priority=0)`

| Event | Arguments | Notes |
|-------|-----------|-------|
| `on_before_request` | `messages` → return `messages` | filter; runs before every model request |
| `on_after_response` | `result`, `model`, `provider` | |
| `on_before_tool` | `tool_name`, `args` | |
| `on_after_tool` | `tool_name`, `args`, `result` | |
| `on_content_chunk` | `content`, `iteration` | streamed text |
| `on_session_start` | `session_id` | new chat created |
| `on_session_end` | `session_id` | chat deleted |

Always include `**kwargs` in callbacks for forward compatibility.

### Custom Tools

```python
ctx.register_tool(name="my_tool", description="desc", schema={...}, handler=fn)
```

- The tool is offered to the agent in Agent mode from the next new chat.
- It is not offered in Ask / Plan (read-only) modes.
- With "Approve each step" on, every call asks the user first.

### Settings

`ctx.get_setting(key, default=None)` and `ctx.set_setting(key, value)`

### Logging

`ctx.log(msg)` - Prefixed with [Plugin:Name]

## Decorator API

```python
from houdini_agent.utils.hooks import hook, tool

@hook("on_after_tool")
def my_hook(tool_name, args, result, **kwargs):
    pass

@tool(name="my_tool", description="desc", parameters={"type": "object", "properties": {}})
def handler(args):
    return {"success": True, "result": "done"}
```

## Plugins vs. hooks.json vs. skills

- **Plugins** (this folder): Python code — new tools, event listeners, prompt filters.
- **hooks.json** (`%LOCALAPPDATA%\HoudiniAgent\hooks.json`): run any external command before/after tools, on prompt submit, on turn end; can block or rewrite tool calls. No Python needed.
- **Skills** (`%LOCALAPPDATA%\HoudiniAgent\skills\<name>\SKILL.md`): Markdown instructions the agent loads on demand.

## Notes

- Files starting with `_` are not auto-loaded
- Avoid blocking operations in hooks (they run on the agent thread)
- Tool handlers return `{"success": True/False, "result": "...", "error": "..."}`
- See `_example_plugin.py` for a complete example
