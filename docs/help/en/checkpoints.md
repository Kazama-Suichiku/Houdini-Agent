# Rewind a chat and restore scene checkpoints
<!-- related: confirm-undo, sessions, modes -->

Take the conversation back to before a message and undo the scene changes made since then, or have the agent roll the whole scene back to an automatic checkpoint.

## Choose the right tool

| Situation | What to use |
|-----------|-------------|
| You don't want one particular change | **Undo** on the change card; see [Confirm and undo changes](help:confirm-undo) |
| The chat went the wrong way and the scene should go back with it | **Rewind to before this message** |
| The scene is a mess and you want it restored as a whole | Ask the agent to restore a checkpoint |
| You want to try another direction but keep this one | **Fork from here** |

## Rewind to before a message

1. Hover over one of your messages; action buttons appear below it.
2. Click **Rewind to before this message**.
3. In the dialog, click **Rewind**.

This message and everything after it are removed, and the node operations the agent made in Houdini since then are undone.

> [!NOTE]
> You can't rewind while the agent is replying. Click stop or press `Esc` first.

## Rewrite a message and try again

- **Edit & resend**: edit the message in place and click **Save & resend**. The chat restarts from that message, and the later messages are replaced.
- **Fork from here**: leaves the current chat untouched and copies it up to this point into a new session, so you can try a different direction there.

Replies also have **Regenerate** and **Continue**.

## How scene checkpoints are saved

To protect your scene, the app snapshots the whole scene automatically:

- In each turn, right before the agent first changes the scene, it saves a "before" snapshot.
- During a very long turn it saves progress snapshots periodically, and at the end of the turn it saves one more if there are changes not yet captured.
- Each scene keeps its 20 most recent checkpoints; older ones are deleted automatically.
- Snapshots are stored separately in the app's data folder and never overwrite or rename your .hip file.

## Restore a checkpoint

Checkpoints are used through the chat:

1. Ask the agent to "list the checkpoints for this scene". It shows the time, the tool that triggered each one, and its size.
2. Then ask it to "restore checkpoint …" or "roll back to before this turn".
3. If confirmation is on, click **Allow once** for the restore.

Before restoring, the app saves the current state as a checkpoint too, so you can go back again afterwards.

> [!IMPORTANT]
> The restored scene keeps your original file name but hasn't been saved to disk. When it looks right, press `Ctrl+S` in Houdini to save it.
