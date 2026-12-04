# Managing sessions

Each conversation is a session, saved on this computer and still there after a restart. The sidebar on the left is where you create, find, pin, rename, fork, export and delete them.

## New session

- Click "New chat" at the top of the sidebar, or press `Ctrl+N` / `Ctrl+Shift+O`.
- Type `/clear`: starts a fresh session; the current one stays in the list.

Press `Ctrl+B` to collapse or expand the sidebar.

## Finding earlier sessions

- "Search chats…" in the sidebar filters by title.
- Sessions are grouped as "Pinned", "Today", "Yesterday", "Previous 7 days" and "Older".
- Press `Ctrl+K` for the command palette, which searches sessions, commands and models; `/resume` opens it too.
- "Back" and "Forward" at the left of the top bar move between recently viewed sessions.

A spinner next to a session means it is running; a small dot means it finished and you haven't looked yet.

## Session menu

Hover over a session in the sidebar and click "More" on the right:

| Item | What it does |
|------|--------------|
| Pin / Unpin | Keeps it at the top of the list |
| Rename | Changes the title |
| Fork chat | Copies it into a new session; the original is unchanged |
| Export chat | Exports it as a Markdown file |
| Delete | Deletes the session |

You can also click the session title in the top bar to rename it, or type `/rename new name`.

## Forking

To try another approach without losing your progress, fork:

- "Fork chat" in the sidebar menu, "Fork this chat" in the top bar's "More" menu, or `/fork`: copies the whole session.
- "Fork from here" under a message: copies only up to that message.

Forking does not copy the Houdini scene; both sessions work on the same scene.

## Export and copy

- `/export` or Settings › Sessions › "Export current conversation": saves it as Markdown.
- `/copy` copies the last reply; `/copy 2` the one before it.
- Every reply has "Copy as Markdown" below it.

## Deleting

Deleting asks for confirmation in a "Delete chat" dialog, and it can't be undone. Tick "Don't ask again" to skip the dialog; turn it back on in Settings › Sessions › "Confirm before deleting a session".

## Find in a session

Press `Ctrl+F` (or `/find`) to search the text of the current session.

Related: [Rewind and checkpoints](help:checkpoints), [Effort and context](help:effort-context).
