# Subscriptions

Sign in with a ChatGPT, Claude or Google account and use your subscription quota directly, with no API key.

## Supported subscriptions

| Subscription | Models | Also used for |
|--------------|--------|---------------|
| ChatGPT subscription | GPT models | Can be the default image model (Codex) |
| Claude subscription | Claude models | |
| Google Antigravity | Gemini and Claude models served by Antigravity | |

Anthropic does not allow third-party tools to use Claude subscriptions; your account may be refused or restricted. Whether to use it is your decision. The sign-in window points this out as well.

## Sign in

1. Press `Ctrl+,` and choose "Subscriptions" on the left.
2. Click "Sign in" on the card you want.
3. In the window that opens, click "Sign in with browser" and finish signing in and authorizing in the web page.
4. If the browser doesn't open, click "Copy sign-in link" and paste it into a browser yourself, or click "Open again".
5. Once signed in, the window lists the account as "Signed in". Click "Done".
6. Click "Use" on the card, or pick one of that subscription's models from the composer's model list.

ChatGPT subscription also offers "Use device code": the window shows a code; click "Copy", then "Open page" and enter the code there. Handy when signing in through the default browser is awkward.

You can click "Cancel sign-in" at any point while signing in.

## Managing accounts

- Settings › Subscriptions: a signed-in card shows "Signed in" and its button becomes "Manage account", where you can see the account and "Sign out".
- "Refresh subscription models" at the bottom of the window fetches the models your account can use again.
- When a subscription is signed in, the menu at the bottom left of the sidebar has "Subscription account" for quick access.
- In the composer's model list, the current account is shown under the subscription's models, with "Sign out" as well.

## How it works

Subscriptions run through a small proxy on your computer. The app downloads, verifies and manages it in `%LOCALAPPDATA%\HoudiniAgent\cpa\`. It only listens on the local machine, and your sign-in credentials stay on this computer.

## Quota and effort

Subscription models use your own account's quota. Subscription models support reasoning effort; higher effort uses more quota. See [Effort and context](help:effort-context).

## Generating images with ChatGPT

After signing in to ChatGPT, Settings › Image generation › "Default image model" gains a "ChatGPT subscription (Codex)" group. Choose one and the agent uses it for concept images. Click "Sync models" to update the list of image models. See [Generate 3D with Meshy](help:meshy-generate).

Related: [Providers](help:providers), [API keys](help:api-keys).
