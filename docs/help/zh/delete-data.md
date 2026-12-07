# 如何删除本机数据与卸载
<!-- related: data-storage, telemetry, sessions, memory -->

你可以只删除某些对话或记忆，也可以卸载 Houdini Agent 并清除它在电脑上留下的全部数据。

## 删除单个对话或记忆

- **对话**：在侧栏对话上点 **更多** › **删除**，确认后删除，无法恢复。命令行版用 `/delete`。
- **记忆**：在 **设置 › 记忆** 的「全局」或「项目」页，点某条记忆的「删除」。
- **说明文件**：直接删除对应的 `HOUDINI_AGENT.md`，见 [用 HOUDINI_AGENT.md 写项目规则](help:instructions)。

## 退出账号

- **订阅账号**：设置 › 订阅 › 「管理账号」›「退出登录」。
- **Meshy 账号**：设置 › 模型与供应商 › 「3D 生成」，展开 Meshy 那一行，点「退出」。

## 卸载程序

1. 关闭 Houdini Agent。
2. 在 Windows **设置 › 应用** 里找到 **Houdini Agent** 并卸载；或在开始菜单里运行「Uninstall Houdini Agent」。

> [!IMPORTANT]
> 卸载只移除程序文件。你的对话、记忆、日志和程序运行后产生的配置都会留在电脑上，方便以后重新安装时继续使用。想彻底清除，继续下面的步骤。

## 彻底清除本机数据

卸载后，手动删除这些文件夹和文件：

| 内容 | 位置 |
|------|------|
| 对话、记忆、Skill、日志、订阅登录凭据 | `%LOCALAPPDATA%\HoudiniAgent` |
| 程序设置（含 API Key） | 安装目录（默认 `%LOCALAPPDATA%\Programs\Houdini Agent`）里剩下的文件 |
| 匿名安装 ID | `%APPDATA%\HoudiniAgent` |
| Houdini 的连接组件配置 | 每个 Houdini 版本用户偏好目录下的 `packages\HoudiniAgent.json`（例如 `文档\houdini20.5\packages\`） |
| 项目说明文件 | 你自己放在项目里的 `HOUDINI_AGENT.md`、`.houdini_agent\` |

> [!WARNING]
> 删除后无法恢复。删除前确认里面没有你想保留的记忆、Skill 或对话导出。

使用 Unreal 插件、并让 Agent 把连接组件加进了 `UE_PYTHONPATH` 环境变量时，还要在 Windows 的「编辑账户的环境变量」里删掉对应的那一项。

命令行版在 Linux 上的数据在 `~/.local/share/HoudiniAgent`，删除这个文件夹和解压出的 `HoudiniAgent-CLI/` 目录，以及 `~/.local/bin/hagent` 链接即可。
