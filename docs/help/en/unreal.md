# Connect the agent to Unreal Editor
<!-- related: unreal-tasks, unreal-safety, plugins -->

With Unreal Engine turned on, the agent can work in a running Unreal Editor the same way it works in Houdini. There's nothing to install by hand: tell the agent what you want, and it checks UE's state and connects on its own.

## Before you start

| Item | Requirement |
|------|-------------|
| Unreal Engine | 5.5 or later, verified on 5.5 and 5.7; source-built engines are recognized too |
| Plugin | **Unreal Engine** is enabled on the **Plugins** page in the sidebar |

## Connect to Unreal Editor

1. Tell the agent in the chat, for example "open my PCG test project" or "connect to the running UE".
2. The agent checks UE's state first, then picks a way in:

| Situation | What the agent does |
|-----------|---------------------|
| UE isn't running | Lists the projects you opened recently and opens one with its matching engine version. The connection is loaded only into that editor process; nothing is written into the engine or project |
| You want every UE you open yourself to connect | Adds the connection to your user `UE_PYTHONPATH` environment variable; an Epic Games Launcher that's already open needs one restart |
| Several editors are open | Asks you which one to work in |
| You need a new project | Creates and opens one from the engine's Blueprint templates (Blank, Third Person and so on) |

3. Before the agent opens UE or creates a project, it shows a card in the chat, such as **Open Forest in Unreal?** or **Create and open UE project X?**. Nothing happens until you click **Open**.
4. Once connected, just ask for what you want; see [What the agent can do in Unreal](help:unreal-tasks).

You can also open it yourself: when nothing is connected, the home page shows "Unreal Engine not open" below the composer. Click **Open Unreal Engine** next to it and pick a recent project, or choose **Editor only (project browser)**. Unreal Engine's details page on the Plugins page has the same button.

> [!NOTE]
> C++ templates, which need compiling, can't be used for new projects. If the project you ask for is already open in UE, the agent switches to that editor instead of opening a second copy.

## Install the helper plugin

Some operations need a small C++ helper plugin, for example landscapes, Level Instances, Blueprint and Animation Blueprint graphs, Widget Blueprints (UMG UI), material graphs, Niagara and frame stats.

- **When the agent opens UE**: the helper loads automatically, and nothing is installed into the engine or project.
- **When you opened UE yourself**: if the helper isn't loaded or is outdated, the agent tells you and, once you agree, copies it into the project's `Plugins` folder. Restart UE for it to take effect.

## When UE shows as busy

While UE compiles shaders or imports assets, it shows as busy, not disconnected. Wait for it to finish.

## Turn off Unreal Engine

If you don't use UE, you can disable it: on the **Plugins** page, open the ⋯ menu next to Unreal Engine under **Your plugins** and choose **Disable**. Once it's disabled, the agent no longer sees any UE tools or skills and doesn't connect to UE, starting from your next message. See [Plugins](help:plugins).
