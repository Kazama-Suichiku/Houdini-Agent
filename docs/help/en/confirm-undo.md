# Confirm and undo changes
<!-- related: checkpoints, modes, settings, tasks-panel -->

You can make the agent ask before it changes the scene, and undo changes it has already made, one by one or all at once.

## Turn on confirmation before actions

By default the agent runs scene operations directly. To approve them one at a time, turn confirmation on in any of these ways:

- Click **Auto-run** in the composer bar; it switches to **Ask first**. Click again to switch back.
- **Settings › General › Behavior › Ask before each action**.
- Type `/permissions on` or `/permissions off`; without an argument it toggles.

## Respond to a permission card

With confirmation on, a **Permission needed** card appears before any operation that changes the scene or has side effects, showing the tool and what it will do:

| Button | Effect |
|--------|--------|
| Allow once | Runs it this one time |
| Always allow this session | Runs it, and this tool won't ask again in this session |
| Deny | Doesn't run it; the agent is told you declined |

Afterwards the card shrinks to one line: **Allowed**, **Denied**, or **Stopped, not run** if you pressed stop.

**Operations that ask first** include creating, deleting, connecting and copying nodes, setting parameters and expressions, running Python and shell commands, saving the .hip, writing files, rendering, restoring checkpoints, and every external MCP tool. Reading the scene, looking up docs and writing memories never ask.

> [!WARNING]
> Meshy generation shows no permission card and spends credits directly. The result states how many credits were used.

Tools you chose to always allow are listed under **Settings › Sessions › Always-allowed tools in this session**. Click **Reset all** to be asked about each one again.

## Confirm before an app is opened

When a task needs Houdini, Unreal Engine or Unity and it isn't open, the agent opens it itself, but always shows a card in the chat first, such as **Open Houdini?**, **Open Forest in Unreal?**, **Create and open UE project X?** or **Open X in Unity?**. This card appears even when **Ask first** is off.

| Button | Effect |
|--------|--------|
| Open | Launches the app and connects once it's ready |
| Don't open | Doesn't launch it; the agent won't try again and tells you that you can open it yourself |

## Undo the agent's changes

Whether or not confirmation is on, every scene change appears in the reply as a change card:

- **Single card**: shows created (+), modified (~) or deleted (-) nodes, or a parameter's old → new value, with **Undo** and **Keep** on the right.
- **Grouped changes**: shown as "N scene changes". Expand to handle them one by one, or click **Undo all** or **Keep all**.
- Handled items read **Undone** or **Kept**.

Unhandled changes are also summed up above the composer as "N scene operations pending", with **Undo all** (which asks you to confirm first) and **Keep all**. A pending-changes icon appears in the top bar too; open it and click **Review**.

**Keep** only means you accept the change; it doesn't touch the scene.

## Undo in Houdini

Each agent operation is one undo step in Houdini, so you can also press `Ctrl+Z` in Houdini.

## Go further back

To take both the conversation and the scene back to before a message, or roll the whole scene back to how it was before a turn, see [Rewind a chat and restore scene checkpoints](help:checkpoints).
