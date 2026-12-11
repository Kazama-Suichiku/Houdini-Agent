# 如何连接 Houdini
<!-- related: houdini-offline, install-launch, first-chat, cli-direct -->

Houdini Agent 通过本机的 Bridge 连接正在运行的 Houdini。打开 Houdini 后程序会自动连上，也可以同时连接多个 Houdini 并在它们之间切换。

## 连接 Houdini

程序启动时会给本机所有 Houdini 19.5+ 版本装好 Bridge。之后只要打开 Houdini，程序就会在后台发现它并自动连接。Houdini 没开时程序不会弹窗，聊天等功能照常可用。

前提是侧栏 **插件** 页里的 **Houdini** 插件已启用，见 [插件](help:plugins)。

任选一种方式打开 Houdini：

- **从插件页打开**：没有连接时，**插件** 页里 Houdini 的详情页会显示「打开 Houdini」按钮，点它选好版本即可。
- **从命令面板打开**：按 `Ctrl+K`，选「连接 / 启动 Houdini…」，在「Houdini 实例」窗口里点「启动另一个 Houdini」。
- **让 Agent 打开**：直接说要做的事，任务需要 Houdini 时，Agent 会在对话里先出一张「打开 Houdini？」卡片，你点「打开」后它启动 Houdini 并等连接就绪。
- **自己打开**：照常从开始菜单或桌面启动 Houdini，等它加载完即可。

## 查看连接状态

连接状态在右侧面板的 **概览** 页。打开方式：点顶栏右侧的 **⋯**，选「环境与任务面板」；或者在命令面板（`Ctrl+K`）里搜「连接 / 启动 Houdini」。

**概览** 页「环境」一栏：

| 行 | 显示的内容 |
|------|------|
| 第一行 | 当前连接的 Houdini 实例名称，旁边的绿点表示已连接；没有可用实例时显示「未连接 Houdini」 |
| 第二行 | 当前 .hip 的文件名和所在目录，点击在资源管理器里打开该文件夹；没保存过时显示「未保存的工程」 |
| 第三行 | 当前网络路径和选中的节点，右侧按钮可以刷新 |

下面「连接器」一栏的 **Houdini Bridge** 显示「在线」或「离线」；离线时点它会打开 Houdini。

## 在多个 Houdini 之间切换

1. 在 **概览** 页点「环境」第一行的实例名称。
2. 在弹出的列表里点要操作的那个，打勾的是当前目标。
3. 列表没更新时，点列表里的「刷新实例列表」。

也可以用命令面板（`Ctrl+K`）里的「连接 / 启动 Houdini…」，打开「Houdini 实例」窗口来选。

同一版本多开、不同版本同时打开都可以。

> [!NOTE]
> 如果一轮对话中途目标 Houdini 或 .hip 变了，修改场景的操作会被拦下，避免改到错误的场景。

## 再开一个 Houdini

在实例列表里选「启动另一个 Houdini…」，或者在「Houdini 实例」窗口里点「启动另一个 Houdini」，选好版本后启动；就绪后它会自动出现在列表里。

## Houdini 忙的时候

Houdini 正在长时间 cook 或弹着对话框时，Agent 的场景操作会等待，程序显示 Houdini「忙」而不是断开。关掉对话框或等 cook 结束，操作会继续。

## 连不上时

最快的办法是直接跟 Agent 说「检查 Houdini 连接」。它会诊断 Bridge、端口和连接组件的状态并给出建议，必要时重装组件或帮你启动 Houdini。完整排查步骤见 [Houdini 连不上怎么办](help:houdini-offline)。
