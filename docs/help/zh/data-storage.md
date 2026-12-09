# 数据存在哪、发给了谁
<!-- related: telemetry, delete-data, logs-feedback, subscription -->

Houdini Agent 的对话、记忆和设置都保存在你的电脑上；只有完成任务所需的内容，才会发给你选择的服务。

## 哪些内容会离开你的电脑

| 发给谁 | 发送什么 | 什么时候 |
|--------|----------|----------|
| 你选择的模型供应商 | 你的消息、附加的图片、Agent 读取到的场景信息和工具结果 | 每次对话请求 |
| Meshy | 生成用的提示词和图片 | 使用 Meshy 生成时 |
| 搜索与网页 | 搜索词、要读取的网址 | Agent 联网搜索或读取网页时 |
| houdini-agent.com 和 GitHub | 版本检查请求 | 检查和下载更新时 |
| houdini-agent.com | 匿名 Meshy 用量统计 | Meshy 任务完成后；可关闭，见 [匿名用量统计及如何关闭](help:telemetry) |
| houdini-agent.com | 反馈报告（描述、诊断信息、最近日志、卡顿记录，勾选时含当前对话） | 只在你点 **发送反馈** 时 |
| 你配置的 MCP 服务器和 hooks 命令 | 对应工具的参数和结果 | 调用这些工具或触发钩子时 |

使用订阅账号时，请求会先经过本机的订阅代理程序，再发往对应的模型服务，见 [用 ChatGPT、Claude 或 Google 账号登录](help:subscription)。

## 只留在本机的内容

- **工具调用记录**（工具名称、成败、耗时、错误类别）只写在本机，用于排查问题。
- **卡顿记录和线程现场**只有在你发送反馈时才会随报告离开电脑。

## 本机数据文件夹

大部分数据在 `%LOCALAPPDATA%\HoudiniAgent`（命令行版在 Linux 上是 `~/.local/share/HoudiniAgent`）。在账号菜单 **开发者 › 打开日志目录** 可以直接打开它。

| 内容 | 位置 |
|------|------|
| 长期记忆 | `memory\`（全局）和 `projects\<工程>\memory\`（按 .hip 工程） |
| 你自己的 Skill | `skills\` |
| 插件开关状态 | `plugins.json` |
| 外部 MCP 和 hooks 配置 | `mcp_servers.json`、`hooks.json` |
| 已安装的插件 | `plugins\` |
| 插件目录缓存；看过的 MCP Registry 条目 | `plugin_catalog.json`、`plugin_registry.json` |
| 插件的 API key、连接器登录 token（按 Windows 账户加密；登录社区账号时同时加密存到账号，见「插件」） | `secrets.bin` |
| 日志 | `chat.log`、`launcher.log`、`bridge.log`、`agent_events.log` |
| 卡顿记录与线程现场 | `diagnostics\` |
| 视频预览（转码后的副本） | `video_preview\`；超过 2 GB 时先删最久没看的 |

> [!NOTE]
> `chat.log` 以纯文本记录你发送的消息和 Agent 的回复。

## 对话记录

- 想知道对话保存在哪个文件夹：打开 **设置 › 关于**，在 **本地数据** 里点 **缓存位置** 旁的 **查看**。
- 删除对话：在侧栏对话上点 **更多** › **删除**。
- 记忆可以在 **设置 › 记忆** 中查看、编辑和删除，见 [让 Agent 记住你的偏好（长期记忆）](help:memory)。

## 设置和 API Key

程序设置（包括你保存的 API Key）存放在配置文件夹里，用 **开发者 › 打开配置目录** 打开。

> [!WARNING]
> API Key 只保存在本机，但以纯文本形式存放。不要把配置文件夹分享给他人。

想清除这些数据，见 [如何删除本机数据与卸载](help:delete-data)。
