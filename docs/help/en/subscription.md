# Sign in with a ChatGPT, Claude or Google account
<!-- related: providers, api-keys, effort-context, meshy-generate -->

Sign in with a ChatGPT, Claude or Google account to use your subscription directly, with no API key.

## Supported subscriptions

| Subscription | Models | Also used for |
|--------------|--------|---------------|
| ChatGPT subscription | GPT models | Can be the default image model (Codex) |
| Claude subscription | Claude models | |
| Google Antigravity | Gemini and Claude models served by Antigravity | |

> [!WARNING]
> Signing in with a subscription isn't an official way for third-party tools to use these companies' models and may break their terms: Anthropic explicitly prohibits using Claude subscriptions in third-party tools, and signing in with a ChatGPT subscription or through Google Antigravity isn't an official third-party option either. Your account may be rate-limited, suspended or banned, and you bear any consequences and losses, including subscription fees already paid. See section 8 of the [Terms of Service](https://houdini-agent.com/community/terms.html). For reliable use, use an [API key](help:api-keys) instead. The sign-in window points this out as well.

## Sign in to a subscription

1. Press `Ctrl+,` to open Settings and choose **Subscriptions** on the left.
2. Click **Sign in** on the card you want.
3. In the window that opens, click **Sign in with browser**, then finish signing in and authorizing in the web page.
4. If the browser doesn't open, click **Copy sign-in link** and paste it into a browser yourself, or click **Open again**.
5. Once you're signed in, the window lists the account as **Signed in**. Click **Done**.
6. Click **Use** on the card, or pick one of that subscription's models from the composer's model list.

You can click **Cancel sign-in** at any point while signing in.

If sign-in doesn't finish, the window shows why. When it says a local port is in use, the program holding the port is named in parentheses; close it and sign in again. A sign-in process left over from an earlier attempt is ended automatically.

### Sign in to ChatGPT with a device code

If signing in through the default browser is awkward, the ChatGPT subscription also offers **Use device code**:

1. The window shows a code. Click **Copy**.
2. Click **Open page** and enter the code on the web page.

> [!TIP]
> In the CLI, type `/login codex`, `/login claude` or `/login antigravity`. The terminal shows the sign-in address and a code. See [hagent slash commands](help:cli-commands).

## Manage accounts

- **Settings › Subscriptions**: a signed-in card shows **Signed in**, and its button becomes **Manage account**, where you can see the account and **Sign out**.
- **Refresh subscription models** at the bottom of the window fetches the models your account can use again.
- When a subscription is signed in, the menu at the bottom left of the sidebar has **Subscription account** for quick access.
- In the composer's model list, the current account is shown under the subscription's models, with **Sign out** as well.

## Quota and reasoning effort

Subscription models use your own account's quota. They also support reasoning effort; higher effort uses more quota. See [Reasoning effort, context and compaction](help:effort-context).

## Generate images with a ChatGPT subscription

After signing in to ChatGPT, **Settings › Image generation › Default image model** gains a **ChatGPT subscription (Codex)** group. Choose one and the agent uses it for concept images. Click **Sync models** to update the list of image models. See [Generate 3D assets with Meshy](help:meshy-generate).

## How it works

Subscriptions run through a small proxy on your computer. The app downloads, verifies and manages it in `%LOCALAPPDATA%\HoudiniAgent\cpa\`. It only listens on the local machine, and your sign-in credentials stay on this computer.
