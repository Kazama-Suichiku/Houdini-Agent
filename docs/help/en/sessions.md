# Manage sessions: find, fork, export and delete
<!-- related: checkpoints, cli-sessions, composer, delete-data -->

Each conversation is a session, saved on this computer and still there after a restart. Use the sidebar on the left to create, find, pin, rename, fork, export and delete sessions.

## Start a new session

- Click **New chat** at the top of the sidebar, or press `Ctrl+N` / `Ctrl+Shift+O`.
- Or type `/clear`: it starts a blank session, and the current one stays in the list.

Press `Ctrl+B` to collapse or expand the sidebar.

## Find an earlier session

- **Search chats…** in the sidebar filters by title.
- Sessions are grouped as **Pinned**, **Today**, **Yesterday**, **Previous 7 days** and **Older**.
- Press `Ctrl+K` for the command palette, which searches sessions, commands and models; typing `/resume` opens it too.
- **Back** and **Forward** at the left of the top bar move between recently viewed sessions.

A spinner next to a session means it's running; a small dot means it finished and you haven't looked yet.

> [!TIP]
> The `hagent` CLI and the desktop app share the same session history, so you can continue a conversation from either one. See [Continue sessions between the CLI and the desktop app](help:cli-sessions).

## Use the session menu

Hover over a session in the sidebar and click **More** on the right:

| Item | What it does |
|------|--------------|
| Pin / Unpin | Keeps it at the top of the list |
| Rename | Changes the title |
| Fork chat | Copies it into a new session; the original is unchanged |
| Export chat | Exports it as a Markdown file |
| Delete | Deletes the session |

You can also click the session title in the top bar to rename it, or type `/rename new name`.

## Fork a session

To try another approach without losing your progress, fork:

- **Fork chat** in the sidebar menu, **Fork this chat** in the top bar's **More** menu, or `/fork`: copies the whole session.
- **Fork from here** under a message: copies only up to that message.

> [!NOTE]
> Forking doesn't copy the Houdini scene. Both sessions work on the same scene.

## Export and copy

- `/export` or **Settings › Sessions › Export current conversation**: saves it as Markdown.
- `/copy` copies the last reply; `/copy 2` copies the one before it.
- Every reply has **Copy as Markdown** below it.

## Find text in a session

Press `Ctrl+F` (or type `/find`) to search the text of the current session.

## Delete a session

1. In the sidebar, click **More › Delete** on the session.
2. Confirm in the **Delete chat** dialog.

Deleted sessions can't be recovered. Tick **Don't ask again** to skip the dialog in future; turn it back on in **Settings › Sessions › Confirm before deleting a session**.
