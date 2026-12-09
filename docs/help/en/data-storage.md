# Where your data is stored and who receives it
<!-- related: telemetry, delete-data, logs-feedback, subscription -->

Houdini Agent keeps your chats, memories and settings on your computer. Only what a task needs is sent to the services you choose.

## What leaves your computer

| Sent to | What | When |
|---------|------|------|
| The model provider you chose | Your messages, attached images, scene information the agent reads, and tool results | Every chat request |
| Meshy | Prompts and images used for generation | When you generate with Meshy |
| Search and web pages | Search terms and the addresses to read | When the agent searches the web or reads a page |
| houdini-agent.com and GitHub | Version check requests | When checking for and downloading updates |
| houdini-agent.com | Anonymous Meshy usage statistics | After Meshy jobs finish; can be turned off, see [Anonymous usage statistics and how to turn them off](help:telemetry) |
| houdini-agent.com | Feedback reports (description, diagnostics, recent logs, freeze reports, and the current chat if ticked) | Only when you click **Send feedback** |
| MCP servers and hook commands you configured | The arguments and results of those tools | When those tools run or hooks fire |

With a subscription account, requests first go through the local subscription proxy on your computer, then to the model service. See [Sign in with a ChatGPT, Claude or Google account](help:subscription).

## What stays on your computer

- The **Tool call log** (tool name, success, duration, error type) is written only on this computer, for troubleshooting.
- **Freeze reports and thread dumps** only leave your computer inside a feedback report you send.

## The local data folder

Most data lives in `%LOCALAPPDATA%\HoudiniAgent` (for the CLI on Linux, `~/.local/share/HoudiniAgent`). **Developer › Open logs folder** in the account menu opens it.

| What | Where |
|------|-------|
| Long-term memory | `memory\` (global) and `projects\<project>\memory\` (per .hip project) |
| Your own skills | `skills\` |
| Plugin on/off states | `plugins.json` |
| External MCP and hooks settings | `mcp_servers.json`, `hooks.json` |
| Installed plugins | `plugins\` |
| Plugin catalog cache; MCP Registry entries you have viewed | `plugin_catalog.json`, `plugin_registry.json` |
| Plugin API keys and connector sign-in tokens (encrypted to your Windows account; when you're signed in to the community account they're also stored encrypted in your account, see Plugins) | `secrets.bin` |
| Logs | `chat.log`, `launcher.log`, `bridge.log`, `agent_events.log` |
| Freeze reports and thread dumps | `diagnostics\` |
| Video previews (converted copies) | `video_preview\`; above 2 GB the least recently watched are removed first |

> [!NOTE]
> `chat.log` is a plain-text record of your messages and the agent's replies.

## Chat history

- To see which folder your chats are saved in, open **Settings › About** and click **Show** next to **Cache location** under **Local data**.
- To delete a chat, click **More › Delete** on it in the sidebar.
- Memories can be viewed, edited and deleted in **Settings › Memory**; see [Have the agent remember your preferences](help:memory).

## Settings and API keys

App settings, including API keys you save, are kept in the config folder; open it with **Developer › Open config folder**.

> [!WARNING]
> API keys are stored only on this computer, but in plain text. Don't share the config folder with anyone.

To clear this data, see [Delete local data and uninstall](help:delete-data).
