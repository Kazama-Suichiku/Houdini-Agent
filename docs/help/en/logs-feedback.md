# Logs and feedback

When something goes wrong, open the logs from the account menu, or send feedback from inside the app with diagnostics attached automatically.

## Open the logs

Click the account button at the bottom of the sidebar and open **Developer**:

| Item | Opens |
|--------|----------|
| **Open logs folder** | The data folder `%LOCALAPPDATA%\HoudiniAgent`, where the logs live |
| **chat.log** | A plain-text record of the chat: your messages, the assistant's replies and errors |
| **launcher.log** | The app's startup and runtime log; freeze notices are written here too |
| **Houdini bridge log** | The app-side log of the Houdini connection |
| **Tool call log** | Each tool call's name, success, duration and error type (kept on this computer only) |
| **Open config folder** | The folder holding the app's settings |
| **Reload configuration** | Re-reads skills, reconnects external MCP servers and refreshes the model list without restarting |
| **Copy diagnostics** | Copies diagnostics to the clipboard |
| **Dump thread stacks** | Writes what every thread is doing right now to a file and opens it |
| **Freeze reports** | Opens the folder of automatic freeze reports |

If a file doesn't exist yet, the app tells you so.

The data folder also holds `bridge.log` (the Houdini-side connection log) and `agent_events.log` (events such as request errors).

## What the diagnostics contain

**Copy diagnostics** copies a block of text with:

- the app version, operating system, and Python and PySide6 versions;
- the current provider and model, interface language and mode;
- connected Houdini instances (port, process ID, version, .hip path);
- the number of chats and the paths of the logs and data folders;
- the last 40 lines of `launcher.log`.

It doesn't include API keys or chat content. It does include local paths and .hip file names, so read it over and remove anything you don't want public before posting.

## Send feedback

1. Account menu › **Help** › **Send feedback…**.
2. In the **Send feedback** window, describe what you did, what you expected and what actually happened, with steps to reproduce if you can.
3. **Include this conversation** is ticked by default; untick it if the problem has nothing to do with this chat.
4. Click **Send** (or press `Ctrl+Enter`). The window closes and you see "Feedback sent. Thank you!".

The report automatically includes:

| Item | Details |
|------|---------|
| Your description | The text you typed |
| Conversation | The current chat when ticked; images are left out, and only the most recent part is kept if it's very long |
| Diagnostics | Version, system, model and Houdini connection — the same as **Developer › Copy diagnostics** |
| Recent logs | The end of `chat.log`, `launcher.log` and the Houdini bridge log |
| Freeze reports | The newest `freeze_*.txt` / `threads_*.txt` from the last day, if there is one |

The report goes to houdini-agent.com and is used only to debug problems and improve Houdini Agent. No account is needed.

If the network or the server is down, the window shows why, and the report is saved to `feedback_*.json` in the local `diagnostics` folder (**Developer › Freeze reports** opens it), so nothing is lost.

## Other help entries

The **Help** menu also has **Help** (`F1`), **Keyboard shortcuts** (`Ctrl+/`), **Release notes**, **Troubleshooting** (opens the troubleshooting topic in the help center), **Website**, **Check for updates…** and **About Houdini Agent**.

Related: [Freezes and hangs](help:freezes), [Houdini won't connect](help:houdini-offline), [Where data is stored](help:data-storage).
