# Turning apps on and off
<!-- related: connect-houdini, unreal, confirm-undo -->

The agent can work in Houdini and Unreal Engine, and each one can be turned on or off in **Settings › Apps**. Turn off the apps you don't use and the agent no longer mentions them or connects to them.

## Choose on first launch

The first time you open the app, the home page asks **Which apps do you work in?** Check the ones you use, Houdini and/or Unreal Engine; apps you leave unchecked are turned off. If you use neither, click **None, just start**: you can still chat, work with files, look things up on the web and generate 3D models with Meshy. You can change this any time in Settings.

## The Apps page

1. Open **Settings** (`Ctrl+,`).
2. Under **Extensions** on the left, click **Apps**.
3. Each app in the list shows:

| Item | What it is |
|------|------------|
| Status | **Connected**, **Open, not connected**, **Not open** or **Off** |
| Description | What the app lets the agent do |
| Tool and skill counts | How many tools and matching skills the agent can use in that app |
| Switch | The switch on the right turns the app on or off |

When an app is on but not open, an open button appears on the right:

- **Open Houdini**: shows the Houdini version picker, then launches Houdini and connects automatically.
- **Open Unreal Engine**: opens a menu of the UE projects you opened recently; click one to open it, or choose **Editor only (project browser)** to just start the editor.

## What happens when an app is off

- The agent no longer sees that app's tools, skills or instructions, and doesn't probe for it or connect to it.
- Turning Houdini off stops the app from detecting Houdini; a Houdini that's already open keeps running as usual.
- The current chat picks up the change from your next message; no new chat or restart is needed.
- Turn the switch back on to restore it.

On/off states are stored on this computer in `%LOCALAPPDATA%\HoudiniAgent\plugins.json`.

## When an app isn't open

You don't have to open an app that's on before you start. When a task needs it, the agent opens it itself, asking you in the chat first; see [Confirm and undo changes](help:confirm-undo).

To connect tools from other software, configure external MCP servers; see [Connect external MCP servers and hooks](help:mcp-hooks).
