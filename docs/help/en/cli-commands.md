# hagent slash commands
<!-- related: cli-interactive, cli-reference, cli-sessions, composer -->

In hagent's interactive mode, commands that start with `/` manage sessions, modes, models and the scene. Type `/help` at any time to see this list in the terminal.

## Conversation

| Command | What it does |
|---------|--------------|
| `/clear` | Start a new session (the old one stays in the list); alias `/new` |
| `/sessions` | List sessions; `/sessions all` lists them all |
| `/resume [number|ID]` | Switch to an earlier session; without an argument it lists recent sessions to choose from |
| `/fork` | Fork a new session from here; alias `/branch` |
| `/rename <name>` | Rename the session |
| `/delete [number]` | Delete a session (the current one without a number); asks you to confirm first |
| `/regenerate` | Regenerate the last reply; alias `/retry` |
| `/continue` | Have it keep writing |
| `/rewind [n]` | Go back to before your nth-from-last message, undoing the scene changes too |
| `/queue <message>` | Queue a message while a reply runs; it's sent when the turn ends |
| `/stop` | Stop the current reply (same as `Ctrl+C`) |
| `/find <text>` | Find text in the current session |
| `/copy [n]` | Copy the nth-from-last reply |
| `/export` | Export the conversation |

## Modes and models

| Command | What it does |
|---------|--------------|
| `/agent` `/ask` `/plan [message]` | Switch mode, optionally sending a message at the same time |
| `/provider [name]` | Show or switch the provider; you can use the number from the list |
| `/model [name]` | Show or switch the model; you can use the number from the list |
| `/effort [level]` | Reasoning effort |
| `/login [codex|claude|antigravity]` | Sign in to a subscription (`codex` is ChatGPT); the terminal shows the sign-in address and a code |
| `/logout` | Sign out of a subscription |
| `/key [provider]` | Enter an API key (`/key meshy` for the Meshy key); it's wiped from the screen after you enter it |

## Scene

| Command | What it does |
|---------|--------------|
| `/houdini` | List Houdini instances; `/houdini use <number>` switches, `/houdini launch` starts one, `/houdini refresh` refreshes |
| `/diff [n]` | Show the last n file or node-code edits in full (default 1) |
| `/keep [#id|all]` | Keep node changes |
| `/undo [#id|all]` | Undo node changes |
| `/image <path>` | Attach an image to the next message; alias `/img` |
| `/paste` | Attach the image on the clipboard |
| `/images clear` | Remove attached images |
| `/init` | Study the scene and write project notes |
| `/recap` | Sum up progress in one sentence |

## Tools and resources

| Command | What it does |
|---------|--------------|
| `/skills` | List skills; type `/<skill name> [request]` to work through a skill directly |
| `/memory [on|off]` | Show long-term memory, or turn it on or off |
| `/permissions [on|off]` | Confirmation before actions |
| `/yes [on|off]` | Approve confirmations automatically for this run (CLI only) |
| `/tasks` | Background tasks; alias `/bashes` |
| `/library` | Meshy library; `/library sync` syncs now |
| `/meshy` | Meshy account and balance |
| `/watch` | Scheduled tasks |
| `/context` | Context and token usage; aliases `/tokens`, `/usage`, `/cost` |
| `/compact` | Compact the context |

## Other

| Command | What it does |
|---------|--------------|
| `/status` | Version, model, reasoning effort, mode, Houdini connection, scene, session folder and more; aliases `/settings`, `/config` |
| `/lang zh|en` | Interface language |
| `/verbose` | Show or hide the full thinking, tool results and the code being run |
| `/release-notes [version]` | Show the release notes for this version (or the one given) |
| `/update` | Download the new version; it's used the next time you start hagent |
| `/feedback <text>` | Send feedback |
| `/exit` | Exit; aliases `/quit`, `/q` |

> [!NOTE]
> Input only counts as a command when its first word is a known command or skill name. Something that starts with a Houdini path, like `/obj/geo1 why is this empty`, is sent as a normal message.
