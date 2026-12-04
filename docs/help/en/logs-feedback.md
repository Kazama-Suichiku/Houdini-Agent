# Find logs and send feedback
<!-- related: freezes, houdini-offline, data-storage -->

When something goes wrong, the fastest route is to send feedback from inside the app: diagnostics, recent logs and freeze reports are attached automatically. You can also open each log yourself from the account menu.

## Send feedback

1. Click the account button at the bottom left of the sidebar and choose **Help › Send feedback…**.
2. In the **Send feedback** window, describe what you did, what you expected and what actually happened, with steps to reproduce if you can.
3. **Include this conversation** is ticked by default; untick it if the problem has nothing to do with this chat.
4. Click **Send** (or press `Ctrl+Enter`). The window closes and you see "Feedback sent. Thank you!".

In the CLI, type `/feedback <text>`.

The report automatically includes:

| Item | Details |
|------|---------|
| Your description | The text you typed in the window |
| Conversation | The current chat when ticked; images aren't uploaded, and only the most recent part is kept if it's very long |
| Diagnostics | Version, system, model and Houdini connection, the same as **Developer › Copy diagnostics** |
| Recent logs | The end of `chat.log`, `launcher.log` and the Houdini bridge log |
| Freeze reports | The newest `freeze_*.txt` / `threads_*.txt` from the last day, if there is one |

The report goes to houdini-agent.com and is used only to debug problems and improve Houdini Agent. No account is needed.

> [!NOTE]
> If the network or the server is down, the window shows why, and the report is saved as `feedback_*.json` in the local `diagnostics` folder (**Developer › Freeze reports** opens it), so nothing is lost.

## Open the logs

Click the account button at the bottom left of the sidebar and open **Developer**:

| Item | What it opens |
|------|---------------|
| **Open logs folder** | The data folder `%LOCALAPPDATA%\HoudiniAgent`, where the logs live |
| **chat.log** | A plain-text record of the chat: your messages, the agent's replies and errors |
| **launcher.log** | The app's startup and runtime log |
| **Houdini bridge log** | The app-side log of the Houdini connection |
| **Tool call log** | Each tool call's name, success, duration and error type (kept on this computer only) |
| **Open config folder** | The folder holding the app's settings |
| **Reload configuration** | Re-reads skills, reconnects external MCP servers and refreshes the model list without restarting |
| **Copy diagnostics** | Copies diagnostics to the clipboard |
| **Dump thread stacks** | Writes what every thread is doing right now to a file and opens it |
| **Freeze reports** | Opens the folder of automatic freeze reports |

The data folder also holds `bridge.log` (the Houdini-side connection log) and `agent_events.log` (events such as request errors). The CLI's internal log is `cli.log` in the same folder.

## What the diagnostics contain

**Copy diagnostics** copies a block of text with:

- the app version, operating system, and Python and PySide6 versions;
- the current provider and model, interface language and mode;
- connected Houdini instances (port, process ID, version, .hip path);
- the number of sessions and the paths of the logs and data folders;
- the last 40 lines of `launcher.log`.

> [!IMPORTANT]
> Diagnostics don't include API keys or chat content, but they do include local paths and .hip file names. Read them over and remove anything you don't want public before posting them anywhere.

## Other help entries

The **Help** menu also has **Help** (`F1`), **Keyboard shortcuts** (`Ctrl+/`), **Release notes**, **Troubleshooting** (opens the troubleshooting collection in the help center), **Website**, **Check for updates…** and **About Houdini Agent**.
