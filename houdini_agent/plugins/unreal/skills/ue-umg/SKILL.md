---
name: ue-umg
description: Unreal game UI with UMG — build and edit Widget Blueprints (HUDs, main / pause menus, health bars, inventories, dialogs) with the ue_widget_tree / ue_widget_edit / ue_widget_restore tools; widget classes and which panel to use, canvas anchors / offsets / alignment and box-slot padding / alignment / fill, property paths and value formats (text, fonts, colours, brushes / images, margins), button and slider events bound into the event graph and wired with ue_blueprint_edit, nesting user widgets, rendered screenshots to check the layout, showing the widget in game (Create Widget + Add to Viewport, input mode, mouse cursor). Load before any UI / HUD / menu work in Unreal. Verified on UE 5.7 and 5.5.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# Game UI with UMG

## When to use / prerequisites
- Any in-game UI: HUD (health / ammo / minimap frame / crosshair), main and pause menus, settings screens, dialogs,
  inventories, damage numbers, interaction prompts. Editor tools (Editor Utility Widgets) are built the same way.
- **Use the tools, not Python.** UE Python cannot add or arrange widgets in a Widget Blueprint; the Houdini Agent
  helper plugin 1.9 does (`ue_status` shows whether it is loaded and its version).
  - `ue_widget_tree` reads the hierarchy (one line per widget, indented; changed properties and slot settings
    inline), `widget=` shows one widget's every property / slot property / event, `capture=true` renders the
    compiled widget like a game screen and attaches the picture.
  - `ue_widget_edit` applies a batch atomically (any failure rolls the tree and the event graph back), compiles,
    returns the new tree; `create=true` makes the asset; `capture=true` attaches a render; `save=true` saves when it
    compiles. The first edit of a turn leaves a checkpoint for `ue_widget_restore`.
  - Logic (what a button does) lives in the event graph: `bind_event` puts the event node there, then
    `ue_blueprint_edit` on the same asset wires it (load `ue-blueprint`).
- Always look at the result: `capture=true` on the last edit (or `ue_widget_tree capture=true`). Check overlap,
  clipping, text overflow, alignment at the target resolution; try a second aspect ratio (`width=1280 height=1024`)
  for anything anchored to edges.

## Structure: pick the panel for the job
| Need | Root / container | Why |
|---|---|---|
| HUD, free placement over the game | `CanvasPanel` root | anchors pin elements to corners / edges, survives aspect changes |
| Menu column / list | `VerticalBox` (inside a canvas or as root) | stacks children, no manual positions |
| Row of icons / buttons | `HorizontalBox` | same, horizontally |
| Layers on top of each other (background + content) | `Overlay` | children fill / align in the same space |
| Fixed size box, min / max size | `SizeBox` | WidthOverride / HeightOverride / MinDesiredWidth … |
| Background colour / image, inner padding | `Border` | one child, Background (brush) + BrushColor, Padding |
| Grid (inventory) | `UniformGridPanel` / `GridPanel` | Slot.Row / Slot.Column |
| Scrolling list | `ScrollBox` | children stack and scroll |
| Scale everything to fit | `ScaleBox` | Stretch = ScaleToFit |
| Empty gap | `Spacer` | Size |

- Leaf widgets: `TextBlock`, `RichTextBlock`, `Image`, `Button` (one child, usually a TextBlock or Image),
  `CheckBox`, `Slider`, `ProgressBar`, `EditableTextBox` / `MultiLineEditableTextBox`, `ComboBoxString`,
  `SpinBox`, `CircularThrobber` / `Throbber`, `NamedSlot`.
- Single-child widgets (`Button`, `Border`, `SizeBox`, `ScaleBox`, `CheckBox`) refuse a second child: put a
  `VerticalBox` / `HorizontalBox` / `Overlay` inside first, or use `wrap`.
- Prefer boxes inside a canvas over placing every element on the canvas by hand: a menu is a canvas root, one
  centred `VerticalBox`, buttons inside it with padding.
- Reuse: build a button / list row as its own Widget Blueprint, then add it by path (`class: "/Game/UI/WBP_MenuButton"`).
  A Widget Blueprint cannot contain itself or anything that already contains it (the tool refuses).
- Name widgets for what they are (`PlayButton`, `HealthBar`, `AmmoText`); names are the variable names in the graph.
  Buttons, sliders, progress bars, images, check boxes become variables automatically; text blocks and panels do not
  (`variable` op or `variable: true` on add when the graph needs them).

## Layout
### In a CanvasPanel: anchors, offsets, alignment (`layout` op)
- `anchor`: `top_left` `top` `top_right` `left` `center` `right` `bottom_left` `bottom` `bottom_right`, stretches
  `top_stretch` `bottom_stretch` `left_stretch` `right_stretch` `center_h_stretch` `center_v_stretch` `fill`,
  or `[minX, minY, maxX, maxY]` (0–1 of the parent).
- Point anchor (min == max on an axis): `position` is the offset from the anchor, `size` the width / height.
  `alignment` is the pivot inside the widget (0–1); when you give a point `anchor` without `alignment`, alignment
  follows the anchor, so `{anchor: "center", position: [0,0]}` is exactly centred and
  `{anchor: "bottom_right", position: [-24,-24]}` sits 24 px inside the corner.
- Stretched axis (min != max): `margin` `[left, top, right, bottom]` (or one number) is the distance from each edge
  on the stretched axis; `position` / `size` still set the other axis. Full-screen background:
  `{anchor: "fill", margin: 0}`. Bottom bar: `{anchor: "bottom_stretch", margin: [40,0,40,0], position: [0,-40], size: [0,16]}`.
- `auto_size: true` sizes the slot to its content (text labels); `z_order` draws higher numbers on top.
- Units are slate units at the DPI scale of a 1080p screen (the project's DPI curve scales them on other resolutions).

### In boxes / overlays / borders (`layout` op)
- `padding` (number, `[horizontal, vertical]` or `[l,t,r,b]`), `h_align` / `v_align` (`left|center|right|fill`,
  `top|center|bottom|fill`), and in Horizontal / Vertical boxes `fill`: `true` or a ratio (`2` takes twice the
  share) fills the remaining space, `false` sizes to content.
- Canvas keys on a box child (or box keys on a canvas child) are refused with the slot type named; other slot types
  (grid `Row` / `Column`, scroll box, size box) go through `set` with `Slot.` paths — `ue_widget_tree widget=X`
  lists them under `slot_properties`.
- Moving a widget to another parent resets its slot settings (the slot type changes): lay it out again after `move`.

## Properties (`set` op, `props` on add)
- Paths are property names, dotted into structs: `Text`, `Font.Size`, `Font.TypefaceFontName` (`Bold`, `Regular`,
  `Italic`, `Light` on the default Roboto), `Font.LetterSpacing`, `ColorAndOpacity`, `ShadowOffset`,
  `ShadowColorAndOpacity`, `Justification` (`Left|Center|Right`), `AutoWrapText`, `Brush.ResourceObject`
  (texture / material path), `Brush.ImageSize`, `Brush.DrawAs` (`Image|Box|Border|RoundedBox`),
  `Brush.Margin` (9-slice) on Image — a Border's brush is `Background` (`Background.DrawAs`, …) tinted by
  `BrushColor`; `Padding`, `Percent` / `FillColorAndOpacity` (ProgressBar),
  `Value` / `MinValue` / `MaxValue` / `StepSize` (Slider), `HintText` (text box), `Visibility`
  (`Visible|Collapsed|Hidden|HitTestInvisible|SelfHitTestInvisible`), `RenderOpacity`, `RenderTransform`,
  `IsEnabled` is `bIsEnabled`, `ToolTipText`, `WidthOverride` / `HeightOverride` (SizeBox). Button looks live in
  `WidgetStyle` (`WidgetStyle.Normal.TintColor`, `WidgetStyle.Hovered…`, `WidgetStyle.Pressed…`).
  Unsure of a name: `ue_widget_tree widget=X filter=font` (the error for a wrong name also lists the valid ones).
- Values: text as a plain string (Chinese fine with the default font); numbers; booleans; colours as
  `"#RRGGBB"` / `"#RRGGBBAA"` (sRGB, same as the colour picker's hex) or `[r,g,b,a]` linear 0–1; `ColorAndOpacity`
  on TextBlock is a Slate colour and takes the same forms; margins as one number, `[h, v]` or `[l,t,r,b]`; 2D
  vectors as `[x, y]`; enums by UE name; assets by path (`/Game/UI/T_Icon.T_Icon`); any struct also as UE text
  `(Field=…,Field=…)`.
- Images: import the texture first (`ue_import_files`), then `Brush.ResourceObject` and `Brush.ImageSize` (the
  texture's size, or the size you want). Rounded panels: on a Border `Background.DrawAs: RoundedBox` and
  `Background.OutlineSettings.CornerRadii: [12,12,12,12]` (on an Image the same under `Brush.`).
- Fonts: project fonts are Font assets (`Font.FontObject: /Game/UI/Fonts/F_Title.F_Title`); import a TTF through
  `ue_import_files` (creates a Font Face; create the Font asset that uses it) before pointing at it.

## Events and logic
1. `{op: "bind_event", widget: "PlayButton", event: "OnClicked"}` → returns the node name
   (`K2Node_ComponentBoundEvent_0`); `ue_widget_tree widget=X` lists every bindable event
   (Button: OnClicked / OnPressed / OnReleased / OnHovered / OnUnhovered; Slider: OnValueChanged;
   CheckBox: OnCheckStateChanged; EditableTextBox: OnTextChanged / OnTextCommitted; ComboBoxString: OnSelectionChanged).
2. Wire it with `ue_blueprint_edit` (graph `EventGraph`), from `<node>.then`; event parameters are output pins
   (`<node>.Value`, `<node>.Text`, `<node>.bIsChecked`):

```text
{"op": "call", "id": "open", "function": "GameplayStatics.OpenLevel", "defaults": {"LevelName": "L_Game"}}
{"op": "connect", "from": "K2Node_ComponentBoundEvent_0.then", "to": "open.execute"}
{"op": "call", "id": "quit", "function": "KismetSystemLibrary.QuitGame"}
```

- Update text / bars from game data in the widget's own graph (Event Construct, a custom event the owner calls,
  or a function the HUD calls), using `get` on the widget variable and `call` `TextBlock.SetText`,
  `ProgressBar.SetPercent`, `Widget.SetVisibility`. Avoid property bindings (polled every frame) for anything
  that changes rarely.
- `rename` updates the variable references, bound events and animations that used the old name.
- `remove` also deletes the event nodes bound to the removed widgets; nodes wired after them stay (clean them up
  with `ue_blueprint_edit`).

## Showing it in game
In the Player Controller, Game Mode, level Blueprint or the pawn, on BeginPlay (`ue_blueprint_edit`):

```text
{"op": "event", "id": "bp", "name": "BeginPlay"}
{"op": "node", "id": "cw", "class": "K2Node_CreateWidget"}
{"op": "default", "pin": "cw.Class", "value": "/Game/UI/WBP_MainMenu.WBP_MainMenu_C"}
{"op": "connect", "from": "bp.then", "to": "cw.execute"}
{"op": "call", "id": "add", "function": "UserWidget.AddToViewport"}
{"op": "connect", "from": "cw.then", "to": "add.execute"}
{"op": "connect", "from": "cw.ReturnValue", "to": "add.self"}
```

- Owning Player: in a Player Controller connect `self` to `cw.OwningPlayer`; elsewhere `GameplayStatics.GetPlayerController`.
- Menus need the mouse and UI input: `WidgetBlueprintLibrary.SetInputMode_UIOnlyEx` (or `SetInputMode_GameAndUIEx`)
  and set `bShowMouseCursor` on the controller; back to play with `SetInputMode_GameOnly` and the cursor off.
  Pause menus also `GameplayStatics.SetGamePaused`.
- Keep the created widget in a variable (`add_var` of type `object:/Game/UI/WBP_X.WBP_X_C`) when it is shown and
  hidden again; `RemoveFromParent` hides it.
- HUD that must exist for the whole match: create it once in the Player Controller, not in the pawn (pawns respawn).

## Checking the result
- `capture=true` builds a fresh instance (PreConstruct and Construct run, but outside a game: no player, pawn or
  game state, so values filled from game data show their defaults) and renders it; it shows layout, colours,
  fonts, images. Game-time behaviour (clicks, bindings, input mode) needs PIE — say so instead of claiming it works.
- Compile errors come back in `compile_errors` / `node_messages`; a failed batch says which op and why, and nothing
  changed. `ue_widget_restore` lists checkpoints (in UE memory, gone after a restart) and rolls back tree + graphs.
- The user's open Widget Blueprint editor refreshes after the compile; nothing is saved until `save=true` / `ue_save`.

## Common mistakes
- Everything on one canvas with absolute positions: breaks on other aspect ratios. Use anchors + boxes.
- A second child into a Button / Border / SizeBox: wrap the content in a box first.
- Forgetting the event wiring: `bind_event` alone does nothing.
- Hex colour thought of as linear (UI too bright / washed): hex is sRGB; `[r,g,b]` lists are linear.
- Text overflowing a fixed-size button: `auto_size`, `AutoWrapText`, or a SizeBox with min width instead of a fixed width.
- Engine assets (`/Engine/...`) cannot be edited — make the widget under `/Game/`.
