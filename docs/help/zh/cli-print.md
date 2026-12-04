# 用 -p 非交互运行与输出 JSON
<!-- related: cli-reference, cli-sessions, cli-direct, cli-interactive -->

`hagent -p "消息"` 发送一条消息，等这一轮回复结束后输出结果并退出，适合写进脚本、批处理或 CI。配合 `--output json` 或 `stream-json` 可以得到结构化的输出。

## 发一条消息

```powershell
hagent -p "检查 /obj 下的报错"
```

回复的过程和正文会打印到终端，这一轮结束后程序退出。

- **从标准输入读消息**：`-p -` 从标准输入读取消息正文，适合很长的提示词：

```powershell
Get-Content prompt.txt -Raw | hagent -p -
```

- **指定模式、模型和强度**：`--mode Ask|Agent|Plan`、`--provider`、`--model`、`--effort`。这些参数只对这一次运行生效，不会改掉桌面版的默认设置。
- **附图**：`--image 路径`，可以重复。
- **接着某个会话**：`-c` 接最近一次会话，`-r <会话ID>` 接指定会话；不加则开新会话。
- **斜杠命令**：`-p` 的内容也可以是会发出消息的斜杠命令或 Skill，例如 `hagent -p "/init"`、`hagent -p "/vellum 做一面被风吹动的旗子"`。

## 非交互模式下的确认与提问

没人在终端前回答问题，所以 `-p` 有固定的处理方式：

| 情况 | 不加 `-y` | 加 `-y`（`--yes`） |
|------|-----------|--------------------|
| 执行前确认 | 一律拒绝，并提示加 `--yes` | 自动同意 |
| Plan 模式生成的计划 | 输出计划后结束，不执行 | 自动确认并执行 |
| Agent 向你提问 | 告诉 Agent 无法回答，让它按最稳妥的做法继续 | 同左 |

> [!WARNING]
> `-y` 会让 Agent 在没有人确认的情况下修改场景、运行代码、写文件。只在你信任这条提示词、并且场景已经保存时使用。

## 等 Houdini 连上

默认情况下，如果 Houdini 正在运行，hagent 发消息前最多等 15 秒让它连上；Houdini 没开就直接发送。用 `--wait-houdini 秒数` 改这个时间，例如刚用脚本启动 Houdini 时：

```powershell
hagent -p "统计场景里的面数" --wait-houdini 90
```

## 输出格式

用 `--output` 选择输出格式：

| 格式 | 输出什么 |
|------|----------|
| `text`（默认） | 和交互模式一样的可读文本 |
| `json` | 结束时输出一个 JSON 对象 |
| `stream-json` | 每产生或更新一行对话就输出一行 JSON，最后输出一行结果 |

### json

结束时输出一行 JSON：

```json
{"result": "回复正文", "session_id": "3f9c2a…", "is_error": false,
 "usage": {"…": "本会话的 Token 统计"}, "model": "模型名", "provider": "供应商"}
```

- `result`：最后一条回复的正文（Markdown）。
- `session_id`：这次用的会话，传给下一次的 `-r` 可以接着聊。
- `is_error`：这一轮是否以出错结束。
- `usage`：本会话的 Token 用量统计。

### stream-json

每行一个 JSON 对象：

- `{"type": "row", "row": {…}}`：一行对话（你的消息、Agent 的回复、工具调用等）出现或更新时输出，同一行可能输出多次。
- `{"type": "result", "result": "…", "is_error": false}`：最后一行，表示这一轮结束。

## 退出码

| 退出码 | 含义 |
|--------|------|
| `0` | 正常完成 |
| `1` | 消息没能发出，或这一轮以出错结束 |
| `2` | 参数有问题，例如消息为空、`--model` 指定的模型不存在 |

## 脚本示例

```powershell
# 只读检查，结果写进文件
hagent -p "列出所有报错和警告的节点" --mode Ask --output json > report.json

# 允许修改，并接着同一个会话做第二步
$r = hagent -p "把 /obj/geo1 的散点数改成 2000" -y --output json | ConvertFrom-Json
hagent -r $r.session_id -p "渲染一张预览图" -y
```

需要一次跑很多条消息时，可以把它们逐行写进文件，用管道喂给交互模式，见 [在交互模式中使用 hagent](help:cli-interactive)。
