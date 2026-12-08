---
name: ue-scene-panel
description: "UE scene panels — the plain-language control panels users adjust an Unreal level with in the Houdini Agent side bar (sliders, toggles, colors, menus, presets, buttons). How to bind controls to actor transforms, actor / component properties, struct fields (post-process settings), Niagara user parameters, material instance parameters and material parameter collections; which panels belong to a level and which to the whole project; designing them for non-experts; and the ue_list_panels / ue_get_panel / ue_save_panel / ue_delete_panel tools. Verified on UE 5.5 and 5.7."
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.5+"
---

# UE scene panels

The user adjusts their level mostly through scene panels instead of hunting through the Details panel. A panel is a
set of controls bound to values in UE. Its definition is stored in the project at
`Config/HoudiniAgent/ScenePanels.json` (so it goes into version control with the project). The side bar shows the
panels for the open level; moving a slider writes the value into UE as one undo step (Ctrl+Z in UE undoes it), and
edits made in UE show on the panel within a couple of seconds.

## When to build or update one
- You built or changed something the user will want to tune: an effect, a material look, lighting / mood, post
  process, a Blueprint with exposed settings, a PCG setup. Do it in the same turn and tell the user in one line what
  the panel lets them change; paste the panel link `ue_save_panel` returns.
- The user asks for "a panel / controls / sliders", or keeps asking you to nudge the same values.
- Not for one-off edits the user will not revisit.
- Each turn you are told which panels the open level has. When you delete or replace an actor or asset a panel binds,
  update the panel in the same turn. Renaming an actor's label does not break anything (bindings store the actor's
  path); deleting it, or re-creating it under a new name, does.

## Bindings
Each control has `node` (what) and `parm` (which value).

`node` is an actor (label, name or full path; saved as the full path) or an asset path (`/Game/FX/MI_Trail`).

| `parm` on an actor | Binds |
|---|---|
| `location` / `rotation` / `scale` | the actor transform (cm, degrees as Pitch / Yaw / Roll) |
| `intensity`, `light_color`, … | a property on the actor; if the actor has none, its root component |
| `LightComponent0.intensity` | a property on a named component (names: `ue_get_actor`) |
| `settings.bloom_intensity` | a field inside a struct property; for post-process settings the matching `override_…` flag is ticked automatically |
| `PostProcessVolume_0` → `settings.auto_exposure_bias` | same, on a post process volume |
| `user.SpawnRate` / `NiagaraComponent0.user.SpawnRate` | a Niagara user parameter override on the placed effect (helper plugin) |
| button: `Regenerate` | `"type": "button"` calls a CallInEditor function on the actor (or `Component.Function`) |

| `parm` on an asset | Binds |
|---|---|
| Material instance: `EmissiveStrength` | scalar → slider, vector → color, texture → asset path, static switch → toggle |
| Material parameter collection: `WindStrength` | scalar → slider, vector → color (affects every material using it) |
| Niagara system: `user.SpawnRate` | the user parameter's default on the asset (all placed copies that do not override it) |
| any other asset: `property` or `property.field` | an editor property |

Control kinds are detected from the value: float / int → slider + number, bool → toggle, enum → menu, LinearColor /
Color → color picker, Vector / Rotator / Vector2D → per-axis fields, name / string → text, object reference → asset
path. Structs other than these show as text and cannot be edited from the panel (bind their fields instead).

A material itself has no editable parameter values: bind a material instance of it (create one with
`MaterialInstanceConstantFactoryNew` if the actor uses the base material, assign it, then bind it).

## Which level a panel belongs to
A panel that binds any actor belongs to the level that was open when it was saved and only shows while that level is
open. A panel that binds only assets is shared by the whole project. Keep level controls and project-wide material
/ collection controls in separate panels when both make sense on their own.

## Designing for a non-expert
- **Labels**: the effect in plain words ("Trail density", "Glow", "Sun angle", "Fog thickness"), never the property
  name. Write them in the user's language; `help` says what higher / lower does in one sentence.
- **5–15 controls per panel**, grouped by intent ("Effect", "Material", "Lighting", "Camera"), biggest effect first.
- **Ranges**: always give `min` / `max` for sliders. UE rarely exposes a usable range to Python, so without them the
  slider guesses from the current value. Pick the range that looks good (e.g. light intensity in lux 0–20 for a
  directional light, bloom 0–4, spawn rate 0–500).
- **Presets**: 2–4 looks ("Subtle / Strong", "Day / Night") with values for the controls they change.
- Prefer one value that drives many over many copies: a material parameter collection or a material instance shared
  by several actors, a Niagara user parameter instead of module inputs, a Blueprint variable instead of its components.

## Tools
- `ue_list_panels` — panels for the open level, project-wide panels, other levels' panels, broken controls.
- `ue_get_panel(panel)` — definition plus each control's status, kind and current value; prints the JSON to edit.
- `ue_save_panel(panel)` — create, or replace the panel with the same `id`. Every binding must resolve or nothing is
  saved (the error lists the bad ones). Keep control ids stable when re-saving: presets refer to them.
- `ue_delete_panel(panel)`.

```json
{"id": "magic_trail", "title": "Magic trail", "description": "The trail effect, its material and the key light.",
 "groups": [
   {"title": "Effect", "controls": [
     {"id": "rate", "label": "Trail density", "help": "More particles per second = denser trail.",
      "node": "NS_MagicTrail", "parm": "user.SpawnRate", "min": 0, "max": 500},
     {"id": "color", "label": "Trail color", "node": "NS_MagicTrail", "parm": "user.TrailColor"}]},
   {"title": "Material", "controls": [
     {"id": "glow", "label": "Glow", "node": "/Game/FX/MI_Trail", "parm": "EmissiveStrength", "min": 0, "max": 20}]},
   {"title": "Lighting", "controls": [
     {"id": "sun", "label": "Sun brightness", "node": "Sun", "parm": "LightComponent0.intensity", "min": 0, "max": 20},
     {"id": "sun_dir", "label": "Sun direction", "node": "Sun", "parm": "rotation"},
     {"id": "bloom", "label": "Bloom", "node": "PostProcessVolume", "parm": "settings.bloom_intensity", "min": 0, "max": 4}]}],
 "presets": [{"name": "Subtle", "values": {"glow": 3, "bloom": 0.4}}, {"name": "Strong", "values": {"glow": 14, "bloom": 2}}]}
```

## Pitfalls
- Values change in the editor world. During Play In Editor, actor edits do not reach the running game (materials,
  collections and Niagara system defaults do). Stop PIE to see actor changes.
- Panel edits mark the level / asset as modified; they are on disk only after the user (or `ue_save`) saves.
- Actors in World Partition regions that are not loaded show as "not loaded"; the panel never loads regions itself.
- A UE editor started before this feature existed runs an old bridge: the panel says to restart UE.
