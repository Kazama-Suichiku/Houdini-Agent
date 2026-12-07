# Change interface and behavior settings
<!-- related: keyboard, confirm-undo, updates, telemetry -->

The Settings window controls language, appearance, confirmation and session options. Most changes apply immediately.

## Open Settings

- Press `Ctrl+,`.
- Or click the account button at the bottom left of the sidebar and choose **Settings**.

The navigation on the left has three groups: the basic pages, **Extensions** (Memory, Skills, Apps) and **App** (Updates, About). Press `Esc` or the close button at the top right to close Settings.

## General

| Option | What it does |
|--------|--------------|
| **Interface language** | 中文 or English; also sets the language the agent replies in |
| **Ask before each action** | Asks you before changing the scene, writing files or running code (Meshy generation isn't included); see [Confirm and undo changes](help:confirm-undo) |
| **Suggest what to type next** | After each reply, shows a likely next message in grey in the composer: `Tab` fills it in, `Enter` sends it. Costs one small extra model request each time |
| **Auto-compact context** | When older messages are compacted into a summary: **Auto** waits until the context is nearly full; **Custom** sets 20%–85% with a slider; see [Reasoning effort, context and compaction](help:effort-context) |
| **Auto-scroll to latest** | Follows the reply to the bottom; pauses when you scroll up |
| **Anonymous usage statistics** (Privacy) | Counts credits used by Meshy jobs, with no conversations, scenes or prompt text; see [Anonymous usage statistics and how to turn them off](help:telemetry) |

## Appearance

| Option | Choices |
|--------|---------|
| **Theme** | Daylight, Graphite, Noir, Midnight |
| **Accent** | Warm, Clay, Steel, Celadon, Neutral |
| **Text** | Editorial (serif body), Modern (sans-serif), Mono (code-like) |
| **Density** | Compact, Standard, Roomy |
| **Text size** | Scales all text; after changing it you can click **Reset to 100%** |

The account menu also has quick **Theme** and **Language** switches, plus **Font & size**.

## Models, subscriptions and image generation

| Page | What it manages | Details |
|------|-----------------|---------|
| **Models & providers** | API keys, custom providers, the current model and reasoning effort, Meshy account | [Set up a model API key](help:api-keys) |
| **Subscriptions** | Subscription sign-in | [Sign in with a ChatGPT, Claude or Google account](help:subscription) |
| **Image generation** | Default image model | [Connect your Meshy account and check credits](help:meshy-account) |

## Sessions

| Option | What it does |
|--------|--------------|
| **Confirm before deleting a session** | Asks before a chat is deleted |
| **Export current conversation** | Click **Export…** to save the current chat as Markdown |
| **Always-allowed tools in this session** | Tools you chose to always allow when asked; click **Reset all** to clear them |
| **Project workspaces** | Click **Manage** to set instructions and settings tied to a .hip project |
| **Watch tasks** | Click **Open**; see [Set up watch and scheduled tasks](help:scheduled) |

## Extensions

- **Memory**: turn long-term memory on or off and view or edit memories and instruction files; see [Have the agent remember your preferences](help:memory).
- **Skills**: browse the available skills and set a user skill folder; see [Use and add skills](help:skills).
- **Apps**: see whether Houdini and Unreal Engine are connected, turn them on or off, and open them from here when they aren't running; see [Turning apps on and off](help:plugins).

## App

- **Updates**: current version, check for updates, and the background download switch; see [Update Houdini Agent](help:updates).
- **About**: the version number; **Status** shows the model in use and the Houdini connection; **Local data** shows where chats are cached and opens the current project folder.
