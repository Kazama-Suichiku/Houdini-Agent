# hagent 命令行参数参考
<!-- related: cli-print, cli-direct, cli-commands, cli-install -->

`hagent` 全部启动参数和子命令的速查表。运行 `hagent --help` 可以在终端里看到同样的内容。

## 用法

```text
hagent [选项]                     交互模式，或配合 -p 非交互运行
hagent <子命令> [参数]            不经过 AI，直接和 Houdini 通信
```

## 会话与消息

| 参数 | 作用 |
|------|------|
| `-p`, `--print <消息>` | 非交互：发送这条消息，输出回复后退出；`-` 表示从标准输入读 |
| `-c`, `--continue` | 接着最近一次的会话 |
| `-r`, `--resume <会话ID>` | 打开指定会话，ID 前缀即可（见 `/sessions`） |
| `--image <路径>` | 随消息附一张图片，可重复 |

## 模式与模型

| 参数 | 作用 |
|------|------|
| `--mode Agent|Ask|Plan` | 模式，默认 Agent |
| `--provider <供应商>` | 供应商（交互模式里 `/provider` 列出可选值） |
| `--model <模型>` | 模型（交互模式里 `/model` 列出可选值） |
| `--effort <强度>` | 推理强度，例如 `low`、`medium`、`high` |

`--provider`、`--model`、`--effort` 只对这一次运行生效，不会改掉桌面版的默认设置。

## 行为与输出

| 参数 | 作用 |
|------|------|
| `-y`, `--yes` | 自动同意执行前确认和计划；非交互模式下不加则一律拒绝 |
| `--output text|json|stream-json` | 非交互模式的输出格式，默认 `text` |
| `--wait-houdini <秒>` | 非交互模式：发消息前最多等 Houdini 连上多少秒；默认 Houdini 开着就等 15 秒 |
| `--verbose` | 显示思考全文、工具结果详情和执行的代码 |
| `--no-color` | 不输出颜色 |
| `-v`, `--version` | 显示版本 |

## 子命令

| 子命令 | 作用 |
|--------|------|
| `mcp [--app <软件>]` | 作为 MCP 服务器运行，给 Claude Code、Codex 等 Agent 用 |
| `instances` | 列出在线的 Houdini 实例，以及连着的 Unreal、Unity、Blender（JSON） |
| `skills` | 列出 Skill |
| `skill <名字> [文件]` | 输出一份 Skill，或它的一个参考文件 |
| `context` | 当前场景上下文（JSON） |
| `tools [工具名] [--app <软件>]` | 列出工具；给出工具名时显示它的参数 |
| `update` | 更新到最新版本，按安装方式选升级做法（也可以写 `--update`），见 [安装命令行版](help:cli-install) |
| `tool <名字> [JSON|@文件]` | 直接调用一个工具，不经过 AI |
| `py <代码|@文件>` | 在 Houdini 里执行 Python |
| `completion powershell|bash` | 输出所用 shell 的 Tab 补全脚本，见下方「Tab 补全」 |

`context`、`tool`、`py` 还支持 `--port <端口>`（默认最近启动的实例）和 `--timeout <秒>`（默认 180）。详见 [不经 AI 直接调用 Houdini 工具](help:cli-direct)。

## Tab 补全

`hagent completion` 会输出一段补全脚本：按 `Tab` 就能补全子命令、选项和取值（比如 `--mode Agent|Ask|Plan`）。保存一次，然后在 shell 配置文件里加载。

PowerShell（Windows PowerShell 5.1 和 PowerShell 7）：

```powershell
hagent completion powershell > "$HOME\hagent-completion.ps1"
if (-not (Test-Path $PROFILE)) { New-Item -ItemType File -Path $PROFILE -Force | Out-Null }
Add-Content $PROFILE '. "$HOME\hagent-completion.ps1"'
```

bash：

```bash
mkdir -p ~/.local/share/bash-completion/completions
hagent completion bash > ~/.local/share/bash-completion/completions/hagent
```

没装 `bash-completion` 的话，改为在 `~/.bashrc` 里加一行 `source ~/.local/share/bash-completion/completions/hagent`。打开新终端后生效。更新 hagent 后再运行一次，新选项也能补全。

## 常用组合

```powershell
hagent                                   # 进入交互模式（新会话）
hagent -c                                # 接着上一次的会话
hagent -r 3f9c2a                         # 打开指定会话
hagent -p "检查 /obj 下的报错"            # 执行一条消息后退出
hagent -p "..." --mode Ask --output json # 只读运行，输出 JSON
hagent tool get_network_structure '{"network_path": "/obj"}'
hagent py "print(hou.hipFile.path())"
```
