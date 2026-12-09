---
name: scene-panel
description: Scene panels — the plain-language control panels users drive their scene with (sliders, toggles, menus, colors, buttons bound to node / HDA parameters, saved inside the .hip). When to build one, how to pick and name controls for non-experts, ranges, presets, keeping panels in sync when the network changes, and the list / get / save / delete_scene_panel tools.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "19.5+"
---

# Scene panels

Users control their scene mostly through scene panels, not by digging through nodes. Many of them do not know
Houdini. A panel is a set of controls bound to node parameters; its definition is stored in the .hip (user data on
`/obj`), so it travels with the scene (save as, copy, send to a colleague). The app shows the panels of the open
.hip in the side bar; dragging a slider sets the parameter in Houdini (one undo step) and edits made in Houdini show
on the panel.

## When to build or update one
- You built or substantially changed a setup the user will want to adjust: terrain, scatter / forests, materials,
  simulations, lighting, render settings, a generator HDA. Do it in the same turn, then tell the user in one line
  what the panel lets them change.
- The user asks for "a panel / controls / sliders" or keeps asking you to tweak the same values.
- Not for temporary test nodes, or one-off edits the user will not revisit.
- Every turn you are told which panels the scene has and which bindings are broken. When you add, delete, rename
  or rewire nodes a panel covers, update the panel in the same turn. `rename_node` rewrites bindings by itself;
  deleted nodes and changes made with `execute_python` do not.

## Designing for a non-expert
- **Labels**: plain words for the effect, not the parameter: "Mountain height", "Tree density", "Path width",
  "Sun angle" — never `amp`, `npts`, `width`. Write them in the user's language.
- **help**: one short sentence on what higher / lower does ("Higher = more trees; slower to cook").
- **Pick the few controls that change the look** (typically 5–15 per panel). Leave technical parameters (seeds you
  never vary, cache paths, cook settings) out. A seed is worth a control when it gives the user "another variation".
- **Group by intent**: "Shape", "Vegetation", "Materials", "Lighting", "Output". Order from biggest effect to finest.
- **Safe ranges**: set `min` / `max` to the range that gives sensible results and cooks in reasonable time, not the
  parameter's full range (e.g. scatter count 1k–200k, not 0–10M). Leave them out when the parameter's own range is
  already sensible (you see it with `get_scene_panel` after saving).
- **One control per concept**: if several nodes must move together (the same seed on three nodes, a width used in
  two places), drive them from one parameter (a spare parameter or an HDA parameter with channel references) and
  bind the panel to that one.
- **Buttons**: bind HDA / node button parameters ("Rebuild", "Bake", "Save cache") with `"type": "button"`.
- **Presets**: add 2–4 meaningful looks ("Sparse / Dense", "Morning / Sunset", "Low / High quality") with values for
  the controls they change. The user can also save their own from the panel.
- HDAs: prefer binding the HDA's own interface parameters over nodes inside it (those survive edits to the HDA's
  contents). For an HDA with a good interface, the panel is a friendlier, regrouped subset of it.

## Tools
- `list_scene_panels` — panels of the open .hip with control counts and broken bindings.
- `get_scene_panel(panel)` — full definition plus each control's binding status, type, range, menu items, current
  value. Read it before changing a panel; it prints the JSON to edit.
- `save_scene_panel(panel)` — create, or replace the panel with the same `id`. Every `node` + `parm` must exist or
  nothing is saved (the error lists the bad ones). Save the .hip afterwards (`save_hip`) if the user wants it on disk.

Control kinds (detected from the parameter, `type` normally `auto`): float / int → slider + value; vector / color →
bind the tuple name (`t`, `scale`, `color`) for all components or one component (`ty`); toggle; menu (≤4 short
options show as a segmented switch; values are menu tokens); string; file path; node path (with a "show in Houdini"
button); ramp (color or float: gradient / curve preview plus editable points); button. A parameter driven by an
expression or keyframes is shown read-only (the panel never overwrites it) — bind the parameter that drives it
instead. Not supported: multiparm blocks (bind the count and the instances' parameters individually), button / icon
strips.
- `delete_scene_panel(panel)`.

```json
{"id": "forest", "title": "Forest", "description": "Terrain, trees and paths of the valley.",
 "scope": ["/obj/terrain", "/obj/forest"],
 "groups": [
   {"title": "Terrain", "controls": [
     {"id": "height", "label": "Mountain height", "help": "Higher = steeper peaks.",
      "node": "/obj/terrain/hf_noise1", "parm": "amp", "min": 50, "max": 600},
     {"id": "erosion", "label": "Erosion", "node": "/obj/terrain/erode1", "parm": "erosionrate", "min": 0, "max": 1}]},
   {"title": "Trees", "controls": [
     {"id": "density", "label": "Tree density", "help": "Trees per 100 m².", "node": "/obj/forest/scatter1",
      "parm": "densityscale", "min": 0.1, "max": 5},
     {"id": "rebuild", "label": "Rebuild forest", "type": "button", "node": "/obj/forest/forest_hda1", "parm": "rebuild"}]}],
 "presets": [{"name": "Sparse", "values": {"density": 0.4}}, {"name": "Dense", "values": {"density": 3}}]}
```

## Pitfalls
- `scope` is what the panel is responsible for; it decides when you are reminded to update it. Leave it out to use
  the common parent of the bound nodes, or list the networks the panel covers.
- A control id is how presets refer to it: keep ids stable when you re-save a panel.
- Panels live in the .hip: unsaved panel changes are lost if the user closes Houdini without saving.
