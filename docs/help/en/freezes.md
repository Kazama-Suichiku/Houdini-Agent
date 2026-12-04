# Fix freezes and an unresponsive app
<!-- related: houdini-offline, model-issues, logs-feedback -->

When the app's window stops responding or the agent seems stuck, first work out which side is slow, then use the freeze reports the app records automatically to find the cause.

## Work out which side is slow

| What you see | Most likely | What to do |
|--------------|-------------|------------|
| The app window won't move and clicks do nothing | The app's interface is frozen | Wait a few seconds; the app records a freeze report automatically, and you can send feedback afterwards |
| The app responds, but the agent stays on one tool and Houdini won't respond either | Houdini is busy: a modal dialog is open, or a long cook is running | Close the dialog in Houdini, or wait for the cook to finish |
| The app responds, but the agent is stuck thinking or waiting for a reply | The model service is slow or the connection has trouble | See [Fix model errors or a model that won't use tools](help:model-issues) |

To give up on the current task, click **Stop** or press `Esc`.

## Find the automatic freeze reports

When the app's interface stops responding for 4 seconds, the app writes down where every thread was at that moment, so you can see afterwards what it was stuck on.

1. Click the account button at the bottom left of the sidebar and open **Developer**.
2. Click **Freeze reports** to open the folder with these files.

The files are in `%LOCALAPPDATA%\HoudiniAgent\diagnostics\`, named `freeze_<date>_<time>.txt`. There's one file per freeze; the latest 30 files of each kind are kept, and older ones are deleted automatically.

## Capture a snapshot by hand

If the app still responds but is clearly slow, take a snapshot yourself:

1. Account menu › **Developer** › **Dump thread stacks**.
2. The app writes the state of every thread to `threads_<date>_<time>.txt` in the same `diagnostics` folder and opens it.

> [!TIP]
> A snapshot is most useful when taken while the slowdown is happening.

## Report a freeze

1. Account menu › **Help** › **Send feedback…**.
2. Briefly describe what you were doing before it froze, and click **Send**.

The newest freeze report and thread dump from the last day are attached automatically, so you don't need to find the files. See [Find logs and send feedback](help:logs-feedback).
