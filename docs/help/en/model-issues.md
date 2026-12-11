# Fix model errors or a model that won't use tools
<!-- related: api-keys, providers, subscription, logs-feedback -->

When a model request fails, a reply stops partway, or the agent talks but never touches the scene, first see whether the app handled it on its own, then check the settings below.

## What the app handles automatically

Some errors recover by themselves. The status bar shows what's happening, and you don't need to do anything:

| Situation | What the app does |
|-----------|-------------------|
| The service is temporarily unavailable (rate limit, overload, 5xx error, dropped connection) | Waits a few seconds and retries, up to 3 times, showing a countdown in the status bar |
| The conversation is longer than the model's context limit | Compacts the older part of the conversation and retries |
| The current model doesn't accept images | Removes the images and retries |

Only after 3 failed retries does it stop and show the error. Wait a moment, then send again.

## The API key is invalid or has no access

1. Open **Settings › Models & providers**.
2. Find the current provider under **Built-in providers** and click **API Key** to enter it again.
3. Make sure your network can reach that provider's API.

If you've set an environment variable (such as `OPENAI_API_KEY`), the app uses that key first, so check whether it has expired. See [Set up a model API key](help:api-keys).

## No models in the list

Click **Refresh models** in **Settings › Models & providers**. If a provider shows "No models yet; try refreshing.", the key is usually missing or the network can't reach it.

## The agent talks but never touches the scene

Check these in order:

1. **Mode**: is the bottom left of the composer set to Ask? Ask mode is read-only and never changes the scene.
2. **Houdini connection**: does the **Overview** tab of the right panel say **No Houdini connected**? See [Fix a Houdini connection problem](help:houdini-offline).
3. **Model capability**: the model must support tool calling (function calling). Switch to one that does and try again.
4. **Custom provider**: the **API format** on its edit page (**OpenAI** or **Anthropic**) must match the protocol the endpoint actually uses, and the **Base URL** and each model name must be correct.

## Subscription errors

When signed in with a subscription, you may see:

- A message that the subscription account is temporarily unavailable, usually because the quota is used up or rate limited. Wait a few minutes; if it keeps happening, sign out and sign in again.
- A message that the upstream connection closed before output started. This is usually a brief hiccup on the provider's side; just send again.

See [Sign in with a ChatGPT, Claude or Google account](help:subscription).

## Try another model

If the problem only happens with one model, switch models from the picker in the composer, or type `/model` to open the list.

## Where errors are recorded

Request errors are written to `agent_events.log` in `%LOCALAPPDATA%\HoudiniAgent`. To report a problem, see [Find logs and send feedback](help:logs-feedback).
