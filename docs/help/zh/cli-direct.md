# 不经 AI 直接调用工具
<!-- related: cli-print, cli-reference, connect-houdini, houdini-offline -->

`hagent` 的几个子命令绕过 AI：阅读 Skill，调用 Agent 在 Houdini、Unreal Engine、Unity 和 Blender 里使用的同一套工具。不消耗模型额度，输出 JSON，适合写进脚本和流水线，也适合给 Claude Code、Codex 等其它 Agent 使用。

## 子命令一览

| 命令 | 作用 |
|------|------|
| `hagent mcp [--app <软件>]` | 作为 MCP 服务器运行，给别的 Agent 用 |
| `hagent instances` | 列出在线的 Houdini 实例，以及连着的 Unreal、Unity、Blender（JSON） |
| `hagent skills` | 列出全部 Skill 的名字和说明 |
| `hagent skill <名字> [文件]` | 输出一份 Skill，或它的一个参考文件 |
| `hagent context` | 当前 Houdini 场景上下文：.hip、选中节点、网络路径（JSON） |
| `hagent tools [--app <软件>]` | 列出工具的名字和说明；`--app` 可以是 `houdini`、`unreal`、`unity`、`blender`，或 `general`（Meshy、记忆等其余工具） |
| `hagent tools <工具名>` | 显示一个工具的完整说明和参数（JSON Schema） |
| `hagent tool <工具名> '<JSON 参数>'` | 直接调用一个工具 |
| `hagent py "<代码>"` | 在 Houdini 里执行 Python，相当于调用 `execute_python` |

## 在 Claude Code、Codex 等 Agent 里使用

`hagent mcp` 是一个 MCP 服务器，把这些能力全部提供给别的 Agent，对方继续用自己的模型。添加一次即可：

```bash
claude mcp add --scope user hagent -- hagent mcp     # Claude Code
codex mcp add hagent -- hagent mcp                   # Codex
```

其它客户端用这段配置：

```json
{"mcpServers": {"hagent": {"command": "hagent", "args": ["mcp"]}}}
```

对方会得到全部 Skill、四个软件的工具、Meshy、检查点、后台任务、子代理、记忆，以及你在 Houdini Agent 里装的连接器。截图会以图片形式返回，对方能直接看到。

- 停用的软件不列出，在「插件」页开关。只想提供某几个软件就加 `--app`，可以重复：`hagent mcp --app houdini --app blender`。
- 读写文件和联网的工具不列出，这些 Agent 自己都有。
- 后台任务完成后，结果附在下一次工具调用的结果里。
- Codex 对单次工具调用有时间限制。渲染和 Meshy 生成比较久，在 `~/.codex/config.toml` 的 `[mcp_servers.hagent]` 下设置 `tool_timeout_sec = 1800`。
- 子代理用的是你在 Houdini Agent 里配置的模型。
- 发布作品和发帖到社区，仍然要在桌面版里由你确认。

各软件怎么连上，见 [Unreal](help:unreal)、[Unity](help:unity)、[Blender](help:blender)。

## 查看哪些软件在线

```powershell
hagent instances
```

每个实例一项，包含软件 `app` 和端口 `port`。Houdini 的还有是否在线 `online`、进程号 `pid`、Houdini 版本 `houdini` 和当前场景 `hip`。

## 调用一个工具

1. 先用 `hagent tools` 找到工具名，用 `hagent tools <工具名>` 查看参数。Unreal、Unity、Blender 的工具分别以 `ue_`、`unity_`、`blender_` 开头。
2. 用 JSON 对象传参数：

```powershell
hagent tool get_network_structure '{"network_path": "/obj"}'
```

参数比较长时，写进文件，用 `@文件` 传入：

```powershell
hagent tool execute_python @args.json
```

截图类工具会把图片存成文件，路径在结果的 `images` 里。

## 在 Houdini 里执行 Python

```powershell
hagent py "print(hou.hipFile.path())"
hagent py @fix_paths.py
```

代码在 Houdini 里运行，可以直接使用 `hou`。`@文件` 从文件读取代码。

## 选择实例和超时

`context`、`tool`、`py` 支持两个选项：

| 选项 | 作用 |
|------|------|
| `--port <端口>` | 指定要操作的实例（端口见 `hagent instances`）；默认用最近启动的实例 |
| `--timeout <秒>` | 单次请求的超时，默认 180 秒 |

```powershell
hagent py "print(len(hou.node('/obj').children()))" --port 45173 --timeout 30
```

## 退出码

| 退出码 | 含义 |
|--------|------|
| `0` | 成功 |
| `1` | 连不上软件，或请求出错（错误信息写在标准错误输出） |
| `2` | 工具返回失败，包括 Unreal、Unity、Blender 没有连上 |

> [!WARNING]
> 这些子命令不经过执行前确认，也不生成可撤销的变更卡片。`hagent py` 和修改类工具会直接改动场景，运行前先保存。`hagent tool` 不会自动存场景检查点，也不能运行后台任务；`hagent mcp` 两样都支持。

## 连不上时

先运行 `hagent instances` 看软件是否在线。列表里没有 Houdini，说明它没有加载 Houdini Agent 的连接组件，见 [Houdini 连不上怎么办](help:houdini-offline)。
