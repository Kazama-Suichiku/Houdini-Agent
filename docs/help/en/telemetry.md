# Usage statistics

The app only counts how many credits Meshy tasks started through Houdini Agent use. It collects no chat, scene or file content, and you can turn it off at any time.

## When something is recorded

One record is made when each Meshy task ends (text to 3D, image to 3D, image generation, retexture, remesh and so on), whether it succeeded, failed or was canceled. The app sends no other statistics.

## What a record contains

| Field | Details |
|------|------|
| Anonymous install ID | Generated randomly on first use and stored in `%APPDATA%\HoudiniAgent\install_id`; not linked to who you are |
| Account de-duplication tag | A 16-character one-way hash of your Meshy API key, used to recognize the same Meshy account; the key can't be recovered from it and the key itself is never sent |
| Time, app version, how the app is run, a random ID for this launch, operating system name | For example, Windows |
| Task details | Task type, Meshy task ID, AI model and mode, outcome (succeeded / failed / canceled), credits used |
| Prompt length | Only the character count; **the prompt text is not sent** |

**Never sent**: API keys, account names or email addresses, chat content, Houdini scenes and files, generated models.

## How it is sent

Each record is first written to a pending queue in the local cache folder, then uploaded in the background to `https://houdini-agent.com/api/telemetry`. When you're offline, records stay in the queue and upload later. Upload problems never affect generation.

## Turn it off

1. Click the account button at the bottom of the sidebar and open **Settings** (`Ctrl+,`).
2. On the **General** page, under **Privacy**, turn off **Anonymous usage statistics**.

It takes effect immediately, with no restart: later Meshy tasks aren't recorded, and records still waiting in the queue aren't uploaded. Turn the switch back on to resume.

The switch is stored in `houdini_ai.ini` in the config folder (the `telemetry_optout` line). If the environment variable `HAGENT_TELEMETRY_OFF=1` is set, statistics stay off and the switch in Settings is greyed out.

## The local tool call log

The file opened by **Developer › Tool call log** stays on your computer for troubleshooting and is never uploaded.

Related: [Where data is stored](help:data-storage), [Generating with Meshy](help:meshy-generate).
