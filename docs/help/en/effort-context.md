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
| Auto | `auto` |
| Off | `none` |
| Minimal | `minimal` |
| Low | `low` |
| Medium | `medium` |
| High | `high` |
| Extra high | `xhigh` |
| Max | `max` |
| Ultra | `ultra` |

The provider and model decide which levels you can pick; the app shows what the provider's model catalog lists, and the one marked **(default)** is that model's default. Effort is remembered per model, so switching back to a model restores your last choice.

> [!NOTE]
> OpenAI with an API key and custom providers default to **Auto**: no effort parameter is sent and the server decides. A level is sent only after you pick one; if your endpoint then returns an error, switch back to **Auto**. Models without adjustable effort don't show the option.

## Check context usage

The ring at the bottom right of the composer shows how much context the current session uses. Click it to see:

- Used and limit, plus **Last request actual**.
- Usage by category: messages, system prompt, system tools, memory files, autocompact buffer, free space and more.
- How far it is to auto-compaction ("… until auto-compact"), or **Auto-compacts soon** when it's close.
- **Token analytics**: requests, input, output, cache hit rate and more for this session.
- **Compact**: compacts right now.

You can also type `/context`.

## Change the context limit yourself

By default the app uses the context window the provider reports. A subscription's default can be smaller than what you can actually use; for example, most GPT models on a ChatGPT subscription report 272k. To change it:

1. Open **Settings › Models & providers › Context limits**, or click the model name in the composer and choose **Edit context limits…**.
2. Find the model and enter a limit on the right, such as `1005k` or `1m`. Press Enter or click elsewhere to save. The provider's default is shown next to it.
3. It applies from your next message; no restart needed.

To go back, click **Reset to default** next to the field, or clear it and save. Only providers you've signed in to or added an API key for are listed. For providers with many models, such as OpenRouter, only the models you've changed and the one in use are listed; use the search box for the rest. For custom providers, set the limit under **Edit** instead.

### Edit the config file

These settings are stored in `context_limits.json`. Click **Open config file** at the top right of **Context limits** to edit it directly, which is handy for changing many models at once or setting one value for every model of a provider:

```json
{
  "codex": { "gpt-6.3-astra": "1005k" },
  "claude_sub": { "*": 1000000 }
}
```

Provider names: `codex` is the ChatGPT subscription, `claude_sub` the Claude subscription and `antigravity` Google Antigravity; `openai`, `deepseek` and `openrouter` work too. `*` covers every model of that provider, and a named model wins over it. After you save the file, the next message uses the new values; invalid entries are ignored and you'll see a notice when you send a message.

> [!NOTE]
> If you set more than your account allows, the server rejects long chats. A larger context also makes each message use more of your quota.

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
