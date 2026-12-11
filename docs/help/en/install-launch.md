# Install Houdini Agent
<!-- related: connect-houdini, api-keys, first-chat, cli-install -->

Download the installer and set up Houdini Agent. The first time it starts, it finds the Houdini versions on your computer, installs the connection plugin for them, and asks which apps you work in. Houdini, Unreal Engine and Unity are all optional; you can use just one of them.

## System requirements

| Item | Requirement |
|------|-------------|
| Operating system | Windows 10 / 11, 64-bit |
| Houdini (optional) | 19.5 or later, only for having the agent work in Houdini |
| Unreal Engine (optional) | 5.5 or later, only for having the agent work in Unreal |
| Unity (optional) | 2022.3 LTS or later, only for having the agent work in Unity |
| Network | Access to the API of the model provider you use |

Houdini Agent is a standalone desktop app that ships with its own Python and interface. Inside Houdini it only loads a small connection plugin (the Bridge). It does not change your scenes or your Houdini installation folder. For Unreal and Unity, see [Connect the agent to Unreal Editor](help:unreal) and [Connect the agent to Unity Editor](help:unity); Blender can be added as a connector from the plugin catalog, see [Plugins](help:plugins).

## Download and install

1. On houdini-agent.com click **Download**, or get `HoudiniAgent-Setup-<version>.exe` from GitHub Releases.
2. Run the installer. By default it installs for the current user into `%LOCALAPPDATA%\Programs\Houdini Agent` and normally does not need administrator rights.
3. Follow the wizard. You can choose whether to create a desktop shortcut.

> [!TIP]
> The installer also includes the command-line version, `hagent.exe`. The wizard option **Add the hagent command-line tool to PATH** is checked by default, so after installing you can type `hagent` in any terminal. See [Install and start the hagent CLI](help:cli-install).

## First launch

1. Open Houdini Agent. It looks for the Houdini versions installed on this computer and writes `packages/HoudiniAgent.json` into each version's user preferences folder, so Houdini loads the Bridge when it starts.
2. The home page asks **Which apps do you work in?** Check the ones you use, such as Houdini, Unreal Engine or Unity; apps you leave unchecked are disabled. If you use none of them, click **None, just start**. You can change this later on the **Plugins** page in the sidebar; see [Plugins](help:plugins).
3. If Houdini is already open with the Bridge loaded, the app connects automatically. If Houdini was already running before the Bridge was installed, a short notice asks you to restart Houdini; it connects automatically after the restart.
4. Nothing pops up when Houdini isn't running. When you need it, just ask the agent to do something and it asks you before opening Houdini, or click **Open Houdini** on Houdini's details page on the **Plugins** page.

Once connected, the **Environment** section on the **Overview** tab of the right panel shows the instance name. See [Connect to Houdini](help:connect-houdini) for details.

## Using it without Houdini

Chatting, working with files, looking things up on the web, setting up models and Meshy generation don't need Houdini or any other 3D app. While Houdini isn't connected, only reading and changing the scene is unavailable. Open Houdini later and the app connects on its own.

## Next steps

1. Set up a model: [Set up a model API key](help:api-keys), or [Sign in with a ChatGPT, Claude or Google account](help:subscription).
2. Start a conversation: [Start your first chat](help:first-chat).
