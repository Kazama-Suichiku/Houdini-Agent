# 连接 Meshy 账号与查看 credits
<!-- related: meshy-generate, asset-library, telemetry, subscription -->

用 Meshy 生成 3D 资产前，需要先连接你的 Meshy 账号。连接只需要一个 Meshy API Key，连上后资产库和余额会自动同步。

## 连接账号

1. 按 `Ctrl+,` 打开设置，选「模型与供应商」。
2. 在「3D 生成」里 Meshy 那一行点「API Key」。
3. 在「连接 Meshy 账号」窗口粘贴 Key（以 `msy_` 开头），点「保存」。

还没有 Key 时，点窗口里的「获取 API Key」，到 Meshy 网站申请。

也可以从这些地方打开同一个窗口：

- Meshy 资产库顶部账号条上的「登录 / 配置 Key」，见 [使用 Meshy 资产库](help:asset-library)。
- 命令行版里输入 `/key meshy`。
- 或者把 Key 写进用户环境变量 `MESHY_API_KEY`。

Key 只保存在这台电脑上。

## 查看余额和充值

连上后，设置 › 模型与供应商 › 「3D 生成」里的 Meshy 行显示剩余 credits。点这一行展开，能看到 Key 的末几位，旁边有：

| 按钮 | 作用 |
|------|------|
| 充值 | 打开 Meshy 的充值页面 |
| 退出 | 断开这个 Meshy 账号 |

要换一个 Key，点这一行上的「API Key」重新填。

资产库顶部也显示「Meshy 已连接」和「余额」。余额低于 20 credits 时，「充值」按钮会突出显示。命令行版里输入 `/meshy` 查看。

> [!WARNING]
> Meshy 生成不经过执行前确认，会直接消耗 credits。每次生成结束，卡片的摘要里会写明这次用了多少。

## 选择出概念图用的模型

Agent 出概念图时，使用 设置 › 图片生成 › 「默认生图模型」里选中的模型：

- Meshy 提供的生图模型；
- 登录 ChatGPT 订阅后，还可以选「ChatGPT 订阅（Codex）」下的模型，点「同步模型」更新列表。见 [用 ChatGPT、Claude 或 Google 账号登录](help:subscription)。

## 用量统计

程序会匿名统计通过 Houdini Agent 发起的 Meshy 任务消耗了多少 credits，不包含提示词原文和你的 Key，可以随时关闭。见 [匿名用量统计及如何关闭](help:telemetry)。
