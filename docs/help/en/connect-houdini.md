# Connect Houdini

Houdini Agent connects to running Houdini sessions through a local Bridge; it can be connected to several at once and switch between them.

## Getting connected

When the app starts it installs the Bridge for every Houdini 19.5+ version on this computer. After that, just open Houdini: the app discovers it in the background and connects automatically.

- From the app: click the Houdini button at the right of the top bar, choose "Launch another Houdini…" and pick a version.
- On your own: start Houdini from the Start menu or desktop as usual and wait for it to finish loading.

## Connection status

The Houdini button at the right of the top bar shows the connection:

| Shows | Meaning |
|-------|---------|
| Instance name | Connected; the agent works in this Houdini |
| Houdini offline | No Houdini instance is available |
| Number next to the name | How many instances are connected |

Open the button to see the "Houdini instances" list, the current .hip path and the selected nodes.

## Switching between Houdini sessions

1. Click the Houdini button in the top bar.
2. In the "Houdini instances" list, click the one the agent should work in. The checked one is the current target.
3. If the list looks out of date, click "Refresh instances" at the top right.

Several sessions of the same version and different versions side by side are both supported. If the target Houdini or .hip changes in the middle of a turn, scene edits are blocked so the agent does not change the wrong scene.

## Other menu items

- "Launch another Houdini…": opens another Houdini; it appears in the list once ready.
- "Choose a Houdini to connect…": shown while offline; opens the version picker.
- "Open .hip folder": opens the folder of the current scene in Explorer.
- "Refresh": re-reads the current scene path and selection.

## When Houdini is busy

During a long cook or while a dialog is open in Houdini, the agent's scene operations wait and the app shows Houdini as busy rather than disconnected. Close the dialog or let the cook finish and the operation continues.

## If it won't connect

The quickest fix is to tell the agent "check the Houdini connection". It diagnoses the Bridge, port and plugin, suggests a fix, and can reinstall the plugin or launch Houdini for you. More steps in [Houdini won't connect](help:houdini-offline).
