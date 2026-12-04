# API keys

Enter an API key for a model provider in Settings, or add your own compatible endpoint, and the agent is ready to work.

## Open the settings

Any of these works:

- Press `Ctrl+,` and choose "Models & providers" on the left.
- Click the model name in the composer and choose "Manage providers…" at the bottom of the list.
- Open the account menu at the bottom left of the sidebar and choose "Models & providers".

## Add a key for a built-in provider

1. In "Built-in providers", find the provider and click "API Key" on the right.
2. Paste the key in the dialog (the eye icon shows or hides it) and click "Save".
3. If it is not the current provider yet, click "Use".
4. Click the arrow left of the provider name to expand its models; click a model to switch to it.

The key is stored only on this computer and used for that provider's API.

| Provider | Environment variable |
|----------|---------------------|
| Duojie | `DUOJIE_API_KEY` |
| OpenRouter | `OPENROUTER_API_KEY` |
| OpenAI | `OPENAI_API_KEY` |
| DeepSeek | `DEEPSEEK_API_KEY` |
| GLM | `GLM_API_KEY` or `ZHIPU_API_KEY` |

When an environment variable is set, the app uses that key first.

ChatGPT subscription, Claude subscription and Google Antigravity need no key; their button reads "Sign in". See [Subscriptions](help:subscription).

## Add a custom provider

Any OpenAI- or Anthropic-compatible endpoint (a local model server, another relay, and so on) can be added:

1. Under "Custom providers", click "Add provider".
2. Enter a "Name" and pick the "API format": OpenAI or Anthropic. It must match the protocol the endpoint actually speaks.
3. Fill in the Base URL and API Key.
4. Under "Models", enter the model name and its "Context" size, and turn on "Vision" if the model can read images. Click "Add model" for more models.
5. Click "Save", then click "Use" in the list.

To change or remove it, click "Edit" on that provider; "Delete" is at the bottom of the editor.

## Refresh the model list

Model lists for the built-in providers update automatically from each provider from time to time. To update now, click "Refresh models" next to the "Built-in providers" heading. Without a network connection or key, the built-in list is used.

## Common problems

- The model never uses tools: it must support function calling; for a custom provider, check the API format.
- The API returns errors: check the key and that the address is reachable. See [Model errors](help:model-issues).

For an overview of providers and models, see [Providers](help:providers).
