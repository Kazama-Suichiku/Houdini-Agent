# Supported providers and switching models
<!-- related: api-keys, subscription, effort-context, model-issues -->

Houdini Agent works with several model providers and with any OpenAI- or Anthropic-compatible endpoint. You can switch models from the composer at any time.

## Built-in providers

| Provider | How to connect | Notes |
|----------|----------------|-------|
| OpenRouter | API key | A curated set of Claude, GPT, Gemini, DeepSeek, Grok and other models |
| OpenAI | API key | GPT models |
| DeepSeek | API key | DeepSeek models, including a version that reads images |
| ChatGPT subscription | Account sign-in | GPT models on your ChatGPT plan; can also generate images |
| Claude subscription | Account sign-in | Claude models |
| Google Antigravity | Account sign-in | Gemini and Claude models served by Antigravity |

- To enter an API key, see [Set up a model API key](help:api-keys).
- To sign in with an account, see [Sign in with a ChatGPT, Claude or Google account](help:subscription).
- Under **Custom providers** you can also add any compatible endpoint, including a local model server, each with several models. The Duojie relay (Claude, GPT and Grok through one key) is pre-added there; fill in its API key to use it, or edit or delete it like any other custom provider.

> [!WARNING]
> Anthropic doesn't allow third-party tools to use Claude subscriptions, so your account may be refused or restricted. Whether to use it is your decision.

## Switch models

1. Click the model name at the bottom right of the composer.
2. Type in **Search models…** to filter, or browse by provider. The provider in use is marked **Current**; subscriptions you haven't signed in to are marked **Signed out**.
3. Click a model to switch to it.

You can also type `/model name`, or expand a provider in **Settings › Models & providers** and click a model.

> [!NOTE]
> You can't switch models while the agent is replying. Wait for the turn to end.

## How model lists stay up to date

Each provider's available models are fetched from its API from time to time; **Settings › Models & providers** shows "Models updated …". To refresh now, click **Refresh models**, or **Refresh models** at the bottom of the model list. Subscription model lists come from your account.

## Images and vision

Only models with vision see the images you attach and viewport captures. With a model that has no vision, images aren't sent and only the text goes through. For a custom provider's model, turn on **Vision** in the editor to say it can read images.

## Tips for choosing a model

- The model must support function calling, or the agent can't work in the scene.
- For long tasks that chain many tool calls, use a strong, large model.
- For quick lookups and questions, a faster, cheaper model is fine.

For thinking effort and context windows, see [Reasoning effort, context and compaction](help:effort-context).
