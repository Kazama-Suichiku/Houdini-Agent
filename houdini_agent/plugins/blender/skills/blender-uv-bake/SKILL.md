---
name: blender-uv-bake
description: UV unwrapping and texture baking in Blender from Python — UV layers, smart_project / unwrap / lightmap_pack / pack_islands in edit mode, seams, coverage / overlap / texel density checks, Cycles bakes (DIFFUSE colour, NORMAL, AO, ROUGHNESS, EMIT, COMBINED), selected-to-active with cage / extrusion, margins, creating and saving bake images, baking procedural materials to game textures and packing ORM. Load before unwrapping or baking.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_blender: "4.2"
---

# Blender UV & bake

Bake with `blender_bake(object=…, channels=[…], resolution=…)`: it handles engine, selection, target image nodes, colour spaces, the emission route for BASE_COLOR / METALLIC / ALPHA (read straight from the Principled inputs, so metal does not bake black), saving PNG/EXR and building a `<object>_baked` material; `background=true` (2K+, AO / COMBINED, many channels) bakes a copy of the scene in a background Blender and builds the material in the open file when done; `from_objects=[high]` bakes high → low (raise `cage_extrusion` if the normal map shows blotches where rays missed). Use the Python below only for passes it does not cover (SHADOW, POSITION, custom sockets) or many objects into one atlas. UV unwrapping runs in `blender_execute_python`. Check the result with `blender_get_object` (UV layers) and `blender_capture_view(shading="material")`. Materials / node editing: `blender-materials`. Mesh cleanup before unwrapping: `blender-modeling`.

## UV layers (data API)
| Task | Code |
|---|---|
| List / add | `me.uv_layers` · `uvl = me.uv_layers.new(name="UVMap")` (`do_init=True` copies the active layer) |
| Active for editing / for render & export | `me.uv_layers.active = uvl` · `uvl.active_render = True` |
| Remove | `me.uv_layers.remove(uvl)` |
| Read all UVs fast | `a = np.empty(len(me.loops)*2, np.float32); uvl.uv.foreach_get("vector", a)` (per face corner) |
| Seams | `me.edges[i].use_seam = True`, or in bmesh `e.seam = True` |

Primitives (`monkey`, `cube`, `uv_sphere` …) already have a `UVMap`; a second `new()` gives `UVMap.001`. Game engines use UV0 for textures, UV1 for lightmaps — order matters, name does not.

## Unwrap operators
UV operators need the object in **Edit Mode** with faces selected; they act on the active UV layer and selected faces only.

```python
import math
ob = D.objects["Rock"]
for o in C.view_layer.objects: o.select_set(False)
ob.select_set(True); C.view_layer.objects.active = ob
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='SELECT')
bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.02)
bpy.ops.object.mode_set(mode='OBJECT')
```
If an op fails its poll from the bridge (no editor context), wrap it: `with C.temp_override(window=win, area=area, region=region): ...` using a `VIEW_3D` area from `C.window_manager.windows[0].screen.areas` (see `blender-editor-core`).

| Operator (4.5 params) | Use |
|---|---|
| `uv.smart_project(angle_limit=1.15 rad, margin_method='SCALED', rotate_method='AXIS_ALIGNED_Y', island_margin=0.0, area_weight=0.0, correct_aspect=True, scale_to_bounds=False)` | Hard-surface / scanned / Meshy meshes without seams. `angle_limit` is **radians**. |
| `uv.unwrap(method='CONFORMAL'\|'ANGLE_BASED'\|'MINIMUM_STRETCH', fill_holes=False, correct_aspect=True, margin=0.001, ...)` | Seam-based unwrap (mark seams first). |
| `uv.lightmap_pack(PREF_CONTEXT='ALL_FACES'\|'SEL_FACES', PREF_PACK_IN_ONE=True, PREF_NEW_UVLAYER=False, PREF_BOX_DIV=12, PREF_MARGIN_DIV=0.1)` | Non-overlapping lightmap UVs. Make a `Lightmap` layer active first (or `PREF_NEW_UVLAYER=True`). |
| `uv.pack_islands(rotate=True, rotate_method='ANY', scale=True, margin=0.001, shape_method='CONCAVE', merge_overlap=False, udim_source='CLOSEST_UDIM')` | Re-pack after unwrap; `margin` in UV units (0.004 ≈ 4 px at 1024). |
| `uv.average_islands_scale()` | Equalise texel density between islands before packing. |
| `uv.cube_project(cube_size=1.0)`, `uv.follow_active_quads(mode=...)`, `uv.reset()` | Boxy props / quad strips / per-face 0–1. |
| `uv.seams_from_islands(mark_seams=True)` | Turn existing islands into seams. |
| `uv.select_overlap(extend=False)` | Selects overlapping UV faces (needs `uv.select_all(action='DESELECT')` first; sync selection off). |

## Checks
```python
import math
bm = bmesh.new(); bm.from_mesh(ob.data)
uvl = bm.loops.layers.uv.active
a3d = sum(f.calc_area() for f in bm.faces) * ob.matrix_world.to_scale().x ** 2   # uniform scale assumed
auv = 0.0
for f in bm.faces:
    p = [l[uvl].uv for l in f.loops]
    auv += abs(sum(p[i].x * p[i-1].y - p[i-1].x * p[i].y for i in range(len(p)))) / 2
bm.free()
texel = math.sqrt(auv / a3d) * 2048      # px per metre at 2048²
print(f"coverage {auv:.1%}  texel {texel:.0f} px/m")
```
- **Coverage** (UV area / 1.0): 0.6–0.8 is good packing; >1.0 or a low `texel` with overlap means stacked islands.
- **Out of 0–1**: `a.min() < 0 or a.max() > 1` on the foreach_get array (unless UDIM / tiling intended).
- **Texel density targets** (typical): 512–1024 px/m props for third-person games, 1024–2048 first-person hero.
- Overlap: lightmap UVs must have none; mirrored texture UVs may overlap on purpose but then bake only one copy (move the duplicate island +1 U before baking, move back after).

## Baking — rules
1. Engine must be Cycles: store `old = scn.render.engine`, set `scn.render.engine = 'CYCLES'`, restore after. `scn.cycles.device = 'GPU'` only if GPU compute is already configured in preferences (`blender-render`); otherwise CPU.
2. Target image: each material on the baked object needs an **Image Texture node holding the target image, and that node must be the active node** (`nt.nodes.active = tex`). The node does not have to be connected. If the active node is not an image node, Blender may silently bake into another image node in that material — always set it.
3. Only the selected objects bake; the active object is the target (`select_set`, `view_layer.objects.active`).
4. Data maps (normal, roughness, AO, metallic, ORM) → image `colorspace_settings.name = 'Non-Color'`; colour maps → `sRGB`. Use `float_buffer=True` (32-bit) for normal/displacement if saving EXR / 16-bit PNG.
5. Samples: `scn.cycles.samples = 16–64` is enough for colour/normal; AO / COMBINED 128+ with denoising off (bakes are not denoised).
6. A bake blocks Blender; pass `timeout=600` to `blender_execute_python` for 4K or many objects.
7. Bake results live only in memory until saved.

```python
scn = C.scene; old_engine = scn.render.engine
scn.render.engine = 'CYCLES'; scn.cycles.samples = 32
img = D.images.new("Rock_BaseColor", 2048, 2048, alpha=False, float_buffer=False)
for mat in ob.data.materials:
    nt = mat.node_tree
    tex = nt.nodes.get("BAKE_TARGET") or nt.nodes.new("ShaderNodeTexImage")
    tex.name = "BAKE_TARGET"; tex.image = img
    nt.nodes.active = tex
bpy.ops.object.bake(type='DIFFUSE', pass_filter={'COLOR'}, margin=16, margin_type='EXTEND', use_clear=True)
img.filepath_raw = r"D:/out/Rock_BaseColor.png"; img.file_format = 'PNG'; img.save()
scn.render.engine = old_engine
```
Remove the `BAKE_TARGET` nodes afterwards to keep the material clean.

## bpy.ops.object.bake parameters (4.5)
`type` ∈ `COMBINED, AO, SHADOW, POSITION, NORMAL, UV, ROUGHNESS, EMIT, ENVIRONMENT, DIFFUSE, GLOSSY, TRANSMISSION`; `pass_filter` ⊆ `{NONE, EMIT, DIRECT, INDIRECT, COLOR, DIFFUSE, GLOSSY, TRANSMISSION}`; `margin=16` (px), `margin_type='ADJACENT_FACES'|'EXTEND'`; `use_selected_to_active`, `cage_extrusion`, `max_ray_distance`, `use_cage`, `cage_object` (name string); `normal_space='TANGENT'|'OBJECT'`, `normal_r/g/b` ∈ `POS_X…NEG_Z`; `target='IMAGE_TEXTURES'|'VERTEX_COLORS'`; `use_clear`; `uv_layer` (name; default active render). Unset parameters fall back to `scene.render.bake.*` (`margin`, `pass_filter`, `use_pass_color` …).

| Map | Call | Notes |
|---|---|---|
| Base colour (albedo) | `type='DIFFUSE', pass_filter={'COLOR'}` | Lighting-free. Metallic areas bake dark (diffuse weight = 1−metallic): temporarily set Metallic to 0, or use the emission trick. |
| Normal (tangent) | `type='NORMAL', normal_space='TANGENT'` | OpenGL (+Y). For DirectX / Unreal: `normal_g='NEG_Y'`. Image Non-Color. |
| Roughness | `type='ROUGHNESS'` | Non-Color. |
| AO | `type='AO'` | Uses scene geometry; hide unrelated objects (`hide_render`). |
| Emission / any socket | `type='EMIT'` | Emission trick: link any value (Metallic, mask, height) into an Emission shader → Material Output, bake EMIT, restore the links. |
| Lit / lightmap | `type='COMBINED', pass_filter={'DIRECT','INDIRECT','DIFFUSE','GLOSSY','EMIT'}` | Bake to the lightmap UV via `uv_layer="Lightmap"`. |
| Vertex colours | `target='VERTEX_COLORS'` | Bakes into the active colour attribute. |

## High → low (selected to active)
```python
for o in C.view_layer.objects: o.select_set(False)
hi.select_set(True); lo.select_set(True); C.view_layer.objects.active = lo   # low poly active, has the image node
bpy.ops.object.bake(type='NORMAL', use_selected_to_active=True, cage_extrusion=0.02, max_ray_distance=0.1, margin=16)
```
- `cage_extrusion`: rays start this far outside the low mesh (metres) — ~1–3 % of the object size. `max_ray_distance` caps the search (0 = unlimited).
- Explicit cage: `use_cage=True, cage_object="Lo_cage"` (same topology as low, inflated).
- Artifacts: waviness → more extrusion or more low-poly normals smoothing; missing areas → larger `max_ray_distance`; seams → bigger `margin`; the low mesh must have smooth shading/custom normals matching the target engine (triangulate before baking if the engine triangulates differently).

## Procedural material → game textures
1. Unwrap (`smart_project` + `pack_islands`), check no overlap.
2. Create images: `<Name>_BaseColor` (sRGB), `_Normal`, `_Roughness`, `_Metallic`, `_AO` (Non-Color), size 1024–4096 power of two.
3. Bake DIFFUSE colour (metallic 0), NORMAL (if the material has bump/normal nodes), ROUGHNESS, metallic via the EMIT trick, AO.
4. Save each image (`filepath_raw`, `file_format='PNG'`, `save()`), then build a new Principled material from the images (`blender-materials`) for export.
5. Displacement / geometry-nodes detail is not in a material bake — apply modifiers or bake from a high-poly copy with selected-to-active.

## Pack ORM (R=AO, G=Roughness, B=Metallic)
```python
def px(name):
    im = D.images[name]; a = np.empty(im.size[0]*im.size[1]*4, np.float32); im.pixels.foreach_get(a); return a.reshape(-1, 4)
ao, ro, me_ = px("Rock_AO"), px("Rock_Roughness"), px("Rock_Metallic")
w, h = D.images["Rock_AO"].size
orm = D.images.new("Rock_ORM", w, h, alpha=False); orm.colorspace_settings.name = 'Non-Color'
o = np.stack([ao[:,0], ro[:,0], me_[:,0], np.ones(len(ao))], 1).astype(np.float32)
orm.pixels.foreach_set(o.ravel()); orm.filepath_raw = r"D:/out/Rock_ORM.png"; orm.file_format = 'PNG'; orm.save()
```
All sources must be the same size and Non-Color (pixel values are the stored values, not linearised). Unity HDRP mask map is R=Metallic G=AO B=detail A=Smoothness (1−roughness); URP Lit uses Metallic map with smoothness in alpha.

## Image API (4.5)
`D.images.new(name, width, height, alpha=False, float_buffer=False, is_data=False, tiled=False)` · `img.filepath_raw`, `img.file_format` (`PNG`, `JPEG`, `OPEN_EXR`, `TARGA`, `TIFF`, `WEBP` …), `img.save(filepath=..., quality=...)` · `img.save_render(filepath)` (applies scene colour management — avoid for data maps) · `img.pack()` / `img.unpack(method='WRITE_LOCAL')` · `img.scale(w, h)` · `img.colorspace_settings.name`.
