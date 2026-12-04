# Use the composer
<!-- related: first-chat, modes, keyboard, sessions -->

The composer is where you send messages, attach images, reference nodes and run slash commands. While the agent works, you can keep sending messages or queue them for after the current turn.

## Buttons in the composer bar

| Side | Button | What it does |
|------|--------|--------------|
| Left | `+` | **Add images…**, **Paste image from clipboard**, **Reference a node path**, **Slash commands**; plus **Remove all images** when images are attached |
| Left | Mode | Agent / Ask / Plan; see [Choose between Agent, Ask and Plan](help:modes) |
| Left | Auto-run / Ask first | Whether to ask you before changing the scene; see [Confirm and undo changes](help:confirm-undo) |
| Right | Microphone | Voice dictation (Win+H) |
| Right | Model name | Choose the model and reasoning effort; see [Reasoning effort, context and compaction](help:effort-context) |
| Right | Ring | Context usage of the current session |
| Right | Send / Stop | Send the message, or stop the reply |

## Attach images

- Click `+` to pick images, press `Ctrl+V` to paste, or drag images onto the composer.
- Thumbnails appear above the text. Click one to enlarge it, or the cross on its corner to remove it.

Images are only sent to models with vision; other models receive the text only. Attached images can also be handed to Meshy for image-to-3D.

## Reference a node with @

Type `@` to list the node paths in the current scene. Keep typing to filter, use the arrow keys, and press `Enter` or `Tab` to insert. If Houdini is offline, the list tells you to connect it first.

## Run a slash command with /

Type `/` at the start of the composer to open the command list: commands first, then the **Skill** group with each skill. Commands that take an argument are put in the composer first; add the argument and press `Enter`. Picking a skill makes the agent read that skill and follow its steps; you can add your request after it.

| Command | What it does |
|---------|--------------|
| `/clear` (`/new`) | Start a blank session; the current one stays in the list |
| `/resume` | Switch to an earlier session |
| `/rename <name>` | Rename the current session |
| `/fork` (`/branch`) | Fork a new session from this point |
| `/compact` | Compact the context |
| `/context` (`/usage`, `/cost`) | Show context and token usage |
| `/model [model]` | Switch model; without an argument it opens the picker |
| `/effort [level]` | Set reasoning effort |
| `/agent` `/ask` `/plan` | Switch mode |
| `/permissions [on|off]` | Turn confirmation before actions on or off |
| `/tasks` | Open the tasks panel |
| `/panels` | Open scene panels |
| `/library` | Open the Meshy library |
| `/watch` | Open watch and scheduled tasks |
| `/memory` | Manage long-term memory |
| `/skills` | List available skills |
| `/config` (`/settings`) | Open Settings |
| `/theme` | Switch between dark and light themes |
| `/export` | Export the current chat as Markdown |
| `/copy [n]` | Copy the last reply; `/copy 2` copies the one before it |
| `/find` | Find text in the current chat |
| `/status` | Show version, model, Houdini connection and other status |
| `/init` | Study the current scene and write project notes |
| `/recap` | Sum up progress so far in one sentence |
| `/voice` | Voice input |
| `/stop` | Stop the current reply |
| `/help` | List all slash commands |

## Send messages while the agent works

- **`Enter` sends right away.** The agent reads it at its next step. The message shows "Sent · read at the next step", and until it's read you can click **Take back to the composer**.
- **`Ctrl+Enter` queues it after this turn.** "N messages queued" appears above the composer. Drag to reorder, and use **Send now**, **Edit in composer** or **Remove from queue** on each one, or **Clear all**.

> [!NOTE]
> Queued messages go out in order when the turn ends. If you press stop, they stay in the queue and aren't sent automatically.

## Stop a reply

Click the stop button or press `Esc`. If a message you sent hasn't been read yet, the first `Esc` takes it back to the composer; press `Esc` again to stop.

## Suggested next message

With **Suggest what to type next** turned on in **Settings › General**, a grey suggestion appears in the composer after each reply: `Tab` fills it in so you can edit it, and `Enter` sends it as is.
