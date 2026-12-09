# 接入外部 MCP 服务器与 hooks
<!-- related: plugins, skills, confirm-undo, data-storage -->

通过两个 JSON 配置文件，可以给 Agent 接入外部 MCP 服务器的工具，或在 Agent 工作的关键时刻运行你自己的命令。想一键装好别人做的连接器和钩子，或者把它们和 Skill 打包分享，用 [插件](help:plugins)。

两个文件都放在 `%LOCALAPPDATA%\HoudiniAgent\` 下。在账号菜单 **开发者 › 打开日志目录** 可以直接打开这个文件夹。

## 添加外部 MCP 服务器

1. 在上述文件夹里新建 `mcp_servers.json`，格式与 Claude Desktop / Claude Code 的 `mcpServers` 相同：

```json
{"mcpServers": {
  "filesystem": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "D:/projects"]},
  "remote": {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer <token>"}},
  "off": {"command": "uvx", "args": ["x"], "disabled": true}
}}
```

2. 新建一个对话即可生效；也可以在账号菜单点 **开发者 › 重新加载配置**，在后台重连 MCP 服务器。
3. 想确认连上没有，问 Agent「Linear 连上了吗」之类的问题，它会先查连接器状态再回答：连接状态（已连接 / 需要登录 / 需要配置 / 失败 / 连接中 / 已停用）、工具数量和错误。

## 在对话里启用或停用连接器

装好的连接器不一定在每段对话里都要用。点输入框左边的 **+** › **连接器**，每个连接器一个开关，只影响当前对话，不改全局安装；状态是“需要登录”或“需要配置”的，点状态文字跳到插件页去处理。

Agent 也可以自己打开或关掉本对话的连接器、重连失败的连接器。需要登录的服务只能由你在插件页点 **登录**；Agent 想用一个还没装的服务时，会在对话里放一张插件卡片，由你点 **添加** 并在审核框里确认安装。

配置说明：

- 支持本地命令启动的服务器（`command`、`args`，可选 `env`、`cwd`）和远程服务器（`url`，可选 `headers`）。远程服务器默认按 Streamable HTTP 连接；地址以 `/sse` 结尾、写了 `"type": "sse"`，或者服务器不认 Streamable HTTP 时，按旧式 HTTP+SSE 连接。
- 远程服务器要登录时：`headers` 里写了 `Authorization` 就用它；没写的话按 MCP 标准走 OAuth，连接状态显示“需要登录”，到 **插件** 页这个服务器所在插件的详情里点 **登录**，在浏览器里授权。token 加密保存在本机，过期前自动续期。服务器不支持自动注册客户端时，可以写 `"oauth": {"client_id": "…", "client_secret": "…", "scopes": ["…"]}`；写 `"oauth": false` 关掉 OAuth。
- `"disabled": true` 暂时停用某个服务器。
- 服务器的工具以 `mcp__<服务器名>__<工具名>` 的名字出现，用到时才加载，不常驻上下文。

> [!NOTE]
> 开启 **每步操作需批准** 时，所有外部 MCP 工具都需要你确认。工具的参数和结果会发给对应的 MCP 服务器。

## 用 hooks.json 运行命令钩子

在同一文件夹新建 `hooks.json`，格式与 Claude Code 的 hooks 相同：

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

hooks.json 修改后自动重新读取，不需要重启。

### 支持的事件

| 事件 | 时机 | 能做什么 |
|------|------|----------|
| `PreToolUse` | 工具执行前 | 阻止这次调用，或改写参数（`updatedInput`） |
| `PostToolUse` | 工具执行后 | 给结果追加上下文 |
| `UserPromptSubmit` | 你发送消息时 | 拦下消息，或追加上下文 |
| `Stop` | Agent 准备结束本轮时 | 不让它结束，把原因作为下一条消息交给它（每轮最多连续 3 次） |
| `SessionStart` | 新建对话时 | 在后台运行 |

### 输入与返回值

- `matcher` 是匹配工具名的正则，不写则匹配全部；`timeout` 默认 30 秒。
- 命令从标准输入收到一行 JSON，包含 `hook_event_name` 以及该事件的字段（如 `tool_name`、`tool_input`、`tool_response`、`prompt`、`hip`）。
- 退出码 `2` 表示阻止，标准错误输出作为原因。
- 退出码 `0` 时，标准输出可以返回 JSON：`{"decision": "block", "reason": "..."}`、`{"updatedInput": {...}}` 或 `{"additionalContext": "..."}`。
- 其他退出码只记日志，不影响 Agent 继续工作。
