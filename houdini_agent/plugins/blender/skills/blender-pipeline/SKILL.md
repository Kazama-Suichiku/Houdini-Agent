---
name: blender-pipeline
description: Moving assets between Blender and Houdini / Unreal / Unity / Meshy — axis and unit conventions, blender_import_files / blender_export options per format (glTF, FBX, OBJ, USD, Alembic, STL, PLY) with their real operator parameter names, recommended exporter settings per target, Meshy GLB results, applying transforms, UCX_ / LOD naming, texture packing and paths, post-import checks and a batch export recipe. Load before importing files from other tools or exporting for a game engine / Houdini.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_blender: "4.2"
---

# Blender pipeline (import / export)

`blender_import_files(files=[abs paths], collection="Imported", options={...})` and `blender_export(path, objects=[...], options={...})`. `options` goes **straight to the Blender operator** — keys must be that operator's parameter names (below, verified on 4.5); a wrong key is an error. Unsure in another version: `blender_api_describe("bpy.ops.export_scene.fbx")`. Skinned / animated exports: also `blender-animation-rigging`. Baked textures: `blender-uv-bake`.

| Extension | Import operator | Export operator |
|---|---|---|
| .glb / .gltf | `import_scene.gltf` | `export_scene.gltf` |
| .fbx | `import_scene.fbx` | `export_scene.fbx` |
| .obj | `wm.obj_import` | `wm.obj_export` |
| .usd / .usda / .usdc / .usdz | `wm.usd_import` | `wm.usd_export` |
| .abc | `wm.alembic_import` | `wm.alembic_export` |
| .stl / .ply | `wm.stl_import` / `wm.ply_import` | `wm.stl_export` / `wm.ply_export` |

(4.5 also ships an experimental C++ `wm.fbx_import` with different option names — the tool uses `import_scene.fbx`.)

## Conventions
| App | Up | Handedness | Unit |
|---|---|---|---|
| Blender | +Z (front view looks along +Y; "forward" of a character = −Y) | right | metre (`scene.unit_settings.scale_length = 1.0`) |
| Houdini | +Y | right | metre (by convention) |
| Unreal | +Z (forward +X) | left | centimetre |
| Unity | +Y (forward +Z) | left | metre |
| glTF / Meshy | +Y (front +Z) | right | metre |

Exporters convert axes; keep the Blender scene in metres with `scale_length = 1.0` and object transforms applied, and let the exporter / importer do the rest.

## Recommended export options
**Unreal (FBX)**
```python
{"apply_scale_options": "FBX_SCALE_UNITS", "axis_forward": "-Z", "axis_up": "Y",
 "use_mesh_modifiers": True, "mesh_smooth_type": "FACE", "use_tspace": False,
 "add_leaf_bones": False, "use_armature_deform_only": True, "bake_anim": True,
 "object_types": ["MESH", "ARMATURE", "EMPTY"], "path_mode": "COPY", "embed_textures": False}
```
**Unity (FBX)** — same, plus `"apply_scale_options": "FBX_SCALE_ALL"`; for static meshes only, `"bake_space_transform": True` removes the root −90° X rotation (experimental, documented as broken with armatures/animation — for rigs leave it off and enable `bakeAxisConversion` in Unity, see Unity skill `unity-import`).
**One step to an engine** — with UE / Unity connected, `blender_transfer(direction="blender_to_ue" | "blender_to_unity", objects=[…], destination="/Game/…" | "Assets/…")` exports FBX with verified settings and calls `ue_import_files` / `unity_import_files`. Measured (Blender 4.5 → UE 5.7 / Unity 2022.3, a 2×1×3 m box at (5,7,0)): UE gets x 500..700, y −800..−700, z 0..300 cm (UE bakes the object position into the mesh); Unity gets position (−5,0,−7), rotation 0, scale 1. Rigs to Unity are detected automatically: no `bake_space_transform`, the armature root keeps a −90° X rotation (normal in Unity); do not enable Unity's Bake Axis Conversion for them (it turns the position by 180°). Meshy library asset into Blender: `blender_transfer(direction="meshy_to_blender", meshy_id=…)` (GLB with textures).
**Houdini** — with Houdini connected use `blender_transfer`: `direction="houdini_to_blender", houdini_nodes=["/obj/rock/OUT"]` (glb default — UV, normals, Principled material; `fbx` for skeleton + skin; `abc` + `frame_range` for animated caches; `usd` for a LOP node) or `direction="blender_to_houdini", objects=[…]` (glb / abc / usd into a new `/obj` geo node, unpacked polygons). Axes and units are converted (checked: a Blender sphere at (3,0,1) lands at (3,1,0) in Houdini, a Houdini 2×1×3 box is 2×3×1 in Blender). Manual route: glTF/GLB (`export_yup` default True) or USD (`convert_orientation`, Y up) or Alembic; FBX with `FBX_SCALE_UNITS` also lands 1:1 in metres. Houdini side: Houdini skills such as `game-engine-export`.

### FBX scale options (verified on the written file, scene in metres, `global_scale=1`)
| `apply_scale_options` | File unit (`UnitScaleFactor`) | Object scale in file |
|---|---|---|
| `FBX_SCALE_NONE` (default) | 1 = cm | ×100 on each root object |
| `FBX_SCALE_UNITS` | 100 = m | 1 |
| `FBX_SCALE_ALL` | 100 = m | 1 (also folds `global_scale` into the unit) |
`NONE` gives Unreal skeletal meshes a 100× root and Unity objects scale 100 — avoid for engines.

### export_scene.fbx (key parameters)
`use_selection`, `use_visible`, `use_active_collection`, `collection`, `global_scale=1.0`, `apply_unit_scale=True`, `apply_scale_options`, `use_space_transform=True`, `bake_space_transform=False`, `object_types` ⊆ `{EMPTY, CAMERA, LIGHT, ARMATURE, MESH, OTHER}`, `use_mesh_modifiers=True`, `use_mesh_modifiers_render`, `mesh_smooth_type` (`OFF` default — engines warn "no smoothing groups"; use `FACE`), `colors_type` (`SRGB`/`LINEAR`/`NONE`), `use_subsurf`, `use_tspace` (tangents; tris/quads only), `use_triangles`, `use_custom_props`, `add_leaf_bones=True` (set False), `primary_bone_axis='Y'`, `secondary_bone_axis='X'`, `use_armature_deform_only`, `armature_nodetype` (`NULL`), `bake_anim*`, `path_mode` (`AUTO`, `ABSOLUTE`, `RELATIVE`, `MATCH`, `STRIP`, `COPY`), `embed_textures` (needs `path_mode='COPY'`), `batch_mode` (`OFF`, `SCENE`, `COLLECTION`, …), `axis_forward='-Z'`, `axis_up='Y'`.

### export_scene.gltf (key parameters)
`export_format` `GLB` (default for .glb) / `GLTF_SEPARATE` (.gltf + .bin + textures; `export_texture_dir`), `use_selection`, `use_visible`, `use_renderable`, `use_active_collection`, `collection`, `export_yup=True`, `export_apply=False` (apply modifiers — set True), `export_materials` (`EXPORT`, `PLACEHOLDER`, `VIEWPORT`, `NONE`), `export_image_format` (`AUTO` keeps PNG/JPEG, `JPEG`, `WEBP`, `NONE`), `export_jpeg_quality`, `export_texcoords`, `export_normals`, `export_tangents`, `export_vertex_color`, `export_attributes`, `export_cameras=False`, `export_lights=False`, `export_extras` (custom props), `export_draco_mesh_compression_enable` (+ `_level`), animation options in `blender-animation-rigging`.
glTF materials: only Principled BSDF + Image Texture inputs (+ Normal Map node, glTF Material Output for AO) survive; procedural nodes are dropped — bake first.

### wm.obj_export / wm.usd_export / wm.alembic_export
- OBJ: `export_selected_objects`, `forward_axis='NEGATIVE_Z'`, `up_axis='Y'` (Y-up file), `global_scale`, `apply_modifiers`, `export_uv`, `export_normals`, `export_materials`, `export_pbr_extensions`, `path_mode`, `export_triangulated_mesh`, `export_vertex_groups`, `export_smooth_groups`. Enum spelling `NEGATIVE_Z`, not `-Z`.
- USD: `selected_objects_only`, `visible_objects_only`, `export_animation`, `export_materials`, `generate_preview_surface`, `generate_materialx_network`, `export_textures_mode` (`KEEP`, `PRESERVE`, `NEW`), `overwrite_textures`, `relative_paths`, `convert_orientation` + `export_global_forward_selection='NEGATIVE_Z'`, `export_global_up_selection='Y'` (for Y-up stages), `convert_scene_units` (`METERS`, `CENTIMETERS`, … `CUSTOM` + `meters_per_unit`), `root_prim_path='/root'`, `evaluation_mode` (`RENDER`/`VIEWPORT`), `export_armatures`, `only_deform_bones`, `export_shapekeys`, `triangulate_meshes`, `use_instancing`.
- Alembic: `start`, `end`, `selected`, `visible_objects_only`, `flatten`, `uvs`, `normals`, `vcolors`, `face_sets`, `global_scale`, `triangulate`, `apply_subdiv`, `export_hair`, `export_particles`, `evaluation_mode`.
- STL / PLY: `export_selected_objects`, `global_scale`, `forward_axis`, `up_axis`, `apply_modifiers`; STL `ascii_format`, `use_batch`; PLY `export_uv`, `export_normals`, `export_colors`.

## Import options
| Operator | Useful options (4.5) |
|---|---|
| `import_scene.gltf` | `import_shading` (`NORMALS` default / `FLAT` / `SMOOTH`), `merge_vertices`, `bone_heuristic` (`BLENDER`, `TEMPERANCE`, `FORTUNE`), `guess_original_bind_pose`, `import_pack_images=True`, `import_webp_texture`, `import_scene_as_collection`, `import_merge_material_slots`. No scale option — rescale after import. |
| `import_scene.fbx` | `global_scale`, `use_custom_normals=True`, `use_image_search`, `use_anim`, `anim_offset`, `ignore_leaf_bones` (drop `_end` bones), `force_connect_children`, `automatic_bone_orientation`, `primary_bone_axis`/`secondary_bone_axis`, `use_manual_orientation` + `axis_forward`/`axis_up`, `bake_space_transform`, `colors_type`, `use_custom_props`. |
| `wm.obj_import` | `global_scale`, `clamp_size`, `forward_axis`, `up_axis`, `use_split_objects`, `use_split_groups`, `import_vertex_groups`, `validate_meshes`. |
| `wm.usd_import` | `scale`, `apply_unit_conversion_scale`, `set_frame_range`, `import_materials`, `import_textures_mode` (`IMPORT_NONE`, `IMPORT_PACK`, `IMPORT_COPY` + `import_textures_dir`), `import_visible_only`, `import_render`/`import_proxy`/`import_guide`, `prim_path_mask`, `import_skeletons`, `import_blendshapes`, `create_collection`, `mtl_purpose`. |
| `wm.alembic_import` | `scale`, `set_frame_range`, `is_sequence`, `validate_meshes`, `always_add_cache_reader` (result stays linked to the .abc via a MeshSequenceCache modifier). |
| `wm.stl_import` / `wm.ply_import` | `global_scale`, `use_scene_unit`, `forward_axis`, `up_axis`; STL `use_facet_normal`; PLY `merge_verts`, `import_colors`. |

## Meshy results
- GLB, metres, Y-up → Blender converts on import (no root rotation). PBR textures (base colour, metallic-roughness, normal) are embedded and become packed images in the .blend; the material is a Principled BSDF network (metallic-roughness texture split via Separate Color).
- Scale: Meshy normalises output size — check `blender_get_object` → `dimensions` and scale to real-world size, then apply scale.
- Rigged / animated GLB: armature + skinned mesh + actions; options and checks in `blender-animation-rigging`.
- Typical prep for engines: apply transforms, set origin (`bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')` or bottom-centre manually), rename, export FBX/GLB as above.

## Apply transforms
Engines expect scale 1 and rotation 0 on static meshes; armatures must have applied scale.
```python
for o in C.view_layer.objects: o.select_set(False)
for o in objs: o.select_set(True)
C.view_layer.objects.active = objs[0]
bpy.ops.object.transform_apply(location=False, rotation=True, scale=True, isolate_users=True)  # isolate_users: multi-user meshes
```
Negative scale flips normals on apply — recalc (`bpy.ops.mesh.normals_make_consistent(inside=False)` in edit mode).

## Naming
| Convention | Meaning |
|---|---|
| `UCX_<Mesh>_01` | UE convex collision (also `UBX_` box, `USP_` sphere, `UCP_` capsule); exported in the same FBX as `<Mesh>`, each piece convex |
| `<Name>_LOD0`, `_LOD1` … | Unity builds an LODGroup from these suffixes (children of one parent). UE: import LODs separately or via its LOD import settings. |
| `SM_`, `SK_`, `T_<Name>_BaseColor/_Normal/_ORM`, `M_`/`MI_` | Common UE prefixes |
| No dots in names | `Cube.001` becomes `Cube_001` or worse in engines; rename before export |

## Textures and paths
- Packed or not: `img.packed_file is not None`; missing: `img.has_data` false after `img.reload()`, or `bpy.ops.file.report_missing_files()`.
- Unpack all to `//textures/` next to the saved .blend: `bpy.ops.file.unpack_all(method='WRITE_LOCAL')` (needs the file saved — `blender_save(path)` first; methods `USE_LOCAL`, `WRITE_LOCAL`, `USE_ORIGINAL`, `WRITE_ORIGINAL`, `KEEP`, `REMOVE`). One image: `img.unpack(method='WRITE_LOCAL')`.
- Pack: `bpy.ops.file.pack_all()` or `img.pack()`. Paths: `bpy.ops.file.make_paths_relative()` / `make_paths_absolute()`; resolve `//` paths with `bpy.path.abspath(img.filepath)`. Relink: `bpy.ops.file.find_missing_files(directory=...)`.
- FBX: `path_mode='COPY'` copies textures next to the FBX; `embed_textures=True` embeds. GLB always embeds; `.gltf` + `GLTF_SEPARATE` writes image files.

## Checks after import
1. `blender_list_objects(collection="Imported")` — expected objects, no stray empties/cameras; `blender_get_object` → `dimensions` (wrong by 100 = cm/m mix-up → fix `global_scale` / `apply_scale_options`), rotation (unexpected ±90° X = axis settings).
2. Normals: `blender_capture_view(frame=[...], shading="solid")`; dark/inverted faces → recalc; faceted where it should be smooth → `import_shading`/`use_custom_normals`, or `bpy.ops.object.shade_auto_smooth(angle=math.radians(30))` (4.1+, adds a "Smooth by Angle" modifier).
3. Materials & textures: `blender_node_graph(material=...)`; `blender_list_data(kind="image")` for sizes/paths; `blender_capture_view(shading="material")`.
4. Rigs: bone count, vertex groups, play a frame.

## Batch export (one file per object)
```python
import os
out = r"D:/export/props"; os.makedirs(out, exist_ok=True)
opts = dict(apply_scale_options='FBX_SCALE_UNITS', use_selection=True, use_mesh_modifiers=True,
            mesh_smooth_type='FACE', add_leaf_bones=False, object_types={'MESH'}, bake_anim=False)
done = []
for ob in [o for o in D.collections["Props"].all_objects if o.type == 'MESH' and o.parent is None]:
    for o in C.view_layer.objects: o.select_set(False)
    ob.select_set(True)
    for ch in ob.children_recursive: ch.select_set(True)       # UCX_ / LOD children
    C.view_layer.objects.active = ob
    loc = ob.location.copy(); ob.location = (0, 0, 0)           # pivot at origin in the file
    bpy.ops.export_scene.fbx(filepath=os.path.join(out, f"SM_{ob.name}.fbx"), **opts)
    ob.location = loc; done.append(ob.name)
print(len(done), done[:10])
```
Hidden objects are not selectable and are skipped — unhide first. For glTF swap in `bpy.ops.export_scene.gltf(filepath=..., export_format='GLB', use_selection=True, export_apply=True)`. Set `timeout` on `blender_execute_python` for large batches.
