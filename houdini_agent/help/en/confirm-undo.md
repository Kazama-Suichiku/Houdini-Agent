# Confirm and undo

You can make the agent ask before it changes the scene, and changes it has already made can be undone one by one or all at once.

## Turn on confirmation

By default the agent runs scene operations directly. To approve them one at a time, use any of these:

- Click "Auto-run" in the composer bar; it switches to "Ask first". Click again to switch back.
- Settings › General › Behavior › "Ask before each action".
- Type `/permissions on` or `/permissions off`; without an argument it toggles.

## The permission card

With confirmation on, a "Permission needed" card appears before any operation that changes the scene or has side effects, showing the tool and what it will do:

| Button | Effect |
|--------|--------|
| Allow once | Runs it this one time |
| Always allow this session | Runs it, and this tool won't ask again in this session |
| Deny | Doesn't run it; the agent is told you declined |

Afterwards the card shrinks to one line: "Allowed", "Denied", or "Stopped, not run" if you pressed stop.

Confirmation covers creating, deleting, connecting and copying nodes, setting parameters and expressions, running Python and shell commands, saving the .hip, writing files, rendering, restoring checkpoints and more. Reading the scene, looking up docs and writing memories never ask. Meshy generation shows no permission card; the result states the credits used.

Tools you chose to always allow are listed in Settings › Sessions › "Always-allowed tools in this session". Click "Reset all" to be asked again.

## Undo the agent's changes

Whether or not confirmation is on, every scene change appears in the reply as a change card:

- Single card: shows created (+), modified (~) or deleted (-) nodes, or a parameter's old → new value, with "Undo" and "Keep" on the right.
- Several changes are grouped as "N scene changes"; expand to handle them one by one, or click "Undo all" or "Keep all".
- Handled items read "Undone" or "Kept".

Unhandled changes are also summed up above the composer as "N scene operations pending", with "Undo all" (asks you to confirm first) and "Keep all". A pending-changes icon appears in the top bar too; open it and click "Review".

"Keep" only means you accept the change; it does not touch the scene.

## Undo in Houdini

Each agent operation is one undo step in Houdini, so `Ctrl+Z` in Houdini works as well.

## Going further back

To take both the conversation and the scene back to before a message, or roll the whole scene back to how it was before a turn, see [Rewind and checkpoints](help:checkpoints).
