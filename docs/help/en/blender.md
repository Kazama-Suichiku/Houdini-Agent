# Connect the agent to Blender
<!-- related: blender-tasks, blender-safety, plugins -->

With Blender turned on, the agent can work in Blender the same way it works in Houdini. There's nothing to install by hand: tell the agent what you want, and it checks Blender's state, opens the file and connects on its own.

## Before you start

| Item | Requirement |
|------|-------------|
| Blender | 4.2 LTS or later; verified mainly on 4.5 LTS, and 5.x is supported |
| Plugin | **Blender** is enabled on the **Plugins** page in the sidebar (on by default) |

## Connect to Blender

1. Tell the agent in the chat, for example "open my castle.blend in Blender" or "connect to the Blender that's running".
2. The agent checks Blender's state first, then picks a way in:

| Situation | What the agent does |
|-----------|---------------------|
| Blender isn't running | Launches the newest supported Blender installed on this computer, or opens a .blend from Blender's recent files, and connects once it has started |
| Blender is already open and connected | Works in that Blender instead of opening a second copy |
| Several Blenders are open | Tell the agent which file to work in and it switches to that Blender |

3. Before the agent launches Blender, it shows a card in the chat, such as **Open castle.blend in Blender?** or **Open Blender?**. Nothing happens until you click **Open**.
4. Once connected, just ask for what you want; see [What the agent can do in Blender](help:blender-tasks).

You can also open it yourself: open Blender's details page on the **Plugins** page. When nothing is connected it shows an **Open Blender** button; pick one of Blender's recently opened .blend files.

## The bridge script added to Blender

While the plugin is on, Houdini Agent copies a small script, `houdini_agent_bridge.py`, into the `scripts/startup` folder of the user config of every Blender 4.2 or later on this computer (on Windows, `%APPDATA%\Blender Foundation\Blender\<version>\scripts\startup`). Blender loads it at every launch and uses it to talk to the agent on this computer.

- The script only listens locally (127.0.0.1, ports from 45600) and only talks to Houdini Agent on this computer.
- Blender running in background mode (`-b`) doesn't load it.
- The script doesn't change scenes by itself; it only carries out what the agent sends.
- It's licensed GPL-3.0-or-later, as Blender's license requires for code that uses its Python API.

> [!NOTE]
> A Blender that was already open before the script was added doesn't load it. Save your work in that Blender and restart it once.

## When it won't connect

| What you see | Cause and fix |
|--------------|---------------|
| No Blender found | Install Blender 4.2 LTS or later. If you use a portable Blender, give the agent the path to `blender.exe` |
| Blender is open but not connected | That Blender was opened before the script was added. Save your file and restart it once |
| The `BLENDER_USER_RESOURCES` environment variable is set | Blender doesn't read scripts from its default user config folder, so the script can't be added automatically. Copy `houdini_agent_bridge.py` into `scripts/startup` under that folder by hand |

## When Blender shows as busy

While Blender renders or runs a long script, it shows as busy, not disconnected. The agent's tools wait for it to finish.

- A Python script the agent runs has a 120-second limit by default. After you press **Stop**, the script stops at its next line.
- A frame that's rendering can't be interrupted by **Stop**; it finishes rendering first.

## Turn off Blender

If you don't use Blender, you can disable it: on the **Plugins** page, open the ⋯ menu next to Blender under **Your plugins** and choose **Disable**. Once it's disabled, the agent no longer sees any Blender tools or skills and doesn't connect to Blender, starting from your next message. See [Plugins](help:plugins). Disabling it also deletes the bridge script from every Blender version.
