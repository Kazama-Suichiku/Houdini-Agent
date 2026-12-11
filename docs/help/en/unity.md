# Connect the agent to Unity Editor
<!-- related: unity-tasks, unity-safety, plugins -->

With Unity turned on, the agent can work in the Unity Editor the same way it works in Houdini. There's nothing to install by hand: tell the agent what you want, and it checks Unity's state, opens the project and connects on its own.

## Before you start

| Item | Requirement |
|------|-------------|
| Unity | 2022.3 LTS or later (Unity 6 not yet verified). Editors installed through Unity Hub, added to Hub by hand, or installed standalone are all recognized |
| Unity account | Signed in to Unity Hub with a valid license (Personal is free) |
| Plugin | **Unity** is enabled on the **Plugins** page in the sidebar |

## Connect to Unity Editor

1. Tell the agent in the chat, for example "open my Unity tower defense project" or "connect to the running Unity".
2. The agent checks Unity's state first, then picks a way in:

| Situation | What the agent does |
|-----------|---------------------|
| Unity isn't running | Finds the project among Unity Hub's recent projects, opens it with the project's own Unity version, and connects once the editor has loaded |
| The project is already open and connected | Switches to that editor instead of opening a second copy |
| The project is open but not connected | The project doesn't have the connection package yet: once you agree, the agent adds it and asks you to switch back to the Unity window, where Unity compiles it and connects |
| Several editors are open | Tell the agent which project to work in and it switches to that editor |
| You need a new project | Creates and opens one from the editor's own templates (3D with the built-in pipeline, URP, HDRP and so on) |

3. Before the agent opens or creates a project, it shows a card in the chat, such as **Open TowerDefense in Unity?** or **Create and open Unity project X?**. Nothing happens until you click **Open**.
4. A large project, or a new one importing its assets for the first time, takes a while to open. The agent shows progress on the tool card (checking the license, importing assets, compiling scripts) and waits up to 15 minutes.
5. Once connected, just ask for what you want; see [What the agent can do in Unity](help:unity-tasks).

You can also open it yourself: open Unity's details page on the **Plugins** page. When nothing is connected it shows an **Open Unity** button; pick a project from Unity Hub's recent projects.

> [!NOTE]
> The agent only opens a project with the Unity version it was made with. If that version isn't installed, the agent asks you to install it in Unity Hub; opening with a different version would upgrade the project, and that's your call.

## The package added to your project

Unity needs editor code to live inside the project, so the first time a project is opened, Houdini Agent copies a small editor-only package into `Packages/com.houdiniagent.unity` (it shows as Houdini Agent Bridge in Unity's Package Manager). The editor uses it to talk to the agent on this computer.

- The package only opens a port on computers with Houdini Agent installed, and only listens locally. Teammates who pull the project from version control compile it as usual and are unaffected.
- It isn't included in player builds, and adding it doesn't change `Packages/manifest.json`.
- When Houdini Agent ships a newer version of the package, the agent tells you and updates it once you agree; Unity recompiles on its own.

## When it won't connect

| What you see | Cause and fix |
|--------------|---------------|
| No valid license | Open Unity Hub, sign in to your Unity account, check **Preferences › Licenses** for a valid license, then ask the agent to try again |
| The project opens in Safe Mode | The project's scripts have compile errors, so the connection package didn't load. Fix the errors in Unity or leave Safe Mode |
| No Unity editor found | Install Unity 2022.3 LTS or later with Unity Hub |
| The Plugins page shows "Open, not connected" | Unity is running but the project has no connection package, or its scripts have compile errors. Ask the agent to check |

## When Unity shows as busy

While Unity compiles scripts, reloads the script domain (this happens after C# changes and when entering or leaving Play mode) or runs a long operation, it shows as busy, not disconnected. The agent's tools wait for it to finish, up to 3 minutes.

## Turn off Unity

If you don't use Unity, you can disable it: on the **Plugins** page, open the ⋯ menu next to Unity under **Your plugins** and choose **Disable**. Once it's disabled, the agent no longer sees any Unity tools or skills and doesn't connect to Unity, starting from your next message. See [Plugins](help:plugins). Packages already added to projects stay there and do nothing without the agent.
