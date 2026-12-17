# Fix a failed update
<!-- related: updates, logs-feedback, install-launch -->

Use this article when a background update didn't install, the new version won't start, or you keep being asked to update. For the normal update flow, see [Update Houdini Agent](help:updates).

## The card says "Relaunch to retry update"

If the last update didn't finish, the update card at the bottom of the sidebar shows **Relaunch to retry update**, along with the reason. Click the question mark on the card for the full explanation: which file, which program is using it, where the app is installed, and the latest update log. **Copy details** copies all of it so you can send it to us.

1. If the reason says a file is in use by another program (for example UnrealEditor), close that program first. In that case no installed file was changed, and the current version keeps working.
2. If the app is installed somewhere like `Program Files`, Windows asks for administrator approval during the update; choose **Yes**.
3. Save your work.
4. Click **Relaunch to retry update** on the card, or click **Relaunch to retry** in **Settings › Updates**.

## The new version won't start

If the new version fails to start twice in a row, the app rolls back to the previous version automatically and shows **Relaunch to retry update**. It won't download that same version automatically again. Your sessions, memories and settings aren't affected.

## The download is stuck or fails

- Make sure your network can reach houdini-agent.com or GitHub.
- Close and reopen the app; it checks again after starting.
- Click **Check for updates** in **Settings › Updates** to retry by hand.

## "The agent is still working" appears when you update

The app won't restart while the agent is running a task. Instead, **The agent is still working** asks what to do:

| Button | Result |
|--------|--------|
| **Cancel** | Doesn't update for now |
| **Wait for it** | Relaunches to update automatically when the task ends; click the cross on the card to cancel |
| **Update anyway** | Stops the agent and relaunches to update right away |

## Reinstall if it still fails

1. Download the latest installer from houdini-agent.com.
2. Run it to install over the existing version; there's no need to uninstall first. If the app is in a folder like `Program Files`, right-click the installer and choose **Run as administrator**. Your sessions, memories and settings are kept.

If the problem keeps coming back, report it with **Help › Send feedback…**; see [Find logs and send feedback](help:logs-feedback).

> [!NOTE]
> Automatic updates only apply to the Windows installed version. For the standalone CLI package, download and extract the new version; type `/update` in hagent to check whether one is available.
