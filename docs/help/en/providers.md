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
2. Type in **Search models…** to filter, or browse by provider. The provider in use is marked **Current**.
3. Click a model to switch to it.

The list only shows providers you can use now: ones with an API key, subscriptions you're signed in to, and custom providers you added. A note below the list says how many others are hidden; set them up in **Manage providers…** and they appear.

You can also type `/model name`, or expand a provider in **Settings › Models & providers** and click a model.

> [!NOTE]
> You can't switch models while the agent is replying. Wait for the turn to end.

## Add a custom provider

1. Open **Settings › Models & providers** and click **Add provider** under **Custom providers**.
2. Enter a name, pick the API format (OpenAI or Anthropic), and fill in the Base URL and API key.
3. Click **Test connection & fetch models**. When it connects, it lists the endpoint's chat models (embedding, speech and image-generation models are left out).
4. Check the models you want. They're added to the model list below, with the context window and **Vision** switch filled in when the endpoint reports them. If the model list was empty and the endpoint returns 30 models or fewer, all of them start checked; uncheck the ones you don't need.
5. Click **Save**.

If the endpoint doesn't offer a model list, type the model names into the model list yourself.

## How model lists stay up to date

Each provider's available models are fetched from its API from time to time; **Settings › Models & providers** shows "Models updated …". To refresh now, click **Refresh models**, or **Refresh models** at the bottom of the model list. Subscription model lists come from your account.

## Images and vision

Only models with vision see the images you attach and viewport captures. With a model that has no vision, images aren't sent and only the text goes through. For a custom provider's model, turn on **Vision** in the editor to say it can read images.

## Tips for choosing a model

- The model must support function calling, or the agent can't work in the scene.
- For long tasks that chain many tool calls, use a strong, large model.
- For quick lookups and questions, a faster, cheaper model is fine.

For thinking effort and context windows, see [Reasoning effort, context and compaction](help:effort-context).
