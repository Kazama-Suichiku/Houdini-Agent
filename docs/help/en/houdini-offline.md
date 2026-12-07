# Fix a Houdini connection problem
<!-- related: connect-houdini, freezes, logs-feedback, cli-direct -->

If the top bar says **Houdini offline**, or the agent says it can't find Houdini, work through these steps in order.

## 1. Refresh, or launch Houdini from the app

Click the Houdini status in the top bar (it reads **Houdini offline** when not connected). The menu offers:

- **Refresh instances**: looks for running Houdini sessions again.
- **Launch another Houdini…**: starts Houdini from here; the app waits until it's ready and connects automatically.
- **Choose a Houdini to connect…**: shown while offline; opens the version picker, then launches Houdini and connects automatically.

You can also press `Ctrl+K` for the command palette and choose **Connect / launch Houdini…**.

## 2. Check the common causes

| Symptom | Cause | Fix |
|---------|-------|-----|
| **Settings › Apps** shows Houdini as **Off** | The Houdini switch is off, so the app doesn't detect Houdini | Turn it on; see [Turning apps on and off](help:plugins) |
| Houdini is open but not in the list, or a notice says to restart Houdini | Houdini was started before the app installed its connection plugin, so it never loaded | Save your work and restart Houdini |
| You moved the app's install folder, or your Documents folder is on another drive or redirected by OneDrive | The connection plugin is missing or points to an old location | Ask the agent to reinstall the connection plugin, then restart Houdini |
| Still offline after restarting Houdini, and the log mentions a port in use | Another program took the port | Restart Houdini once more; it moves to a free port automatically |
| Connected, but tool calls keep reporting busy or timing out | A modal dialog is open in Houdini, or a long cook is running | Close the dialog or wait for the cook, then try again |

## 3. Let the agent diagnose it

The agent can check the connection even while Houdini is offline. Say "check the Houdini connection", and it reports:

- whether a Houdini process is running, and on which port;
- whether the connection plugin is in the user folder Houdini actually uses, and whether it points to this app;
- the last lines of the connection log;

and then suggests what to do next. If needed, it can also reconnect, reinstall the connection plugin (you then restart Houdini), or launch Houdini and wait until the connection is ready (about a minute).

> [!TIP]
> In the CLI, run `hagent instances` to quickly see which Houdini sessions are online and on which ports.

## 4. Check the logs

Open **Developer** in the account menu:

- **Open logs folder** opens `%LOCALAPPDATA%\HoudiniAgent`. The `bridge.log` file there is written by the Houdini side and shows whether the connection plugin loaded and started.
- **Houdini bridge log** opens the app-side connection log.

## Still not working

Report it with **Help › Send feedback…**. Diagnostics and recent logs are attached automatically; see [Find logs and send feedback](help:logs-feedback).
