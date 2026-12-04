# External MCP and hooks

Two JSON files let you give the assistant tools from external MCP servers, or run your own commands at key moments while it works.

Both files live in `%LOCALAPPDATA%\HoudiniAgent\`. **Developer › Open logs folder** in the account menu opens that folder.

## External MCP servers

Create `mcp_servers.json` in that folder. It uses the same `mcpServers` format as Claude Desktop and Claude Code:

```json
{"mcpServers": {
  "filesystem": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "D:/projects"]},
  "remote": {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer <token>"}},
  "off": {"command": "uvx", "args": ["x"], "disabled": true}
}}
```

- Both local command servers (`command`, `args`, optional `env` and `cwd`) and Streamable HTTP servers (`url`, optional `headers`) are supported.
- `"disabled": true` switches a server off for now.
- A server's tools appear as `mcp__<server>__<tool>` and load only when needed, so they don't sit in the context.
- With **Ask before each action** on, every external MCP tool needs your approval.

After editing the file, start a new chat for it to take effect, or click **Developer › Reload configuration** in the account menu to reconnect MCP servers in the background. To check the connections, ask the assistant to "list the MCP servers"; it reports each server's status, tool count and errors.

## hooks.json (command hooks)

Create `hooks.json` in the same folder. It uses the same format as Claude Code hooks:

```json
{
  "hooks": {
    "PreToolUse":  [{"matcher": "execute_shell|write_file", "command": "python C:/hooks/audit.py", "timeout": 30}],
    "PostToolUse": [{"matcher": ".*", "command": "..."}],
    "UserPromptSubmit": [{"command": "..."}],
    "Stop": [{"command": "..."}],
    "SessionStart": [{"command": "..."}]
  }
}
```

| Event | When | What it can do |
|------|------|----------|
| `PreToolUse` | Before a tool runs | Block the call or rewrite its arguments (`updatedInput`) |
| `PostToolUse` | After a tool runs | Add context to the result |
| `UserPromptSubmit` | When you send a message | Block the message or add context |
| `Stop` | When the assistant is about to end its turn | Keep it going, passing the reason as the next message (up to 3 times in a row per turn) |
| `SessionStart` | When a new chat starts | Runs in the background |

Rules:

- `matcher` is a regular expression on the tool name; leave it out to match every tool. `timeout` defaults to 30 seconds.
- The command receives one line of JSON on standard input: `hook_event_name` plus that event's fields (such as `tool_name`, `tool_input`, `tool_response`, `prompt`, `hip`).
- Exit code 2 blocks; standard error is the reason.
- With exit code 0, standard output may return JSON: `{"decision": "block", "reason": "..."}`, `{"updatedInput": {...}}` or `{"additionalContext": "..."}`.
- Any other exit code is only logged; the assistant carries on.

Changes to hooks.json are picked up automatically, with no restart.

Related: [Plugins](help:plugins), [Confirm and undo](help:confirm-undo).
