# Track background work in the tasks panel
<!-- related: scheduled, meshy-generate, confirm-undo -->

The tasks panel shows running chats, commands the agent runs in the background, background Meshy generations and scene changes waiting for review in one place, so you can check output or stop things at any time.

## Open the tasks panel

- Type `/tasks` in the composer and send it.
- Or press `Ctrl+Shift+P` to open the right-hand panel and click the **Tasks** tab at the top.

The **Tasks** tab shows a small dot while something is running or scene changes are waiting for review.

## What's in the panel

From top to bottom:

| Card | Shows | What you can do |
|------|-------|-----------------|
| Current conversation | What the agent is doing right now | **Stop** |
| Another chat · running | Other chats that are running | **Open** to switch to that chat |
| Background command | Name, full command and how long it has run | Click the title to see live output; **Stop** |
| Meshy background task | Progress percentage and current stage | Watch progress; when done, it moves to the finished list below |
| N scene changes to review | Node operations the agent made that you haven't confirmed yet | **Undo all** or **Keep all** |

Background commands are long operations the agent runs in the background, such as exports and renders. Expanded output refreshes every 1.5 seconds and shows "No output yet" until something arrives.

> [!NOTE]
> Only background commands and Meshy generations moved to the background appear here; ordinary one-step tool calls show directly in the chat. When nothing is running, the panel shows "No background tasks".

## Review finished items

Finished background tasks collect under **Finished N**, with a count of failures next to it if any failed.

1. Click the group title to collapse or expand it.
2. Click an item to see its details: **Status**, **Started**, **Ended**, **Tool**, **Command**, **Task id** and the output.
3. With many items, click **Show more** at the bottom to show 10 more at a time.
4. Click the trash icon next to the group to **Clear history**.

## Other tabs in the right-hand panel

The right-hand panel also has **Panels** (see [Adjust parameters with scene panels](help:scene-panels)), **Overview**, **Watch** (see [Set up watch and scheduled tasks](help:scheduled)) and **Library**.
