# 不经 AI 直接调用 Houdini 工具
<!-- related: cli-print, cli-reference, connect-houdini, houdini-offline -->

`hagent` 的几个子命令绕过 AI，直接通过 Bridge 和正在运行的 Houdini 通信：查看在线实例、读取场景上下文、调用 Agent 使用的同一套 Houdini 工具，或在 Houdini 里执行 Python。不消耗模型额度，输出 JSON，适合写进脚本和流水线。

## 子命令一览

| 命令 | 作用 |
|------|------|
| `hagent instances` | 列出在线的 Houdini 实例（JSON） |
| `hagent context` | 当前场景上下文：.hip、选中节点、网络路径（JSON） |
| `hagent tools` | 列出全部 Houdini 侧工具的名字和说明 |
| `hagent tool <工具名> '<JSON 参数>'` | 直接调用一个工具 |
| `hagent py "<代码>"` | 在 Houdini 里执行 Python，相当于调用 `execute_python` |

## 查看在线的 Houdini

```powershell
hagent instances
```

每个实例一项，包含端口 `port`、是否在线 `online`、进程号 `pid`、Houdini 版本 `houdini` 和当前场景 `hip`。

## 调用一个工具

1. 先用 `hagent tools` 找到工具名。
2. 用 JSON 对象传参数：

```powershell
hagent tool get_network_structure '{"network_path": "/obj"}'
```

参数比较长时，写进文件，用 `@文件` 传入：

```powershell
hagent tool execute_python @args.json
```

## 执行 Python

```powershell
hagent py "print(hou.hipFile.path())"
hagent py @fix_paths.py
```

代码在 Houdini 里运行，可以直接使用 `hou`。`@文件` 从文件读取代码。

## 选择实例和超时

`context`、`tool`、`py` 支持两个选项：

| 选项 | 作用 |
|------|------|
| `--port <端口>` | 指定要操作的 Houdini（端口见 `hagent instances`）；默认用最近启动的实例 |
| `--timeout <秒>` | 单次请求的超时，默认 180 秒 |

```powershell
hagent py "print(len(hou.node('/obj').children()))" --port 45173 --timeout 30
```

## 退出码

| 退出码 | 含义 |
|--------|------|
| `0` | 成功 |
| `1` | 连不上 Houdini，或请求出错（错误信息写在标准错误输出） |
| `2` | 工具执行了，但返回失败 |

> [!WARNING]
> 这些子命令不经过执行前确认，也不生成可撤销的变更卡片。`hagent py` 和修改类工具会直接改动场景，运行前先保存 .hip。

## 连不上时

先运行 `hagent instances` 看 Houdini 是否在线。列表为空说明 Houdini 没有加载 Houdini Agent 的连接组件，见 [Houdini 连不上怎么办](help:houdini-offline)。
