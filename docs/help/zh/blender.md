# 让 Agent 连接 Blender
<!-- related: blender-tasks, blender-safety, plugins -->

打开 Blender 开关后，Agent 可以像操作 Houdini 一样操作 Blender。不用手动装任何东西：告诉 Agent 你要做什么，它会自己检查 Blender 的状态，打开文件并接入。

## 开始之前

| 项目 | 要求 |
|------|------|
| Blender | 4.2 LTS 或更高版本，主要在 4.5 LTS 上验证过，5.x 也支持 |
| 插件 | 侧栏 **插件** 页里的 **Blender** 已启用（默认启用） |

## 连接 Blender

1. 直接在对话里告诉 Agent，例如「用 Blender 打开我的 castle.blend」或「连上正在运行的 Blender」。
2. Agent 先检查 Blender 的状态，再按情况选择接入方式：

| 情况 | Agent 的做法 |
|------|------------|
| Blender 没开 | 用电脑上装的最新的受支持版本打开 Blender，或打开 Blender 最近文件里的 .blend，等它启动完自动连上 |
| Blender 已经开着并连上了 | 直接在那个 Blender 里操作，不会再开第二份 |
| 开着多个 Blender | 告诉 Agent 要操作哪个文件，它会切到那个 Blender |

3. Agent 要启动 Blender 时，会先在对话里出一张卡片，例如「用 Blender 打开 castle.blend？」或「打开 Blender？」，点「打开」才会执行。
4. 连上后就可以直接提要求，见 [Agent 能在 Blender 里做什么](help:blender-tasks)。

也可以自己打开：在 **插件** 页打开 Blender 的详情页，没有连接时会显示「打开 Blender」按钮，从 Blender 最近打开过的 .blend 文件里选一个即可。

## 自动放进 Blender 的连接脚本

插件开着时，Houdini Agent 会把一个小脚本 `houdini_agent_bridge.py` 复制到本机每个 Blender 4.2 及以上版本用户配置的 `scripts/startup` 文件夹（Windows 上是 `%APPDATA%\Blender Foundation\Blender\<版本>\scripts\startup`）。Blender 每次启动都会自动加载它，通过它和本机的 Agent 通信。

- 脚本只监听本机（127.0.0.1，端口从 45600 起），只和这台电脑上的 Houdini Agent 通信。
- 用 `-b` 在后台模式运行的 Blender 不会加载它。
- 脚本自己不会改动任何场景，只执行 Agent 发来的操作。
- 脚本以 GPL-3.0-or-later 授权：调用 Blender Python API 的代码按 Blender 的许可要求必须这样授权。

> [!NOTE]
> 脚本放进去之前就已经开着的 Blender 不会加载它。把这个 Blender 里的文件保存好，关掉重开一次即可。

## 连不上时

| 现象 | 原因和办法 |
|------|-----------|
| 没找到 Blender | 安装 Blender 4.2 LTS 或更新版本。用的是免安装（便携）版时，把 `blender.exe` 的路径告诉 Agent |
| Blender 开着但没连上 | 这个 Blender 是在脚本放进去之前打开的，保存文件后重开一次 |
| 设置了环境变量 `BLENDER_USER_RESOURCES` | Blender 不从默认的用户配置文件夹读脚本，无法自动放入。请手动把 `houdini_agent_bridge.py` 复制到该目录下的 `scripts/startup` |

## Blender 显示「忙」

Blender 渲染或执行耗时的脚本时会显示为「忙」，这不是断开。Agent 的工具会等它完成再继续。

- Agent 执行的 Python 脚本默认最长运行 120 秒；按 **停止** 后，脚本会在执行到下一行时停下。
- 正在渲染的一帧不能被 **停止** 中途打断，会等这一帧渲染完。

## 关闭 Blender

不用 Blender 的话可以停用：在 **插件** 页的 **您的插件** 里点 Blender 右侧的 ⋯ › **停用**。停用后 Agent 不再看到任何 Blender 工具和 Skill，也不会去连接 Blender，从下一条消息起生效，见 [插件](help:plugins)。停用时，放进各个 Blender 版本里的连接脚本会一并删除。
