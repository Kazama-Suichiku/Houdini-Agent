# Adjust parameters with scene panels
<!-- related: tasks-panel, scheduled, confirm-undo -->

Scene panels gather a scene's key parameters into sliders, toggles and menus, so you can adjust the scene without digging through nodes or the Details panel. They work in Houdini and in Unreal; changes are written when you sync them, or automatically.

## Open scene panels

Any of these works:

- Click the **Scene panels** button at the right of the top bar, or press `Ctrl+Shift+P`.
- Click **Scene panels** in the sidebar.
- Type `/panels`.
- When a reply mentions a panel, click the link to open it directly.

Panels appear on the **Panels** tab of the right-hand panel. When both Houdini and Unreal are connected, switch between them with **Houdini / Unreal** at the top; with neither connected it shows **not connected**.

## Create a panel

1. Ask the agent to "make a control panel for this scene".
2. The agent groups the key parameters by purpose and turns them into controls with plain names.
3. Once the panel appears, you can start adjusting.

Panels are stored in the .hip file and travel with the scene. A scene can have several panels, switched with tabs at the top. If you change the network later, ask the agent to update the panel as well.

## Use the controls

| Control | How to use it |
|---------|---------------|
| Slider | Drag, or type a value |
| Toggle, menu | Click to choose |
| Color | Color square and hue bar, or type hex / RGB |
| Vector | Type X, Y and Z separately |
| Button | Click to press the matching button in Houdini |
| Text, file path | Type it in |
| Node path | Type a path; the crosshair next to it is **Show in Houdini** |
| Ramp | Edit each point's position and value; **Add point** or remove points |

Hover over a control's name to see the node and parameter it drives. Parameters driven by an expression or keyframes only show their value; change those in Houdini.

## Choose manual sync or auto update

At the top of the panel, choose how changes reach Houdini:

- **Manual sync** (default): changes wait and don't trigger a cook yet. The panel shows "N unsynced"; click **Sync** to write them all at once, or **Discard** to go back to the values in Houdini. One sync is one undo step in Houdini.
- **Auto update**: changes are written as you make them. While you keep dragging, they're combined into one write about 0.3 seconds after you stop.

> [!TIP]
> Use manual sync for scenes where a parameter change causes a long cook. Switching from manual to auto first syncs any waiting changes. Your choice is remembered.

When you change a parameter in Houdini, the panel follows.

## Save and apply presets

1. Once the values look right, click **Preset**, enter a **Preset name** and save.
2. Later, click the preset name to apply all those values at once.
3. Click the cross next to a preset name to delete it.

## Fix broken controls

If a bound node or parameter is deleted or renamed, that control turns grey and shows the reason, while the other controls keep working. Click **Remove** to drop the control, or ask the agent to fix the panel.

## Scene panels in Unreal

With the Unreal Editor connected, ask the agent to "make a control panel for this level". It turns the key light, material, effect and post-process settings into controls.

| What a control can drive | Examples |
|------|------|
| Actor and component properties | Light intensity and color, mobility, cast shadows |
| Actor location, rotation, scale | Rotation shows as Pitch, Yaw and Roll |
| Post-process settings | Bloom, exposure; the matching override box is ticked for you |
| Niagara user parameters | Particle count, color |
| Material instance parameters | Scalars, colors, textures, static switches |
| Material parameter collections | Global values such as wind or fog color, shared by every material that uses them |
| Buttons | Call an actor's Call In Editor function, such as Regenerate |

- Panels are stored in the project at `Config/HoudiniAgent/ScenePanels.json`, so they can go into version control with the project.
- A panel that drives actors only shows while its level is open; a panel that drives only assets (material instances, collections, Niagara systems) shows everywhere in the project.
- Each write is one undo step in Unreal, so `Ctrl+Z` in Unreal undoes it. Save the level or asset in Unreal to keep the change on disk.
- Renaming an actor doesn't affect the panel; deleting it marks its controls as broken.
- In World Partition levels, controls for regions that aren't loaded say so; load the region in the editor to adjust them.
- During Play In Editor, actor changes don't reach the running game; material, collection and Niagara system defaults do.

> [!NOTE]
> If the Unreal Editor was opened before Houdini Agent was updated, the panel asks you to restart Unreal; after that it works.

## Delete a panel

Click **Panel actions** at the top right of the panel and choose **Delete this panel (parameters stay)**. Only the panel goes away; the parameters in Houdini are untouched.
