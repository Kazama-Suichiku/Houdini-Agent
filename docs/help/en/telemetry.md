# Anonymous usage statistics and how to turn them off
<!-- related: data-storage, meshy-account, delete-data -->

The app only records how many credits the Meshy jobs started from Houdini Agent used. It doesn't collect conversations, scenes or file contents, and you can turn it off at any time.

## Turn off usage statistics

1. Press `Ctrl+,` to open Settings.
2. On the **General** page, under **Privacy**, switch off **Anonymous usage statistics**.

It takes effect immediately, with no restart: later Meshy jobs aren't recorded, and records still waiting in the queue aren't uploaded. Switch it back on to resume.

> [!TIP]
> Set the environment variable `HAGENT_TELEMETRY_OFF=1` to force it off; the switch in Settings then appears greyed out. This is handy when managing several computers.

## When a record is made

One record is made when each Meshy job (text to 3D, image to 3D, image generation, retexture, remesh and so on) ends, whether it succeeded, failed or was cancelled. Apart from this, the app sends no statistics.

## What is recorded

| Field | Details |
|-------|---------|
| Anonymous install ID | Generated randomly on first use and stored in `%APPDATA%\HoudiniAgent\install_id`; not linked to your identity |
| Account dedup ID | A 16-character one-way hash of your Meshy API key, used to recognize the same Meshy account; the key can't be recovered from it |
| Time, app version, how it's run, a random ID for this launch, operating system name | For example Windows |
| Job details | Job type, Meshy job ID, the AI model and mode used, the outcome (succeeded / failed / cancelled), credits used |
| Prompt length | Only the number of characters; **the prompt text itself is never sent** |

**Never sent**: API keys, account names or email addresses, conversation content, Houdini scenes and files, generated models.

## How it's sent

Each record is first written to a queue in the local cache folder, then uploaded in the background to `https://houdini-agent.com/api/telemetry`. Without a network connection, records stay in the queue and are sent later. Upload failures never affect generation.

The switch is saved in `houdini_ai.ini` in the config folder (the `telemetry_optout` line).

## The local tool call log

The file opened by **Developer › Tool call log** is kept only on this computer for troubleshooting and is never uploaded.
