# Choose between Agent, Ask and Plan
<!-- related: confirm-undo, checkpoints, composer, cli-interactive -->

The mode button at the bottom left of the composer decides what the agent may do: act directly (Agent), answer read-only (Ask), or draft a plan for you to approve first (Plan).

## Compare the three modes

| Mode | What it can do | Good for |
|------|----------------|----------|
| Agent | Acts directly in Houdini | Everyday work: building networks, changing parameters, writing VEX, rendering, importing assets |
| Ask | Read-only: answers questions about the scene, never edits it | Understanding someone else's scene, checking attributes, asking how a node works |
| Plan | Drafts a plan for you to approve, then carries it out | Long or far-reaching tasks |

## Switch modes

- Click the mode button at the bottom left of the composer (it shows Agent by default) and pick one.
- Or type the slash command `/agent`, `/ask` or `/plan`. Add a sentence after the command to switch and send it in one go, for example `/plan build a FLIP splash simulation`.

## Agent mode

The agent has its full tool set: create, connect and delete nodes, set parameters, run Python, write files, render, generate and import Meshy assets, and save the scene. Every change shows up in the reply and can be undone item by item. To approve each action before it runs, see [Confirm and undo changes](help:confirm-undo).

## Ask mode

Ask gives the agent read-only tools only: scene queries, documentation, web search, reading files and so on. It never changes the scene. The composer reads "Ask about the scene… (read-only)".

## Plan first with Plan mode

1. Switch to Plan and describe your goal. The agent studies the scene with read-only tools first.
2. If it needs more information, an **A few questions** card appears with options to choose from. You can also type in **Or type your own answer…**, then click **Submit**.
3. The agent produces a plan card: steps in phases, their dependencies and an estimate of the number of operations.
4. On the plan card, choose:
   - **Approve & run**: the agent carries out the plan; step status and the done count update live.
   - **Edit plan**: edit the plan by hand and click **Save edits**, or describe a change (for example "make step 3 a low-res preview first") and click **Revise with AI**.
   - **Reject**: discard the plan.

Once approved, execution uses the full tool set, and every change can be undone just like in Agent mode.

## Which one to use

- Not sure whether something might break the scene? Start in **Ask** to learn what's there.
- Big, many-step jobs, such as a whole simulation setup: use **Plan** to agree on the approach first.
- Everything else: **Agent**, with the scene change cards to undo anything.

> [!TIP]
> The CLI supports the same three modes: start it with `--mode Ask`, or type `/ask`, `/plan` or `/agent` in interactive mode. See [Use hagent in interactive mode](help:cli-interactive).
