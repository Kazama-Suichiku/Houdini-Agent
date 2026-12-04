# Install Houdini Agent
<!-- related: connect-houdini, api-keys, first-chat, cli-install -->

Download the installer and set up Houdini Agent. The first time it starts, it finds the Houdini versions on your computer and installs the connection plugin for them.

## System requirements

| Item | Requirement |
|------|-------------|
| Operating system | Windows 10 / 11, 64-bit |
| Houdini | 19.5 or later |
| Unreal Engine (optional) | 5.5 or later, only for the Unreal plugin |
| Network | Access to the API of the model provider you use |

Houdini Agent is a standalone desktop app that ships with its own Python and interface. Inside Houdini it only loads a small connection plugin (the Bridge). It does not change your scenes or your Houdini installation folder.

## Download and install

1. On houdini-agent.com click **Download**, or get `HoudiniAgent-Setup-<version>.exe` from GitHub Releases.
2. Run the installer. By default it installs for the current user into `%LOCALAPPDATA%\Programs\Houdini Agent` and normally does not need administrator rights.
3. Follow the wizard. You can choose whether to create a desktop shortcut.

> [!TIP]
> The installer also includes the command-line version, `hagent.exe`. The wizard option **Add the hagent command-line tool to PATH** is checked by default, so after installing you can type `hagent` in any terminal. See [Install and start the hagent CLI](help:cli-install).

## First launch

1. Open Houdini Agent. It looks for the Houdini versions installed on this computer and writes `packages/HoudiniAgent.json` into each version's user preferences folder, so Houdini loads the Bridge when it starts.
2. If Houdini is not open yet, the **Choose a Houdini to connect** window lists the 19.5+ versions it found. Pick one and click **Open Houdini**; the app launches it and connects automatically. Click **Not now** to skip for the moment.
3. If Houdini was already running before the Bridge was installed, the app asks you to reopen or restart Houdini from here so the Bridge gets loaded.

Once connected, the Houdini button at the right of the top bar shows the instance name. See [Connect to Houdini](help:connect-houdini) for details.

## Using it without Houdini

Chatting, setting up models and Meshy generation don't need Houdini. While Houdini isn't connected, only reading and changing the scene is unavailable. Open Houdini later and the app connects on its own.

## Next steps

1. Set up a model: [Set up a model API key](help:api-keys), or [Sign in with a ChatGPT, Claude or Google account](help:subscription).
2. Start a conversation: [Start your first chat](help:first-chat).
