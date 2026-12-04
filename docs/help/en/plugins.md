# Turn plugins on or off
<!-- related: unreal, skills, mcp-hooks -->

Plugins connect the agent to software other than Houdini, and each one can be turned on or off in Settings. The plugin available today is **Unreal Engine**, which is on by default.

## What a plugin is

A plugin is an extension that ships with the app. It gives the agent a set of new tools plus matching skills.

Plugin tools load on demand: normally each one takes a single line in the tool index, and the agent loads the full tool only when it decides it needs it. Keeping a plugin on therefore adds little to the context and doesn't get in the way of Houdini-only chats. A plugin's skills are also only read when the related tools are used.

## Turn a plugin on or off

1. Open **Settings** (`Ctrl+,`).
2. Under **Extensions** on the left, click **Plugins**.
3. Each plugin shows its name and description; use the switch on the right to turn it on or off.

A short notice confirms that it's been enabled or disabled.

## What happens when a plugin is off

- All of the plugin's tools, its tool index entries and its skills disappear, and the agent no longer uses them.
- The current chat picks up the change from your next message; no new chat or restart is needed.
- Turn the switch back on to restore it.

Plugin on/off states are stored on this computer in `%LOCALAPPDATA%\HoudiniAgent\plugins.json`, which only records plugins you changed from their default.

## Plugins compared with skills

| | Plugin | Skill |
|--|--------|-------|
| Provides | New tools that actually operate another application, plus matching skills | Instructions only, telling the agent how to use existing tools |
| Comes from | Ships with the app | Built in, or written by you or the agent |
| Managed in | Settings › Plugins | Settings › Skills |

In **Settings › Skills**, skills that come from a plugin show a **Plugin** badge.

To connect tools beyond the plugins, configure external MCP servers; see [Connect external MCP servers and hooks](help:mcp-hooks).
