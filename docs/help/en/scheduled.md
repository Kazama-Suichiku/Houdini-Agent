# Scheduled tasks

Have the assistant check the scene, watch Meshy jobs or send a prompt on a fixed interval, or ask it to do something at a set time.

There are two ways: create watch tasks yourself in the **Watch** panel, or ask the assistant in chat to schedule something. Both run only while the app is open.

## The Watch panel

To open it, do any of the following:

- Click **Watch tasks** in the sidebar.
- Type `/watch` in the composer and send it.
- Go to **Settings › Sessions › Watch tasks** and click **Open**.

### Create a watch task

1. Click **New** at the top right (or **New task** when the list is empty).
2. Choose a type:

| Type | What happens on each run |
|------|------------------|
| **Houdini scene check** | Checks that Houdini is online and refreshes the scene info; shows a desktop notification if it's not connected |
| **Meshy task watcher** | Counts running and finished Meshy background tasks; shows a desktop notification when they're all done |
| **Scheduled prompt** | Sends your prompt to the assistant; if it's busy, the prompt queues after the current reply |

3. Fill in **Name** and **Every (min)** (1 to 1440). For **Scheduled prompt**, also fill in **Prompt**, written as a complete instruction the assistant can carry out on its own.
4. Click **Add**.

A new task first runs within about half a minute of being added, then repeats on its interval.

### Manage watch tasks

Each task shows its type, "every N min", and the result and time of its last run. The three buttons on the right:

- **Run now**: run it once immediately.
- **Pause** / **Resume**: stop it for now or start it again.
- **Delete**: remove the task.

## Ask the assistant to schedule something

You can also just say it in chat, for example "render a preview of the current scene every day at 18:00" or "in 30 minutes, check whether the cache has finished writing". Three kinds of timing are supported:

| Timing | Details |
|------|------|
| Every N minutes | 5 minutes minimum |
| Daily at a set time | Local time, 24-hour clock |
| Once | A specific date and time; doesn't repeat |

When it's due, the instruction reaches the assistant as a new message starting with "【定时任务】" (scheduled task) and runs when the assistant is idle. With **Ask before each action** on, the assistant asks you before creating a scheduled task.

To review or cancel these, ask the assistant to "list scheduled tasks" or "cancel the … task". They don't appear in the **Watch** panel.

## When the app is closed

Watch tasks and scheduled tasks need the app to be running. If a task the assistant scheduled was missed while the app was closed, it is sent once at the next launch, then the schedule continues as normal.

Related: [Tasks panel](help:tasks-panel), [Generating with Meshy](help:meshy-generate).
