---
name: blender-editor-core
description: Blender basics for the blender_* tools — which tool to use when, right-handed Z-up metres and unit scale, objects vs datablocks (users, fake user, linked duplicates), unique names, collections and view layers, object/edit mode, data API and bmesh vs bpy.ops (temp_override), depsgraph and evaluated meshes, undo, RNA paths for `properties`, and version differences 4.2 LTS → 4.5 LTS → 5.x. Load before any Blender work.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_blender: "4.2"
---

# Blender — core conventions

Use the dedicated tools first; `blender_execute_python` only for what they cannot do. Unsure whether a class, property, enum value, operator or node exists in this Blender: `blender_api_search(query=...)` / `blender_api_describe(name=...)` query the running Blender — never guess identifiers. Domain skills: `blender-modeling`, `blender-geometry-nodes`, `blender-materials`, `blender-uv-bake`, `blender-render`, `blender-animation-rigging`, `blender-pipeline` (import / export, Houdini / Meshy / engines).

## Which tool

| Need | Tool |
|---|---|
| Not connected / which Blenders exist | `blender_status`, then `blender_setup(action="launch", file=...)`; several online → `action="select", port=` |
| Version, file (dirty?), units, frame range, engine, mode, active / selected objects, collections | `blender_get_state` |
| Find objects | `blender_list_objects(name_filter=, type=, collection=, selected_only=)` |
| Transform, bounds, mesh stats, modifiers (all params, GN inputs), materials, constraints, animation | `blender_get_object(object=)` |
| Primitive / empty / light / camera / curve / text with transform, material, modifiers, properties | `blender_create_object` |
| Move / rotate / scale / rename / reparent / hide / move to collection / material / modifiers / any property | `blender_modify_objects` |
| Delete, select + frame | `blender_delete_objects(children=)`, `blender_select_objects(focus=)` |
| Datablocks (materials, meshes, node_groups, images, worlds …) | `blender_list_data(kind=)`, `blender_get_data(kind=, name=)` |
| Node graphs (materials, worlds, GN groups / modifiers, compositor) | read `blender_node_graph`, change `blender_node_edit` (atomic batch) |
| Texture baking | `blender_bake` (see `blender-uv-bake`); large bakes `background=true` |
| Go back to an earlier state | `blender_list_checkpoints` → `blender_restore_checkpoint` |
| Keyframes, frame range, fps | `blender_animate`; read `blender_get_animation` |
| What a modifier / GN stack produced, node errors | `blender_get_object` (`evaluated`, `warnings`, `attribute=`) |
| Send to UE / Unity, pull a Meshy model | `blender_transfer(direction="blender_to_ue" / "blender_to_unity" / "meshy_to_blender")` |
| Houdini ↔ Blender assets | `blender_transfer` (see `blender-pipeline`) |
| Files in / out | `blender_import_files`, `blender_export` (see `blender-pipeline`) |
| Open / new / save .blend | `blender_open_file(path= / new=true)`, `blender_save(path=)` |
| Look at the result | `blender_capture_view(frame=[...], annotate=true)` or `source="camera"`; final image `blender_render` (finals / sequences `background=true`) |
| Everything else (bmesh, UV ops, zones, batch edits) | `blender_execute_python` |

Modifying tools push one undo step per call (a `blender_execute_python` that changed nothing pushes none); they never save. Before the first change of each turn the whole scene is saved as a checkpoint (`blender_list_checkpoints`; `blender_restore_checkpoint` opens a copy of it, the original .blend stays untouched until `blender_save(path=original)`) — use it when undo history is gone or the damage spans many steps. Call `blender_save` only when the user asks or a later step needs the file on disk. `blender_open_file` refuses while the file is dirty — ask before `discard_changes=true`.

## Units and axes
- Blender: **right-handed, Z up, −Y forward (front view looks along +Y)**, 1 unit = 1 m when `scene.unit_settings.scale_length == 1.0` and `system == 'METRIC'` (factory default). Check `blender_get_state` → units before trusting sizes; with another `scale_length`, displayed lengths ≠ internal values.
- Houdini / glTF / Unity are Y up. Importers/exporters convert (glTF `export_yup`, FBX `axis_forward` / `axis_up`); direct value transfer from a Y-up app: `(x, y, z)` → `(x, -z, y)`.
- Tool `rotation` is Euler degrees in the object's `rotation_mode` (`XYZ` default; also `XZY` `YXZ` `YZX` `ZXY` `ZYX` `QUATERNION` `AXIS_ANGLE`). In Python, `obj.rotation_euler` is **radians** (`math.radians`).
- Light `energy`: watts for point / spot / area, W/m² (irradiance) for sun. Camera `lens` in mm, `sensor_width` 36 mm default.

## Objects vs data
- An **Object** (`bpy.data.objects`) holds transform, parent, modifiers, constraints, visibility. Its `data` is a separate datablock: `Mesh`, `Curve`, `Light`, `Camera`, `Armature` … (empties have `data = None`).
- Several objects can share one data block (linked duplicate, Alt+D): `obj.copy()` shares `data`; `obj.data = obj.data.copy()` makes it single-user. Editing shared mesh data changes every user — check `obj.data.users` before destructive edits.
- `id.users` counts references; `id.use_fake_user = True` keeps an unused block when saving. Zero-user blocks are dropped on save/reload; `bpy.data.orphans_purge()` removes them now.
- Materials sit in slots on the mesh data by default (`slot.link == 'DATA'`), so linked duplicates share them; `'OBJECT'` puts the slot on the object.
- **Names are unique per datablock type**: a second mesh "Rock" becomes "Rock.001". Mesh and object may share a name. Always read back `obj.name` after creating/renaming. The tools address objects by name.

```python
me = D.meshes.new("Rock")                    # data
ob = D.objects.new("Rock", me)               # object (pass None for an empty)
C.scene.collection.objects.link(ob)          # not in any scene until linked
coll = D.collections.get("Props") or D.collections.new("Props")
if coll.name not in C.scene.collection.children: C.scene.collection.children.link(coll)
coll.objects.link(ob); C.scene.collection.objects.unlink(ob)   # move
D.objects.remove(ob)                         # delete object (data stays, 0 users)
```

## Collections and view layers
- `Collection.objects` (direct), `.all_objects` (recursive), `.children`. An object can be in several collections. Collection flags: `hide_viewport`, `hide_render`, `hide_select`.
- Per view layer: `C.view_layer.layer_collection.children["Props"]` → `exclude`, `hide_viewport`, `holdout`, `indirect_only`.
- Object visibility: `obj.hide_set(True)` / `obj.hide_get()` (eye icon, per view layer), `obj.hide_viewport` (monitor, global), `obj.hide_render`. The tool's `hide` sets viewport + render.
- Selection: `obj.select_set(True)`, `C.view_layer.objects.active = obj`.

## Modes
- `obj.mode`: `OBJECT`, `EDIT`, `SCULPT`, `POSE`, `WEIGHT_PAINT` … In EDIT mode the real mesh lives in an edit-BMesh: `obj.data.vertices` is stale and writes through `me.vertices / polygons` are lost when leaving edit mode.
- Data API (`me.vertices`, `me.attributes`, `bm.from_mesh/to_mesh`) → **OBJECT mode**. Inside edit mode use `bm = bmesh.from_edit_mesh(me)` … `bmesh.update_edit_mesh(me)` and never `bm.free()` it.
- Switch mode: `with C.temp_override(object=ob, active_object=ob): bpy.ops.object.mode_set(mode='OBJECT')`. Leave the user's mode as you found it (`blender_get_state` → mode).

## Data API first, bpy.ops last
`bpy.ops` operators act on context (active object, selection, area under the mouse) and fail with "context is incorrect" from scripts. Prefer `bpy.data`, object/mesh methods, `bmesh`, and modifier/node APIs. When an operator is unavoidable, give it an explicit context:

```python
with C.temp_override(object=ob, active_object=ob):
    bpy.ops.object.modifier_apply(modifier="Bevel")
with C.temp_override(active_object=a, selected_editable_objects=[a, b]):
    bpy.ops.object.join()                    # b merged into a
# ops needing a 3D view (view3d.*, some edit tools):
win = C.window_manager.windows[0]
area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
with C.temp_override(window=win, area=area, region=next(r for r in area.regions if r.type == 'WINDOW')):
    bpy.ops.view3d.view_selected()
```
Check the return set (`{'FINISHED'}` vs `{'CANCELLED'}`); a cancelled op does nothing silently.

## Depsgraph and evaluated data
- `obj.data` is the original (pre-modifier) data. Final geometry = evaluated object:
```python
dg = C.evaluated_depsgraph_get()
ev = ob.evaluated_get(dg)
me_eval = ev.to_mesh(); n = len(me_eval.polygons); ev.to_mesh_clear()   # temporary
me_new = D.meshes.new_from_object(ev)                                     # persistent copy
```
- After changing data in Python, call `me.update()` (mesh) or `ob.update_tag()`; `C.view_layer.update()` refreshes `matrix_world` and the depsgraph before reading evaluated results.
- `obj.matrix_world` is stale after setting `location` until `C.view_layer.update()`.

## blender_execute_python
- Preloaded: `bpy`, `bmesh`, `mathutils`, `np`, `C`, `D`. Set `_result = ...` or `print` to return values. Variables persist between calls — but re-fetch datablocks by name (`D.objects["Rock"]`) after undo / file load; stale references crash with `ReferenceError`.
- One call = one undo step; put related query + change in one call. Long loops: bulk `foreach_get` / `foreach_set` with numpy instead of per-element Python.
- Stop/timeout interrupts at the next Python line, not inside a slow operator.

## Work the user judges by eye (shots, characters, animation)
- Numeric checks prove contacts and ranges, not looks. Look at the images: `blender_capture_view(source="camera", shading="material")`, `blender_render` stills, `read_image` on rendered frames.
- Critique each image like the viewer will: silhouette and proportions, intersections and floating parts, contacts, framing, lighting, whether materials read as intended. Write the concrete defects down, fix them, look again. One look is not a review; stop when you can no longer name a visible defect.
- Motion: check several frames across a cycle (extremes and in-betweens), or a contact sheet of frames from the whole range, before the final render.
- "精致 / polished / high quality": spend the time. Build secondary shapes (bevels, subdivision, layered parts), real materials and lighting, and render the final in Cycles with denoising unless the look is stylised. Fast previews are for checking, not for the deliverable.
- Scene built from scratch: keep the build script in a file (`write_file`) and rebuild from it after each fix (`exec(open(r"D:/…/build.py", encoding="utf-8").read())` in `blender_execute_python`), so fixes stay in one place instead of piling up as patches.
- If an image comes back without visible content, say you could not see it; do not describe it.

## RNA paths for `properties`
`properties` on create/modify is `{rna_path: value}` relative to the object (same syntax as `obj.path_resolve`):

| Path | Meaning |
|---|---|
| `"data.energy"`, `"data.color"`, `"data.shadow_soft_size"` | light |
| `"data.lens"`, `"data.clip_end"`, `"data.type": "ORTHO"`, `"data.ortho_scale"` | camera |
| `"modifiers['Bevel'].width"`, `"modifiers['Bevel'].segments"` | modifier property |
| `"modifiers['GeometryNodes']['Socket_2']"` | GN modifier input (by identifier, see `blender-geometry-nodes`) |
| `"data.materials[0]": "Rock"` | datablock pointer → give the datablock name |
| `"display_type": "WIRE"`, `"hide_select"`, `"visible_shadow"`, `"show_in_front"` | object flags |
| `"rotation_mode": "QUATERNION"`, `"rotation_quaternion": [w, x, y, z]` | rotation |

Colours are linear floats `[r, g, b]` / `[r, g, b, a]`; enums by identifier (`"SUN"`, not "Sun"). Read `property_errors` — a wrong enum lists the valid ones. Discover paths: `blender_get_object` or `blender_api_describe(name="SpotLight")`.

## Version notes (4.2 LTS → 4.5 LTS → 5.x)
Supported: 4.2+. `blender_get_state` → version; branch code on `bpy.app.version >= (5, 0, 0)` when it matters.

| Topic | 4.2 – 4.5 | 5.x / notes |
|---|---|---|
| EEVEE engine id | `scene.render.engine = 'BLENDER_EEVEE_NEXT'` (`'BLENDER_EEVEE'` is rejected) | `'BLENDER_EEVEE'` — verify with `blender_api_describe(name="RenderSettings", member_filter="engine")`. Others: `'CYCLES'`, `'BLENDER_WORKBENCH'` |
| Auto smooth | `Mesh.use_auto_smooth` removed (4.1). Use the "Smooth by Angle" GN modifier, `me.set_sharp_from_angle(angle=rad)`, or `bpy.ops.object.shade_auto_smooth` | same |
| Smooth / flat | `me.shade_smooth()` / `me.shade_flat()`, `poly.use_smooth`; stored as `sharp_face` / `sharp_edge` bool attributes | same |
| Custom normals | `me.normals_split_custom_set(...)`; `calc_normals_split()` removed — read `me.corner_normals` | same |
| Material transparency (EEVEE) | `mat.surface_render_method` `'DITHERED'` / `'BLENDED'`; `blend_method` is legacy, `shadow_method` removed (use `use_transparent_shadow`) | verify `blend_method` with `blender_api_describe(name="Material")` |
| Principled BSDF sockets (4.0+) | `Subsurface Weight`, `Specular IOR Level`, `Emission Color`, `Transmission Weight`, `Coat Weight`, `Sheen Weight` (old `Subsurface`, `Specular`, `Emission`, `Transmission`, `Clearcoat`, `Sheen` are gone) | same; check `blender_api_describe(name="ShaderNodeBsdfPrincipled")` |
| GN group interface | `node_group.interface.new_socket(...)` (4.0+); `inputs.new` / `outputs.new` gone | same |
| Boolean solver | `'EXACT'`, `'FAST'` (UI "Float", 4.5), `'MANIFOLD'` (4.5+); 4.2–4.4: `'EXACT'`, `'FAST'` | verify identifiers |
| Drawing | `bgl` removed — use the `gpu` module | — |
| `Material.use_nodes` | needed (`True`) for node materials | deprecated in 5.0 (always nodes) — setting it is harmless; verify |

When a script written for older Blender fails with `AttributeError` / `KeyError` on a socket, look the name up with `blender_api_describe` instead of trying variants.
