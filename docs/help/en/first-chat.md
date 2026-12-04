# Your first chat

Describe in plain words what you want in the scene; the agent calls its tools to do it in Houdini and shows you every change it makes.

## Before you start

- A model is set up: [API keys](help:api-keys) or [Subscriptions](help:subscription).
- For the agent to work in a scene, Houdini must be connected: [Connect Houdini](help:connect-houdini). Chatting and asking questions work without it.

## Send your first message

1. A new chat opens on a home page with a greeting and a row of starter topics (including "Meshy 3D"). Click a topic to see a few example prompts; click one to put it in the composer.
2. Or type your own, for example: "Make a box, scatter 500 points on it and copy small spheres onto them."
3. Press `Enter` to send. `Shift+Enter` adds a new line.

The mode at the bottom left of the composer starts as Agent, which acts directly in Houdini. Switch to Ask for questions only, or Plan to review a plan before anything changes. See [Modes](help:modes).

## Reading the reply

- Process timeline: the model's thinking and each tool call are collected in one collapsible timeline; expand it for details.
- Scene change cards: which nodes were created, deleted or changed, and parameter values from old to new. Each has "Undo" and "Keep"; see [Confirm and undo](help:confirm-undo).
- Node paths: node paths in replies and cards are clickable and select that node in Houdini.
- To-dos: multi-step work shows a "To-dos" list in the reply that gets checked off as it goes.

When a reply finishes, the buttons under it let you rate it, copy it as Markdown, regenerate it or continue it.

## Referencing nodes

Type `@` to open a list of node paths in the current scene. Use the arrow keys, then `Enter` or `Tab` to insert one, so the agent knows exactly which node you mean.

## Stopping

Click the stop button at the right of the composer, or press `Esc` anywhere in the window, and the reply stops at once. What was already written stays, and the reply ends with "You stopped the response". You can also keep sending messages while the agent works; see [The composer](help:composer).

## Tips

- Describe the goal rather than the steps; the agent looks up docs and picks the nodes.
- Ask for changes directly: "make it 2000 points".
- To review scene changes before they happen, click "Auto-run" in the composer bar so it switches to "Ask first".
