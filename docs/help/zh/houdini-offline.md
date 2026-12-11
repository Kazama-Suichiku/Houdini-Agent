# Houdini 连不上怎么办
<!-- related: connect-houdini, freezes, logs-feedback, cli-direct -->

右侧面板 **概览** 页显示「未连接 Houdini」，或 Agent 说找不到 Houdini 时，按下面的顺序排查。

## 1. 刷新或从程序里启动 Houdini

打开右侧面板的 **概览** 页（顶栏 **⋯** › 「环境与任务面板」），点「环境」第一行（未连接时显示 **未连接 Houdini**），弹出的列表里有：

- **刷新实例列表**：重新查找正在运行的 Houdini。
- **启动另一个 Houdini…**：从这里打开 Houdini，程序会等它就绪后自动连接。

也可以按 `Ctrl+K` 打开命令面板，选择 **连接 / 启动 Houdini…**；或者在 **插件** 页 Houdini 的详情里点「打开 Houdini」。

## 2. 对照常见原因

| 现象 | 原因 | 处理 |
|------|------|------|
| 插件页里 Houdini 显示「已停用」 | Houdini 插件停用了，程序不检测 Houdini | 启用它，见 [插件](help:plugins) |
| Houdini 开着，但列表里没有它，或提示要重启 Houdini | Houdini 在程序装好连接组件之前就已经打开，没有加载它 | 保存工作，重启 Houdini |
| 移动过程序安装目录，或「文档」文件夹被移到别的盘 / 被 OneDrive 重定向 | 连接组件找不到或指向旧位置 | 让 Agent 重装连接组件，然后重启 Houdini |
| 重启 Houdini 后仍连不上，日志提示端口被占用 | 端口被别的程序占了 | 再重启一次 Houdini，会自动换到空闲端口 |
| 已连接，但工具调用一直报「忙」或超时 | Houdini 里开着模态对话框，或正在长时间 cook | 关闭对话框或等 cook 完成后重试 |

## 3. 让 Agent 帮你诊断

Houdini 没连上时，Agent 仍然可以检查连接。直接说「检查一下 Houdini 连接」，它会报告：

- Houdini 进程是否在运行、在哪个端口；
- 连接组件是否装在 Houdini 实际使用的用户目录里、是否指向当前程序；
- 连接日志的最后几行。

并给出下一步建议。需要时，它还可以重新连接、重装连接组件（之后需要你重启 Houdini），或启动 Houdini 并等连接就绪（大约需要一分钟）。

> [!TIP]
> 用命令行版时，运行 `hagent instances` 可以快速看到哪些 Houdini 在线、各自在哪个端口。

## 4. 查看日志

打开账号菜单 **开发者**：

- **打开日志目录** 打开 `%LOCALAPPDATA%\HoudiniAgent`，其中 `bridge.log` 由 Houdini 一侧写入，记录连接组件是否加载、是否启动成功。
- **Houdini 连接日志** 打开程序一侧的连接日志。

## 仍然解决不了

用 **帮助 › 发送反馈…** 提交问题，诊断信息和最近的日志会自动附上，见 [如何查看日志和发送反馈](help:logs-feedback)。
