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

<p align="center"><img src="docs/readme/how-it-works.svg" width="860" alt="Houdini Agent 工作方式"></p>

## 快速开始

**系统要求：** Windows 10/11 x64 · Houdini 19.5 及以上 · 使用 UE 插件需要 Unreal Engine 5.5 及以上（可选）

1. 从[官网](https://houdini-agent.com)或 [Releases](https://github.com/Kazama-Suichiku/Houdini-Agent/releases/latest) 下载 `HoudiniAgent-Setup-<版本>.exe` 并运行，按用户安装，不需要管理员权限。
2. 启动 Houdini，或在软件里选一个版本启动。软件会给找到的每个 Houdini 版本装一个小插件包并自动连接，可以同时连接多个。
3. 在 **设置 › 模型与 Provider** 里填 API Key，或登录 ChatGPT、Claude、Google 订阅账号。
4. 在对话框里描述你想做的事。

软件会在后台自动更新，新版本下载好后提示你重启。

## 不只是一个聊天窗口

- **三种模式**：*Agent* 修改场景；*Ask* 只读；*Plan* 先提问、出一份可编辑的计划，再一步步执行。
- **默认安全**：场景改动按撤销步骤分组，可以逐条保留或撤销；检查点能回滚整个任务；可选的确认模式会在每次改动前询问。危险的 Python 和 Shell 命令会被拒绝。
- **面向真实场景**：像改文件一样读写节点代码，后台渲染 ROP，可以同时操作多个 Houdini，按 Esc 立即停止。
- **模型**：DeepSeek、OpenAI、OpenRouter、ChatGPT / Claude / Google 订阅，或任何 OpenAI / Anthropic 兼容接口。
- **不写代码也能扩展**：Agent Skills（`SKILL.md`）、`HOUDINI_AGENT.md` 说明文件、文件式记忆、`hooks.json` 命令钩子和外部 MCP 服务器。
- **社区**：把做好的工具连同介绍页、图片和工程文件发布到 [houdini-agent.com/community](https://houdini-agent.com/community/)。

## 命令行

`hagent` 在终端里运行同一个 Agent，会话、登录和 Skill 都和桌面程序共用。Windows 安装包自带，另有 [Linux 版](https://houdini-agent.com/download/HoudiniAgent-CLI-linux-x64.tar.gz)。

```bash
hagent                                      # 交互模式
hagent -p "列出 /obj 下的节点" --mode Ask
hagent py "print(hou.hipFile.name())"       # 直接操作 Houdini，不经过 AI
```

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
