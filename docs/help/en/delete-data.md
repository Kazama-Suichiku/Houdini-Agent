# Delete local data and uninstall
<!-- related: data-storage, telemetry, sessions, memory -->

You can delete individual chats or memories, or uninstall Houdini Agent and remove everything it left on your computer.

## Delete a single chat or memory

- **Chats**: in the sidebar, click **More › Delete** on a chat and confirm. Deleted chats can't be recovered. In the CLI, use `/delete`.
- **Memories**: on the **Global** or **Project** tab of **Settings › Memory**, click **Delete** on a memory.
- **Instruction files**: delete the `HOUDINI_AGENT.md` file itself; see [Write project rules in HOUDINI_AGENT.md](help:instructions).

## Sign out of accounts

- **Subscription accounts**: **Settings › Subscriptions › Manage account › Sign out**.
- **Meshy account**: **Settings › Models & providers › 3D generation**, expand the Meshy row and click **Sign out**.

## Uninstall the app

1. Quit Houdini Agent.
2. Uninstall **Houdini Agent** from Windows **Settings › Apps**, or run **Uninstall Houdini Agent** from the Start menu.

> [!IMPORTANT]
> Uninstalling only removes the program files. Your chats, memories, logs and the settings created while using the app stay on your computer, so a later reinstall can pick up where you left off. To remove everything, continue with the steps below.

## Remove all local data

After uninstalling, delete these folders and files by hand:

| What | Where |
|------|-------|
| Chats, memories, skills, logs, subscription sign-in credentials | `%LOCALAPPDATA%\HoudiniAgent` |
| App settings (including API keys) | Whatever remains in the install folder (by default `%LOCALAPPDATA%\Programs\Houdini Agent`) |
| Anonymous install ID | `%APPDATA%\HoudiniAgent` |
| Houdini connection plugin config | `packages\HoudiniAgent.json` in each Houdini version's user preferences folder (for example `Documents\houdini20.5\packages\`) |
| Project instruction files | `HOUDINI_AGENT.md` and `.houdini_agent\` that you put in your projects |

> [!WARNING]
> Deleted data can't be recovered. Before deleting, make sure there are no memories, skills or exported chats you want to keep.

If you use the Unreal plugin and had the agent add the connection to the `UE_PYTHONPATH` environment variable, also remove that entry in Windows under "Edit environment variables for your account".

For the CLI on Linux, data is in `~/.local/share/HoudiniAgent`. Delete that folder, the extracted `HoudiniAgent-CLI/` folder and the `~/.local/bin/hagent` link.
