# Reasoning effort, context and compaction
<!-- related: providers, subscription, model-issues, sessions -->

Reasoning effort controls how deeply the model thinks. The context window controls how much one conversation can hold, and the app compacts it automatically when it's nearly full.

## Adjust reasoning effort

Higher effort means more thorough thinking, but slower replies and more of your quota. Change it in any of these ways:

- Click the model name in the composer and pick a level in the **Effort** row at the bottom of the list.
- **Settings › Models & providers › Current › Reasoning effort**.
- Type a command such as `/effort high`; without an argument it tells you the current level and the options.

| Level | `/effort` value |
|-------|-----------------|
| Low | `low` |
| Medium | `medium` |
| High | `high` |
| Extra high | `xhigh` |
| Max | `max` |

Each model offers its own set of levels, and the one marked **(default)** is that model's default. Effort is remembered per model, so switching back to a model restores your last choice.

> [!NOTE]
> Only some models let you set effort: subscription models, and Claude models called over the Anthropic protocol. Other models don't show the option.

## Check context usage

The ring at the bottom right of the composer shows how much context the current session uses. Click it to see:

- Used and limit, plus **Last request actual**.
- Usage by category: messages, system prompt, system tools, memory files, autocompact buffer, free space and more.
- How far it is to auto-compaction ("… until auto-compact"), or **Auto-compacts soon** when it's close.
- **Token analytics**: requests, input, output, cache hit rate and more for this session.
- **Compact**: compacts right now.

You can also type `/context`.

## Compact the context

By default the app compacts automatically when the context is nearly full (about 85% of the window): earlier conversation is summarized, only the most recent steps are kept word for word, and a task in progress can carry on. You can also compact at any time: click **Compact** or type `/compact`.

To compact earlier, open **Settings › General › Auto-compact context**, choose **Custom** and set a percentage with the slider (20%–85%); 40% compacts when the context is 40% full. Compacting earlier makes each message in a long chat cheaper and faster, but older details survive only as a summary. With a small window the point is never later than Auto, so there is room left for the reply.

While compacting, a status line appears in the chat:

| Status | Meaning |
|--------|---------|
| Compacting… | In progress |
| Compacted session · saved N tokens | Done |
| Compaction failed | No space could be freed; the reason is shown below |

If compaction fails or doesn't help much, compact again or start a new session.

## Tips for saving quota

- Start a new session when a task is done; don't pile unrelated topics into one.
- Use medium or the default effort for routine work, and raise it for hard problems.
- In a long chat, `/compact` before continuing makes replies faster.
