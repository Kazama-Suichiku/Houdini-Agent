# Undo and safety limits in Blender
<!-- related: blender, blender-tasks, confirm-undo -->

The agent's changes in Blender go through Blender's own undo, so you can press `Ctrl+Z` right in Blender. This article explains how undo works, which operations need your confirmation, which ones write files, and which safety limits apply.

## How undo works

Each tool call the agent makes that changes the scene is one undo step in Blender, named "Houdini Agent: <tool name>". You can see them under **Edit › Undo History** in Blender and step back with `Ctrl+Z`. A whole Python script run in one call also counts as a single step; a script that only reads and changes nothing adds no undo step.

| Change | Undoable with `Ctrl+Z` |
|--------|------------------------|
| Creating, modifying and deleting objects, adding and removing modifiers, assigning materials, importing models | Yes |
| Editing a node graph | Yes, all steps of one change as one step |
| Adding or deleting keyframes, changing the frame range and frame rate | Yes, one change as one step |
| Baking: the new textures and material | Yes (texture files already saved to disk stay) |
| Models moved from Blender into Houdini | Yes, press `Ctrl+Z` in Houdini to remove the new geometry node |
| Models sent to Unreal or Unity | Not with Blender undo: they are newly imported assets in the engine project; delete them in the engine if needed |
| Scene changes made by a Python script the agent runs | Yes, the whole script as one step |
| Background renders and bakes | They run on a copy of the scene and don't change the scene you have open; the material created after a bake is undoable |
| Files written to disk, such as saved .blend files, exported models and baked textures | No: ask the agent to delete them, or restore them from a backup or version control |

> [!IMPORTANT]
> Blender's undo history only lasts for the file that's currently open. Opening another file, creating a new one or closing Blender clears it. Save a copy of important files before you start.

Blender changes don't appear in the chat's change cards or the pending changes list; to roll back, undo in Blender or use the checkpoints below.

## Checkpoints

In each turn, before the agent first changes the Blender scene, it saves the whole scene as a checkpoint. Your file name stays the same and the unsaved-changes mark isn't cleared. When the undo history is gone (for example after Blender was closed), or too many steps went wrong, ask the agent to go back to a checkpoint.

- The latest 10 checkpoints are kept for each .blend, in the Houdini Agent data folder.
- Before going back, the agent saves the current state as another checkpoint, so you can always return.
- Going back opens a copy of that checkpoint in Blender; your original .blend isn't changed until you confirm saving over it.
- If you ask the agent to open another file while there are unsaved changes, it saves them as a checkpoint first.

## Confirmation before running

- **Launching Blender**: before the agent launches Blender it always shows a card, such as **Open castle.blend in Blender?**, even when **Ask first** is off.
- **Tools that change things**: with **Ask first** on, every Blender tool that changes the scene or writes files (including running Python, editing node graphs, editing animation, baking, transfers with Houdini, Unreal and Unity, importing, exporting, and opening and saving files) needs you to click **Allow once**; see [Confirm and undo changes before they run](help:confirm-undo). Checking status, listing objects, reading data, node graphs and animation, screenshots, preview renders and API lookups don't.

## Python scripts

A Python script the agent runs can do anything Blender's Python can, including reading and writing files on disk. For important files, turn on **Ask first** and check what a script does before you allow it.

## Rendering

To render, the agent temporarily changes render settings (such as the render engine and samples) and restores them afterwards, so nothing is left changed. Background renders and bakes use a copy of the scene, which is deleted when the job ends.

## Safety limits

- The bridge script only listens locally (127.0.0.1), only talks to Houdini Agent on this computer, and doesn't change scenes by itself.
- If the current file has unsaved changes, opening another .blend is refused unless you agree to discard them, so your edits are never dropped silently.
- Saving and exporting write files only where you ask.
- Disabling Blender on the **Plugins** page deletes the bridge script from every Blender version.
- The Blender plugin adds no usage statistics of its own.
