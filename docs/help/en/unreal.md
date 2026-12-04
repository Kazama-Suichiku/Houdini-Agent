# Connect the agent to Unreal Editor
<!-- related: unreal-tasks, unreal-safety, plugins -->

With the Unreal Engine plugin on, the agent can work in a running Unreal Editor the same way it works in Houdini. There's nothing to install by hand: tell the agent what you want, and it checks UE's state and connects on its own.

## Before you start

| Item | Requirement |
|------|-------------|
| Unreal Engine | 5.5 or later, verified on 5.5 and 5.7; source-built engines are recognized too |
| Plugin switch | **Unreal Engine** is on in **Settings › Plugins** (on by default) |

## Connect to Unreal Editor

1. Tell the agent in the chat, for example "open my PCG test project" or "connect to the running UE".
2. The agent checks UE's state first, then picks a way in:

| Situation | What the agent does |
|-----------|---------------------|
| UE isn't running | Lists the projects you opened recently and opens one with its matching engine version. The connection is loaded only into that editor process; nothing is written into the engine or project |
| You want every UE you open yourself to connect | Adds the connection to your user `UE_PYTHONPATH` environment variable; an Epic Games Launcher that's already open needs one restart |
| Several editors are open | Asks you which one to work in |
| You need a new project | Creates and opens one from the engine's Blueprint templates (Blank, Third Person and so on) |

3. Once connected, just ask for what you want; see [What the agent can do in Unreal](help:unreal-tasks).

> [!NOTE]
> C++ templates, which need compiling, can't be used for new projects. If the project you ask for is already open in UE, the agent switches to that editor instead of opening a second copy.

## Install the helper plugin

Some operations need a small C++ helper plugin, for example landscapes, Level Instances, Blueprint and Animation Blueprint graphs, material graphs, Niagara and frame stats.

- **When the agent opens UE**: the helper loads automatically, and nothing is installed into the engine or project.
- **When you opened UE yourself**: if the helper isn't loaded or is outdated, the agent tells you and, once you agree, copies it into the project's `Plugins` folder. Restart UE for it to take effect.

## When UE shows as busy

While UE compiles shaders or imports assets, it shows as busy, not disconnected. Wait for it to finish.

## Turn off the Unreal plugin

If you only work in Houdini, you can turn it off: **Settings › Plugins › Unreal Engine**. Once it's off, the agent no longer sees any UE tools, starting from your next message. While it's on, its tools are only loaded when needed, so they don't take up noticeable context. See [Turn plugins on or off](help:plugins).
