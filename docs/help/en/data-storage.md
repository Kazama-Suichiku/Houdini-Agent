# Where data is stored

Houdini Agent keeps your chats, memory and settings on your computer; only what a task needs is sent to the services you choose.

## The data folder

Most data lives in `%LOCALAPPDATA%\HoudiniAgent`. **Developer › Open logs folder** in the account menu opens it.

| What | Where |
|------|------|
| Long-term memory | `memory\` (global) and `projects\<project>\memory\` (per .hip project) |
| Your own skills | `skills\` |
| Plugin on/off states | `plugins.json` |
| External MCP and hooks settings | `mcp_servers.json`, `hooks.json` |
| Logs | `chat.log`, `launcher.log`, `bridge.log`, `agent_events.log` |
| Freeze reports and thread dumps | `diagnostics\` |

Note that `chat.log` is a plain-text record of your messages and the assistant's replies.

## Chats

To see which folder your chats are saved in, open **Settings › About** and click **Show** next to **Cache location** under **Local data**.

To delete a chat, use **More** › **Delete** on it in the sidebar. You're asked to confirm by default; change this with **Confirm before deleting a session** in **Settings › Sessions**.

Memories can be viewed, edited and deleted in **Settings › Memory**; see [Memory](help:memory).

## Settings and API keys

App settings, including API keys you save, are kept in the config folder; open it with **Developer › Open config folder**. API keys are stored only on this computer, in plain text, so don't share that folder.

## What leaves your computer

| Sent to | What | When |
|--------|----------|----------|
| The model provider you chose | Your messages, attached images, scene information the assistant reads and tool results | Every chat request |
| Meshy | Prompts and images used for generation | When you generate with Meshy |
| Search and web pages | Search terms and the addresses to read | When the assistant searches the web or reads a page |
| houdini-agent.com and GitHub | Version check requests | When checking for and downloading updates |
| houdini-agent.com | Anonymous Meshy usage statistics | After Meshy tasks finish; can be turned off, see [Usage statistics](help:telemetry) |
| houdini-agent.com | Feedback reports (description, diagnostics, recent logs, freeze reports, and the current chat if ticked) | Only when you click **Send feedback**; see [Logs and feedback](help:logs-feedback) |
| MCP servers and hook commands you configured | The arguments and results of those tools | When those tools run or hooks fire |

With a subscription account, requests go through a local subscription service on your computer first, then to the model service; see [Subscriptions](help:subscription).

## Kept locally, never uploaded

- The **Tool call log** (tool name, success, duration, error type) is written only to the local cache folder, for troubleshooting.
- Freeze reports and thread dumps only leave your computer inside a feedback report you send; see [Logs and feedback](help:logs-feedback).
