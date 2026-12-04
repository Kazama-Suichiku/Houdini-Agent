# Effort and context

Reasoning effort controls how deeply the model thinks; the context window controls how much one conversation can hold, and the app compacts it automatically when it gets full.

## Reasoning effort

Higher effort thinks more thoroughly, but takes longer and uses more of your limits.

### Where to set it

- Click the model name in the composer and pick a level in the "Effort" row at the bottom of the list.
- Settings › Models & providers › "Current" › "Reasoning effort".
- Type a command such as `/effort high`; without an argument it tells you the current level and the options.

### Levels

| Level | `/effort` value |
|-------|-----------------|
| Low | `low` |
| Medium | `medium` |
| High | `high` |
| Extra high | `xhigh` |
| Max | `max` |

Each model offers its own set of levels, and the one marked "(default)" is that model's default. Only some models let you set effort: subscription models, and Claude models called over the Anthropic protocol. Other models don't show the option. Effort is remembered per model, so switching back to a model restores your last choice.

## Context window

The ring at the bottom right of the composer shows how much context the current session uses. Click it to see:

- Used and limit, plus "Last request actual".
- Usage by category: Messages, System prompt, System tools, Memory files, Autocompact buffer, Free space and more.
- How far it is to auto-compaction ("… until auto-compact"), or "Auto-compacts soon" when it is close.
- "Token analytics": requests, input, output, cache hit rate and other usage for this session.
- "Compact": compacts right now.

You can also type `/context`.

## Compaction

When the context reaches about 85% of the window, the app compacts automatically: earlier conversation is summarized, only the most recent steps are kept word for word, and a task in progress can carry on. You can also compact any time: click "Compact" or type `/compact`.

While compacting, a status line appears in the chat:

| Status | Meaning |
|--------|---------|
| Compacting… | In progress |
| Compacted session · saved N tokens | Done |
| Compaction failed | No space could be freed; the reason is shown below |

If compaction fails or doesn't help much, compact again or start a new session.

## Saving your limits

- Start a new session when a task is done; don't pile unrelated topics into one.
- Use medium or the default effort for routine work, and raise it for hard problems.
- In a long chat, `/compact` before continuing makes replies faster.

Related: [Providers](help:providers), [Subscriptions](help:subscription).
