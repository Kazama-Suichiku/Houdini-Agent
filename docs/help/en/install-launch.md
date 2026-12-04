# Install and launch

Download the installer, set up Houdini Agent, and let it find your Houdini the first time it starts.

## Requirements

| Item | Requirement |
|------|-------------|
| Operating system | Windows 10 / 11, 64-bit |
| Houdini | 19.5 or later |
| Network | Access to the API of the model provider you use |

Houdini Agent is a standalone desktop app with its own Python and interface. Inside Houdini it only loads a small connection plugin (the Bridge); it does not change your scenes or your Houdini installation folder.

## Install

1. Download `HoudiniAgent-Setup-<version>.exe` from houdini-agent.com or GitHub Releases.
2. Run it. The installer installs for the current user and normally does not need administrator rights.
3. Follow the wizard. You can choose whether to create a desktop shortcut.

## First launch

1. Open Houdini Agent. It looks for the Houdini versions installed on this computer and writes `packages/HoudiniAgent.json` into each version's user preferences folder, so Houdini loads the Bridge when it starts.
2. If Houdini is not open yet, the "Choose a Houdini to connect" window lists the 19.5+ versions it found. Pick one and click "Open Houdini"; the app launches it and connects automatically. Click "Not now" to skip for the moment.
3. If Houdini was already running before the Bridge was installed, the app asks you to reopen or restart Houdini from here so the Bridge gets loaded.

Once connected, the Houdini button at the right of the top bar shows the instance name. See [Connect Houdini](help:connect-houdini) for details.

## Works without Houdini

Chatting, setting up models and Meshy generation do not need Houdini. While it is not connected, reading and changing the scene is unavailable and everything else works as usual. Open Houdini later and the app connects on its own.

## Next steps

- Set up a model: [API keys](help:api-keys)
- Sign in with a subscription instead of an API key: [Subscriptions](help:subscription)
- Start your first conversation: [Your first chat](help:first-chat)
