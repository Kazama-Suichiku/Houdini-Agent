<p align="center">
  <img src="assets/brand/mark-color.svg" width="84" alt="Houdini Agent">
</p>

<h1 align="center">Houdini Agent</h1>

<p align="center"><b>在 SideFX Houdini、Unreal Engine、Unity 和 Blender 里干活的 AI Agent。</b><br>描述你想要的场景，它来搭节点网络、写 VEX、渲染，看过结果再把不对的地方改好。</p>

<p align="center">
  <a href="https://github.com/Kazama-Suichiku/Houdini-Agent/releases/latest"><img alt="release" src="https://img.shields.io/github/v/release/Kazama-Suichiku/Houdini-Agent?color=E85D3A&label=release"></a> <a href="https://github.com/Kazama-Suichiku/Houdini-Agent/releases"><img alt="downloads" src="https://img.shields.io/github/downloads/Kazama-Suichiku/Houdini-Agent/total?color=E85D3A"></a> <a href="https://github.com/Kazama-Suichiku/Houdini-Agent/stargazers"><img alt="stars" src="https://img.shields.io/github/stars/Kazama-Suichiku/Houdini-Agent?style=flat&color=E85D3A"></a> <img alt="Houdini 19.5+" src="https://img.shields.io/badge/Houdini-19.5%2B-FF4713"> <img alt="Unreal Engine 5.5+" src="https://img.shields.io/badge/Unreal_Engine-5.5%2B-313131"> <img alt="Unity 2022.3+" src="https://img.shields.io/badge/Unity-2022.3%2B-222C37"> <img alt="Blender 4.2+" src="https://img.shields.io/badge/Blender-4.2%2B-F5792A"> <img alt="Windows 10/11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4"> <img alt="MIT" src="https://img.shields.io/badge/license-MIT-555">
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
    <td width="33%" valign="top"><b>也能操作 Unreal、Unity 和 Blender</b><br>直接在运行中的编辑器里干活：关卡、材质、蓝图和 C# 脚本、几何节点、动画、游戏界面。</td>
    <td width="33%" valign="top"><b>自己检查结果</b><br>截取视口、读取报错和 cook 耗时，有问题先修好再汇报。</td>
  </tr>
  <tr>
    <td width="33%" valign="top"><b>场景面板</b><br>用通俗的滑块和预设绑定 Houdini 或 Unreal 的参数，不熟悉软件的人也能调整结果。</td>
    <td width="33%" valign="top"><b>80 多个内置 Skill</b><br>其中 38 个用于 Houdini，按 Houdini 21 核对过：地形、FLIP、RBD、Karma、USD 等；其余用于 Unreal、Unity、Blender 和 Meshy。</td>
    <td width="33%" valign="top"><b>模型随你选</b><br>Claude、GPT、Gemini、DeepSeek 等，可以用 API Key，也可以登录订阅账号。</td>
  </tr>
</table>

## 工作方式

<p align="center"><img src="docs/readme/how-it-works.svg" width="860" alt="Houdini Agent 工作方式"></p>

## 快速开始

**系统要求：** Windows 10/11 x64，以及你想让 Agent 操作的软件，装了哪个就用哪个：

| 软件 | 版本 | 连接方式 |
|------|------|----------|
| Houdini | 19.5 及以上 | 给找到的每个 Houdini 版本装一个小插件包 |
| Unreal Engine | 5.5 及以上 | Agent 打开编辑器时自动加载，也能连接已经打开的编辑器 |
| Unity | 2022.3 LTS 及以上 | 在工程里放一个只在编辑器里运行的小包 |
| Blender | 4.2 LTS 及以上 | 给找到的每个 Blender 版本放一个启动脚本 |

1. 从[官网](https://houdini-agent.com)或 [Releases](https://github.com/Kazama-Suichiku/Houdini-Agent/releases/latest) 下载 `HoudiniAgent-Setup-<版本>.exe` 并运行，按用户安装，不需要管理员权限。
2. 第一次启动时勾选你用的软件，然后自己打开它，或让 Agent 打开工程，之后会自动连接。如果 Houdini 或 Blender 之前就开着，需要重启一次。
3. 在 **设置 › 模型与供应商** 里填 API Key，或登录 ChatGPT、Claude、Google 订阅账号。
4. 在对话框里描述你想做的事。

软件会在后台自动更新，新版本下载好后提示你重启。

## 不只是一个聊天窗口

- **三种模式**：*Agent* 修改场景；*Ask* 只读；*Plan* 先提问、出一份可编辑的计划，再一步步执行。
- **默认安全**：场景改动按撤销步骤分组，可以逐条保留或撤销；检查点能回滚整个任务；可选的确认模式会在每次改动前询问。危险的 Python 和 Shell 命令会被拒绝。
- **面向真实场景**：像改文件一样读写节点代码，后台渲染 ROP，可以同时操作多个 Houdini，导出的视频和图片序列直接在对话里播放，按 Esc 立即停止。
- **模型**：DeepSeek、OpenAI、OpenRouter、ChatGPT / Claude / Google 订阅，或任何 OpenAI / Anthropic 兼容接口。
- **软件之间搬模型**：在 Houdini、Blender、Unreal、Unity 之间搬模型，自动换算轴向、单位和缩放。
- **插件**：从 1000 多项的目录里安装 Skill 包和连接器，例如 GitHub、Notion、Figma、ComfyUI，也能搜索官方 MCP Registry。
- **定时任务**：软件开着时，可以每隔几分钟、每天或在指定时间执行一次提示词。
- **不写代码也能扩展**：Agent Skills（`SKILL.md`）、`HOUDINI_AGENT.md` 说明文件、文件式记忆、`hooks.json` 命令钩子和外部 MCP 服务器。
- **社区**：提问、分享教程、发布作品，在软件里或 [houdini-agent.com/community](https://houdini-agent.com/community/) 都可以。

## 命令行

`hagent` 在终端里运行同一个 Agent，会话、登录和 Skill 都和桌面程序共用。Windows 安装包自带。只装命令行版的话，Windows 和 Linux x64 都可以用一行命令：

```bash
curl -fsSL https://houdini-agent.com/install.sh | sh      # Linux
irm https://houdini-agent.com/install.ps1 | iex           # Windows PowerShell
npm install -g houdini-agent                              # 两者皆可，需要 Node.js 18+
```

```bash
hagent                                      # 交互模式
hagent -p "列出 /obj 下的节点" --mode Ask
hagent py "print(hou.hipFile.name())"       # 直接操作 Houdini，不经过 AI
hagent update                               # 更新到最新版本
```

### 在 Claude Code、Codex 等 Agent 里使用

任何能运行命令行的 Agent 都可以通过 `hagent` 使用 Houdini Agent 的 Skill 和工具，用的是它自己的模型，不需要在 Houdini Agent 里配置模型：

```bash
hagent instances                            # 查看连着的 Houdini、Unreal、Unity、Blender
hagent skills                               # 列出 80 多个 Skill
hagent skill terrain-heightfield            # 读其中一份
hagent tools --app unreal                   # 列出一个软件的工具（四个软件共 150 多个）
hagent tools create_node                    # 查看一个工具的参数（JSON Schema）
hagent tool ue_status                       # 调用工具，输出 JSON，截图存成文件
```

把下面这段加进项目的 `CLAUDE.md` 或 `AGENTS.md`，Agent 就知道怎么用了：

```markdown
用 `hagent` 命令行操作 Houdini、Unreal Engine、Unity 和 Blender。
- `hagent instances` 查看连着哪些软件。
- 动手前先用 `hagent skills` 找到对应的 Skill，再用 `hagent skill <名字>` 读完。
- `hagent tools --app <houdini|unreal|unity|blender>` 列出工具；`hagent tools <工具名>` 查看参数。
- 调用工具：`hagent tool <工具名> @args.json`，args.json 里是 JSON 对象形式的参数。
- Skill 里写着 `run_skill` 的地方，改用 `hagent skill <名字> [文件]`。
```

软件要先连上：装好桌面程序并打开一次。直接调用工具不会先询问，会直接改动场景，请先保存。详见[不经 AI 直接调用工具](https://houdini-agent.com/help/cli/cli-direct/)。

## 文档

- [帮助中心](https://houdini-agent.com/help/)：安装、全部功能、常见问题、命令行参考
- [更新日志](https://houdini-agent.com/help/release-notes/)

<details>
<summary>从源码构建</summary>

```bash
python launcher.py                          # 从源码运行
cd houdini_agent/ui_web && npm install && npm run build   # 先构建一次 Web 界面（npm run dev 可在浏览器里看模拟界面）
pytest                                      # 测试
./build_installer.ps1                       # 打包安装程序和命令行版
```

</details>

## Star 趋势

<a href="https://star-history.com/#Kazama-Suichiku/Houdini-Agent&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=Kazama-Suichiku/Houdini-Agent&type=Date&theme=dark">
    <img alt="Star history" src="https://api.star-history.com/svg?repos=Kazama-Suichiku/Houdini-Agent&type=Date" width="640">
  </picture>
</a>

## 许可证

MIT · 作者 KazamaSuichiku
