# Unity 中的撤销与安全限制
<!-- related: unity, unity-tasks, confirm-undo -->

Agent 在 Unity 里的改动走 Unity 自己的撤销，你可以直接在 Unity 里按 `Ctrl+Z`。这篇文章说明撤销怎么工作、哪些操作要你确认、Agent 会往工程里写什么，以及有哪些安全限制。

## 撤销规则

Agent 的每次工具调用在 Unity 里都是一个撤销步骤，名字是「Houdini Agent: 工具名」，可以在 Unity 的 编辑 › 撤销历史 里看到，按 `Ctrl+Z` 一步步撤回。一次批量修改（例如一次改多个物体、一批 uGUI 或 Animator 操作）只算一步。

| 改动 | 能否用 `Ctrl+Z` 撤销 |
|------|--------------------|
| 创建、修改、删除 GameObject 和组件 | 能 |
| 地形、粒子系统、灯光和探针、Volume 覆盖、VFX Graph 暴露属性、uGUI 界面、Animator、Timeline | 能 |
| Agent 执行的 C# 代码 | 代码里用 Unity 的 Undo 接口记录的改动能，Agent 按这个要求写；其它改动不能 |
| 导入的文件、新建的资产、写入的脚本、烘焙出的光照贴图 | 不能：它们是磁盘上的文件，需要时让 Agent 删掉，或用版本控制恢复 |

> [!IMPORTANT]
> Unity 的撤销历史只在当前编辑器会话里有效，场景保存后照常可撤，但关掉 Unity 就没了。重要的场景和资产，动手前先提交到版本控制。

Unity 的改动不进入对话里的改动卡片和「待确认」列表，回滚请直接在 Unity 里撤销。

## 执行前确认

- **打开工程**：Agent 打开或新建 Unity 工程前一定先出卡片，例如「用 Unity 打开工程 X？」，即使关着「执行前确认」也会出现。
- **修改类工具**：开启「执行前确认」时，会改场景、资产或设置的 Unity 工具（包括执行 C#、导入、保存、烘焙、构建）都需要你点「允许一次」，见 [如何在执行前确认和撤销改动](help:confirm-undo)。查看状态、列物体、截图、读控制台、查 API、编译脚本和进出 Play 模式不需要确认。
- **会改工程的操作**：把连接包装进你没有点名的工程、往工程里添加 Unity 包（例如 Timeline）时，Agent 会先征得你同意。

## Agent 会往工程里写什么

| 位置 | 内容 |
|------|------|
| `Packages/com.houdiniagent.unity` | 连接包，只在编辑器里运行，见 [让 Agent 连接 Unity 编辑器](help:unity) |
| `Logs/HoudiniAgent-Editor.log` | 由 Agent 打开的编辑器把日志写到这里，方便查启动进度 |
| `Assets/Imported` | 导入文件的默认位置，可以让 Agent 换一个文件夹 |
| Agent 新建的资产 | 例如 `Assets/Terrain/` 下的地形数据和地形层、`Assets/VFX/` 下复制的 VFX 模板、`Assets/Settings/` 下的 Volume 配置、`Assets/UI/PanelSettings.asset`，以及你要求的场景、材质、脚本 |
| `Builds/<平台>/` | 构建输出的默认位置 |

**不会碰的东西**：Unity 编辑器的安装目录、Unity Hub 的设置和许可证。装连接包不改 `Packages/manifest.json`；只有你同意添加 Unity 包时才会改它。

## Play 模式

在 Play 模式里对场景做的改动，退出 Play 时 Unity 会全部丢弃，这是 Unity 本身的行为。Agent 用 Play 来试玩、看日志和游戏画面，要保留的改动需要在退出 Play 后再做。

## 构建和切换平台

切换目标平台会重新导入资产，构建播放器可能要几分钟到几小时。这两类操作都要你确认，Agent 会一直等到完成（默认最多 2 小时），期间在工具卡片上显示进度。目标平台的模块没装时会报错，需要你在 Unity Hub 里安装。构建只用磁盘上的场景，所以要先保存场景。

## 安全限制

- 连接包只监听本机（127.0.0.1），只在装了 Houdini Agent 的电脑上启动。
- Unity 一次只执行一个工具：上一个还没完成时，新的调用会收到「Unity 正忙」，不会同时改场景。
- 当前场景有未保存的改动时，打开别的场景会被拒绝，除非先保存或明确放弃这些改动，不会悄悄丢掉你的修改。
- 按 **停止**（或 `Esc`）会停止等待烘焙、构建、切换平台和编辑器启动；正在烘焙的光照会被取消，构建和切换平台会在 Unity 里继续完成。
