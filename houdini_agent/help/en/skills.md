# Skills

A skill is a written workflow guide that the assistant reads before a related task, then follows its steps and settings.

## What a skill is

Each skill is a folder containing a `SKILL.md` file: a header with its name and "what it does and when to use it", then a body with steps, key nodes, parameters and pitfalls, optionally with reference files. The app ships with dozens of skills covering SOP modeling, attributes, VEX, Vellum, Pyro, RBD, FLIP, terrain, KineFX, Solaris, TOPs, SideFX Labs, Meshy and more.

The assistant normally sees only each skill's name and one-line description and loads the full text when it needs it, so many skills don't crowd the context. You don't need to turn them on; mention a related task and the assistant reads the right one.

## See the available skills

1. Click the account button at the bottom of the sidebar and choose **Skills**, or open **Settings** (`Ctrl+,`) and click **Skills** under **Extensions**.
2. The list shows each skill's name, description and number of resource files. Skills that come with a plugin carry a **Plugin** badge.
3. Use the **Filter** box to search by name or description.

## Ask for a skill by name

Type `/` in the composer. Besides slash commands, the completion list includes skills. Pick one and add your request, for example:

`/vellum make a flag blowing in the wind`

If you send just the skill name, the assistant follows that skill's workflow.

## Save a workflow as a skill

After finishing a reusable setup, say "save what we just did as a skill". The assistant writes a new skill to `%LOCALAPPDATA%\HoudiniAgent\skills\<name>\SKILL.md`. With **Ask before each action** on, it asks you first.

- The new skill works in the current chat right away; chats you start later list it among the available skills.
- If the name matches a built-in skill, the built-in one wins. The assistant can only edit your own skills, never the built-in ones.

## Add skills yourself

There are two ways:

- Put a skill folder (containing `SKILL.md`) into `%LOCALAPPDATA%\HoudiniAgent\skills\`, the same place the assistant saves skills. **Developer › Open logs folder** in the account menu opens the `HoudiniAgent` folder.
- If you already keep skills in a folder (a shared team drive, for example), open **Settings › Skills**, click **Browse…** under **User skill folder**, pick the folder and click **Apply**. Skills reload right away and a message tells you how many were loaded. Clear the box and click **Apply** to remove it.

When writing a skill by hand:

| Rule | Details |
|------|---------|
| Folder name | Same as `name` in `SKILL.md`; lowercase letters, digits and hyphens, up to 64 characters |
| `description` | Required, up to 1024 characters; say what it does and when to use it |
| Houdini version | Optionally set `version_houdini` under `metadata` so it only loads in that version |

Skills with formatting errors are skipped. After editing files, use **Developer › Reload configuration** in the account menu to reload them without restarting.

Related: [Plugins](help:plugins), [Memory](help:memory).
