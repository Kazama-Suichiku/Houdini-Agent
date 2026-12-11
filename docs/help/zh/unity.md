# 让 Agent 连接 Unity 编辑器
<!-- related: unity-tasks, unity-safety, plugins -->

打开 Unity 开关后，Agent 可以像操作 Houdini 一样操作 Unity 编辑器。不用手动装任何东西：告诉 Agent 你要做什么，它会自己检查 Unity 的状态，打开工程并接入。

## 开始之前

| 项目 | 要求 |
|------|------|
| Unity | 2022.3 LTS 或更高版本（Unity 6 尚未实测）；通过 Unity Hub 安装的、在 Hub 里手动添加的和独立安装的编辑器都能识别 |
| Unity 账号 | Unity Hub 已登录并有有效许可证（个人版免费） |
| 插件 | 侧栏 **插件** 页里的 **Unity** 已启用 |

## 连接 Unity 编辑器

1. 直接在对话里告诉 Agent，例如「打开我那个 Unity 塔防工程」或「连上正在运行的 Unity」。
2. Agent 先检查 Unity 的状态，再按情况选择接入方式：

| 情况 | Agent 的做法 |
|------|------------|
| Unity 没开 | 从 Unity Hub 的最近工程里找到工程，用工程对应的 Unity 版本打开它，等编辑器加载完自动连上 |
| 工程已经开着并连上了 | 直接切到那个编辑器，不会再开第二份 |
| 工程开着但没连上 | 工程里还没有连接包：征得你同意后装上包，然后请你切回 Unity 窗口，Unity 会自动编译并连上 |
| 开着多个编辑器 | 告诉 Agent 要操作哪个工程，它会切到那个编辑器 |
| 需要新工程 | 用编辑器自带的模板（3D 内置管线、URP、HDRP 等）新建并打开 |

3. Agent 要打开工程或新建工程时，会先在对话里出一张卡片，例如「用 Unity 打开工程 TowerDefense？」或「新建并打开 Unity 工程 X？」，点「打开」才会执行。
4. 打开大工程或新工程第一次导入资产会比较久，Agent 会在工具卡片上显示进度（验证许可证、导入资产、编译脚本等），最多等 15 分钟。
5. 连上后就可以直接提要求，见 [Agent 能在 Unity 里做什么](help:unity-tasks)。

也可以自己打开：在 **插件** 页打开 Unity 的详情页，没有连接时会显示「打开 Unity」按钮，从 Unity Hub 最近的工程里选一个即可。

> [!NOTE]
> Agent 只用工程原本的 Unity 版本打开它。电脑上没有这个版本时，Agent 会请你在 Unity Hub 里安装；换别的版本打开会触发工程升级，要不要升级由你决定。

## 工程里会多一个包

Unity 的编辑器代码必须放在工程里，所以第一次打开某个工程时，Houdini Agent 会把一个只在编辑器里运行的小包复制到工程的 `Packages/com.houdiniagent.unity`（在 Unity 的 Package Manager 里显示为 Houdini Agent Bridge），编辑器通过它和本机的 Agent 通信。

- 这个包只在装了 Houdini Agent 的电脑上开端口，只监听本机。队友从版本库拉到这个工程，编辑器照常编译，不受影响。
- 包不进入构建出的游戏，也不改 `Packages/manifest.json`。
- Houdini Agent 更新了这个包时，Agent 会提示你，并在你同意后更新，Unity 会自动重新编译。

## 连不上时

| 现象 | 原因和办法 |
|------|-----------|
| 提示没有可用的许可证 | 打开 Unity Hub 登录 Unity 账号，在 Hub 的 偏好设置 › 许可证 里确认有有效许可证，再让 Agent 重试 |
| 工程进了安全模式 | 工程脚本有编译错误，连接包没有加载。在 Unity 里修好错误或退出安全模式 |
| 没找到 Unity 编辑器 | 用 Unity Hub 安装 Unity 2022.3 LTS 或更新版本 |
| 插件页显示「已打开，未连接」 | Unity 在运行，但工程里没有连接包或脚本有编译错误，让 Agent 检查一下即可 |

## Unity 显示「忙」

Unity 编译脚本、重载脚本域（改完 C# 脚本、进出 Play 模式时都会发生）或执行耗时操作时会显示为「忙」，这不是断开。Agent 的工具会等它完成再继续，最多等 3 分钟。

## 关闭 Unity

不用 Unity 的话可以停用：在 **插件** 页的 **您的插件** 里点 Unity 右侧的 ⋯ › **停用**。停用后 Agent 不再看到任何 Unity 工具和 Skill，也不会去连接 Unity，从下一条消息起生效，见 [插件](help:plugins)。已经装进工程的包不会被删除，没有 Agent 连接时它什么也不做。
