# Connect to Houdini
<!-- related: houdini-offline, install-launch, first-chat, cli-direct -->

Houdini Agent talks to running Houdini sessions through a local Bridge. Open Houdini and the app connects automatically; you can also connect several sessions at once and switch between them.

## Get connected

When the app starts, it installs the Bridge for every Houdini 19.5+ version on this computer. After that, just open Houdini: the app discovers it in the background and connects. Nothing pops up while Houdini isn't running, and chatting and everything else keep working.

This requires the **Houdini** plugin to be enabled on the **Plugins** page in the sidebar; see [Plugins](help:plugins).

Open Houdini any of these ways:

- **From the Plugins page**: when nothing is connected, Houdini's details page on the **Plugins** page shows an **Open Houdini** button. Click it and pick a version.
- **From the command palette**: press `Ctrl+K`, choose **Connect / launch Houdini…**, then click **Launch another Houdini** in the **Houdini instances** window.
- **Let the agent open it**: just say what you want. When the task needs Houdini, the agent first shows an **Open Houdini?** card in the chat; click **Open** and it launches Houdini and waits until the connection is ready.
- **On your own**: start Houdini from the Start menu or desktop as usual and wait for it to finish loading.

## Check the connection status

The connection status lives on the **Overview** tab of the right panel. To open it, click **⋯** at the right of the top bar and choose **Environment & tasks panel**, or search for "Connect / launch Houdini" in the command palette (`Ctrl+K`).

The **Environment** section of **Overview**:

| Row | What it shows |
|-----|---------------|
| First row | The name of the connected Houdini instance, with a green dot when connected; **No Houdini connected** when no instance is available |
| Second row | The current .hip file name and folder; click it to open the folder in Explorer. Unsaved scenes show **Unsaved scene** |
| Third row | The current network path and selected nodes, with a button to refresh them |

Under **Connectors**, **Houdini Bridge** shows **Online** or **Offline**; while offline, clicking it opens Houdini.

## Switch between Houdini sessions

1. On the **Overview** tab, click the instance name in the first row of **Environment**.
2. In the list that opens, click the one the agent should work in. The checked one is the current target.
3. If the list looks out of date, click **Refresh Houdini instances** in the list.

You can also use **Connect / launch Houdini…** in the command palette (`Ctrl+K`), which opens the **Houdini instances** window.

Several sessions of the same version, or different versions side by side, are both supported.

> [!NOTE]
> If the target Houdini or .hip changes in the middle of a turn, scene edits are blocked so the agent doesn't change the wrong scene.

## Open another Houdini

Choose **Launch another Houdini…** in the instance list, or click **Launch another Houdini** in the **Houdini instances** window, and pick a version. Once it's ready it shows up in the list.

## When Houdini is busy

During a long cook, or while a dialog is open in Houdini, the agent's scene operations wait and the app shows Houdini as busy rather than disconnected. Close the dialog or let the cook finish and the operation continues.

## If it won't connect

The quickest fix is to tell the agent "check the Houdini connection". It diagnoses the Bridge, the port and the plugin, suggests a fix, and can reinstall the plugin or launch Houdini for you. For the full checklist, see [Fix a Houdini connection problem](help:houdini-offline).
