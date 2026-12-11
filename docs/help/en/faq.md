# Frequently asked questions
<!-- related: install-launch, providers, confirm-undo, data-storage -->

Answers to the questions people ask most about Houdini Agent, each with a link to the full article.

## What is Houdini Agent?

Houdini Agent is an AI assistant for 3D and game production, built around SideFX Houdini. You describe what you want in plain language, and it uses dedicated tools to create nodes, set parameters, write VEX, read errors and take screenshots to check its work in Houdini, showing you every change along the way. It works in other apps too: Unreal Engine and Unity ship with the app and just need enabling on the **Plugins** page (see [Connect the agent to Unreal Editor](help:unreal) and [Connect the agent to Unity Editor](help:unity)), and Blender can be added as a connector from the plugin catalog. Houdini isn't required; you can use any one of these apps on its own.

## Which systems and app versions are supported?

The desktop app runs on Windows 10 / 11 (64-bit) with Houdini 19.5 or later, and can connect to several Houdini sessions at once; Unreal Engine needs 5.5 or later and Unity 2022.3 LTS or later. The `hagent` CLI is also available as a Linux package. See [Install Houdini Agent](help:install-launch) and [Install and start the hagent CLI](help:cli-install).

## Does Houdini have to be open?

No. Chatting, working with files, looking things up on the web, setting up models and Meshy generation don't need Houdini or any other 3D app, and on first launch you can pick no apps at all, or only Unreal or Unity. Only reading and changing a scene needs a connection to that app: if Houdini is open, the app connects on its own; if not, the agent asks you before opening it when a task needs it, and the same goes for Unreal and Unity. See [Plugins](help:plugins).

## Does it cost anything?

Houdini Agent is open source under the MIT license. Model and Meshy usage is billed by those services to your own account: use your own API key, or sign in with a ChatGPT, Claude or Google subscription. See [Supported providers and switching models](help:providers).

## Which model should I pick?

The model must support function calling to work in the scene. For long tasks that chain many tool calls, choose a strong, large model; quick lookups can use a faster, cheaper one. You can also connect a local model server or any OpenAI- or Anthropic-compatible endpoint; see [Set up a model API key](help:api-keys).

## Can the agent break my scene?

Every change appears as a change card that you can undo item by item or all at once, and each operation is also one undo step in Houdini. Before the first change in each turn, the app saves a checkpoint of the scene without overwriting your .hip. To approve each action before it runs, turn on **Ask first**. See [Confirm and undo changes](help:confirm-undo) and [Rewind a chat and restore scene checkpoints](help:checkpoints).

## I only want answers, not changes. What do I do?

Switch the mode at the bottom left of the composer to Ask. Ask mode only gives the agent read-only tools, so it can't change the scene. See [Choose between Agent, Ask and Plan](help:modes).

## Why does the agent talk but not act in the scene?

Common causes: the mode is Ask; Houdini isn't connected, or the Houdini plugin is disabled; or the model doesn't support function calling, or a custom provider has the wrong **API format**. See [Fix model errors or a model that won't use tools](help:model-issues).

## Where are my chats and data stored, and who receives them?

Chats, memories and settings are stored on your computer. Only what's needed for the task is sent to the model provider you choose; Meshy generation sends the prompt and images to Meshy. See [Where your data is stored and who receives it](help:data-storage).

## Can I use it in a terminal or in scripts?

Yes. The `hagent` CLI shares models, sign-ins and session history with the desktop app. It supports interactive chat, non-interactive runs with `-p`, JSON output, and calling Houdini tools directly without the AI. See [Install and start the hagent CLI](help:cli-install).

## How do I update?

The installed app checks for and downloads new versions in the background. When the download finishes, click **Restart to update**, or let it install the next time you restart. See [Update Houdini Agent](help:updates).

## How do I report a problem?

In the app, open **Help › Send feedback…**, describe what you did and what happened, and diagnostic details plus recent logs are attached automatically. See [Find logs and send feedback](help:logs-feedback).
