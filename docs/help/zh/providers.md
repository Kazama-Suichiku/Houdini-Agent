# 支持的模型供应商与切换模型
<!-- related: api-keys, subscription, effort-context, model-issues -->

Houdini Agent 支持多家模型供应商，也可以接入任何 OpenAI 或 Anthropic 兼容的接口；在输入框里随时可以切换模型。

## 内置供应商

| 供应商 | 接入方式 | 说明 |
|--------|----------|------|
| OpenRouter | API Key | 精选的 Claude、GPT、Gemini、DeepSeek、Grok 等模型 |
| OpenAI | API Key | GPT 系列 |
| DeepSeek | API Key | DeepSeek 系列，含支持图片的版本 |
| ChatGPT 订阅 | 账号登录 | 用 ChatGPT 订阅额度使用 GPT 模型，还可以用来生成图片 |
| Claude 订阅 | 账号登录 | Claude 模型 |
| Google 反重力 | 账号登录 | Antigravity 提供的 Gemini 和 Claude 模型 |

- API Key 的填法见 [如何配置模型 API Key](help:api-keys)。
- 账号登录见 [用 ChatGPT、Claude 或 Google 账号登录](help:subscription)。
- 还可以在「自定义供应商」里添加任意兼容接口（包括本地模型服务），每个可以配多个模型。那里已预置 Duojie 中转（一个 Key 使用 Claude、GPT、Grok），点「编辑」填入它的 API Key 即可使用，也可以像其它自定义供应商一样修改或删除。

> [!WARNING]
> Anthropic 不允许第三方工具使用 Claude 订阅，账号可能被拒绝或限制，是否使用请自行决定。

## 切换模型

1. 点输入框右下角的模型名。
2. 在「搜索模型…」里输入名字筛选，或按供应商分组浏览。当前用的供应商标着「当前」，未登录的订阅标着「未登录」。
3. 点一个模型即切换。

也可以输入 `/model 模型名` 直接切换，或在 设置 › 模型与供应商 里展开某个供应商点模型。

> [!NOTE]
> Agent 正在回复时不能切换模型，等本轮结束再换。

## 模型列表自动更新

各供应商的可用模型会定期从它们的接口拉取，设置 › 模型与供应商 会显示「模型更新于 …」。想马上刷新，点「刷新模型」，或在模型列表底部点「刷新模型列表」。订阅渠道的模型列表来自你的账号。

## 图片与视觉

只有支持视觉的模型能看到你附加的图片和视口截图。选了不支持视觉的模型时，图片不会发给它，只发送文字。自定义供应商的模型可以在编辑页打开「图片」开关，声明它能看图。

## 选模型的建议

- 模型必须支持函数调用（Function Calling），否则 Agent 无法操作场景。
- 需要连续调用很多工具的长任务，选能力强的大模型。
- 简单查询和问答可以用更快、更便宜的模型。

思考强度和上下文窗口见 [推理强度、上下文与压缩](help:effort-context)。
