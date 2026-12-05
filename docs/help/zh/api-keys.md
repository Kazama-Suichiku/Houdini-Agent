# 如何配置模型 API Key
<!-- related: providers, subscription, model-issues, first-chat -->

Houdini Agent 需要一个模型才能工作。你可以给内置供应商填 API Key，也可以添加任何 OpenAI 或 Anthropic 兼容的接口。不想用 Key 的话，可以改用订阅账号登录，见 [用 ChatGPT、Claude 或 Google 账号登录](help:subscription)。

## 打开模型设置

任选一种方式：

- 按 `Ctrl+,` 打开设置，在左侧选「模型与供应商」。
- 点输入框里的模型名，在弹出列表底部点「管理供应商…」。
- 点侧栏左下角的账号菜单，选「模型与供应商」。

## 给内置供应商填 Key

1. 在「内置供应商」列表里找到要用的供应商，点右侧的「API Key」。
2. 在弹出的对话框里粘贴 Key（点眼睛图标可以显示或隐藏），点「保存」。
3. 如果它还不是当前供应商，点「使用」。
4. 点供应商名称左侧的箭头展开模型列表，点一个模型即切换过去。

Key 只保存在这台电脑上，只用于调用该供应商的接口。

### 用环境变量提供 Key

也可以把 Key 写进用户环境变量。设置了环境变量时，程序优先使用环境变量里的 Key。

| 供应商 | 环境变量 |
|--------|----------|
| OpenRouter | `OPENROUTER_API_KEY` |
| OpenAI | `OPENAI_API_KEY` |
| DeepSeek | `DEEPSEEK_API_KEY` |

例如在 PowerShell 里：

```powershell
[Environment]::SetEnvironmentVariable('DEEPSEEK_API_KEY', 'sk-xxx', 'User')
```

设置后重启 Houdini Agent 生效。

## 添加自定义供应商

本地模型服务、其他中转等任何 OpenAI 或 Anthropic 兼容的接口都可以添加：

1. 在「自定义供应商」一栏点「添加供应商」。
2. 填写「名称」，选择「API 格式」：OpenAI 或 Anthropic，要和接口实际使用的协议一致。
3. 填写 Base URL 和 API Key。
4. 在「模型列表」里填模型名和「上下文窗口」大小；模型能看图就打开「图片」开关。需要多个模型就点「添加模型」。
5. 点「保存」，再在列表里点「使用」。

要修改或删除，点该供应商的「编辑」，「删除」在编辑页底部。

列表里预置了 **Duojie**：一个 Key 使用 Claude、GPT、Grok 的中转。点「编辑」，把 Duojie 的 Key 粘贴到「API Key」，保存后点「使用」。不需要的话直接删除，之后不会再自动加回来。

> [!IMPORTANT]
> 模型必须支持函数调用（Function Calling），否则 Agent 无法操作场景。自定义供应商选错「API 格式」也会导致模型不调用工具。

## 刷新模型列表

内置供应商的模型列表会定期从各家接口自动更新。想马上更新，点「内置供应商」标题旁的「刷新模型」。没有网络或没有 Key 时使用内置清单。

## 遇到问题

- 接口报错、列表里没有模型、模型只说话不操作：见 [模型报错或不调用工具怎么办](help:model-issues)。
- 想了解每家供应商提供什么：见 [支持的模型供应商与切换模型](help:providers)。
