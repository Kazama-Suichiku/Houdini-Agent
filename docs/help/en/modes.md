# Modes: Agent, Ask and Plan

The mode button at the bottom left of the composer decides what the agent may do: act directly, answer read-only, or draft a plan for you to approve first.

## Switching modes

Click the mode button at the bottom left of the composer (it shows Agent by default) and pick one. You can also type the slash commands `/agent`, `/ask` or `/plan`; add a sentence after the command to switch and send it in one go.

## The three modes

| Mode | Menu description | Good for |
|------|------------------|----------|
| Agent | Acts directly in Houdini | Building networks, changing parameters, writing VEX, rendering, importing assets |
| Ask | Read-only: answers questions, never edits the scene | Understanding someone else's scene, checking attributes, asking how a node works |
| Plan | Drafts a plan for you to approve first | Long or far-reaching tasks |

## Agent mode

The agent has its full tool set: create, connect and delete nodes, set parameters, run Python, write files, render, generate and import Meshy assets, save the scene. Every change shows up in the reply and can be undone item by item. To approve each action before it runs, see [Confirm and undo](help:confirm-undo).

## Ask mode

Ask gives the agent read-only tools only: scene queries, documentation, web search, reading files and so on. It never changes the scene. The composer reads "Ask about the scene… (read-only)".

## Plan mode

1. After you describe the goal, the agent studies the scene with read-only tools. If it needs more information it shows an "A few questions" card with options; you can also type in "Or type your own answer…". Then click "Submit".
2. The agent produces a plan card: steps in phases, dependencies and an estimate of the number of operations.
3. On the plan card, choose:
   - "Approve & run": the agent carries out the plan; step status and the done count update live.
   - "Edit plan": edit the plan by hand and click "Save edits", or describe a change (for example "make step 3 a low-res preview first") and click "Revise with AI".
   - "Reject": discard the plan.

Once approved, execution uses the full tool set, and every change can be undone just like in Agent mode.

## Which one to use

- Not sure whether something might break the scene? Start in Ask to learn what is there.
- Big, many-step jobs (a whole simulation setup, say): use Plan to agree on the approach first.
- Everything else: Agent, with the scene change cards to undo anything.

Related: [The composer](help:composer), [Rewind and checkpoints](help:checkpoints).
