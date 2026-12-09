# 插件
<!-- related: skills, mcp-hooks, connect-houdini, unreal -->

插件是给 Agent 加能力的扩展包。一个插件可以带 Skills（工作流说明）、连接器（MCP 服务器，提供额外的工具）和钩子（在特定时刻运行的命令）。Houdini、Unreal Engine 和核心 Skills 也都是插件，随程序附带。

## 打开插件页

点侧栏的 **插件**，或按 `Ctrl+K` 打开命令面板，选「打开插件」。插件页占满主区域，点侧栏里任意一个对话就回到对话。

页面顶部：

| 控件 | 作用 |
|------|------|
| 搜索框 | 按名称、简介、提供方、类别搜索 |
| 全部 / 软件 / 连接器 / Skills | 只看某一类插件 |
| 筛选按钮 | 只看已安装、只看官方、有更新 |
| **添加** | 从 GitHub 添加、从本地文件夹添加、刷新目录 |

下面按分区排列：

- **您的插件**：已经装好的插件，包括内置的。右侧 ⋯ 菜单里可以启用、停用、更新、打开文件夹、卸载。
- **推荐**、**连接器**、**Skills 工作流**、**最新添加**：插件目录里还没装的条目。每个分区先显示几个，点 **显示全部** 看完整列表。

每张卡片显示图标、名称、一行简介、类型（软件、Skills、连接器、钩子）和提供方。名称旁的对勾表示来源是官方或已收录进目录。鼠标移到卡片上会出现 **+**，点一下开始安装。

## 插件详情

点卡片打开详情页：

- **概览**：插件的说明，以及它包含的内容：
  - **Skills**：每个 Skill 的名称和用途。点开能直接读 `SKILL.md`，未安装的插件会跳到 GitHub 上的原文。
  - **连接器**：要启动的 MCP 服务器和完整命令。
  - **钩子**：在什么时候运行什么命令，例如「在会话开始时运行命令」。
- **文件**：已安装插件目录里的所有文件，点文本文件可以查看。
- **右侧栏**：开发者（官方 / 目录收录 / 未收录）、安全与访问权限、源代码链接、类别、版本、许可证、上架时间。
- **相关插件**：同类别的其他插件。

Houdini、Unreal Engine 这类软件插件的详情页还会显示连接状态。软件没打开时，旁边有打开按钮：Houdini 会弹出版本选择，UE 会列出最近打开过的工程。

## 安装插件

插件有三种来源：

1. **插件目录**：在插件页点卡片上的 **+**，或在详情页点 **添加**。
2. **GitHub**：点 **添加 › 从 GitHub 添加…**，填 `owner/repo`、`owner/repo/子目录`、`owner/repo@标签`，或者直接贴仓库链接（包括 `.../tree/分支/子目录` 这种）。
3. **本地文件夹**：点 **添加 › 从本地文件夹添加…**，选插件所在的文件夹。

不管从哪里装，程序都会先把插件下载或复制到临时目录，再弹出确认框，写明：

- 来源、版本，以及这个插件是官方、已收录进目录，还是未收录。
- 包含几个 Skill。
- **它会在你的电脑上运行哪些命令**，包括每个连接器和钩子的完整命令行，以及要连接的网络服务。

确认后才会真正安装。点 **取消** 会丢掉下载的内容。

装好的插件存放在 `%LOCALAPPDATA%\HoudiniAgent\plugins\<插件 id>\`，从下一条消息起生效，不需要新建对话或重启。

> [!WARNING]
> 连接器和钩子会以你的身份运行命令。只安装你信任的插件，安装前看一遍确认框里列出的命令。

## 启用、停用、更新、卸载

在 **您的插件** 里点插件右侧的 ⋯，或在详情页右上角操作：

- **停用**：这个插件的 Skills、工具、连接器和钩子都不再给 Agent，文件保留在本机。再次启用即可恢复。
- **更新**（还没发现新版本时显示为「检查更新」）：从原来的来源重新获取，同样先弹确认框。从 GitHub 装的插件有新提交时，菜单里会直接显示「更新」。启停状态保持不变。
- **打开文件夹**：在资源管理器里打开插件目录。
- **卸载**：删除插件目录。内置插件不能卸载，只能停用；**核心 Skills** 也不能停用。

停用 Houdini 时，程序不再检测和连接 Houdini，已经开着的 Houdini 照常运行。软件插件没打开时，Agent 需要用到它会先在对话里问你，再去打开，见 [如何在执行前确认和撤销改动](help:confirm-undo)。

启停状态保存在 `%LOCALAPPDATA%\HoudiniAgent\plugins.json`。

## 第一次启动时选择软件

第一次打开程序时，首页会问「你主要用哪些软件？」。勾选你用的 Houdini、Unreal Engine，没勾的会被停用。都不用就点「都不用，直接开始」，照样可以聊天、处理文件、上网查资料、用 Meshy 生成 3D 模型。之后随时可以在插件页修改。

## 安全边界

- 只有随程序附带的内置插件可以带程序代码。从目录、GitHub 或本地文件夹装的插件只能带三样东西：Skills（纯文本）、连接器（独立进程）和钩子（命令）。
- 从 GitHub 安装时，程序会把分支或标签解析成一个具体的提交，然后按这个提交逐个下载文件。符号链接和子模块不会下载。插件不能超过 1000 个文件、50 MB，所有文件都必须落在插件目录里。
- 连接器的工具和外部 MCP 服务器的工具一样，开启 **每步操作需批准** 时需要你确认。
- 卸载只删除插件自己的目录。

## 自己做一个插件

插件就是一个文件夹，根目录放一份 `plugin.json`：

```json
{
  "id": "team-pipeline",
  "name": "团队流程",
  "name_en": "Team pipeline",
  "description": "我们的命名规范、导出检查和资产库查询。",
  "description_en": "Our naming rules, export checks and asset library lookup.",
  "version": "1.0.0",
  "author": {"name": "TD Team", "url": "https://example.com"},
  "license": "MIT",
  "repository": "https://github.com/your-org/team-pipeline",
  "categories": ["pipeline"],
  "icon": "icon.png",
  "skills": "skills",
  "mcpServers": {
    "assets": {"command": "uvx", "args": ["our-asset-mcp"]}
  },
  "hooks": {
    "PostToolUse": [{"matcher": "^write_file$", "command": "python \"${PLUGIN_ROOT}/hooks/check.py\""}]
  }
}
```

字段说明：

| 字段 | 说明 |
|------|------|
| `id` | 小写字母、数字、`.`、`-`、`_`，最长 64 个字符，安装后就是目录名 |
| `name` / `name_en`、`description` / `description_en` | 中英文的显示名和一行简介 |
| `overview` / `overview_en` | 详情页的长说明（Markdown），不写就显示 `README.md` |
| `version`、`license`、`author`、`homepage`、`repository` | 显示在详情页右侧栏 |
| `categories` | 类别，可用 `modeling`、`fx`、`rendering`、`animation`、`pipeline`、`game`、`ai3d`、`dev`、`web`、`data`、`productivity`、`design`，也可以写任意文字 |
| `icon` | 插件里的图片（png / svg / jpg / webp，不超过 256 KB），或 `lucide:图标名`，图标名可选 Box、Brush、Camera、Clock、Cloud、Code、Cpu、Database、Download、FileText、Film、Frame、Gamepad2、GitBranch、Globe、Image、Layers、ListTree、Mountain、Network、Orbit、Package、Palette、Plug、Puzzle、Shapes、Sparkles、Terminal、Wand2、Wrench；不写就显示名称首字母 |
| `skills` | Skill 文件夹所在目录，默认 `skills/`。每个 Skill 是一个带 `SKILL.md` 的子文件夹，格式见 [使用和添加 Skill](help:skills) |
| `mcpServers` | 连接器，格式与 `mcp_servers.json` 相同；也可以写成插件里某个 JSON 文件的路径，默认读 `.mcp.json` |
| `hooks` | 钩子，格式与 `hooks.json` 相同；也可以写成文件路径，默认读 `hooks/hooks.json` |

命令和路径里的 `${PLUGIN_ROOT}` 会换成插件所在目录，其他 `${变量名}` 取同名的环境变量。钩子命令在插件目录里运行。连接器和钩子的写法见 [接入外部 MCP 服务器与 hooks](help:mcp-hooks)。

### 和 Claude Code 插件兼容

带 `.claude-plugin/plugin.json` 的 Claude Code 插件仓库可以直接添加。`skills/`、`.mcp.json`、`hooks/hooks.json` 都能识别，`${CLAUDE_PLUGIN_ROOT}` 同样会被替换。钩子只支持上面表格里列出的五种事件，其他事件会被忽略；Claude Code 的斜杠命令和子代理不会加载。

没有 `plugin.json` 的文件夹或仓库也能添加：

- 根目录有 `SKILL.md`：当作单个 Skill 安装。
- 有 `skills/` 目录，或者第一层子文件夹里有 `SKILL.md`：当作一组 Skills 安装。
- 只有 `.mcp.json`：当作连接器安装。

### 收录进插件目录

插件目录就是公开仓库里的 [`houdini_agent/plugins/catalog.json`](https://github.com/Kazama-Suichiku/Houdini-Agent/blob/main/houdini_agent/plugins/catalog.json)。程序在后台每天刷新一次，也可以点 **添加 › 刷新目录** 立即刷新。想让自己的插件出现在目录里，往这个文件提交一个 PR 即可。
