# Undo and safety limits in Unity
<!-- related: unity, unity-tasks, confirm-undo -->

The agent's changes in Unity go through Unity's own undo, so you can press `Ctrl+Z` right in Unity. This article explains how undo works, which operations need your confirmation, what the agent writes into your project, and which safety limits apply.

## How undo works

Each tool call the agent makes is one undo step in Unity, named "Houdini Agent: <tool name>". You can see them under **Edit › Undo History** in Unity and step back with `Ctrl+Z`. A batch change (several objects at once, or a batch of uGUI or Animator operations) counts as a single step.

| Change | Undoable with `Ctrl+Z` |
|--------|------------------------|
| Creating, modifying and deleting GameObjects and components | Yes |
| Terrain, particle systems, lights and probes, Volume overrides, VFX Graph exposed properties, uGUI, Animator, Timeline | Yes |
| C# code the agent runs | Changes the code records with Unity's Undo API are, and the agent is told to write it that way; anything else isn't |
| Imported files, new assets, written scripts, baked lightmaps | No: they're files on disk. Ask the agent to delete them, or restore them from version control |

> [!IMPORTANT]
> Unity's undo history only lasts for the current editor session. Saving the scene doesn't clear it, but closing Unity does. Commit important scenes and assets to version control before you start.

Unity changes don't appear in the chat's change cards or the pending changes list; to roll back, undo in Unity.

## Confirmation before running

- **Opening a project**: before the agent opens or creates a Unity project it always shows a card, such as **Open X in Unity?**, even when **Ask first** is off.
- **Tools that change things**: with **Ask first** on, every Unity tool that changes the scene, assets or settings (including running C#, importing, saving, baking and building) needs you to click **Allow once**; see [Confirm and undo changes before they run](help:confirm-undo). Checking status, listing objects, screenshots, reading the console, API lookups, compiling scripts and entering or leaving Play mode don't.
- **Changes to the project itself**: the agent asks first before adding the connection package to a project you didn't name, or adding a Unity package (such as Timeline) to the project.

## What the agent writes into your project

| Location | Contents |
|----------|----------|
| `Packages/com.houdiniagent.unity` | The connection package, editor-only; see [Connect the agent to Unity Editor](help:unity) |
| `Logs/HoudiniAgent-Editor.log` | The log of an editor the agent opened, used to follow startup progress |
| `Assets/Imported` | Default destination for imported files; ask the agent for a different folder if you like |
| Assets the agent creates | For example terrain data and terrain layers under `Assets/Terrain/`, VFX templates copied to `Assets/VFX/`, Volume profiles under `Assets/Settings/`, `Assets/UI/PanelSettings.asset`, plus any scenes, materials and scripts you ask for |
| `Builds/<platform>/` | Default build output |

**Never touched**: the Unity Editor installation folder, and Unity Hub's settings and licenses. Adding the connection package doesn't change `Packages/manifest.json`; it only changes when you agree to add a Unity package.

## Play mode

Changes made to the scene in Play mode are all discarded by Unity when Play mode ends; that's how Unity works. The agent uses Play mode to test, read logs and see the game view; changes you want to keep have to be made after leaving Play mode.

## Builds and platform switches

Switching the target platform reimports assets, and building a player can take minutes to hours. Both need your confirmation, and the agent waits until they finish (up to 2 hours by default), showing progress on the tool card. If the target platform's module isn't installed you get an error and need to install it in Unity Hub. Builds use the scenes on disk, so scenes must be saved first.

## Safety limits

- The connection package only listens locally (127.0.0.1), and only starts on computers with Houdini Agent installed.
- Unity runs one tool at a time: if the previous one hasn't finished, a new call gets "Unity is busy" instead of changing the scene at the same time.
- If the current scene has unsaved changes, opening another scene is refused unless the changes are saved or explicitly discarded, so your edits are never dropped silently.
- **Stop** (or `Esc`) stops waiting for a bake, build, platform switch or editor startup. A running lightmap bake is cancelled; builds and platform switches carry on in Unity until they finish.
