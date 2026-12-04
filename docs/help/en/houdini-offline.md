# Houdini won't connect

If the title bar says Houdini is offline or the assistant can't find Houdini, work through these steps in order.

## Start with the title bar

Click the Houdini status in the title bar (it reads **Houdini offline** when not connected). The menu offers:

- **Refresh instances**: look for running Houdini sessions again.
- **Launch another Houdini…**: start Houdini from here.
- **Choose a Houdini to connect…**: pick which one to work in when several are open.

You can also press `Ctrl+K` for the command palette and choose **Connect / launch Houdini…**. For the basics, see [Connect Houdini](help:connect-houdini).

## Common causes

| Symptom | Cause | Fix |
|------|------|------|
| Houdini is open but not in the list | Houdini was started before the app installed its integration package, so the connection never loaded | Save your work and restart Houdini |
| You moved the app's install folder, or your Documents folder is on another drive or redirected by OneDrive | The integration package is missing or points to an old location | Ask the assistant to reinstall the integration package, then restart Houdini |
| Still offline after a restart, and the log mentions a port in use | Another program took the port | Restart Houdini once more; it moves to a free port automatically |
| Connected, but tool calls keep reporting busy or timing out | A modal dialog is open in Houdini, or a long cook is running | Close the dialog or wait for the cook, then try again |

## Let the assistant diagnose it

The assistant can check the connection even while Houdini is offline. Say "check the Houdini connection" and it reports:

- whether a Houdini process is running and on which port;
- whether the integration package is in the user folder Houdini actually uses, and whether it points to this app;
- the last lines of the connection log;

and suggests what to do next. If needed, it can also:

1. reconnect;
2. reinstall the integration package (you then restart Houdini);
3. launch Houdini and wait until the connection is ready (about a minute).

## Check the logs

Open **Developer** in the account menu:

- **Open logs folder** opens `%LOCALAPPDATA%\HoudiniAgent`. `bridge.log` there is written by the Houdini side and shows whether the integration package loaded and the connection started.
- **Houdini bridge log** opens the app-side connection log.

If you still can't solve it, report it with **Help › Send feedback…**; see [Logs and feedback](help:logs-feedback).
