# Scene panels

Scene panels gather a scene's key parameters into sliders, toggles and menus, so you can adjust the scene without digging through nodes; changes reach Houdini by manual sync or auto update.

## Open scene panels

- The "Scene panels" button at the right of the top bar, or `Ctrl+Shift+P`.
- "Scene panels" in the sidebar.
- Type `/panels`.
- When a reply mentions a panel, click the link to open it directly.

Panels appear on the "Panels" tab of the right-hand panel. Without Houdini it shows "Houdini not connected".

## Create a panel

Ask the agent to "make a control panel for this scene". It groups the key parameters by purpose and turns them into controls with plain names. Panels are stored in the .hip file and travel with the scene; a scene can have several panels, switched with tabs at the top. If you change the network later, ask the agent to update the panel as well.

## Controls

| Control | How to use it |
|---------|---------------|
| Slider | Drag, or type a value |
| Toggle, menu | Click to choose |
| Color | Color square and hue bar, or type hex / RGB |
| Vector | Type X, Y, Z separately |
| Button | Click to press the matching button in Houdini |
| Text, file path | Type it in |
| Node path | Type a path; the crosshair next to it is "Show in Houdini" |
| Ramp | Edit each point's position and value; "Add point" or remove points |

Hover over a control's name to see the node and parameter it drives. Parameters driven by an expression or keyframes only show their value; change those in Houdini.

## Manual sync and auto update

At the top of the panel, choose how changes reach Houdini:

- Manual sync (default): changes wait and don't trigger a cook yet. The panel shows "N unsynced"; click "Sync" to write them all at once, or "Discard" to go back to the values in Houdini. One sync is one undo step in Houdini.
- Auto update: changes are written as you make them. While you keep dragging, they are combined into one write about 0.3 s after you stop.

Use manual sync for scenes where a parameter change causes a long cook. Switching from manual to auto first syncs any waiting changes. Your choice is remembered.

When you change a parameter in Houdini, the panel follows.

## Presets

1. Once the values look right, click "Preset", enter a "Preset name" and save.
2. Click the preset name later to apply all those values at once.
3. Click the cross next to a preset name to delete it.

## Broken controls

If a bound node or parameter is deleted or renamed, that control turns grey with the reason, and the other controls keep working. Click "Remove" to drop the control, or ask the agent to fix the panel.

## Delete a panel

Click "Panel actions" at the top right of the panel and choose "Delete this panel (parameters stay)". Only the panel goes away; the parameters in Houdini are untouched.
