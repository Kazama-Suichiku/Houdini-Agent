# Update Houdini Agent
<!-- related: update-issues, install-launch, settings -->

Houdini Agent checks for and downloads new versions in the background; you just restart once when it suits you.

## How automatic updates work

1. The app checks for a new version after it starts, then about every 4 hours.
2. When there is one, it downloads and verifies it in the background. An update card appears at the bottom of the sidebar showing "Downloading update… N%".
3. When the download is done, the card changes to **Relaunch to update**. Click it, and the app restarts on the new version.
4. If you don't click it, that's fine: the update installs the next time you restart or quit the app.

When the sidebar is collapsed, the update status shows as a small button at the right of the title bar.

> [!NOTE]
> If a downloaded update has waited more than 3 days, the app saves and restarts into it on its own, but only while the agent isn't working and you haven't used the computer for 10 minutes. Installs that need administrator rights never restart automatically.

## Check for updates by hand

Any of these works:

- Account menu › **Help** › **Check for updates…**;
- **Settings › Updates**, then **Check for updates**;
- **Check for updates** in the command palette (`Ctrl+K`).

If you're up to date, the app tells you so.

## Turn off background downloads

Open **Settings › Updates** and switch off **Download updates in the background**. New versions then show **Update available** on the card, and downloading starts only when you click it.

## Update while the agent is working

If the agent is in the middle of a task when you click to update, **The agent is still working** appears:

| Button | Result |
|--------|--------|
| **Cancel** | Doesn't update for now |
| **Wait for it** | Relaunches and updates when the task ends; the card reads "Updates when the agent finishes", and the cross on the card cancels it |
| **Update anyway** | Stops the agent and relaunches right away |

If only Meshy background tasks are running, relaunching now stops tracking them; submitted tasks can still be found in the library.

## See what's new

- On the first launch after an update, **Updated to vX** appears at the bottom of the sidebar. Click **See what's new** to open the **What's new** dialog, where each version is listed by date with **New**, **Improved** and **Fixed** items.
- Open the same dialog at any time from **Help › Release notes** in the account menu, or read the [release notes](https://houdini-agent.com/help/en/release-notes/) on the website.

> [!IMPORTANT]
> Automatic updates are only available for the installed Windows version. If an update doesn't finish, see [Fix a failed update](help:update-issues).
