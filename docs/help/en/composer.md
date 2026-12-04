# The composer

The composer is where you send messages, attach images, reference nodes and run slash commands; you can keep sending or queueing messages while the agent works.

## Bar buttons

| Side | Button | What it does |
|------|--------|--------------|
| Left | `+` | "Add images…", "Paste image from clipboard", "Reference a node path", "Slash commands"; plus "Remove all images" when images are attached |
| Left | Mode | Agent / Ask / Plan; see [Modes](help:modes) |
| Left | Auto-run / Ask first | Whether to ask before changing the scene; see [Confirm and undo](help:confirm-undo) |
| Right | Microphone | Voice dictation (Win+H) |
| Right | Model name | Choose the model and effort; see [Effort and context](help:effort-context) |
| Right | Ring | Context usage |
| Right | Send / Stop | Send the message, or stop the reply |

## Images

Click `+` to pick images, press `Ctrl+V` to paste, or drag images onto the composer. Thumbnails appear above the text; click one to enlarge it, or the cross on its corner to remove it. Images are only sent to models with vision; other models receive the text only. Attached images can also be handed to Meshy for image-to-3D.

## Reference nodes: @

Type `@` to list node paths in the current scene. Keep typing to filter, use the arrow keys, and press `Enter` or `Tab` to insert. If Houdini is offline, the list tells you to connect it first.

## Slash commands: /

Type `/` at the start of the composer for the command list: commands first, then the "Skill" group with each skill. Common commands:

| Command | What it does |
|---------|--------------|
| `/clear` | Start a fresh session |
| `/compact` | Compact the context |
| `/model [model]` | Switch model |
| `/effort [effort]` | Set reasoning effort |
| `/plan` `/ask` `/agent` | Switch mode |
| `/panels` `/library` | Open scene panels / the Meshy library |
| `/memory` | Manage long-term memory |
| `/init` | Study the current scene and write project notes |
| `/help` | List all slash commands |

Commands that take an argument are put in the composer first; add the argument and press `Enter`. Picking a skill makes the agent read that skill and follow it; you can add your request after it.

## Sending while the agent works

- `Enter`: sends right away; the agent reads it at its next step. It shows "Sent · read at the next step", and until it is read you can click "Take back to the composer".
- `Ctrl+Enter`: queues it after this turn. "N messages queued" appears above the composer; drag to reorder, and use "Send now", "Edit in composer" or "Remove from queue" on each, or "Clear all". Queued messages go out in order when the turn ends; if you press stop, they stay in the queue and are not sent automatically.

## Stopping

Click the stop button or press `Esc`. If a message you sent hasn't been read yet, the first `Esc` takes it back to the composer; press again to stop.

## Suggested next message

With Settings › General › "Suggest what to type next" turned on, a grey suggestion appears in the composer after each reply: `Tab` fills it in so you can edit it, `Enter` sends it as is.
