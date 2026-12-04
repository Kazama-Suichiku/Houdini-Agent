# Providers

Houdini Agent works with several model providers and with any OpenAI- or Anthropic-compatible endpoint; you can switch models from the composer at any time.

## Built-in providers

| Provider | How to connect | Notes |
|----------|----------------|-------|
| Duojie | API key | One key for Claude, GPT, Grok, GLM and other models |
| OpenRouter | API key | A curated set of Claude, GPT, Gemini, DeepSeek, GLM, Grok and other models |
| OpenAI | API key | GPT models |
| DeepSeek | API key | DeepSeek models, including a version that reads images |
| GLM | API key | Zhipu GLM |
| ChatGPT subscription | Account sign-in | GPT models on your ChatGPT plan; can also generate images |
| Claude subscription | Account sign-in | Claude models. Anthropic does not allow third-party tools to use Claude subscriptions; your account may be restricted |
| Google Antigravity | Account sign-in | Gemini and Claude models served by Antigravity |

For keys see [API keys](help:api-keys); for sign-in see [Subscriptions](help:subscription). Under "Custom providers" you can also add any compatible endpoint, each with several models.

## Model lists update themselves

Each provider's available models are fetched from its API from time to time; Settings › Models & providers shows "Models updated …". To refresh now, click "Refresh models", or "Refresh models" at the bottom of the model list. Subscription model lists come from your account.

## Switching models

1. Click the model name at the bottom right of the composer.
2. Type in "Search models…" to filter, or browse by provider. The provider in use is marked "Current"; subscriptions you haven't signed in to are marked "Signed out".
3. Click a model to switch.

You can also type `/model name`, or expand a provider in Settings › Models & providers and click a model. You can't switch models while the agent is replying; wait for the turn to end.

## Images and vision

Only models with vision see the images you attach and viewport captures. With a model that has no vision, images are not sent and only the text goes through. For a custom provider's model, turn on "Vision" in the editor to say it can read images.

## Choosing a model

- For long tasks with many tool calls, use a strong, capable model.
- For quick questions, a faster and cheaper model is fine.
- The model must support function calling, or the agent cannot work in the scene.

For thinking effort and context windows, see [Effort and context](help:effort-context).
