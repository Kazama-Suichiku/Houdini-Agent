# Plugins

Plugins connect the assistant to software other than Houdini, and each one can be turned on or off in Settings.

## What a plugin is

A plugin is an extension that ships with the app. It adds a set of tools for the assistant plus matching skills. The plugin available today is **Unreal Engine**, which is on by default; see [Unreal Engine](help:unreal).

Plugin tools load on demand: normally each one takes a single line in the tool index, and the assistant loads the full tool only when it needs it. Keeping a plugin on therefore adds little to the context and doesn't get in the way of Houdini-only chats. A plugin's skills are not in the assistant's always-visible list either; they're read when the related tools are used.

## See and switch plugins

1. Open **Settings** (`Ctrl+,`).
2. Under **Extensions** on the left, click **Plugins**.
3. Each plugin shows its name and description; the switch on the right turns it on or off.

A short notice confirms the change.

## What turning a plugin off does

- All of the plugin's tools, its tool index entries and its skills disappear; the assistant no longer uses them.
- The current chat picks up the change from your next message. No new chat or restart is needed.
- Turn the switch back on to restore it.

Plugin on/off states are stored on this computer in `%LOCALAPPDATA%\HoudiniAgent\plugins.json`, which only records plugins you changed from their default.

## Plugins vs. skills

| | Plugin | Skill |
|------|------|------|
| Provides | New tools that operate another application, plus matching skills | Instructions only, telling the assistant how to use existing tools |
| Comes from | Ships with the app | Built in, or written by you or the assistant |
| Managed in | Settings › Plugins | Settings › Skills |

In **Settings › Skills**, skills that come from a plugin show a **Plugin** badge.

Related: [Skills](help:skills), [External MCP and hooks](help:mcp-hooks).
