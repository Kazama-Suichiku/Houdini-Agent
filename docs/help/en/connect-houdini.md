# Connect to Houdini
<!-- related: houdini-offline, install-launch, first-chat, cli-direct -->

Houdini Agent talks to running Houdini sessions through a local Bridge. Open Houdini and the app connects automatically; you can also connect several sessions at once and switch between them.

## Get connected

When the app starts, it installs the Bridge for every Houdini 19.5+ version on this computer. After that, just open Houdini: the app discovers it in the background and connects. Nothing pops up while Houdini isn't running, and chatting and everything else keep working.

This requires the **Houdini** plugin to be enabled on the **Plugins** page in the sidebar; see [Plugins](help:plugins).

Open Houdini any of these ways:

- **From the home page**: when nothing is connected, the home page shows "Houdini not open" below the composer. Click **Open Houdini** next to it and pick a version. Houdini's details page on the Plugins page has the same button.
- **From the top bar**: click the Houdini button at the right of the top bar, choose **Launch another Houdini…** and pick a version.
- **Let the agent open it**: just say what you want. When the task needs Houdini, the agent first shows an **Open Houdini?** card in the chat; click **Open** and it launches Houdini and waits until the connection is ready.
- **On your own**: start Houdini from the Start menu or desktop as usual and wait for it to finish loading.

## Check the connection status

The Houdini button at the right of the top bar shows the connection:

| The button shows | Meaning |
|------------------|---------|
| An instance name | Connected; the agent works in this Houdini |
| Houdini offline | No Houdini instance is available |
| A number next to the name | How many instances are connected |

Open the button to see the **Houdini instances** list, the current .hip path and the selected nodes.

## Switch between Houdini sessions

1. Click the Houdini button in the top bar.
2. In the **Houdini instances** list, click the one the agent should work in. The checked one is the current target.
3. If the list looks out of date, click **Refresh instances** at the top right.

Several sessions of the same version, or different versions side by side, are both supported.

> [!NOTE]
> If the target Houdini or .hip changes in the middle of a turn, scene edits are blocked so the agent doesn't change the wrong scene.

## Other items in the Houdini menu

- **Launch another Houdini…**: opens another Houdini; it appears in the list once it's ready.
- **Choose a Houdini to connect…**: shown while offline; opens the version picker.
- **Open .hip folder**: opens the folder of the current scene in Explorer.
- **Refresh**: re-reads the current scene path and selected nodes.

## When Houdini is busy

During a long cook, or while a dialog is open in Houdini, the agent's scene operations wait and the app shows Houdini as busy rather than disconnected. Close the dialog or let the cook finish and the operation continues.

## If it won't connect

The quickest fix is to tell the agent "check the Houdini connection". It diagnoses the Bridge, the port and the plugin, suggests a fix, and can reinstall the plugin or launch Houdini for you. For the full checklist, see [Fix a Houdini connection problem](help:houdini-offline).
