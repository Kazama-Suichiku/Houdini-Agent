# Freezes and hangs

When the app's window stops responding or the assistant seems stuck, first work out which side is slow, then use the automatic freeze reports to find the cause.

## Which side is slow?

| What you see | Most likely |
|------|--------|
| The app window won't move and clicks do nothing | The app's interface is frozen |
| The app responds, but the assistant stays on one tool and Houdini won't respond either | Houdini is busy: a modal dialog is open, or a long cook is running |
| The app responds, but the assistant is stuck thinking or waiting for a reply | The model service is slow or the connection has trouble; see [Model errors](help:model-issues) |

If Houdini is busy, close the dialog in Houdini or wait for the cook. To give up on the current task, click **Stop** or press `Esc`.

## Automatic freeze reports

When the app's interface stops responding for 4 seconds, the app automatically writes down where every thread was at that moment, so you can see afterwards what it was stuck on.

- Location: `%LOCALAPPDATA%\HoudiniAgent\diagnostics\`, named `freeze_<date>_<time>.txt`.
- One file per freeze. The latest 30 files of each kind are kept; older ones are deleted.
- A line is also added to `launcher.log` when a report is written.

To find them:

1. Click the account button at the bottom of the sidebar and open **Developer**.
2. Click **Freeze reports** to open the folder.

## Capture one by hand

If the app still responds but is clearly slow, take a snapshot yourself:

1. Account menu › **Developer** › **Dump thread stacks**.
2. The app writes the state of every thread to `threads_<date>_<time>.txt` in the same `diagnostics` folder and opens it.

It's most useful when taken while the slowdown is happening.

## Report a freeze

1. Account menu › **Help** › **Send feedback…**.
2. Briefly describe what you were doing before it froze and click **Send**.

The newest freeze report and thread dump from the last day are attached to the report automatically, so you don't need to find the files.

See [Logs and feedback](help:logs-feedback).
