# Start your first chat
<!-- related: modes, composer, confirm-undo, connect-houdini -->

Describe in plain words what you want in the scene. The agent calls its tools to do it in Houdini, shows you every change, and lets you undo any of them.

## Before you start

- A model is set up: see [Set up a model API key](help:api-keys) or [Sign in with a ChatGPT, Claude or Google account](help:subscription).
- For the agent to work in a scene, Houdini must be connected: see [Connect to Houdini](help:connect-houdini). You don't have to open it first; when a task needs it, the agent asks you before opening it. Chatting and asking questions work without it.

## Send your first message

1. A new chat opens on a home page with a greeting and a row of starter topics (including **Meshy 3D**; Houdini topics appear only when Houdini is turned on). Click a topic to see a few example prompts; click one to put it in the composer. When no app is connected, each app that's turned on is listed below the composer with an open button.
2. Or write your own, for example: "Make a box, scatter 500 points on it and copy small spheres onto them."
3. Press `Enter` to send. `Shift+Enter` adds a new line.

The mode at the bottom left of the composer starts as Agent, which acts directly in Houdini. Switch to Ask for questions only, or to Plan to review a plan first for bigger jobs. See [Choose between Agent, Ask and Plan](help:modes).

## Read the reply

| You'll see | What it is |
|------------|------------|
| Process timeline | The model's thinking and every tool call, collected in one collapsible timeline; expand it for details |
| Scene change cards | Which nodes were created, deleted or changed, and parameters from old to new values; each item has **Undo** and **Keep** |
| Node paths | Node paths in replies and cards are clickable and select that node in Houdini |
| To-dos | Multi-step work shows a **To-dos** list that gets checked off as it goes |
| Video previews | When the agent exports a video or renders an image sequence in Houdini or Unreal, a player appears in the chat: play it, scrub it, step frames with `←` `→`, open it in your default player or show it in its folder. Formats such as H.264 and ProRes are converted first, which needs FFmpeg on your computer (Houdini includes it) |
| Open-app card | When a task needs an app that isn't open, the agent asks first, for example **Open Houdini?**; click **Open** or **Don't open** |

When a reply finishes, the buttons under it let you rate it, copy it as Markdown, regenerate it or continue it.

## Reference a node

Type `@` to open a list of node paths in the current scene. Use the arrow keys, then `Enter` or `Tab` to insert one, so the agent knows exactly which node you mean.

## Stop a reply

Click the stop button at the right of the composer, or press `Esc` anywhere in the window, and the reply stops at once. What was already written stays, and the reply ends with "You stopped the response". You can also keep sending messages while the agent works; see [Use the composer](help:composer).

## Tips for good prompts

- **Describe the goal, not the steps**: the agent looks up docs and picks the nodes itself.
- **Ask for changes directly**: if a reply mentions a value, just say "make it 2000 points".
- **Review before it runs**: click **Auto-run** in the composer bar so it switches to **Ask first**, and the agent asks before every scene change. See [Confirm and undo changes](help:confirm-undo).
