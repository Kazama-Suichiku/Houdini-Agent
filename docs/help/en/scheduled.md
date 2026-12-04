# Set up watch and scheduled tasks
<!-- related: tasks-panel, meshy-generate, confirm-undo -->

Have the agent check the scene, watch Meshy jobs or send a prompt on a fixed interval, or ask it to do something at a set time.

There are two ways: create tasks yourself in the **Watch** panel, or ask the agent in the chat to schedule something.

> [!IMPORTANT]
> Watch tasks and scheduled tasks only run while the app is open.

## Create a task in the Watch panel

1. Open the Watch panel in any of these ways:
   - Click **Watch tasks** in the sidebar.
   - Type `/watch` in the composer and send it.
   - Go to **Settings › Sessions › Watch tasks** and click **Open**.
2. Click **New** at the top right (or **New task** when the list is empty).
3. Choose a type:

| Type | What happens on each run |
|------|--------------------------|
| **Houdini scene check** | Checks that Houdini is online and refreshes the scene info; shows a desktop notification if it isn't connected |
| **Meshy task watcher** | Counts running and finished Meshy background tasks; shows a desktop notification when they're all done |
| **Scheduled prompt** | Sends your prompt to the agent; if it's busy, the prompt queues after the current reply |

4. Fill in **Name** and **Every (min)** (1 to 1440). For **Scheduled prompt**, also fill in **Prompt**, written as a complete instruction the agent can carry out on its own when the time comes.
5. Click **Add**.

A new task first runs about half a minute after you add it, then repeats on its interval.

## Manage watch tasks

Each task shows its type, "every N min", and the result and time of its last run. The three buttons on the right:

- **Run now**: runs it once immediately, without waiting for the interval.
- **Pause** / **Resume**: stops it for now or starts it again.
- **Delete**: removes the task.

## Ask the agent to schedule something

Just say it in the chat, for example "render a preview of the current scene every day at 18:00" or "in 30 minutes, check whether the cache has finished writing". Three kinds of timing are supported:

| Timing | Details |
|--------|---------|
| Every N minutes | 5 minutes minimum |
| Daily at a set time | Local time, 24-hour clock |
| Once | A specific date and time; doesn't repeat |

When it's due, the instruction reaches the agent as a new message marked as a scheduled task, and runs when the agent is idle. With **Ask before each action** on, the agent asks you before creating a scheduled task.

To review or cancel these, ask the agent to "list scheduled tasks" or "cancel the … task". They don't appear in the **Watch** panel.

## Tasks missed while the app was closed

If a task the agent scheduled was missed while the app was closed, it's sent once at the next launch, and then the schedule continues as normal.
