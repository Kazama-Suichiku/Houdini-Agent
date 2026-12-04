# Updates

Houdini Agent checks for and downloads new versions in the background; you just restart once when it suits you.

## How automatic updates work

1. The app checks for a new version shortly after it starts, then about every 4 hours.
2. When there is one, it downloads and verifies it in the background. An update card appears at the bottom of the sidebar showing "Downloading update… N%".
3. When the download is done, the card changes to **Relaunch to update**. Click it and the app restarts on the new version.
4. If you don't click it, the update installs the next time you restart or quit the app.

If a downloaded update has waited more than 3 days, the app saves and restarts into it on its own, but only while the assistant isn't working and you haven't used the computer for 10 minutes. Installs that need administrator rights never restart automatically.

When the sidebar is collapsed, the update status shows as a small button at the right of the title bar.

## Turn off background downloads

Open **Settings › Updates** and switch off **Download updates in the background**. New versions then show **Update available** on the card, and downloading starts only when you click it.

## Check by hand

- Account menu › **Help** › **Check for updates…**;
- or **Settings › Updates**, then **Check for updates**;
- or choose **Check for updates** in the command palette (`Ctrl+K`).

If you're up to date, the app says so.

## If the assistant is working

If the assistant is in the middle of a task when you start an update, **The agent is still working** appears:

| Button | Result |
|------|------|
| **Cancel** | Don't update now |
| **Wait for it** | Relaunch and update when the task ends; the card reads "Updates when the agent finishes", and its close button cancels |
| **Update anyway** | Stops the assistant and relaunches right away |

If only Meshy background tasks are running, relaunching stops tracking them; submitted tasks stay in the library.

## If an update didn't finish

The card shows **Relaunch to retry update** with the reason. Click it to try again, or click **Relaunch to retry** in **Settings › Updates**. If it still fails, download the installer from houdini-agent.com and reinstall.

## See what's new

- On the first launch after an update, **Updated to vX** appears at the bottom of the sidebar; click **See what's new** to open the **What's new** dialog. Each version is listed by date with **New**, **Improved** and **Fixed** items, newest first.
- Open the same dialog any time from **Help › Release notes** in the account menu, or read the [release notes](https://houdini-agent.com/help/en/release-notes/) on the website.

Automatic updates are available for the installed Windows version only.

Related: [Install and launch](help:install-launch), [Settings](help:settings).
