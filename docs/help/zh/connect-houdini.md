# 如何连接 Houdini
<!-- related: houdini-offline, install-launch, first-chat, cli-direct -->

Houdini Agent 通过本机的 Bridge 连接正在运行的 Houdini。打开 Houdini 后程序会自动连上，也可以同时连接多个 Houdini 并在它们之间切换。

## 连接 Houdini

程序启动时会给本机所有 Houdini 19.5+ 版本装好 Bridge。之后只要打开 Houdini，程序就会在后台发现它并自动连接。Houdini 没开时程序不会弹窗，聊天等功能照常可用。

前提是侧栏 **插件** 页里的 **Houdini** 插件已启用，见 [插件](help:plugins)。

任选一种方式打开 Houdini：

- **从首页打开**：没有连接时，首页输入框下方会显示「Houdini 未打开」，点旁边的「打开 Houdini」，选好版本即可。插件页里 Houdini 的详情页也有同样的按钮。
- **从顶栏打开**：点顶栏右侧的 Houdini 按钮，选「启动另一个 Houdini…」，在列表里选版本。
- **让 Agent 打开**：直接说要做的事，任务需要 Houdini 时，Agent 会在对话里先出一张「打开 Houdini？」卡片，你点「打开」后它启动 Houdini 并等连接就绪。
- **自己打开**：照常从开始菜单或桌面启动 Houdini，等它加载完即可。

## 查看连接状态

顶栏右侧的 Houdini 按钮就是连接指示：

| 按钮显示 | 含义 |
|------|------|
| 实例名称 | 已连接，Agent 操作的是这个 Houdini |
| 未连接 Houdini | 没有可用的 Houdini 实例 |
| 名称旁的数字 | 当前连着的实例数量 |

点开按钮可以看到「Houdini 实例」列表、当前 .hip 路径和选中的节点。

## 在多个 Houdini 之间切换

1. 点顶栏的 Houdini 按钮。
2. 在「Houdini 实例」列表里点要操作的那个，打勾的是当前目标。
3. 列表没更新时，点右上角的「刷新实例列表」。

同一版本多开、不同版本同时打开都可以。

> [!NOTE]
> 如果一轮对话中途目标 Houdini 或 .hip 变了，修改场景的操作会被拦下，避免改到错误的场景。

## Houdini 菜单里的其他选项

- **启动另一个 Houdini…**：再开一个 Houdini，就绪后自动出现在列表里。
- **选择要连接的 Houdini…**：未连接时出现，打开版本选择窗口。
- **打开 .hip 工程目录**：在资源管理器里打开当前场景所在文件夹。
- **刷新**：重新读取当前场景路径和选中节点。

## Houdini 忙的时候

Houdini 正在长时间 cook 或弹着对话框时，Agent 的场景操作会等待，程序显示 Houdini「忙」而不是断开。关掉对话框或等 cook 结束，操作会继续。

## 连不上时

最快的办法是直接跟 Agent 说「检查 Houdini 连接」。它会诊断 Bridge、端口和连接组件的状态并给出建议，必要时重装组件或帮你启动 Houdini。完整排查步骤见 [Houdini 连不上怎么办](help:houdini-offline)。
