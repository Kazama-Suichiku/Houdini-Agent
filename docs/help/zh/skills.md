# 使用和添加 Skill
<!-- related: plugins, instructions, mcp-hooks -->

Skill 是一份写好的工作流说明，Agent 在做相关任务时会先读它，再按里面的步骤和参数动手。程序自带几十个 Skill，你也可以添加自己团队的。

## Skill 是什么

每个 Skill 是一个文件夹，里面有一份 `SKILL.md`：开头写明名字和「做什么、什么时候用」，正文是步骤、关键节点、参数和注意事项，还可以附带参考文件。内置的 Houdini 插件带的 Skill 覆盖 SOP 建模、属性、VEX、Vellum、Pyro、RBD、FLIP、地形、KineFX、Solaris、TOPs、SideFX Labs 等领域，核心 Skills 插件管 Meshy 生成和 Agent 自身的运行，Unreal 插件另带一组 UE Skill，Unity 插件另带一组 Unity Skill。还可以在 [插件](help:plugins) 页安装别人做好的 Skill 包。

Agent 平时只看到每个 Skill 的名字和一句描述，需要时才读取全文，所以 Skill 再多也不会占满上下文。你不用手动启用：提到相关任务时它会自己去读。

## 查看可用的 Skill

1. 点侧栏左下角的账号按钮，选择 **Skills**；或打开 **设置**（`Ctrl+,`），在 **扩展** 下点 **Skills**。
2. 列表显示每个 Skill 的名字、描述和资源文件数量。插件自带的 Skill 带有 **插件** 标记。
3. 用右上的 **筛选** 框按名字或描述搜索。

## 在对话里点名使用 Skill

在输入框输入 `/`，补全列表里除了斜杠命令，还会列出 Skill。选中后接着写要求，例如：

```text
/vellum 做一面被风吹动的旗子
```

只输入 Skill 名直接发送时，Agent 会按这个 Skill 的流程来做。

## 把做好的流程存成 Skill

完成一套可复用的流程后，直接说「把刚才的做法存成 Skill」。Agent 会写一份新的 Skill，保存在 `%LOCALAPPDATA%\HoudiniAgent\skills\<名字>\SKILL.md`。开启了 **每步操作需批准** 时，会先请你确认。

- 新 Skill 在当前对话里马上可以用；之后新建的对话会把它列进可用清单。
- 和插件带的 Skill 同名时以插件的为准；Agent 只能修改你自己的 Skill，不能改插件带的。

## 自己添加 Skill

有两种放法：

- **放进用户 Skill 文件夹**：把 Skill 文件夹（含 `SKILL.md`）放进 `%LOCALAPPDATA%\HoudiniAgent\skills\`。在账号菜单 **开发者 › 打开日志目录** 可以打开 `HoudiniAgent` 文件夹。
- **指定一个已有的文件夹**（比如团队共享盘）：打开 **设置 › Skills**，在 **用户 Skill 目录** 里点 **浏览…** 选中它，再点 **应用**。会立即重新载入，并提示载入了几个 Skill。清空输入框再点 **应用** 即可取消。

手写 Skill 时注意：

| 要求 | 说明 |
|------|------|
| 文件夹名 | 与 `SKILL.md` 里的 `name` 相同，只用小写字母、数字和连字符，不超过 64 个字符 |
| `description` | 必填，不超过 1024 个字符；写清做什么、什么时候用 |
| Houdini 版本 | 可在 `metadata` 里写 `version_houdini`，只在对应版本下加载 |

格式不对的 Skill 会被跳过。改完文件后，在账号菜单点 **开发者 › 重新加载配置** 即可重新读取，不用重启。
