# Use and add skills
<!-- related: plugins, instructions, mcp-hooks -->

A skill is a written workflow guide. Before a related task, the agent reads it and then follows its steps and settings. The app ships with dozens of skills, and you can add your team's own.

## What a skill is

Each skill is a folder containing a `SKILL.md` file: a header with its name and "what it does and when to use it", then a body with steps, key nodes, parameters and pitfalls, optionally with reference files. The built-in Houdini plugin's skills cover SOP modeling, attributes, VEX, Vellum, Pyro, RBD, FLIP, terrain, KineFX, Solaris, TOPs, SideFX Labs and more; the Core skills plugin covers Meshy generation and how the agent itself works; the Unreal and Unity plugins each add their own set of skills. You can also install skill packs made by others from the [Plugins](help:plugins) page.

The agent normally sees only each skill's name and one-line description, and loads the full text when it needs it, so even many skills don't crowd the context. You don't need to turn them on: mention a related task and the agent reads the right one.

## See the available skills

1. Click the account button at the bottom left of the sidebar and choose **Skills**, or open **Settings** (`Ctrl+,`) and click **Skills** under **Extensions**.
2. The list shows each skill's name, description and number of resource files. Skills that come with a plugin carry a **Plugin** badge.
3. Use the **Filter** box at the top right to search by name or description.

## Ask for a skill by name in the chat

Type `/` in the composer. Besides slash commands, the completion list includes skills. Pick one and add your request, for example:

```text
/vellum make a flag blowing in the wind
```

If you send just the skill name, the agent follows that skill's workflow.

## Save a workflow as a skill

After finishing a reusable setup, say "save what we just did as a skill". The agent writes a new skill to `%LOCALAPPDATA%\HoudiniAgent\skills\<name>\SKILL.md`. With **Ask before each action** on, it asks you first.

- The new skill works in the current chat right away, and chats you start later list it among the available skills.
- If the name matches a skill that comes with a plugin, the plugin's skill wins. The agent can only edit your own skills, never ones that come with plugins.

## Add skills yourself

There are two ways:

- **Put it in the user skills folder**: copy a skill folder (containing `SKILL.md`) into `%LOCALAPPDATA%\HoudiniAgent\skills\`. **Developer › Open logs folder** in the account menu opens the `HoudiniAgent` folder.
- **Point to an existing folder** (a shared team drive, for example): open **Settings › Skills**, click **Browse…** under **User skill folder**, pick the folder and click **Apply**. Skills reload right away, and a message tells you how many were loaded. Clear the box and click **Apply** to remove it.

When writing a skill by hand:

| Rule | Details |
|------|---------|
| Folder name | Same as `name` in `SKILL.md`; lowercase letters, digits and hyphens only, up to 64 characters |
| `description` | Required, up to 1024 characters; say what it does and when to use it |
| Houdini version | Optionally set `version_houdini` under `metadata` so it only loads in that version |

Skills with formatting errors are skipped. After editing files, click **Developer › Reload configuration** in the account menu to reload them without restarting.
