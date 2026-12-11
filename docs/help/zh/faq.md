# 常见问题
<!-- related: install-launch, providers, confirm-undo, data-storage -->

关于 Houdini Agent 最常被问到的问题，每条都附有详细说明的链接。

## Houdini Agent 是什么？

Houdini Agent 是给 3D 和游戏制作用的 AI 助手，以 SideFX Houdini 为核心。你用自然语言描述要做的事，它会调用专用工具在 Houdini 里建节点、改参数、写 VEX、查报错、截图核对，并把每一步改动展示给你。它也能操作其它软件：Unreal Engine 和 Unity 随程序附带，在侧栏 **插件** 页启用即可，见 [让 Agent 连接 Unreal 编辑器](help:unreal) 和 [让 Agent 连接 Unity 编辑器](help:unity)；Blender 可以从插件目录添加连接器。Houdini 不是必需的，只用其中一个软件也行。

## 支持哪些系统和软件版本？

桌面版支持 Windows 10 / 11（64 位）和 Houdini 19.5 及以上版本，可以同时连接多个 Houdini；Unreal Engine 需要 5.5 及以上，Unity 需要 2022.3 LTS 及以上。命令行版 `hagent` 另外提供 Linux 包。见 [安装 Houdini Agent](help:install-launch) 和 [安装和启动命令行版 hagent](help:cli-install)。

## 必须开着 Houdini 才能用吗？

不是。聊天、处理文件、上网查资料、配置模型、Meshy 生成都不需要 Houdini 或其他 3D 软件，第一次启动时也可以一个软件都不选，或者只选 Unreal、Unity。只有读取和修改场景需要连接对应的软件：Houdini 开着时程序会自动连上；没开时，任务需要的话 Agent 会先问你再打开它，Unreal 和 Unity 也一样。见 [插件](help:plugins)。

## 需要付费吗？

Houdini Agent 以 MIT 许可证开源。模型和 Meshy 的用量由对应的服务商按你自己的账号计费：你可以填自己的 API Key，也可以用 ChatGPT、Claude 或 Google 订阅账号登录。见 [支持的模型供应商与切换模型](help:providers)。

## 应该选哪个模型？

模型必须支持函数调用（Function Calling）才能操作场景。需要连续调用很多工具的长任务，选能力强的大模型；简单查询可以用更快、更便宜的模型。也可以接入本地模型服务等任何 OpenAI 或 Anthropic 兼容接口，见 [如何配置模型 API Key](help:api-keys)。

## Agent 会把我的场景改坏吗？

每次改动都会以变更卡片显示，可以逐项或全部撤销；每次操作在 Houdini 里也是一个撤销步骤。程序还会在每轮第一次修改前自动给场景存检查点，不会覆盖你的 .hip。想在执行前逐个批准，打开「执行前确认」。见 [如何在执行前确认和撤销改动](help:confirm-undo) 和 [如何回退对话与恢复场景检查点](help:checkpoints)。

## 只想了解场景、不想让它改东西怎么办？

把输入框左下角的模式切到 Ask。Ask 模式只给 Agent 只读工具，不会修改场景。见 [Agent、Ask、Plan 三种模式怎么选](help:modes)。

## 为什么 Agent 只说话、不操作场景？

常见原因有几个：当前是 Ask 模式；Houdini 没连上，或 Houdini 插件被停用了；所选模型不支持函数调用，或自定义供应商的「API 格式」选错了。见 [模型报错或不调用工具怎么办](help:model-issues)。

## 我的对话和数据存在哪里？会发给谁？

对话、记忆和设置都保存在你的电脑上。只有完成任务所需的内容会发给你选择的模型供应商；Meshy 生成会把提示词和图片发给 Meshy。见 [数据存在哪、发给了谁](help:data-storage)。

## 能在终端或脚本里使用吗？

可以。命令行版 `hagent` 和桌面版共用同一套模型、登录和会话记录，支持交互对话、`-p` 非交互运行和 JSON 输出，还能不经 AI 直接调用 Houdini 工具。见 [安装和启动命令行版 hagent](help:cli-install)。

## 怎么更新？

安装版会在后台检查并下载新版本，下载完成后点「重启以更新」即可，也可以等下次重启时自动安装。见 [更新 Houdini Agent](help:updates)。

## 遇到问题怎么反馈？

在程序里打开 帮助 › 发送反馈…，写下你做了什么、发生了什么，诊断信息和最近的日志会自动附上。见 [如何查看日志和发送反馈](help:logs-feedback)。
