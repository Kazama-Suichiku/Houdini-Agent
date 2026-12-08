# Undo, checkpoints and safety limits in Unreal
<!-- related: unreal, unreal-tasks, confirm-undo -->

The agent's changes in Unreal work differently from its changes in Houdini: they don't go on UE's undo stack. This article explains which changes can be rolled back, how to do it, and which safety limits apply.

## How undo works in UE

> [!IMPORTANT]
> The agent's changes in UE aren't on UE's undo stack, so `Ctrl+Z` won't revert them. Save important levels and assets, or back them up with version control, before you start.

### Undo from the pending changes

These changes show up on the change cards in the conversation and in the pending changes list, just like Houdini changes. **Undo** them one by one, or use **Undo all**:

| Change | After undo |
|--------|------------|
| Spawned actors (including actors the agent spawned with Python) | Removed from the level |
| Modified actors (location, rotation, scale, name, folder, hidden, properties) | Back to their earlier values |
| Deleted actors | Back in place with the same properties |
| Imported assets | The assets this import created are deleted; assets it overwrote can't be restored |
| Edited materials, Blueprints and Widget Blueprints | Back to how they were before this turn |

> [!NOTE]
> Undoing actors spawned with Python, and undoing deletes, needs the Houdini Agent helper plugin that installs with the plugin. Other changes made by Python code (such as asset properties) can't be recorded automatically. After UE restarts, earlier deletes can no longer be undone.

### Roll back with checkpoints

These kinds of changes also have checkpoints that the agent can roll back to:

| What | When the checkpoint is saved | How to roll back |
|------|------------------------------|------------------|
| Material graphs | Before the first edit in each turn | Ask the agent to "roll this material back to before the change" |
| Blueprint graphs | Before the first edit in each turn | Ask the agent to "roll this Blueprint back to before the change" |
| Widget Blueprints (UI layout and event graph) | Before the first edit in each turn | Ask the agent to "roll this UI back to before the change" |
| C++ source | After each successful build | Ask the agent to "roll back to the last code that built" |

If any step in a batch of material, Blueprint or Widget Blueprint edits fails, the whole batch is reverted, so you're never left with a half-edited graph.

## Confirmation before actions

With **Ask before each action** on, UE tools that change things need you to click **Allow once**, just like Houdini tools. See [Confirm and undo changes](help:confirm-undo).

## Safety limits

- Console commands that would crash or close the editor are refused.
- Viewport captures render off-screen and don't change your viewport.
- **Stop** (or `Esc`) also interrupts Python running inside UE.
- If there's an unsaved, untitled level, the agent won't reopen the editor automatically (for example after enabling a plugin), so it doesn't get stuck on a Save As dialog.
- A UE editor connected to Houdini Agent has a memory cap: an operation that would use up all memory fails inside UE instead of freezing the whole computer, and the agent switches to processing in chunks.
