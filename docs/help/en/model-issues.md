# Model errors

When a model request fails, a reply stops partway, or the assistant won't use tools, first check whether the app handled it on its own, then go through the settings below.

## What the app handles automatically

Some errors recover by themselves; the status bar shows what's happening and you don't need to do anything:

| Situation | What the app does |
|------|------------|
| The service is temporarily unavailable (rate limit, overload, 5xx error, dropped connection) | Waits a few seconds and retries, up to 3 times, showing the countdown in the status bar |
| The conversation is longer than the model's context limit | Compacts the older part of the conversation and retries |
| The current model doesn't accept images | Removes the images and retries |

Only after 3 failed retries does it stop and show the error. Wait a moment, then send again.

## Things to check yourself

### Invalid API key or no access

1. Open **Settings › Models & providers**.
2. Find the current provider under **Built-in providers** and click **API Key** to enter it again.
3. Make sure your network can reach that provider.

See [API keys](help:api-keys).

### No models in the list

Click **Refresh models** in **Settings › Models & providers**. "No models yet; try refreshing." under a provider usually means the key is missing or the network can't reach it.

### The assistant talks but never touches the scene

The model you picked must support tool calling (function calling). Switch to a model that does.

For a **Custom provider**, also make sure **API format** (**OpenAI** or **Anthropic**) on its edit page matches the protocol the endpoint really uses, and that the **Base URL** and model names are correct.

### Subscription errors

When signed in with a subscription you may see:

- A message that the subscription account is temporarily unavailable, usually because the quota is used up or rate limited. Wait a few minutes; if it keeps happening, sign out and sign in again.
- A message that the upstream connection closed before output started. This is usually a brief hiccup on the provider's side; just send again.

See [Subscriptions](help:subscription).

## Try another model

If the problem only happens with one model, switch models from the picker in the composer, or type `/model` to open the list. For context and reasoning effort, see [Effort and context](help:effort-context).

## Where errors are recorded

Request errors are written to `agent_events.log` in `%LOCALAPPDATA%\HoudiniAgent`. To report a problem, see [Logs and feedback](help:logs-feedback).
