<p align="center">
  <img src="assets/brand/mark-color.svg" width="84" alt="Houdini Agent">
</p>

<h1 align="center">Houdini Agent</h1>

<p align="center"><b>在 SideFX Houdini 和 Unreal Engine 里干活的 AI Agent。</b><br>描述你想要的场景，它来搭节点网络、写 VEX、渲染，看过结果再把不对的地方改好。</p>

<p align="center">
  <a href="https://github.com/Kazama-Suichiku/Houdini-Agent/releases/latest"><img alt="release" src="https://img.shields.io/github/v/release/Kazama-Suichiku/Houdini-Agent?color=E85D3A&label=release"></a> <a href="https://github.com/Kazama-Suichiku/Houdini-Agent/releases"><img alt="downloads" src="https://img.shields.io/github/downloads/Kazama-Suichiku/Houdini-Agent/total?color=E85D3A"></a> <a href="https://github.com/Kazama-Suichiku/Houdini-Agent/stargazers"><img alt="stars" src="https://img.shields.io/github/stars/Kazama-Suichiku/Houdini-Agent?style=flat&color=E85D3A"></a> <img alt="Houdini 19.5+" src="https://img.shields.io/badge/Houdini-19.5%2B-FF4713"> <img alt="Unreal Engine 5.5+" src="https://img.shields.io/badge/Unreal_Engine-5.5%2B-313131"> <img alt="Windows 10/11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4"> <img alt="MIT" src="https://img.shields.io/badge/license-MIT-555">
</p>

<p align="center"><a href="https://houdini-agent.com"><b>官网</b></a> · <a href="https://github.com/Kazama-Suichiku/Houdini-Agent/releases/latest"><b>下载</b></a> · <a href="https://houdini-agent.com/community/"><b>社区</b></a> · <a href="#快速开始"><b>快速开始</b></a> · <a href="README.md"><b>English</b></a></p>

<p align="center">
  <img src="docs/readme/build.webp" width="920" alt="Houdini Agent building a valley scene">
  <br><sub>一句话需求，搭出四阶段的山谷场景：地形、道路、村庄、水系、电线和森林，全程在运行中的 Houdini 里搭建并自检。</sub>
</p>

## 实际效果

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/readme/plan.webp" alt="先规划再动手">
      <p><b>先规划再动手</b><br>Plan 模式先问清需求，列出阶段和步骤，你确认后再执行。</p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/readme/meshy.webp" alt="生成 3D 资产">
      <p><b>生成 3D 资产</b><br>用 Meshy 出概念图、图生 3D、重贴图、绑骨和动画，再导入场景。</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top" colspan="2">
      <img src="docs/readme/network.webp" alt="看得懂的节点网络">
      <p><b>看得懂的节点网络</b><br>每个阶段都有名字、分好组，输出按图层拆开，可以逐层查看。</p>
    </td>
  </tr>
</table>

<p align="center"><img src="docs/readme/cam_overview.jpg" width="24%" alt=""> <img src="docs/readme/cam_falls.jpg" width="24%" alt=""> <img src="docs/readme/cam_village.jpg" width="24%" alt=""> <img src="docs/readme/cam_power.jpg" width="24%" alt=""><br><sub>上面演示中那个场景的渲染图</sub></p>

## 为什么用 Houdini Agent

<table>
  <tr>
    <td width="33%" valign="top"><b>真正的节点网络</b><br>创建、连接、修改节点，写 VEX 和 Python，保存 HDA。每次改动都能保留或撤销。</td>
    <td width="33%" valign="top"><b>Unreal Engine 插件</b><br>操作运行中的 UE 编辑器：地形、PCG、World Partition、Sequencer、蓝图、Niagara。</td>
    <td width="33%" valign="top"><b>自己检查结果</b><br>截取视口、读取报错和 cook 耗时，有问题先修好再汇报。</td>
  </tr>
  <tr>
    <td width="33%" valign="top"><b>场景面板</b><br>用通俗的滑块和预设绑定参数，不会 Houdini 的人也能调整结果。</td>
    <td width="33%" valign="top"><b>40 多个内置 Skill</b><br>地形、散布、FLIP、RBD、Karma、USD 等，全部按 Houdini 21 核对过。</td>
    <td width="33%" valign="top"><b>模型随你选</b><br>Claude、GPT、Gemini、DeepSeek 等，可以用 API Key，也可以登录订阅账号。</td>
  </tr>
</table>

## 工作方式

```mermaid
flowchart LR
  U["你"] -->|"描述任务"| A["Houdini Agent<br/>桌面程序"]
  A <-->|"工具调用"| M["AI 模型<br/>Claude · GPT · Gemini · DeepSeek"]
  A <-->|"本机 Bridge"| H["Houdini 19.5+<br/>可连多个"]
  A <-->|"插件"| E["Unreal 编辑器 5.5+"]
  A -->|"资产"| Y["Meshy AI"]
```

## 简介

面向 SideFX Houdini 的 AI Agent，并通过插件扩展到其他 3D 软件，第一个是 **Unreal Engine**。Houdini Agent 是一个独立桌面程序（Qt 外壳 + QtWebEngine 中的 Web 前端，布局参照 Claude 桌面端），通过本机 TCP **Bridge** 连接一个或多个正在运行的 Houdini，并以自主工具调用循环操作场景：读取和搭建节点网络、编写 VEX Wrangle、执行 Python 与 Shell 命令、后台渲染 ROP、读写文件、联网搜索与查询内置 Houdini 文档、规划复杂任务、把调研工作委派给子代理、用 **Meshy AI** 生成并导入 3D 资产，并跨会话记住用户偏好。

无需改代码即可扩展：Agent Skills（`SKILL.md` 文件夹）、说明文件（`HOUDINI_AGENT.md`）、文件式记忆、`hooks.json` 命令钩子和外部 MCP 服务器。

## 3.0 新内容

3.0 是改为独立程序以来改动最大的版本。主要内容：

- **Unreal Engine** — 第一个插件：Agent 像操作 Houdini 一样操作正在运行的 Unreal 编辑器（actor、资产、关卡、导入、截图、在编辑器里执行 Python 并可撤销）。13 个 UE skill 覆盖地形、PCG、World Partition、Geometry Script、灯光、Sequencer、蓝图、动画和 Niagara，每条做法都在真实的 UE 5.5 和 5.7 编辑器里验证过。一个小型 C++ 辅助插件（只加载到 Agent 打开的那个编辑器）补上 UE Python 做不到的操作：地形与绘制层、地形样条、Level Instance、蓝图图表节点、动画蓝图状态机、Niagara 发射器和模块、帧统计。详见 [Unreal Engine](#unreal-engine插件-unreal)。
- **插件** — 其他软件通过插件（`houdini_agent/plugins/<id>/`）接入，带自己的工具和 skill，在 设置 › 插件 里开关；插件的工具用到时才加载。
- **新界面** — 参照 Claude 桌面端布局的 Web 前端取代 QML 界面：每条回复的思考与工具调用合在一条可折叠的时间线里；Agent 工作时也能发消息（下一步读到，或排队）；停止立即生效；上下文构成对齐 Claude Code 的 `/context`；压缩在对话里显示为一行状态；后台更新后「重启以更新」。
- **Agent 核心对齐 Claude Code** — 上下文压缩重做，保住提示缓存（摘要包含当前这一轮，长任务能接着做）；文件、Shell 和后台任务工具；只读与通用子代理；`tool_search` 按需加载工具；通过 Claude 订阅联网搜索；用推理强度取代「思考」开关；输出截断续写与回合结束检查；Python 与 Shell 共用一张权限规则表；`hooks.json`；外部 MCP 服务器。
- **记忆与说明文件** — `HOUDINI_AGENT.md` 说明文件和文件式自动记忆取代旧的数据库记忆。
- **Skill** — 按 Agent Skills 标准（`SKILL.md` 文件夹）重建：40 个内置 skill，其中 12 个是新的，写到的节点、参数、HOM 和 VEX 名字都对照 Houdini 21 核对过。
- **操作 Houdini** — 节点代码像文件一样读和改（`read_node_code` / `edit_node_code`）；每次 `execute_python` 是一个撤销步骤，出错整体回滚；停止会真正中断 Houdini（正在跑的 Python、TOP cook）；长时间 cook 显示为忙而不是断开；改场景前自动存检查点；每个 .hip 的任务台账让长任务不迷路；ROP 在后台 hython 进程里渲染。
- **Meshy** — 14 个由 Agent 驱动的工具（概念图、单图 / 多视图转 3D、重新贴图、重拓扑、绑定、预设动画、导入导出）；出图可用 Meshy，也可用 ChatGPT 订阅的 GPT Image 模型。
- **移除** — QML 界面、规则模块、模板库、带逐个工具开关的 Python 插件 / 钩子系统、Houdini 内嵌面板、数据库记忆和「思考」开关。

## 核心特性

### Agent 循环与模式

模型接收请求后调用工具、检查结果、继续迭代，直到任务完成。输入框里的模式选择器提供：

- **Agent** — 完整工具集：创建、修改、连接、删除节点，设置参数，执行 Python/Shell，写文件，渲染，生成并导入资产，保存场景。
- **Ask** — 只读。模型只拿到只读工具（场景查询、文档、联网、读文件、Skill、记忆检索、只读子代理），最多 15 轮迭代。
- **Plan** — 先用只读工具加 `ask_question`（带选项的澄清提问）和 `create_plan`（阶段、步骤、依赖、风险和 DAG 图）做规划。计划以卡片呈现，可编辑、按指令修订、确认或驳回；确认后用完整工具集加 `update_plan_step` 执行，步骤状态实时更新。

```
用户请求 → 模型 → 工具调用 → 结果 → 更多工具调用 → … → 最终回复
```

- **流式输出** — 思考与回答实时显示；一次回复的所有思考步骤合并在一张可折叠卡片里。
- **思考与强度** — 模型都自带思考，思考过程始终显示在回复的过程组里。模型选择器上在模型名旁显示**思考强度**（「模型 · 中」）：订阅渠道，以及经 Anthropic 协议调用的 Claude 模型（自适应思考 + `output_config.effort`，按模型支持提供 低 / 中 / 高 / 超高 / 最高；Opus 5.5 与 Haiku 5.5 默认「中」，其余默认「高」）。强度越高思考越充分，但更慢、更耗额度。
- **运行中发消息** — `Enter` 发送，Agent 在下一步读到：消息先停在对话末尾（可收回；按一次停止 / `Esc` 也会先把它收回输入框），读到后固定在读到它的位置。`Ctrl+Enter` 排到之后，显示在输入框上方的托盘里（可拖动排序、编辑、立即发送、移出），本轮结束后逐条发送；按停止后保留在队列里，不会自动发送。
- **把一轮做完** — 回复被输出 token 上限截断时不会结束本轮，而是注入一条说明截断位置的续写消息；截在工具调用参数中间的那次调用直接丢弃、绝不执行（最多恢复 3 次）。模型结束本轮时，若计划步骤或 Todo 仍未完成，或回复只是宣布下一步却既没行动也没提问，会被提醒继续或向用户提问（每轮最多提醒 2 次）。`hooks.json` 的 `Stop` 钩子也可以让本轮继续。
- **停止** — 点停止按钮或按 `Esc`（窗口任意位置）立即停止，模型还在思考或工具正在执行时也一样。已经写出的内容保留；执行中被打断的工具标为「已停止」（Houdini 会自行把这次调用跑完，可能已部分生效），待确认的操作显示「已停止，未执行」，回复末尾显示「你停止了回复」。模型会以 Claude Code 的原话得知自己被打断，下一条消息从这里接着来，而不是继续原来的计划。
- 在回复中实时显示的 **Todo 清单**（`add_todo` / `update_todo`）。
- **消息操作** — 复制为 Markdown、编辑后重发、重新生成、继续、评分、从任意消息分叉，以及回退到某条消息（可选同时撤销其后的场景改动）。
- **多会话** — 侧边栏支持搜索、置顶、重命名、分叉、导出和删除；会话保存到磁盘，启动时恢复。

### 支持的 AI 提供商

| 提供商 | 模型（内置清单） | 说明 |
|--------|------------------|------|
| **DeepSeek** | `deepseek-v4-flash`、`deepseek-v4-pro`、`deepseek-v4-flash-vision-exp` | Key：`DEEPSEEK_API_KEY` |
| **OpenAI** | `gpt-5.6-sol`、`gpt-5.6-terra`、`gpt-5.6-luna`、`gpt-5.5` | Key：`OPENAI_API_KEY` |
| **OpenRouter** | 精选 16 个：Claude Opus/Sonnet/Haiku 5.5、Fable 5.1、Opus 5、GPT-6.1 Sol、GPT-6 Astra/Luna、GPT-5.6 Sol、Gemini 4 Argon、Gemini 3.8 Flash、DeepSeek V4.1 Flash / V4 Pro、Grok 4.7、Kimi K3、MiniMax M3 | Key：`OPENROUTER_API_KEY` |
| **ChatGPT 订阅** | GPT-6.2 / 6.1 / 6 / 5.6 / 5.5 系列（Codex） | 用 ChatGPT 账号登录，无需 API Key |
| **Claude 订阅** | Claude Opus / Fable / Sonnet / Haiku 系列 | 用 Claude 账号登录。Anthropic 不允许第三方产品使用 Claude 订阅；界面会提示这一点，账号可能被拒绝或限制 |
| **Google 反重力** | Gemini 4 / 3.8 / 3 系列及 Claude 模型 | 用 Google 账号登录 |
| **自定义** | 任意 | 可添加多个自定义供应商，每个包含 Base URL、API Key、OpenAI 兼容或 Anthropic Messages 协议，以及自己的模型列表（每个模型可设上下文大小和是否支持视觉）。Duojie 中转（一个 Key 使用 Claude / GPT / Grok）作为预置的自定义供应商提供，可编辑或删除 |

- **订阅** 通过本机 [CLIProxyAPI](https://github.com/router-for-me/CLIProxyAPI) 进程实现：程序自动下载（校验 sha256）、配置并托管在 `%LOCALAPPDATA%\HoudiniAgent\cpa\` 下。它只监听 `127.0.0.1` 并使用随机客户端 Key；OAuth 凭据只保存在本机。
- **模型目录刷新** — OpenRouter、OpenAI、DeepSeek 的模型列表从各自 `/v1/models` 拉取（只保留对话模型，缓存 6 小时；启动时若过期会后台静默刷新，也可在 设置 › 模型与 Provider 中手动刷新）。订阅模型列表从本机代理同步。没有网络或 Key 时使用内置清单。
- API Key 读取上表中的环境变量（每个也接受带 `DCC_AI_` 前缀的名字），或在 设置 › 模型与 Provider 中填写，保存到 `config/houdini_ai.ini`。

### 视觉与图片

- 用 `+` 按钮、`Ctrl+V` 或拖拽给消息附加图片；缩略图显示在对话中。
- 图片只发给支持视觉的模型；其他模型只发送文字并给出提示（附加的图片仍可供 Meshy 图生图使用）。
- `capture_viewport`、`capture_houdini_window` 和 `read_image` 返回模型能直接看的图片；不支持视觉的模型不提供 `capture_viewport`。

### 桌面界面

- **布局** — 可折叠的会话侧边栏、对话列、带模型 / 实例切换的顶栏、场景上下文条，以及可选的右侧面板：**检查器**（Houdini 实例、.hip、上下文用量、连接器、后台任务）和**场景面板**（见下条）。
- **场景面板** — 用户操控场景的主要方式，面向不懂 Houdini 的用户：用大白话命名的滑块、开关、下拉、颜色、向量和按钮，绑定到节点 / HDA 参数，按用途分组，带预设。面板存在 .hip 里（`/obj` 的 user data），跟着场景走；侧边栏显示当前 .hip 的面板。拖动控件即修改 Houdini 里的参数（一步撤销），在 Houdini 里改了参数，面板也会同步。节点或参数没了，对应控件变灰并标出原因，其余照常可用。Agent 搭好可调的设置后按 `scene-panel` skill 建面板；每轮都会知道场景里有哪些面板、哪些绑定失效，并保持同步（`rename_node` 自动改写绑定）；改了面板覆盖的节点却没更新面板时，回合结束前会被提醒。
- **场景反馈** — 工具调用显示为紧凑的行；节点操作列出创建 / 删除 / 修改的节点并提供 **保留 / 撤销**，参数修改显示旧值 → 新值，回复中的节点路径可点击并在 Houdini 中选中该节点。
- **确认卡片** — 确认模式下，需确认的工具会弹出卡片：**允许一次 / 本会话始终允许 / 拒绝**。
- **命令面板**（`Ctrl+K`）— 模糊搜索命令、会话、模型、项目和场景节点。
- **快捷窗口**（Windows）— `Ctrl+Shift+Space` 在 Houdini 上方唤出悬浮输入条；程序还有系统托盘图标和桌面通知。
- **起手式** — 空对话页提供几条 Meshy 与 Houdini 起手提示词，点一下填进输入框。
- **项目** — 把项目绑定到 .hip 所在目录并配置专属说明；设置、项目和值班任务可导出 / 导入为不含密钥的 JSON 包。
- **值班任务** — 定期运行提示词、检查 Houdini 连接或 Meshy 后台任务，并发出桌面通知。
- **上下文弹窗** — 显示已用 / 上限 token、按类别的占用明细、离自动压缩还剩多少（不足 30K 时显示「即将自动压缩」），以及「压缩会话」按钮。压缩（自动或手动）在对话里显示为一行状态：「正在压缩…」→「已压缩会话 · 节省 N tokens」，失败时显示「压缩失败」和下一步怎么做。
- **设置** — 常规（语言、长期记忆、默认生图模型）、外观与字号（四种主题含浅色「日光」、强调色、字体风格、密度、字号）、会话（删除确认、确认模式）、模型与 Provider、Skills、记忆、关于（版本、检查更新、后台自动静默更新）。
- **Meshy 资产库** — 侧边面板列出你的 Meshy 生成历史（带缩略图），一键导入 Houdini，并显示账户与剩余 credits。
- **双语** — 中文 / English 界面（设置 › 常规）。英文界面下 Agent 用英文回复，否则跟随用户使用的语言。

## 工具

97 个内置工具，另有外部 MCP 服务器的工具。低频工具（下表标 ◇ 的：NetworkBox、节点位置读取、性能分析、跨实例工具、`find_nodes_by_param`、全部 Meshy 工具和全部外部 MCP 工具）采用**延迟加载**：模型只在 `tool_search` 的说明里看到它们的名字，需要时再加载完整定义（`select:a,b` 或关键词搜索）。Ask / Plan 模式下 `tool_search` 只加载只读工具。

### 节点操作

| 工具 | 说明 |
|------|------|
| `create_wrangle_node` | 创建带 VEX 代码的 Wrangle 节点（attrib/point/primitive/volume/vertex；运行模式） |
| `create_node` | 按类型名创建单个节点，可带初始参数 |
| `create_nodes_batch` | 一次创建多个节点及其连接 |
| `connect_nodes` | 连接两个节点（指定输入端口） |
| `delete_node` | 删除节点 |
| `copy_node` | 复制节点到同一或其他网络 |
| `set_node_parameter` | 设置单个参数（参数名错误时报错会列出相似 / 可用参数名） |
| `batch_set_parameters` | 在多个节点上设置同一参数 |
| `set_display_flag` | 设置显示 / 渲染标志 |
| `set_node_flags` | 批量设置 bypass / template / display / render / lock / selectable 标志 |
| `rename_node` | 重命名节点 |
| `set_parm_expression` | 给参数设置 HScript 或 Python 表达式 |
| `set_keyframes` | 给参数打关键帧（帧、值、可选斜率） |
| `read_node_code` | 原样读取节点代码（Wrangle 的 VEX、Python SOP），带行号 |
| `edit_node_code` | 精确替换节点代码中的一段；必须先读，`old_string` 匹配不上时给出原文行，锁定 HDA 内的节点需 `allow_hda_edit` |
| `save_hip` | 保存当前 .hip（可另存到新路径） |
| `undo_redo` | 撤销或重做 |
| `save_as_hda` | 把 subnet（或先折叠成 subnet 的一组节点）保存为 HDA |

### 查询与检查

| 工具 | 说明 |
|------|------|
| `get_network_structure` | 网络拓扑；NetworkBox 折叠为概览，`box_name` 可钻入某个 box |
| `get_node_parameters` | 节点状态、标志、错误、连接及全部参数（名称、类型、默认值、当前值、菜单项），分页 |
| `get_geometry_info` | SOP 输出的点 / 顶点 / 图元数、包围盒、属性、分组及属性取样值 |
| `list_children` | 列出子节点及标志（可递归） |
| `read_selection` | 当前选中节点的详情 |
| `search_node_types` | 按关键词搜索节点类型 |
| `find_nodes_by_param` ◇ | 按参数值查找节点 |
| `get_node_inputs` | 输入端口含义（预缓存 210+ 常用节点） |
| `check_errors` | Cook 错误与警告 |
| `verify_and_summarize` | 检查孤立 / 报错节点、连接和显示标志，并总结网络 |
| `capture_viewport` | 视口截图回传给模型（最高 1920×1080），可选保存到文件 |
| `capture_houdini_window` | 截取主窗口或某个面板（网络编辑器、参数面板、场景视图、渲染视图） |

### 网络整理与性能分析

| 工具 | 说明 |
|------|------|
| `layout_nodes` | 自动布局（`auto` / `grid` / `columns`） |
| `get_node_positions` ◇ | 节点位置 |
| `collapse_into_subnet` | 把同一网络里的一组节点收进命名的 subnet（连线和显示标志自动保留） |
| `list_network_boxes` ◇ | 列出 NetworkBox 及其内容 |
| `perf_start_profile` ◇ | 启动 `hou.perfMon` 性能分析，可强制 cook 某个节点 |
| `perf_stop_and_report` ◇ | 停止分析并按节点报告 cook 时间 / 内存 |

### 代码、Shell 与渲染

| 工具 | 说明 |
|------|------|
| `execute_python` | 在 Houdini 中执行带 `hou` 的 Python；长输出分页。每次调用是一个撤销组；中途报错会整体回滚，报错指出出错的那一行 |
| `execute_shell` | 在程序进程（不在 Houdini 内）执行 Shell 命令，`PATH` 已含 `$HFS/bin` 并设置 `HIP` / `HIPFILE`；前台最多等 `timeout`（默认 120 秒、最长 600 秒），到时还没结束就转为后台继续跑，不会被杀掉；`run_in_background` 直接后台启动。后台任务完成后自动通知 Agent |
| `run_rop` | 基于场景快照在独立 hython 进程中渲染 / 写出 ROP 或缓存节点，Houdini 不会卡住；默认后台运行 |
| `get_background_job` | 后台任务的状态和输出尾部 |
| `stop_background_job` | 终止后台任务及其进程树 |

后台任务完成时会自动通知 Agent。

### 文件

| 工具 | 说明 |
|------|------|
| `read_file` | 带行号读取文本文件（分页） |
| `read_image` | 查看本地图片（EXR / HDR 自动转为 PNG） |
| `list_directory` | 列出目录 |
| `glob_files` | 按通配模式查找文件，按修改时间倒序 |
| `grep_files` | 用正则搜索文件内容 |
| `write_file` | 新建或覆盖文本文件（已有文件必须先读过） |
| `edit_file` | 精确字符串替换；保留原文件编码和换行风格 |

系统目录、Houdini 安装目录、本程序安装目录以及二进制场景文件（`.hip`、`.hda` 等）拒绝写入。

### 联网与文档

| 工具 | 说明 |
|------|------|
| `web_search` | 联网搜索。已登录 Claude 订阅时，单独发一个 Haiku 小请求经订阅调用 Anthropic 服务端搜索，返回带出处的摘要与来源（计入订阅额度）；未登录或失败时抓取 Brave，再回退 DuckDuckGo。缓存 5 分钟 |
| `fetch_webpage` | 抓取网页正文，按行分页 |
| `search_local_doc` | 按名字或英文描述检索节点 / VEX / HOM 文档和知识库，按相关度排序（APEX 节点只在明确要找时出现） |
| `get_houdini_node_doc` | 节点帮助（本地帮助服务器 → SideFX 在线文档 → 节点类型信息），分页 |

### Skill、子代理与记忆

| 工具 | 说明 |
|------|------|
| `run_skill` | 加载某个 Skill 的指令或其中一个参考文件 |
| `list_skills` | 列出 Skill 及其描述和资源 |
| `create_skill` / `update_skill` | 把可复用工作流保存为用户 Skill / 更新用户 Skill |
| `run_subagent` | 把一项自包含任务交给子代理，只拿回它的报告（可在后台运行） |
| `save_memory` / `forget_memory` / `search_memory` | 新建/更新、删除和检索记忆文件 |

### 场景检查点

| 工具 | 说明 |
|------|------|
| `list_checkpoints` | 当前 .hip 的自动场景快照 |
| `restore_checkpoint` | 把场景回滚到某个检查点（先保存当前状态） |

每轮第一个修改场景的工具执行前，程序会保存一份整场景快照，不改变你正在使用的文件名；每个场景保留最近 20 个。回滚后的场景要等你自己保存才会落盘。

### 定时任务

| 工具 | 说明 |
|------|------|
| `schedule_task` | 每 N 分钟（≥ 5）、每天定时或一次性地把提示词发给 Agent |
| `list_scheduled_tasks` / `cancel_scheduled_task` | 列出 / 删除定时任务 |

定时任务在程序打开期间运行；程序关闭期间错过的运行，会在下次启动时补发一次。

### Houdini 连接与多实例（独立程序）

| 工具 | 说明 |
|------|------|
| `check_houdini_connection` | 诊断 Bridge（进程、端口、集成包安装、日志）并给出修复建议 |
| `repair_houdini_connection` | `reconnect`、`reinstall_package`，或 `launch_houdini` 并等待 Bridge 就绪 |
| `list_houdini_instances` | Bridge 上所有正在运行的 Houdini 实例（端口、PID、版本、.hip、当前网络） |
| `switch_houdini_instance` | 切换场景工具指向的实例 |
| `run_in_houdini_instance` ◇ | 在指定实例上执行一个场景工具 |
| `transfer_nodes_between_instances` ◇ | 在两个实例间复制节点，支持跨 Houdini 版本 |
| `close_houdini_instance` ◇ | 关闭一个实例，默认先保存 |

### 场景面板

| 工具 | 说明 |
|------|------|
| `list_scene_panels` | 当前 .hip 的面板，含控件数与失效绑定 |
| `get_scene_panel` | 面板定义，以及每个控件的绑定状态、类型、范围和当前值 |
| `save_scene_panel` | 新建或替换面板；有控件的节点或参数不存在时拒绝保存 |
| `delete_scene_panel` | 删除面板 |

### 计划与任务

| 工具 | 说明 |
|------|------|
| `add_todo` / `update_todo` | 显示在回复中的 Todo 清单 |
| `ask_question` | 带选项的澄清提问（Plan 模式） |
| `create_plan` | 结构化计划卡片（Plan 模式） |
| `update_plan_step` | 计划执行中更新步骤状态与结果 |

### 外部 MCP 与工具加载

| 工具 | 说明 |
|------|------|
| `list_mcp_servers` | 已配置的 MCP 服务器、连接状态、工具数、错误以及添加方法 |
| `mcp__<server>__<tool>` ◇ | 已连接 MCP 服务器的工具 |
| `tool_search` | 加载延迟工具 |

### 3D 生成（Meshy）

`houdini_agent/meshy/` 包封装了 [Meshy](https://meshy.ai) API。API 调用在程序的后台线程执行；下载的 GLB / FBX 和 PBR 贴图存到 `cache/meshy/`，导入在 Houdini 主线程执行。用 `MESHY_API_KEY` 或在 Meshy 资产库面板中设置 Key。生成类工具不经过确认步骤，结果里会写明消耗的 credits。

| 工具 | 说明 |
|------|------|
| `meshy_text_to_image` ◇ | 由文字并行生成概念图 / 参考图（多个提示词或同词变体）；图片回传给模型自行评估 |
| `meshy_image_to_image` ◇ | 编辑 / 改风格参考图（未指定图片时使用用户最近附加的图） |
| `meshy_image_to_3d` ◇ | 图片 → 带贴图的 3D 模型（质量、拓扑、面数、贴图和姿势选项；最多 4 个变体） |
| `meshy_multi_image_to_3d` ◇ | 同一物体的 1–4 张视角图 → 3D 模型 |
| `meshy_retexture` ◇ | 按文字或图片给已有模型重做 PBR 贴图 |
| `meshy_remesh` ◇ | 按目标面数重拓扑为四边面 / 三角面 |
| `meshy_rig` ◇ | 给带贴图的人形角色自动绑定骨骼 |
| `meshy_search_animations` ◇ | 在内置预设动作库中检索（免费、离线） |
| `meshy_animate` ◇ | 给已绑定角色套用预设动作 |
| `meshy_balance` ◇ | 剩余 credits |
| `meshy_task_status` ◇ | 已转入后台的生成任务进度 |
| `import_3d_asset` ◇ | 把 GLB / glTF / FBX / OBJ 导入 `/obj`，并用 PBR 贴图搭建 Principled Shader |
| `import_rigged_character` ◇ | 把绑定 / 动画 FBX 导入为含骨骼、蒙皮和动画的 subnet |
| `export_node_to_glb` ◇ | 把节点几何导出为 GLB（例如用于重打材质或绑定） |

每次生成都有进度卡片；运行中的生成可以**转入后台**，完成后结果会作为新消息发给 Agent。文生图和图生图使用 设置 › 常规 中的默认生图模型：Meshy，或登录 ChatGPT 订阅后使用 Codex 生图模型（`gpt-image-*`）。

### 插件

Houdini 之外的软件通过插件接入（`houdini_agent/plugins/<id>/`）。设置 › 插件里列出全部插件，每个都有开关；状态保存在 `%LOCALAPPDATA%/HoudiniAgent/plugins.json`。

- **插件由什么组成** — 一份 `plugin.json`（id、名称、说明、版本、`tools` 模块、`skills` 目录、`default_enabled`）；一个工具模块，约定与内置 App 工具相同（`TOOLS`、`READONLY`、`CONFIRM`、`handle(ctx, name, kwargs)`，可选 `on_stop()`，按「停止」时调用）；可选的 `SKILL.md` 文件夹。
- **用到才发给模型** — 插件的工具一律延迟加载：每个工具只在 `tool_search` 的索引里占一行，模型用 `tool_search` 加载后，完整定义才进入请求。插件的 Skill 不列进系统提示词，由插件工具的描述指过去。上下文面板里已加载的插件工具单独一行（「插件工具」）。
- **停用** 会移除插件的工具（包括已加载的）、索引行和 Skill。当前对话从下一条消息起生效（工具列表变了，提示词缓存会重建一次）。
- 新增插件：建 `houdini_agent/plugins/<id>/plugin.json`，加上工具模块和 Skill 即可，不用在别处登记。

### Unreal Engine（插件 `unreal`）

Agent 可以像操作 Houdini 一样操作正在运行的 Unreal 编辑器。已在 UE 5.7 上测试；源码编译版引擎也能识别。

- **UE 怎么加载** — UE 启动时会执行 `UE_PYTHONPATH` 里每个目录下的 `init_unreal.py`。我们的（`houdini_agent/plugins/unreal/ue_boot/`）在本机 45300 起的端口启动 Bridge，不往你的工程里写任何东西。命令行 commandlet（`-run=…`）和 `-game` 不启动；`HAGENT_UE_BRIDGE=0` 可关闭。UE 端的工具代码在文件变了（程序更新、改代码）后，会在下一次调用工具前自动重新载入，已打开的编辑器不用重启也能用上修复。
- **接入** — 直接跟 Agent 说；它会先调 `ue_status`，再用 `ue_setup`：`launch` 按工程的 `EngineAssociation` 选引擎打开工程，只给这个进程加载 Bridge；`install_env` 把 Bridge 目录加进当前用户的 `UE_PYTHONPATH`，之后打开的 UE 都会加载（已开着的 Epic 启动器先重开一次）；`select` 在多个编辑器之间选目标。
- **工程** — `ue_status` 会列出最近打开过的工程（读取各引擎版本的 `EditorSettings.ini`，按时间倒序，已不存在的不列），所以可以直接说“打开我那个 PCG 测试工程”。`ue_setup(action='list_templates')` 列出引擎自带的蓝图工程模板（空白、第三人称、第一人称、俯视角、载具……，以及 Combat 等变体）；`create_project` 按编辑器「新建工程」的做法复制模板——模板文件加上它引用的共享内容包（放在 `/Game/<包名>` 下）——改名、写上引擎版本并打开。不支持 C++ 模板（需要编译）。
- **辅助插件（C++）** — 小型编辑器插件 `HoudiniAgentUE`（`houdini_agent/plugins/unreal/ue_plugin`）补上 UE Python 接口做不到的操作：`unreal.HoudiniAgentLandscapeLibrary`（新建地形、绘制层，导入 Houdini 写出的 `.r16` / `.r8` 高度 / 权重原始文件，地形样条做道路和小径，保存 World Partition 地形的全部分块）、`unreal.HoudiniAgentEditorLibrary`（把 actor 做成 Level Instance 或 Packed Level Actor，不弹另存为对话框；帧时间 / GPU / draw call 统计；视口实时开关；测量时关掉后台降频；PCG 图用户参数）、`unreal.HoudiniAgentBlueprintLibrary`（蓝图图表节点：事件、函数调用、变量、连线、引脚默认值、节点属性，编译并给出错误信息）、`unreal.HoudiniAgentAnimGraphLibrary`（动画蓝图的状态机、状态、带条件的转换、动画节点）、`unreal.HoudiniAgentNiagaraLibrary`（Niagara 系统的用户参数和组件上的类型化覆盖值；发射器、模块及其输入、渲染器、编译）。失败时返回 None / False，`HoudiniAgentLandscapeLibrary.get_last_error()` 给出原因。按引擎版本预编译在 `ue_plugin_bin/<5.x>/`（目前有 5.5 和 5.7；用 `python tools/build_ue_plugin.py [5.x …]` 编译，`--check` 只检查能否编译；需要 Visual Studio）。由 Agent 打开 UE 时，启动命令自动加 `-PLUGIN=<对应版本>`，不往引擎和工程里装任何东西。你自己打开的 UE 没有加载或加载的是旧版时，`ue_status` 会提示，`ue_setup(action='install_helper')` 在你同意后复制到工程的 `Plugins` 目录（重启 UE 生效）。
- **安全** — `ue_run_console_command` 拒绝会弄崩或关闭编辑器的命令（`FreezeRendering`、`debug crash`、`gpucrash`、`quit` 等）。截图（`ue_capture_viewport`，可带 `camera=` / `frame=`）离屏渲染，UE 在后台也能截，也不会改动你的视口。画面效果不对时，`view=` 看单个 GBuffer 图层（固有色、法线、粗糙度、金属度、深度…），`hide=` 在这次截图里关掉雾 / 后处理 / GI / 阴影等做排除，`ue_probe_pixel` 读一个像素在各图层的数值，并反查到 actor、材质实例、参数值和贴图。
- **工具**（`ue_*`，经 `tool_search` 按需加载）：在运行中的编辑器里查 API（`ue_api_categories` / `ue_api_search` / `ue_api_describe`：这个编辑器的 `unreal` Python 模块提供什么，按 PCG、几何建模、地形水体、材质、Sequencer 等领域分好，已弃用的接口会标出），让 `ue_execute_python` 用的都是这个引擎和插件组合里真实存在的接口；编辑器状态；actor 的列出 / 查看 / 生成 / 修改 / 删除 / 选中（actor 上没有的属性落到根组件）；资产列出 / 查看；导入 FBX / OBJ / glTF / 贴图；打开与保存关卡；控制台命令；视口截图（模型能看到）；在编辑器里执行 Python（带超时）。Agent 的改动不进 UE 的撤销栈。确认模式下改动类工具需要确认，与 Houdini 工具一致。
- **材质节点图** — 按 Houdini 节点网络的方式处理：`ue_material_graph` 看材质 / 材质函数（材质输出、用到的函数、参数、每个节点的连线和没连的输入口、孤立节点），按路径进入函数调用节点（相当于进 subnet），也能看任一节点的全部属性；`ue_material_edit` 一次提交一批修改（加节点、改属性、连线、断线、删除、移动、复制、注释框、改 Custom HLSL、调用材质函数、把一组节点收成新的材质函数），任何一步失败整批撤回，改完自动重编并返回带出错节点名的着色器错误、孤立节点和指令数；每轮第一次修改会留检查点，用 `ue_material_restore` 回滚；`ue_material_node_types` 查节点类型和现成的材质函数（工程里的与引擎函数库）。需要辅助插件 1.6。
- **蓝图节点图** — 同样的方式：`ue_blueprint_graph` 看蓝图（各张图、变量及默认值、组件、每个事件的执行流概要），按路径进入函数、宏和折叠图，看任一节点的全部信息，在所有图里搜索，读用户在蓝图编辑器里选中的节点；`ue_blueprint_edit` 一次提交一批修改（变量、事件、函数调用、取值 / 赋值、分支、序列、类型转换、循环等宏、Switch、结构体拆合、连线、引脚默认值、删除、移动、注释框、折叠成函数或折叠图），任何一步失败整批撤回，改完自动编译并返回带出错节点的编译错误；每轮第一次修改会留检查点，用 `ue_blueprint_restore` 回滚；`ue_blueprint_node_types` 查右键菜单里的任意节点。需要辅助插件 1.7。
- **C++** — `ue_cpp_info` 看工程的代码模块（Build.cs 依赖、反射类）、VS 的 C++ 工具链是否装好、自上次编译成功以来改了什么、下一次编译走哪条路；给 `class=` 时返回任意类的 C++ 名、所在模块和 `#include`。`ue_cpp_new_class` 生成新类的头文件和源文件（导出宏、include、Actor / 组件默认不 Tick、父类模块自动加进 Build.cs），纯蓝图工程会先变成 C++ 工程。`ue_cpp_build` 自己选路：只改了 `.cpp` 用 Live Coding 热补丁，编辑器不用重启；改了头文件、增删文件、Build.cs 或模块时保存全部、关掉编辑器、用 UnrealBuildTool 编译、再在原来的关卡上重开工程。编译错误带文件、行、错误码、源码片段和修法提示；改动的文件会检查不安全写法（没有 `UPROPERTY` 的 UObject 指针、对 UObject 用 `new`、开着 Tick）。并行编译数跟着系统可提交内存走，内存快不够时停止编译。每次编译成功留一个源码检查点，用 `ue_cpp_restore` 回滚。Live Coding 补丁只在当时的编辑器进程里，所以 Agent 重开工程前会先完整编译。调用中编辑器崩溃时，工具结果里带崩溃报告的错误和调用栈。Skill `ue-cpp`。需要辅助插件 1.7。
- **插件** — UE 的 Python 接口只能读插件信息，所以 `ue_list_plugins` 扫描引擎和工程里的 `.uplugin`，`ue_set_plugins` 按编辑器「插件」窗口的做法启用 / 禁用：改工程 `.uproject`（保留原格式），再保存、关闭、重新打开编辑器并等它连回来。有未保存的未命名关卡时不自动重启（UE 会卡在另存为对话框）。`ue_setup(action='launch')` 同样会等新编辑器连上再返回。
- **UE Skill** — UE 的 Python API 太大，没法都写进工具说明，所以领域知识放在插件自带的 Skill 里（`houdini_agent/plugins/unreal/skills/`），Agent 写 `ue_execute_python` 代码前先加载：`ue-editor-core`（子系统与已弃用库、单位、actor、资产、关卡、撤销）、`ue-import`、`ue-mesh`、`ue-materials`、`ue-landscape`、`ue-pcg`、`ue-world`（World Partition、Data Layer、HLOD、Level Instance）、`ue-geometry-script`（Geometry Script 程序化网格，Houdini 点面数据转静态网格）、`ue-lighting-render`（天空灯光套件、灯光、后期、相机、截图）、`ue-sequencer`（Level Sequence、按 Houdini 逐帧数据打关键帧、Movie Render Queue 出片）、`ue-blueprint`（蓝图类、组件、变量、图表逻辑）、`ue-cpp`（C++ 类、编译路线、垃圾回收下的内存安全写法、崩溃）、`ue-animation`（角色与动画导入、IK Rig 重定向、动画蓝图、Control Rig）、`ue-niagara`（放置特效、用户参数、Houdini 点进 Niagara 数组、音频）。配方在 UE 5.7 和 5.5 上验证。和所有插件 Skill 一样不列进系统提示词，由 `ue_*` 工具说明和 `ue_api_categories` 指过去。每段代码都带一个在真实编辑器里运行的检查：`python tools/check_ue_skills.py` 按 `tools/ue_api_names.json`（UE 5.7 含插件和辅助插件）核对 API 名称，`--live [skill…]` 在无界面测试编辑器里逐段运行（每个 skill 一个新编辑器；`--workdir`、`--port`、`--keep`；`--gpu` 用真实渲染代替 `-nullrhi`，`ue-lighting-render` / `ue-sequencer` 里的相机、截图和 Movie Render Queue 块只在它下面运行，无界面时跳过；`--rebuild-names dump.json` 为新引擎重建名称表）。
- **忙与断开** — 工具在 UE 游戏线程上逐个执行；ping 不经过游戏线程，所以编译着色器、导入资产时显示为忙而不是断开。「停止」同样会中断 UE 里正在执行的 Python。
- 单位是厘米，Z 轴朝上。把 Houdini 的结果带过去：在 Houdini 里导出，再用 `ue_import_files` 导入写出的文件。

## 权限与安全

- **执行前确认** — 在输入框或 设置 › 会话 中切换（默认关闭）。开启后以下工具需要批准：`create_node`、`create_nodes_batch`、`create_wrangle_node`、`delete_node`、`set_node_parameter`、`batch_set_parameters`、`connect_nodes`、`copy_node`、`execute_python`、`execute_shell`、`save_hip`、`run_skill`、`repair_houdini_connection`、`transfer_nodes_between_instances`、`write_file`、`edit_file`、`stop_background_job`、`run_rop`、`save_as_hda`、`set_node_flags`、`rename_node`、`set_parm_expression`、`set_keyframes`、`edit_node_code`、`restore_checkpoint`、`create_skill`、`update_skill`、`schedule_task` 和所有外部 MCP 工具。记忆目录内的写入不需要确认。「本会话始终允许」会把该工具加入本会话白名单。
- **只读模式** — Ask 模式和 Plan 规划阶段只提供只读工具；此时 `run_subagent` 拒绝 `general` 子代理。
- **拦截规则**（`core/permissions.py`）— `execute_python` 与 `execute_shell` 共用一张规则表：递归删除、格式化磁盘、改注册表、关机、提权，以及 Python 中的 `os.system` / `subprocess` / `__import__`、`hou.exit`、`hou.hipFile` 清空/保存/加载和 `execute_python` 写文件都会被拒绝。拒绝信息会告诉模型：该操作没有执行、不要换写法绕过规则、应改用哪个工具（`write_file` / `edit_file`、`execute_shell`、`save_hip`、`restore_checkpoint`、`close_houdini_instance` 等），并继续完成其余工作。
- **撤销** — 修改场景的工具在 Houdini 撤销组内执行；节点操作行提供撤销，场景检查点支持整体回滚。
- **多实例保护** — 若一轮中目标 Houdini 进程或 .hip 发生变化，写操作会被拦截，避免改到错误的场景。
- **内存保护** — 连着 App 的每个 Houdini 和 UE 编辑器都放进一个 Windows 作业对象，提交上限跟着系统剩余可提交内存走，给系统留 4 GB：会把内存吃光的 cook 或脚本在 Houdini / UE 里面失败，而不是让整台电脑卡死，同时提醒 Agent 分块处理。打开一个已经在 UE 里开着的工程时切到那个编辑器，不再开第二份。

## Skill

Skill 遵循 [Agent Skills](https://agentskills.io/specification) 标准：一个文件夹，包含 `SKILL.md`（YAML frontmatter `name` / `description` + Markdown 指令）以及可选的 `references/`、`scripts/`、`assets/`。采用渐进加载：系统提示词按任务把常见工作路由到对应 Skill，其余 Skill 列出名字和一句描述；`run_skill` 返回 Skill 的指令正文和资源文件清单，`resource=` 读取单个文件。

内置 Skill（`houdini_agent/skills/`）：

| 领域 | Skill |
|------|-------|
| SOP | `sop-modeling`、`sop-attributes`、`sop-scatter-copy`、`sop-volumes-vdb`、`sop-particles`、`sop-deform-animation`、`curves-sweep`、`uv-native`、`vex-language`、`expressions-channels` |
| 地形、模拟、渲染 | `terrain-heightfield`、`dop-simulation`（总览与缓存）、`vellum`、`pyro`、`rbd-destruction`、`flip-ocean`、`shading-materials`、`solaris-usd`、`render-preview`、`copernicus` |
| 角色与管线 | `kinefx`、`groom`、`muscles-tissue`、`crowds`、`ml-tools`、`game-asset-pipeline`、`game-engine-export`、`tops-pdg`、`hda-authoring`、`houdini-python-common` |

| SideFX Labs | `labs-nodes`（Houdini 20 / 20.5 / 21 / 22 分版本节点索引）、`labs-uv-texturing`、`labs-geometry-fx`、`labs-terrain-biome`、`labs-photogrammetry`、`labs-render-materials`、`labs-tops-pipeline` |
| 程序自身 | `meshy-3d-workflow`、`agent-runtime`（本程序的工具执行规则）、`memory-consolidate`（记忆整理） |

Skill 里写到的节点类型、参数名、HOM 调用和 VEX 函数由 `tests/test_skill_names.py` 对照 Houdini 21 核对（名字清单用 `hython tools/dump_houdini_names.py` 导出）。

- **用户 Skill** 放在 `%LOCALAPPDATA%\HoudiniAgent\skills\<name>\SKILL.md`（可用 `HOUDINI_AGENT_USER_SKILLS` 覆盖）。Agent 可以用 `create_skill` / `update_skill` 写入；与内置 Skill 同名时以内置为准。
- 可在 设置 › Skills 中指定额外的 Skill 目录（保存为 `houdini_ai.ini` 的 `[skills] user_skill_dir`），其中的 Skill 名带 `user_` 前缀。
- Skill 可在 `metadata.version_houdini` 中声明 Houdini 版本（`"21"`、`"21.5"` 或 `"20+"`），只在匹配的 Houdini 版本下注册。

## 记忆、说明文件与扩展

### 记忆系统

| 组成 | 说明 |
|------|------|
| `core/instructions.py` | 说明文件（对标 CLAUDE.md）：`<base>/HOUDINI_AGENT.md` + `<base>/rules/*.md`，再从文件系统根一路到 .hip 所在目录读取每层的 `HOUDINI_AGENT.md` / `.houdini_agent/HOUDINI_AGENT.md` / `HOUDINI_AGENT.local.md` / `.houdini_agent/rules/*.md`（整条链没有 HOUDINI_AGENT.md 时读 `AGENTS.md`）。支持 `@路径` 导入（最多 4 跳），剥除 HTML 注释。 |
| `core/memory_files.py` | 自动记忆：一条记忆一个 `.md` 文件（frontmatter `name` / `description` / `metadata.type` = user、feedback、project、reference）+ `MEMORY.md` 索引。全局目录 `<base>/memory/`，项目目录 `<base>/projects/<key>/memory/`。 |
| `core/app_tools/memory_tools.py` | `save_memory` / `forget_memory` / `search_memory`；模型也可以直接用文件工具编辑记忆文件（记忆目录内免确认）。 |

`<base>` 为 `%LOCALAPPDATA%/HoudiniAgent`。说明文件和每个 `MEMORY.md` 的前 200 行 / 25KB 在对话开始时放进系统上下文，整段对话内保持不变，提示缓存持续命中；中途有改动时，最新内容以 `<system-reminder>` 附在下一条用户消息里。与某条用户消息最相关的几条记忆正文附在那条消息里（同一条记忆每段对话只附一次）。子代理加载说明文件，不加载自动记忆。记忆默认开启（设置 › 记忆）。

### hooks.json（命令钩子）

`%LOCALAPPDATA%\HoudiniAgent\hooks.json` 在 Agent 运行的各个节点执行外部命令，格式与 Claude Code hooks 相同：

```json
{
  "hooks": {
    "PreToolUse":  [{"matcher": "execute_shell|write_file", "command": "python C:/hooks/audit.py", "timeout": 30}],
    "PostToolUse": [{"matcher": ".*", "command": "..."}],
    "UserPromptSubmit": [{"command": "..."}],
    "Stop": [{"command": "..."}],
    "SessionStart": [{"command": "..."}]
  }
}
```

每个命令通过 stdin 收到一行 JSON（`hook_event_name` 加上该事件的字段，如 `tool_name`、`tool_input`、`tool_response`、`prompt`、`hip`）。退出码 2 表示阻断（stderr 为原因）；退出码 0 时 stdout 的 JSON 可以返回 `{"decision": "block", "reason": "..."}`、`{"updatedInput": {...}}`（PreToolUse）或 `{"additionalContext": "..."}`（PostToolUse / UserPromptSubmit）。`matcher` 是对工具名的正则。

- **PreToolUse** 可阻断工具调用或改写参数；**PostToolUse** 可给结果追加上下文；**UserPromptSubmit** 可拦下消息或追加上下文。
- **Stop** 在模型准备结束本轮时运行，收到 `last_assistant_message`、`stop_hook_active` 和 `hip`。阻断会让本轮继续，原因作为下一条消息交给模型（最多连续阻断 3 次；本轮已被 Stop 钩子阻断过时 `stop_hook_active` 为 true）。
- **SessionStart** 在新建对话时于后台运行（`session_id`）。

### 外部 MCP 服务器

`%LOCALAPPDATA%\HoudiniAgent\mcp_servers.json` 使用 Claude Desktop / Claude Code 的 `mcpServers` 格式：

```json
{"mcpServers": {
  "filesystem": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "D:/projects"]},
  "remote": {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer <token>"}},
  "off": {"command": "uvx", "args": ["x"], "disabled": true}
}}
```

支持 stdio 和 Streamable HTTP 服务器。新建对话时在后台连接服务器；其工具以延迟加载的 `mcp__<server>__<tool>` 形式出现在新对话中，确认模式下需要批准。

## 项目结构

```
Houdini-Agent/
├── launcher.py                  # 入口：启动独立程序
├── hagent.py                    # 入口：命令行版（hagent）
├── VERSION                      # 程序版本号
├── HoudiniAgent.spec            # PyInstaller 配置（独立程序）
├── build_installer.ps1          # PyInstaller + Inno Setup → dist_installer/HoudiniAgent-Setup-<版本>.exe
├── release.ps1                  # 构建并上传发布版本
├── installer/HoudiniAgent.iss   # Inno Setup 脚本（按用户安装，无需管理员）
├── pytest.ini, tests/           # 离线测试套件（不需要 Houdini、不联网）；CI 见 .github/workflows/tests.yml
├── assets/                      # 程序图标
├── config/                      # houdini_ai.ini（Key 与设置，不入库）
├── Doc/                         # 离线文档：nodes / vex / hom 压缩包和知识库（Labs、高度场、Copernicus、MPM、ML、VEX）
├── lib/                         # 内置依赖（requests、urllib3、certifi、trafilatura、lxml 等）
├── shared/common_utils.py       # 配置 / 缓存路径与 ini 读写
├── trainData/                   # 导出的训练数据格式对话（JSONL）
├── tools/make_app_icon.py       # 生成 assets/houdini-agent.ico
├── website/                     # 官网主页与下载页
├── deploy/                      # 站点部署、安装包上传（服务器 / COS）、latest.json 版本清单、埋点服务端
└── houdini_agent/
    ├── bridge/                  # server.py（运行在 Houdini 中）、client.py、doctor.py（诊断 / 修复 / 多实例工具）、app_exec.py
    ├── houdini_package/         # Houdini 加载集成包时启动 Bridge 的 pythonrc.py
    ├── launcher/                # houdini_discovery.py：查找 Houdini 安装、安装集成包、启动 Houdini
    ├── core/
    │   ├── system_prompt.py     # 系统提示词与 Skill 路由
    │   ├── instructions.py      # HOUDINI_AGENT.md 加载
    │   ├── memory_files.py      # 文件式记忆
    │   ├── permissions.py       # Python 与 Shell 的拦截 / 确认规则
    │   ├── config_hooks.py      # hooks.json
    │   ├── turn_guard.py        # 截断恢复与回合结束检查
    │   ├── task_ledger.py       # 按 .hip 记录节点变更，用于压缩后和新会话
    │   ├── tool_observability.py # 本地工具调用日志（cache/telemetry/tool_calls.jsonl）
    │   └── app_tools/           # 程序侧工具：file_ops、bg_jobs、subagent、mcp_external、memory_tools、
    │                            #   houdini_extra、checkpoints、skill_tools、schedule_tools、tool_search
    ├── meshy/                   # Meshy 客户端、工具定义、后台编排、Houdini 导入导出、动作库、用量埋点
    ├── plugins/                 # 插件框架（__init__.py）+ 插件：unreal/（plugin.json、agent_tools、
    │                            #   UE 侧 Bridge 与启动脚本、UE 插件文件读写、skills/ue-*、
    │                            #   ue_plugin/ C++ 辅助插件源码 + ue_plugin_bin/<5.x>/ 预编译）
    ├── skills/                  # 内置 SKILL.md Skill + 加载器
    ├── subscription/cpa.py      # 订阅类提供商所用的本机 CLIProxyAPI 管理
    ├── ui/
    │   ├── controller.py, controller_shared.py   # Controller（QObject）+ ChatModel；工具分派、确认门
    │   ├── mixins/              # bridge、plan、Meshy、文件、程序侧工具、管理、markdown、订阅、
    │   │                        #   更新、workbench（项目、值班任务、命令面板、消息操作）、场景面板
    │   ├── agent_session.py     # 会话后端（AIClient + 工具 + 历史）
    │   ├── bridge_session.py    # 独立程序后端：场景工具经 Bridge 执行
    │   ├── external_app.py      # 独立程序（检测 Houdini、安装集成包、托盘、快捷窗口热键）
    │   ├── web_bridge.py, web_host.py   # QWebChannel 桥 + QtWebEngine 视图
    │   └── quick_window.py, houdini_picker.py
    ├── ui_web/                  # Web 前端：React + TypeScript（src/），构建为 dist/index.html；协议见 PROTOCOL.md
    └── utils/
        ├── ai_client.py         # 核心工具定义 + AIClient
        ├── ai_client_*.py       # 提供商、流式、上下文压缩、Agent 循环
        ├── model_catalog.py     # 内置模型清单 + /v1/models 刷新
        ├── plan_manager.py      # Plan 工具定义
        ├── doc_rag.py           # 本地文档索引
        ├── web_searcher.py      # 联网搜索与网页抓取
        ├── token_optimizer.py   # Token 计数
        ├── training_data_exporter.py, updater.py, lang.py
        └── mcp/                 # Houdini 侧工具实现（client.py + tools/）、node_inputs.json
```

## 快速开始

### 环境要求

- 独立程序和安装包需要 **Windows 10/11 x64**（Houdini 检测和快捷窗口热键依赖 Windows）。
- **Houdini 19.5 或更高版本**。程序自带 Python 和 Qt；Houdini 只加载一个很小的 Bridge 集成包。
- **Unreal Engine 5.5 或更高版本**（用 UE 插件时；在 5.5 和 5.7 上验证过，C++ 辅助插件预编译了这两个版本）。

### 安装与启动

1. 从 [houdini-agent.com](https://houdini-agent.com) 或 [GitHub Releases](https://github.com/Kazama-Suichiku/Houdini-Agent/releases/latest) 下载 `HoudiniAgent-Setup-<版本>.exe` 并运行（按用户安装，无需管理员权限）。
2. 程序启动时查找已安装的 Houdini 版本，并在每个版本的用户偏好目录写入 `packages/HoudiniAgent.json`。
3. 启动 Houdini（或在程序里选择版本启动）。集成包会在 Houdini 中启动 Bridge 服务，程序自动连接；可同时连接多个 Houdini。
4. 在 设置 › 模型与 Provider 中填写 API Key 或登录订阅。

程序在启动时和之后每 4 小时检查更新（先读官网 `latest.json`，再回退 GitHub Releases）。开启「在后台下载更新」（设置 › 更新，默认开启）时，新版本在后台下载并校验大小和 sha256；侧栏底部的卡片（侧栏收起时是标题栏上的按钮）显示下载进度，完成后显示 **重启以更新**。如果此时 Agent 正在工作，会让你选择：取消、等它完成（完成后自动重启）或仍然更新。不重启的话，下次关闭应用时自动装好。新版本连续两次没能启动会自动回滚，并显示 **重启以重试更新**，不会再自动下载同一版本。更新后侧栏会提示一次这一版的更新说明。

> **开发者** — 用 `python launcher.py` 从源码运行（Houdini 侧只需要启动 Bridge 的集成包）。Web 前端：在 `houdini_agent/ui_web` 里 `npm install` 后 `npm run dev`，在浏览器里用模拟数据打开界面（加 `?mock=transcript` 载入所有消息与卡片类型）；`npm run build` 生成程序加载的 `dist/index.html`（不提交进仓库，从源码运行前先构建一次；发版时 `build_installer.ps1` 会自动构建）。用 `build_installer.ps1` 构建；用 `pytest` 运行测试。

### 用环境变量配置 API Key

```powershell
[Environment]::SetEnvironmentVariable('DEEPSEEK_API_KEY', 'sk-xxx', 'User')
[Environment]::SetEnvironmentVariable('OPENAI_API_KEY', 'sk-xxx', 'User')
[Environment]::SetEnvironmentVariable('OPENROUTER_API_KEY', 'xxx', 'User')
[Environment]::SetEnvironmentVariable('MESHY_API_KEY', 'msy_xxx', 'User')
```

## 命令行版（hagent）

`hagent` 在终端里驱动同一个 Agent，会话、登录、模型、模式和 Skill 都与桌面版共用。

- **Windows** — 安装版自带 `hagent.exe`（安装向导里勾选 *Add the hagent command-line tool to PATH*），也可以单独下载 [HoudiniAgent-CLI-win64.zip](https://houdini-agent.com/download/HoudiniAgent-CLI-win64.zip)。
- **Linux x86_64** — [HoudiniAgent-CLI-linux-x64.tar.gz](https://houdini-agent.com/download/HoudiniAgent-CLI-linux-x64.tar.gz) 自带 Python（需 glibc 2.28+），解压后运行 `./HoudiniAgent-CLI/install.sh`。
- **源码** — `python hagent.py`。

```bash
hagent                                        # 交互模式，/help 查看斜杠命令
hagent -p "/obj 下面有哪些节点" --mode Ask
hagent -c -p "一共几个？" --output json         # 接着最近的会话，输出 JSON
cat steps.txt | hagent                        # 管道喂入的每一行依次执行
hagent instances                              # 不经过 AI，直接操作 Houdini
hagent tool list_children '{"path": "/obj"}'
hagent py "print(hou.hipFile.name())"
```

参数：`-p/--print`、`-c/--continue`、`-r/--resume ID`、`--mode Agent|Ask|Plan`、`--provider`、`--model`、`--effort`、`--image 路径`、`-y/--yes`、`--output text|json|stream-json`、`--wait-houdini 秒`、`-v`、`--no-color`。打包：`build_installer.ps1`（Windows，并通过 WSL 构建 Linux 包）或 `bash tools/build_cli_linux.sh`。

## 架构

### 独立程序 ⇄ Houdini

```
┌──────────────── Houdini Agent（程序进程） ───────────────────┐        ┌──────── Houdini ────────┐
│ Web 界面 ⇄ QWebChannel ⇄ Controller ⇄ Agent 循环（工作线程）  │        │ bridge/server.py         │
│   程序侧工具：文件、Shell、后台任务、子代理、Meshy、MCP、     │  TCP   │  → Houdini 主线程        │
│   记忆、Skill、定时任务、连接诊断                             │ ─────► │  → utils/mcp 工具实现    │
│   场景工具 ───────────────── bridge/client.py ───────────────│ JSON   │  → hou.*                 │
└──────────────────────────────────────────────────────────────┘ lines  └──────────────────────────┘
```

- **Bridge** — `bridge/server.py` 运行在 Houdini 中，在 Houdini 主线程执行工具调用；主线程被占用（模态对话框、长时间 cook）时返回"忙"而不是卡住。`ping` 不经过主线程，会报告主线程已多久没响应、正在执行哪个工具，因此 Houdini 忙时不会被误判为断开：程序发调用前最多等主线程 2 分钟，调用超时但 Houdini 仍可达时报「忙」而不是「断开」。服务监听 `127.0.0.1:45172`（被占用时顺延到下一个空闲端口，或用 `HAGENT_BRIDGE_PORT` 指定），把端口写到 `%LOCALAPPDATA%\HoudiniAgent\bridge.port`，并在 `%LOCALAPPDATA%\HoudiniAgent\bridges\<pid>.json` 登记自己，程序据此发现多个实例。启动问题记录在 `%LOCALAPPDATA%\HoudiniAgent\bridge.log`。
- **自愈** — 连接断开时程序重新扫描候选端口并重连；连接工具让模型能诊断、重装集成包或启动 Houdini。
- **程序侧工具** 不会阻塞 Houdini：Shell 命令、渲染（`run_rop` 用 hython）、文件工具、联网、Meshy 和 MCP 调用都在程序进程中执行。固定的内部代码片段（检查点、ROP 准备、窗口截图、HDA 导出）经 `bridge/app_exec.py` 在 Houdini 中执行，模型无法作为工具调用它们。

### Agent 循环

```
用户消息
  → 系统提示词 + 说明文件 + MEMORY.md 索引 + 历史
  → + 本轮上下文（文档片段、召回的记忆），只追加到最新的用户消息
  → 模型（流式：思考、文本、工具调用）
  → 工具执行：hooks.json PreToolUse → 确认门 → 检查点
      → 程序侧工具 | 连接工具 | Meshy | Bridge / Houdini 主线程
  → 结果回传模型 → …
  → 输出被 token 上限截断？→ 续写消息（截断的工具调用丢弃）
  → 模型结束本轮 → 回合结束检查（Stop 钩子、未完成的计划步骤 / Todo、只宣布未执行）
      → 继续，或给出最终回复
```

- 同一次回复中的联网搜索、网页抓取和 Shell 命令并行执行；Houdini 场景工具逐个执行。
- 同一轮内相同的只读查询直接从缓存返回；相同参数反复失败的工具调用会被拦下。
- `run_subagent` 用同一模型启动独立的 Agent 循环：`explore` 子代理只读（通过 `tasks` 最多并行 4 个），`general` 子代理可以修改场景；只有最终报告回到主对话。设置 `run_in_background` 时调用立即返回，报告稍后作为新消息送达。

### 上下文管理

- 两次请求之间不改写已有对话前缀，提供商的提示词缓存可以持续命中；本轮临时上下文只追加到最新的用户消息。
- 接近上下文窗口约 85%（或点击「压缩会话」）时压缩对话：把完整对话原样（同一前缀，命中提示缓存）加一条总结指令发给当前模型，除最近若干步（约窗口的 15%）外全部替换为摘要——当前这一轮同样会被压缩，单轮长任务可以一直做下去。API 报超限时走同一套压缩，摘要请求先清掉最旧的工具输出以便放得下；摘要失败时丢弃较早部分并留一条说明。临时服务端错误（429 / 5xx）只等待重试，不删上下文。工具调用发送时总是紧跟它的结果。
- 图片（视口截图、附加的图）留在对话里，但超过 8 张后只发送最新 4 张（最新一条带图消息总是整条保留），更早的换成文字占位。分批进行并写回历史，提示缓存每批只断一次，而不是每张新截图都断。
- 排查记录：每次压缩、请求出错、因配对损坏而丢弃的工具调用 / 结果，都以 JSON 行记在 `%LOCALAPPDATA%\HoudiniAgent\agent_events.log`。临时服务端错误以外的出错、以及丢弃配对时，当时发出的请求（去掉图片）存进旁边的 `debug_requests\`（保留最近 20 份）。都只在本机，不上传。
- 任务台账（`cache/ledger/<hip>.json`）按 .hip 记录创建和删除的节点，并附到摘要和新会话中，让长任务不迷失。
- 长工具输出分页；超大结果会被截断。

### 本地文档

`utils/doc_rag.py` 对当前 Houdini 自带的帮助（`$HFS/houdini/help/nodes.zip`、`vex.zip`、`hom.zip`；`Doc/` 里的副本作兜底）和 `Doc/*.txt` 知识库建立索引。不会自动注入上下文，模型需要时调用 `search_local_doc` 和 `get_houdini_node_doc`。

### 用量埋点（匿名、可关闭）

每个 Meshy 任务结束时（成功、失败或取消）记录一条匿名事件（`meshy/telemetry.py`）：随机安装 ID、时间戳、程序版本、操作系统、任务类型与 ID、AI 模型、模式、结果、消耗的 credits、提示词长度（不含原文），以及由 Meshy API Key 单向哈希得到的账号去重标识（不含 Key 本身）。事件先写入缓存目录下的本地队列，再在后台上传到 `https://houdini-agent.com/api/telemetry`。在 **设置 › 常规 › 隐私** 关掉 **匿名用量统计** 即可关闭（写入 `houdini_ai.ini` 的 `telemetry_optout`），环境变量 `HAGENT_TELEMETRY_OFF=1` 也可关闭。**帮助 › 发送反馈…** 发出的报告（描述、诊断信息、最近日志、可选的当前对话）发往 `https://houdini-agent.com/api/feedback`。服务端代码在 `deploy/telemetry_server/`。

## 使用示例

**搭建散布：**
```
用户：创建一个 box，在上面散布 500 个点，再把小球复制到这些点上。
Agent：[create_nodes_batch: box → scatter → sphere → copytopoints]
       [set_node_parameter: scatter npts=500, sphere radius=0.05]
       [verify_and_summarize] [layout_nodes]
完成：/obj/geo1/box1 → /obj/geo1/scatter1 → /obj/geo1/copytopoints1，500 个点，半径 0.05。
```

**检查几何：**
```
用户：/obj/geo1/OUT 有哪些属性？
Agent：[get_geometry_info: node_path=/obj/geo1/OUT, sample_attribs=["Cd"]]
5 个点属性：P、N、Cd、pscale、id ……
```

**后台渲染：**
```
用户：渲染 /out/karma1 的 1–24 帧，然后给我看最后一帧。
Agent：[run_rop: node_path=/out/karma1, frame_range=[1, 24, 1]]
       ……（任务完成时收到通知）……
       [read_image: …/render.0024.exr]
```

**先加载 Skill：**
```
用户：做一个带河流的侵蚀地形。
Agent：[run_skill: terrain-heightfield] [create_nodes_batch: heightfield → heightfield_noise → heightfield_erode …]
```

**生成 3D 资产：**
```
用户：做一个风格化的木桶放进场景。
Agent：[tool_search: select:meshy_text_to_image,meshy_image_to_3d,import_3d_asset]
       [meshy_text_to_image] [meshy_image_to_3d] [import_3d_asset]
```

## 常见问题

### Houdini 未连接
- 让 Agent 检查连接（`check_houdini_connection`）——它会报告进程、端口、集成包状态和日志摘要，并给出建议。
- 移动过程序目录后，重装集成包（`repair_houdini_connection` → `reinstall_package`）并重启 Houdini。
- 查看 `%LOCALAPPDATA%\HoudiniAgent\bridge.log`。

### 模型不调用工具
- 所选模型必须支持 Function Calling。自定义供应商要选对端点实际使用的协议（OpenAI 兼容或 Anthropic Messages）。

### API 报错
- 在 设置 › 模型与 Provider（或环境变量）中检查 Key，并确认能访问该端点。

### 工具调用超时
- Houdini 中的模态对话框或长时间 cook 会占住主线程，此时 Bridge 返回"忙"。关闭对话框或等待 cook 完成后重试。

## 版本历史

<details>
<summary>展开全部版本</summary>

- **v3.0.5** *（2026-12-05）* — 新增社区：让 Agent 把你做的工具整理成网页，连同工程文件发布到 houdini-agent.com 社区，大家可以点赞、评论、反馈能不能用。Agent 同时支持 Houdini 和 Unreal，并补全了 UE 角色 3C 与动画技能。之后的自动更新只下几 MB 的补丁，重启更新只要几秒；修复完整更新后生成图片和设置丢失。
- **v3.0.4** *（2026-12-05）* — 全新图片查看器：缩放、在对话所有图片间切换、复制图片、另存为、旋转翻转等；按 Esc 关闭图片不再停止正在运行的任务。Meshy 同一轮的多个生成任务改为同时提交。
- **v3.0.3** *（2026-12-05）* — 修复从旧版本自动更新时，安装目录里有文件被占用会把安装目录删坏（提示 no Qt platform plugin could be initialized）；更新失败时已安装的版本保持原样。
- **v3.0.2** *（2026-12-05）* — 新增 `hagent update`：按安装方式（npm、一行命令安装、Scoop、桌面版）升级命令行版；交互模式启动时提示新版本。
- **v3.0.1** *（2026-12-04）* — 命令行交互界面重做（欢迎面板、常驻输入框、实时状态、命令补全）；`-v` 显示版本；修复 3.0.0 安装包漏装插件目录。
- **v3.0.0** *（2026-12-04）* — **Unreal Engine 插件、新界面、对齐 Claude Code 的核心**：见 [3.0 新内容](#30-新内容)。
- **v2.1.8** — **增量更新**：按运行时指纹打增量补丁（约 4.6 MB，全量包 110 MB）、断点续传、GitHub 镜像兜底、单一下载锁、启动互斥与连续闪退自动回滚、同步 Windows 卸载信息里的版本号、Ed25519 签名清单。
- **v2.1.7** — **更新器修复**：后台静默更新在 Windows 上能正常替换并重启，安装在其他盘也可以；带文件锁重试、回滚，不误删卸载程序。
- **v2.1.6** — **核心重构**：Claude Agent SDK 式压缩（平时不动前缀保住缓存，接近上限时一次结构化交接摘要并写回历史，保留 Plan / Todo 状态）；Anthropic 缓存断点；系统提示词瘦身 85%；修正 token 与费用统计；多实例写操作目标锁，重连后不会改到另一个打开的 .hip。
- **v2.1.5** — **静默更新**：启动时和每 4 小时在后台下载并校验新版本，重启即生效；新安装默认装到用户目录（不需要 UAC）。
- **v2.1.4** — **Google 反重力（Antigravity）登录**（不用 API Key 使用 Gemini 和 Claude 模型）；本机 CLIProxyAPI 升级到 8.1.4，模型目录自动更新。
- **v2.1.3** — **多个 Houdini 实例**：同版本多开、不同版本同时接入，实例切换下拉，四个跨实例工具（包括在打开的 .hip 之间复制节点）。
- **v2.1.2** — DeepSeek Flash / Vision 路线支持图片输入和视口截图。
- **v2.1.1** — **用 ChatGPT 订阅出图**（Codex 的 GPT Image 模型），与 Meshy 并列，可设默认生图模型。
- **v2.1.0** — **订阅登录**：通过本机 CLIProxyAPI 登录 ChatGPT 和 Claude，可选推理强度；模型目录从各供应商的 `/v1/models` 拉取；数学公式渲染；按 API 真实用量统计用量与费用。
- **v2.0.19** — 检查更新对话框直接提供「立即更新」，并显示两个版本号和更新说明。
- **v2.0.18** — 更新会等正在进行的回复或 Meshy 任务结束再安装；拒绝 UAC 不再让程序退出。
- **v2.0.17** — **应用内更新**：先读官网清单，校验 SHA-256，覆盖安装保留用户设置。
- **v2.0.16** — 长对话流式输出时界面开销降到约十分之一；截图和附图改存为文件。
- **v2.0.15** — 各供应商的模型阵容、上下文上限、视觉能力和价格对齐；修复 OpenRouter 费用统计。
- **v2.0.14** — 从更新横幅一键下载、安装并重启。
- **v2.0.11 – v2.0.13** — 不连 Houdini 也能用（聊天、配置 Key、Meshy）；常驻心跳自动重连；连接自检工具；修复「文档」目录被重定向时集成包装错位置；启动脚本热修复。
- **v2.0.9 – v2.0.10** — 自定义供应商修复；Bridge 端口被占用时自动顺延。
- **v2.0.8** — 四套主题、强调色、字体和密度；多供应商管理。
- **v2.0.6 – v2.0.7** — 人形角色自动绑定与 600 多个预设动画，FBX 导入；概念图可选生图模型。
- **v2.0.4 – v2.0.5** — 通过 Bridge 支持 Houdini 19.5+；关闭 Houdini 后立即识别断开。
- **v2.0.1** — **就地更新后正确进入新 QML 界面**：修复"更新到 2.0 却还是以前的 UI"。旧版(1.5.x)的 Houdini 内嵌自动更新通过 `houdini_agent.main.show_tool()` 重启，而 2.0.0 里它是旧 PySide 入口——就地更新的用户因此停在旧界面。现在 `main.show_tool()` 默认转发到内嵌 QML 界面（`HAGENT_UI=legacy` 可回退）；官网下载的仍是独立安装包（启动方式不同）。另修复打包后更新器误报"当前版本 0.0.0"（健壮的 VERSION 查找），并新增离线 pytest 测试套件 + CI。
- **v2.0.0** — **独立程序 + QML 重写 + Meshy 全家桶**：Houdini Agent 变为**独立桌面程序**，通过全新的**套接字 Bridge**（`bridge/client.py` + `bridge/server.py`）连接正在运行的 Houdini —— 不再嵌入 Houdini 进程，所有 `hou.*` 调用仍保持主线程安全。前端**完全用 QML/Qt Quick 重写**（`houdini_agent/ui/`），Mono Editorial 设计风格，由精简的 `Controller`（QObject）驱动 Agent 循环并把状态流式推送给模块化 QML 组件库，外加 `ChatModel`（`QAbstractListModel`）。**Meshy 工具扩到 11 个** —— 新增 `meshy_text_to_image`（并行概念图画廊，单一/多方向）、`meshy_image_to_image`（2D 图生图 / 二次编辑，自动取附带的图）、`meshy_task_status`（查询后台任务）；所有交互类工具都弹出 `ConceptGalleryCard`（多选、改提示词、重新生成、升级成 3D）。**后台任务** —— 任何耗时生成都可转入后台，结果作为新消息自动送回，Agent 空闲时画廊自动弹出。**云资产库** —— 侧滑抽屉聚合你在 Meshy 的历史生成（带缩略图、一键导入），并显示账号/额度。**匿名用量埋点**（可关闭）把每个任务消耗的 credits 上报到纯标准库后端（`deploy/telemetry_server/`）。新增品牌化应用/安装包图标；PyInstaller + Inno Setup 打包。
- **v1.6.0** — **Meshy 3D 生成集成**：新增自包含 `houdini_agent/meshy/` 包，接入 Meshy 的文生/图生 3D、重打材质、重拓扑，外加 `import_3d_asset`（GLB 导入 + 用 PBR 贴图自动搭 Principled Shader）与 `export_node_to_glb`。网络调用跑在 App 后台线程；Houdini I/O 跑在主线程（in-process 或经 bridge）。生成类工具消耗 credits，受执行前确认门控。工具通过 `ToolRegistry` 的 handler 自注册——核心文件（`agent_session`/`bridge_session`/`controller`/`bridge.server`）只留最小引用钩子。新增 `MeshyCard` QML 卡片实时显示生成进度；应用内填 key 走 ⋯ → Meshy API Key…（`MESHY_API_KEY`）。
- **v1.5.5** — **DeepSeek V4 API 适配 + JSON Output**：新增 `deepseek-v4-flash` / `deepseek-v4-pro` 模型，支持显式 `thinking` 参数和 `reasoning_effort`。旧模型（`deepseek-chat` / `deepseek-reasoner`）保留兼容（2026/07/24 废弃）。默认模型迁移至 `deepseek-v4-flash`。`chat_stream()` / `chat()` 新增 `response_format` 参数；反思模块使用 `json_object` 模式确保可靠的 JSON 输出。V4 模型定价、上下文限制和功能配置已添加。
- **v1.5.4** — **长期记忆系统全局开关**：新增记忆系统启用/禁用开关。多项修复。
- **v1.5.3** — **记忆管理器对话框**：新增 `MemoryManagerDialog` UI，支持浏览、编辑、删除和导出语义记忆。支持 `/memories` 命令。
- **v1.5.2** — **进度体验与横幅 Release Notes**：更新进度指示器和更新通知横幅内容。
- **v1.5.1** — **Wrangle run_over 修复**：修复 wrangle `class`（run_over）参数映射，匹配 Houdini 参数菜单值。
- **v1.5.0** — **自定义提供商 + capture_viewport**：新增 **Custom Model** 提供商 — 用户可配置 URL、API Key、模型名、上下文限制、Vision 和 Function Calling 支持；兼容任何 OpenAI 兼容端点（LM Studio、vLLM 等）。新增 `capture_viewport` 工具用于视觉验证 — 截取 3D 视口截图，返回 base64 JPEG 给视觉模型或保存到文件。`execute_python` 新增 stop-event 保护和 30s 超时。Agent 模式移除基于意图的工具过滤。
- **v1.4.3** — **Cook 死锁防护**：修复 Agent 工具执行期间 cook 操作导致的死锁，通过延迟 Houdini 场景评估解决。
- **v1.4.2** — **MCP Client 类型修复**：MCP Client 模块类型注解小修。
- **v1.4.0** — **OpenRouter 提供商**：新增 OpenRouter 集成，16 个模型覆盖 Claude、GPT、Gemini、DeepSeek、Grok、Llama、Qwen、Mistral，单一 API Key。Skill 参数类型 `float` 映射为 JSON Schema `number`。多项稳定性修复。
- **v1.3.4** — **ToolRegistry 与插件系统全面升级**：新增统一 `ToolRegistry` 单例，集中管理核心工具、技能和插件工具，支持基于模式的访问控制（`agent`/`ask`/`plan_planning`/`plan_executing`）和标签分类（`readonly`/`geometry`/`network`/`system`/`docs`/`skill`/`task`/`plugin`）。技能自动注册为 `skill:xxx` 工具。用户技能目录支持（可配置）。插件管理器重构为 3 标签页 UI（插件/工具/技能），支持单工具启用/禁用开关。装饰器 API（`@hook`/`@tool`/`@ui_button`）通过 `_apply_decorators` 正式生效。MCP Client 新增 ToolRegistry 降级分发。模式安全守卫迁移至 `ToolRegistry.is_tool_allowed_in_mode()`。macOS 线程安全修复：移除 `BlockingQueuedConnection` 槽中的 `processEvents()` 防止重入崩溃；新增主线程断言；工具超时增加到 60s。规则编辑器 UI 重新设计，使用 `QStackedWidget` 分离空状态/编辑器视图，暖卡其色主题。
- **v1.3.3** — **插件与输入法修复**：修复插件管理器「打开插件文件夹」按钮失效（缺少 `import os`）。macOS PySide2 中文输入法全面修复 — 重写 `inputMethodQuery` 提供光标矩形/周边文本/光标位置给 macOS NSTextInputClient；设置 `StrongFocus` 焦点策略和 `ImhNone` 提示；增强 `focusInEvent` 强制输入法重新激活；`inputMethodEvent` 新增 `commitString` 降级插入。插件管理器和规则编辑器对话框统一为暖卡其色主题（之前为冷色调蓝灰）。新增 `PLUGIN_DEV_GUIDE.md` 插件开发文档。
- **v1.3.2** — **用户规则系统**：类似 Cursor Rules 的自定义上下文规则 — 通过规则编辑器对话框管理 UI 规则（创建/编辑/删除/启用禁用，存储在 `config/user_rules.json`）+ `rules/` 目录下的文件规则（`.md`/`.txt` 自动加载）。所有启用规则合并后以 `<user_rules>` 标签注入系统提示词。规则集成到系统提示词构建流水线。
- **v1.3.1** — **插件 Hook 系统**：外部社区扩展架构 — `HookManager` 单例支持事件注册/分发（7 个事件：request/tool/content/session 的前后钩子），`PluginLoader` 扫描 `plugins/` 目录，`PluginContext` API（钩子、工具、按钮、设置、聊天卡片），外部工具注册（AI Function Calling），`PluginManagerDialog` 带启用/禁用/重载/设置 UI，`PluginSettingsPage` 从 Schema 自动生成表单，装饰器 API（`@hook`/`@tool`/`@ui_button`），示例插件模板，Glassmorphism 风格样式，i18n 支持。
- **v1.3.0** — **Plan 模式自动续接**：修复 AI 过早终止 Plan 执行的问题。在 `agent_loop_stream` 中新增 `on_plan_incomplete` 回调 — 当 AI 返回纯文本但计划仍有待完成步骤时，注入包含最新计划进度的「续接」用户消息强制继续。增强 Plan 执行提示词，加入严格的「永不提前停止」纪律。`update_plan_step` 返回更丰富的进度摘要（如「已完成 3/10 步骤」）。每个会话最多 3 次续接尝试，防止无限循环。
- **v1.2.9** — **更新通知与 Plan DAG 修复**：新增 `UpdateNotificationBanner` 组件 — 输入区上方轻量横幅（不在聊天流中），带「立即更新」和关闭按钮。Plan 模式 DAG 架构图现在完整显示，不再截断（移除 400px `setFixedHeight` 高度限制）。
- **v1.2.8** — **撤销快照修复**：修复容器节点撤销 — 子节点现在完全恢复，通过 `createNode` 传入 `run_init_scripts=False` 和 `load_contents=False` 阻止默认子节点创建，然后从快照递归恢复子节点。修复「全部撤销」创建重复节点 — 移除 `_undo_all_ops` 中冗余的双重执行。
- **v1.2.7** — **PySide2 输入法支持**：在 `ChatInput` 中启用中文输入法 — 显式设置 `WA_InputMethodEnabled`，通过 `_ime_composing` 标志追踪输入法组合状态，防止 `keyPressEvent` 拦截输入法候选词确认。
- **v1.2.6** — **流式内容修复**：修复多轮 Agent 循环内容粘连 — 保留流式管道中的纯换行 chunk，跨迭代自动注入 `\n\n` 分隔符。
- **v1.2.5** — **README 与 Release 更新**：全面更新 README — 记录 Plan 模式（3 个工具：`create_plan`、`update_plan_step`、`ask_question`；交互式 PlanViewer 带 DAG 流程图）、大脑启发式长期记忆系统（5 个模块：记忆存储、Embedding、奖励引擎、反思模块、成长追踪器）、双语 i18n 系统，工具总数更新至 38+，扩展Duojie模型列表（13 个模型覆盖 Claude、Gemini、GLM、Kimi、MiniMax、Qwen），更新项目结构含所有新文件，新增 Plan 模式、记忆系统和国际化架构章节。
- **v1.2.4** — **现代 UI：暖色调主题与紧凑布局**：视觉刷新 — CursorTheme 调色板转向暖卡其色调，药丸式开关样式。Header 和输入区域重新设计为紧凑单行布局。Provider/模型选择器、Web/Think 开关和溢出菜单合并为一行。隐藏按钮移入溢出菜单使界面更清爽。
- **v1.2.3** — **双语 i18n 系统与温度调优**：完整国际化 — `i18n.py` 模块含 `tr()` 函数，800+ 条中英文翻译。溢出菜单中语言切换，即时重译 UI（Header、输入区域、会话标签、系统提示词）。语言偏好通过 QSettings 持久化。针对不同提供商和模型的 Temperature 参数调优。
- **v1.2.2** — **Anthropic Messages 协议适配层与 Think 开关生效**：为 Duojie 的 GLM-4.7、GLM-5 模型新增完整 Anthropic Messages API 兼容层 — 消息格式转换（system 提取、多模态图片转换、tool_use/tool_result 块、严格角色交替）、工具定义转换（OpenAI function → Anthropic input_schema）、流式 SSE 解析器（支持 thinking/text/tool_use delta）、非流式回退。新增 `DUOJIE_ANTHROPIC_API_URL` 端点和 `_DUOJIE_ANTHROPIC_MODELS` 注册表实现自动协议路由。**Think 开关真正生效**：`_think_enabled` 标志控制 `<think>` 块内容和原生 `reasoning_content` 是否显示 — 关闭 Think 时静默丢弃思考内容，不再显示。适用于 XML `<think>` 标签解析和原生推理字段（`reasoning_content`、`thinking_content`、`reasoning`）。**思考字段统一**：OpenAI 协议分支现在检查 3 种可能的思考内容字段名，兼容不同提供商。**新增模型**：`glm-4.7`、`glm-5` 加入 Duojie 提供商，200K 上下文，支持提示缓存。
- **v1.2.1** — **流式 VEX 代码预览**：新增类似 Cursor Apply 的实时代码书写预览 — AI 通过 `create_wrangle_node` 或 `set_node_parameter` 写入 VEX 代码时，`StreamingCodePreview` 组件逐字符显示代码书写过程。基于新增的 `tool_args_delta` SSE 事件，在流式输出期间广播 tool_call 参数增量。包含不完整 JSON 解析器从部分 JSON 中提取 VEX 代码字段。工具执行完成后预览自动消失，由 `ParamDiffWidget` 接替。**AIResponse 高度修复**：`_auto_resize_content` 改用 `block.layout().lineCount()` 统计真实视觉行数，修复流式追加时高度不准问题。**ParamDiffWidget 折叠重设计**：多行 diff 默认折叠但露出 120px 预览窗口（QScrollArea），而非完全隐藏。
- **v1.2.0** — **Glassmorphism UI 全面升级**：完整视觉重设计 — `CursorTheme` 调色板从 VS Code 灰色系（`#1e1e1e`）升级为深邃蓝黑系（`#0f1019`），边框改用 `rgba()` 半透明，强调色更鲜艳。**AuroraBar 流光边框**：AI 回复期间左侧显示 3px 银白流动渐变光带，完成后凝固为极淡银灰。**输入框呼吸光晕**：AI 运行期间正弦波驱动输入框边框银灰⇌亮白呼吸效果。**玻璃面板投影**：Header 和 Input 面板添加 `QGraphicsDropShadowEffect` 柔和阴影增加层次感。**Agent/Ask 模式下拉框**：原双 CheckBox 互斥切换改为 `QComboBox`，放在输入框左侧，通过 QSS 属性选择器动态着色。**SimpleMarkdown 颜色适配**：标题、表格、链接、列表、引用块中所有内联 HTML 颜色更新为新蓝黑系。**QSS 模板大幅重写**：`style_template.qss` 599 行插入 / 500 行删除，全面适配新主题。
- **v1.1.4** — **集中式 QSS 主题系统与字号缩放**：重大 UI 架构重构 — 7 个文件中的所有内联 `setStyleSheet()` 替换为 `setObjectName()` 选择器，统一由 `style_template.qss`（1497 行）控制。新增 `ThemeEngine` 管理 QSS 模板渲染与字号缩放令牌（`{FS_BODY}`、`{FS_SM}` 等）。**字号缩放**：`Ctrl+=`/`Ctrl+-` 放大缩小、`Ctrl+0` 重置，Header 新增 "Aa" 按钮弹出 `FontSettingsDialog` 滑块实时预览。缩放偏好通过 `QSettings` 持久化。**动态状态样式**：上下文标签、Key 状态、优化按钮改用 QSS 属性选择器（`[state="warning"]`、`[state="critical"]`）替代运行时 `setStyleSheet` 调用。**CursorTheme 清理**：从 `main_window.py`、`session_manager.py`、`chat_view.py` 移除直接 `CursorTheme` 导入 — 样式完全由 QSS 驱动。
- **v1.1.3** — **更新器 ETag 缓存**：自动更新器现使用 HTTP ETag 条件请求 — 304 响应不计入 GitHub API 速率限制配额。新增 `cache/update_cache.json` 存储 ETag 和 release 数据。遇到 403 限流或网络异常时，自动降级使用缓存的 release 数据而非直接失败。改善版本号解析的错误处理。移除尚未集成的 `theme.py`。
- **v1.1.2** — **节点布局工具**：新增 `layout_nodes` 工具，支持 3 种策略 — `auto`（智能，使用 NetworkEditor.layoutNodes 或 moveToGoodPosition）、`grid`（固定宽度网格排列）、`columns`（基于拓扑深度的分列布局，可调间距）。新增 `get_node_positions` 查询节点坐标。**布局工作流规则**：System Prompt 强制执行顺序：创建节点 → 连接 → verify_and_summarize → layout_nodes → create_network_box（布局必须在 NetworkBox 之前，因为 fitAroundContents 依赖节点位置）。**Widget 闪烁修复**：`CollapsibleSection` 和 `ParamDiffWidget` 将 `setVisible` 调用移到 `addWidget` 之后，防止无 parent 窗口闪烁。
- **v1.1.1** — **英文 System Prompt 与裸节点名自动解析**：System Prompt 全面改写为英文以提升多模型兼容性（通过 `CRITICAL: You MUST reply in Simplified Chinese` 指令确保中文回复）。**裸节点名自动解析**：新增 `_resolve_bare_node_names()` 后处理器，自动将 AI 回复中的裸节点名（如 `box1`）替换为完整绝对路径（如 `/obj/geo1/box1`），数据来源为会话级节点路径映射（从工具结果中收集）。安全规则：仅替换以数字结尾的名称、仅在唯一路径映射时替换、跳过代码块、跳过已有路径成分。**Labs 目录英文标签**：`doc_rag.py` 中 Labs 分类名切换为英文。**NetworkBox 分组阈值**：调整为 6 个以上节点才创建 NetworkBox，避免小组过度封装。
- **v1.1.0** — **性能分析与扩展知识库**：新增 `perf_start_profile` / `perf_stop_and_report` 工具，基于 hou.perfMon 进行精确的 cook 时间和内存分析。新增 `analyze_cook_performance` Skill，快速诊断全网络 cook 时间排名和瓶颈节点（无需 perfMon）。**扩展知识库**：新增 5 个专题知识库 — SideFX Labs（301KB，含自动注入的节点分类目录）、HeightField/地形（249KB）、Copernicus/COP（87KB）、MPM 求解器（91KB）、机器学习（53KB）；知识库触发关键词从纯 VEX 扩展至全领域。**Labs 目录注入**：系统提示词动态注入 Labs 节点分类目录，AI 可主动推荐 Labs 工具用于游戏开发、纹理烘焙、地形生成、程序化创建等场景。**通用节点变更检测**：`execute_python`、`run_skill`、`copy_node` 等修改类工具执行前后自动快照网络子节点，检测到变更时生成 checkpoint 标签和撤销入口（之前仅 `create_node` / `set_node_parameter` 有此功能）。**连接端口名称**：`get_network_structure` 及所有连接关系显示中新增 `input_label`（如 `First Input(0)`），便于理解数据流方向。**思考区块默认展开**：`ThinkingSection` 默认展开且结束后保持展开状态（用户偏好）。**障碍协作规则**：系统提示词明确禁止 AI 在遇到障碍时放弃方案，要求暂停并清晰描述障碍和所需用户操作。**性能优化策略**：系统提示词内置 6 种常见优化手段（Cache 节点、避免 time dependent 表达式、VEX 替代 Python SOP、减少散点数量、Packed Primitives、for-each 循环审查）。**待确认操作清理**：清空对话时正确重置批量操作栏和待确认列表。
- **v1.0.5** — **PySide2/PySide6 兼容**：统一 `qt_compat.py` 兼容层自动检测 PySide 版本，所有模块从单一源导入。`invoke_on_main()` 辅助函数抽象 `QMetaObject.invokeMethod`+`Q_ARG`（PySide6）vs `QTimer.singleShot`（PySide2）差异。支持 Houdini 20.5（PySide2）到 Houdini 21+（PySide6）。**流式输出性能修复**：`AIResponse.content_label` 从 `QLabel.setText`（O(n) 全文重排）切换为 `QPlainTextEdit.insertPlainText`（O(1) 增量追加），彻底消除长回复流式输出卡顿。通过 `contentsChanged` 信号自动调整高度。缓冲刷新阈值提升至 200 字符 / 250ms。**图片内容剥离**：`AIClient` 新增 `_strip_image_content()` 方法，从旧消息中剥离 base64 `image_url`，防止 413 上下文溢出；集成到 `_progressive_trim`（按裁剪级别保留 2→1→0 张近期图片）和 `agent_loop_auto`/`agent_loop_json_mode`（非视觉模型预处理剥离）。**Cursor 风格图片生命周期**：仅当前轮次的用户消息为视觉模型保留图片，旧轮次自动转为纯文本。**@提及键盘导航**：上下箭头在补全列表中导航，Enter/Tab 选中，Escape 关闭，鼠标点击和失焦自动收起弹窗。**Token 分析面板**：记录改为倒序显示（最新优先）。**DeepSeek 上下文限制**：从 64K 更新为 128K（`deepseek-chat` 和 `deepseek-reasoner`）。**Wrangle class 参数映射**：系统提示词新增 run_over class 整数值对应关系（0=Detail, 1=Primitives, 2=Points, 3=Vertices, 4=Numbers），方便 `set_node_parameter` 设置。**渐进裁剪调优**：Level 2 保留 3 轮（原 5 轮），Level 3 保留 2 轮（原 3 轮）；`isinstance(c, str)` 类型守卫防止多模态 tool 内容导致崩溃。
- **v1.0.4** — **Mixin 架构拆分**：`ai_tab.py` 拆分为 5 个聚焦的 Mixin 模块（`HeaderMixin`、`InputAreaMixin`、`ChatViewMixin`、`AgentRunnerMixin`、`SessionManagerMixin`），提升可维护性。**NetworkBox 工具**：新增 3 个工具 — `create_network_box`（语义颜色预设：input 蓝/processing 绿/deform 橙/output 红/simulation 紫/utility 灰，可直接包含节点）、`add_nodes_to_box`、`list_network_boxes`；`get_network_structure` 增强支持 `box_name` 钻入模式和概览模式（自动折叠 box 节省 Token）。**NetworkBox 分组规范**：系统提示词要求 AI 在每个逻辑阶段完成后将节点打包到 NetworkBox 中（每组至少 6 个节点），并提供层级导航准则。**确认模式**：`AgentRunnerMixin` 为破坏性工具（创建/删除/修改）添加执行前确认对话框。**思考区块重构**：`ThinkingSection` 从 `QLabel` 切换为 `QPlainTextEdit`，自带滚动条和动态高度计算（与 `ChatInput` 同方案），最大高度 400px。**脉冲指示器**：`PulseIndicator` 动画透明度脉冲圆点，表示"进行中"状态。**工具状态栏**：`ToolStatusBar` 在输入框下方实时显示工具执行状态。**节点补全弹窗**：`NodeCompleterPopup` 支持 `@` 提及自动补全节点路径。**更新器重构**：改用 GitHub Releases API（而非基于 branch 的 VERSION 文件检查），缓存 `zipball_url`。**训练数据导出**：支持多模态消息内容提取（剥离图片，保留 list 格式中的文本）。**模块重载**：所有 Mixin 模块加入重载列表；`MainWindow` 引用重载后刷新；旧窗口调用 `deleteLater()` 干净销毁。
- **v1.0.3** — **Agent / Ask 模式**：输入区域下方 Radio 风格切换 — Agent 模式拥有全部工具权限；Ask 模式限制为只读/查询工具，带白名单守卫和系统提示词约束。**Undo All / Keep All**：批量操作栏追踪所有待确认的节点/参数变更，"Undo All" 按逆序撤销，"Keep All" 一键全部确认。**深度思考框架**：`<think>` 标签现在要求结构化 6 步流程（理解→现状→方案→决策→计划→风险），附带明确的思考原则。**自动更新器**：`VERSION` 文件用于语义版本追踪；启动时静默检查 GitHub；一键下载+覆盖+重启，带进度对话框；更新时保留 `config/`、`cache/`、`trainData/`。`tools_override` 参数支持模式级工具过滤。ParamDiff 默认展开。参数值未变时跳过 undo 快照。
- **v1.0.2** — **参数 Diff UI**：`set_node_parameter` 显示内联红绿 diff（标量值）和可折叠统一 diff（多行 VEX 代码），支持一键撤销恢复旧值（标量/元组/表达式）。**用户消息折叠**：超过 2 行的消息自动折叠，点击展开/收起。**场景感知 RAG**：用选中节点类型增强检索查询，根据对话长度动态调整注入量（400/800/1200 字符）。**持久化 HTTP Session**：连接池复用，消除每轮 TLS 握手开销。**预编译正则**：XML 标签清洗模式类级编译一次。**消息清洗脏标志**：无新 tool 消息时跳过 O(n) 遍历。**去除工具间延迟**：Houdini 工具执行之间不再 sleep。
- **v1.0.1** — **图片放大预览**：点击缩略图弹出全尺寸查看窗口。**`<think>` 标签强制规则升级**：系统提示词将缺失标签视为格式违规；工具执行后的后续回复同样要求标签。**健壮的 usage 解析**：统一处理 DeepSeek、OpenAI、Anthropic 和 Factory/Duojie中转的缓存命中/未命中/写入指标（含首次诊断输出）。**精确节点路径提取**：`_extract_node_paths` 按工具类型使用专用正则，避免提取父网络等上下文路径。**多模态 Token 计算**：图片按 ~765 Token 估算，预算跟踪更准确。**Duojie 思考模式**：弃用 `reasoningEffort` 参数（实测无效），改为纯 `<think>` 标签提示。工具 Schema：数组参数值增加 `items` 类型提示。
- **v1.0.0** — **图片/多模态输入**：支持粘贴/拖拽/文件选择器附加图片，发送前缩略图预览，模型视觉能力自动检测。**Wrangle run_over 指导**：系统提示词新增 VEX 执行上下文选择规则（防止错误的 run_over 模式）。**新增模型**：`gpt-5.3-codex`、`claude-opus-4-6-normal`、`claude-opus-4-6-kiro`。**代理 tool_call 修复**：健壮拆分中转服务拼接的 `{...}{...}` arguments。**旧模块清理**：启动时自动清理 `HOUDINI_HIP_MANAGER` 残留模块。
- **v0.6.1** *(dev)* — 可点击节点路径、Token 费用追踪（tiktoken + 按模型计费）、Token 分析面板、参数智能纠错提示、`verify_and_summarize` 优化（内置网络检查）、重复调用去重、文档查阅建议、连接指数退避重试、模型默认值更新（GLM-4.7、GPT-5.2、Gemini-3-Pro）
- **v0.6.0** *(dev)* — **Houdini Agent**：原生工具链、按轮次上下文裁剪、合并 `get_node_details` 到 `get_node_parameters`、Skill 系统（8 个分析脚本）、`execute_shell` 工具、本地文档 RAG、Duojie/Ollama 提供商、多会话标签页、线程安全工具分发、连接重试逻辑
- **v0.5.0** *(dev)* — 深色 UI 大更新：深色主题、可折叠区块、停止按钮、自动上下文压缩、代码高亮
- **v0.4.0** *(dev)* — Agent 模式：多轮工具调用、GLM-4 支持
- **v0.3.0** *(dev)* — 精简为纯 Houdini 工具
- **v0.2.0** *(dev)* — 多 DCC 架构
- **v0.1.0** *(dev)* — 初始原型

</details>

## Star 趋势

<a href="https://star-history.com/#Kazama-Suichiku/Houdini-Agent&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=Kazama-Suichiku/Houdini-Agent&type=Date&theme=dark">
    <img alt="Star history" src="https://api.star-history.com/svg?repos=Kazama-Suichiku/Houdini-Agent&type=Date" width="640">
  </picture>
</a>

## 作者

KazamaSuichiku

## 许可证

MIT
