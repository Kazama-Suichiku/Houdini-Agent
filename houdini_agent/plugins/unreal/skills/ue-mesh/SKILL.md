---
name: ue-mesh
description: Unreal static meshes and instancing from Python — StaticMeshEditorSubsystem for Nanite, LODs (reduction, screen sizes, LOD groups), collision (simple shapes, convex decomposition, complexity), UV / lightmap channels, material slots and material replacement; spawning, merging and joining static mesh actors; scattering many meshes from point data with ISM/HISM components (transforms + per-instance custom data) or foliage, and when to use which; load for any static-mesh asset edit or mass placement. Verified on UE 5.7.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# UE static meshes & instancing

## When to use / prerequisites
- After import (see **ue-import**) to fix Nanite / LOD / collision / UVs / materials, to place meshes in the level, or to scatter thousands of copies from Houdini point data.
- No extra plugins (StaticMeshEditor + EditorScriptingUtilities are on by default). Edits mark assets dirty; save with `EditorAssetSubsystem.save_loaded_assets`.

## Entry points (current, non-deprecated)
| Need | API |
|---|---|
| Nanite, LODs, collision, UV channels, merge/join, material swap on actors | `unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)` |
| spawn / find / destroy actors | `unreal.get_editor_subsystem(unreal.EditorActorSubsystem)` |
| duplicate / save / delete assets | `unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)` |
| add components to a placed actor | `unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)` |
| slots on the asset | `StaticMesh.static_materials`, `.set_material(i, m)`, `.get_material_index(slot)` |
| collision complexity | `StaticMesh.body_setup.collision_trace_flag` (read back with `sme.get_collision_complexity`) |
| instances | `InstancedStaticMeshComponent` / `HierarchicalInstancedStaticMeshComponent`: `add_instances`, `set_num_custom_data_floats`, `set_custom_data_value`, `batch_update_instances_transforms`, `remove_instances`, `clear_instances` |
| foliage | `unreal.InstancedFoliageActor.add_instances(world, foliage_type, transforms)` / `remove_all_instances` |

## Recipes

### 1. Handles and a working copy
```python
def sme():
    return unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)


def actors_ss():
    return unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def assets_ss():
    return unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)


def editor_world():
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()


def working_copy(src, dest):
    """Duplicate a mesh (e.g. /Engine/BasicShapes/Sphere) to dest so engine content is never edited."""
    a = assets_ss()
    if a.does_asset_exist(dest):
        a.delete_asset(dest)
    return a.duplicate_asset(src, dest)
```
<!-- ue-check:
m = working_copy("/Engine/BasicShapes/Sphere", "/Game/SkillTest/ue-mesh/SM_Sphere")
print(m.get_path_name(), "tris", m.get_num_triangles(0), "lods", sme().get_lod_count(m))
assert m.get_num_triangles(0) > 0
-->

### 2. Nanite
```python
def set_nanite(mesh, enabled=True, keep_percent=1.0, fallback_percent=None):
    """Toggle Nanite; keep_percent trims source triangles, fallback_percent sizes the non-Nanite fallback mesh."""
    ns = sme().get_nanite_settings(mesh)
    ns.enabled = enabled
    ns.keep_percent_triangles = keep_percent
    if fallback_percent is not None:
        ns.fallback_percent_triangles = fallback_percent
    sme().set_nanite_settings(mesh, ns, True)   # apply_changes=True rebuilds
    return sme().get_nanite_settings(mesh).enabled
```
<!-- ue-check:
m = working_copy("/Engine/BasicShapes/Sphere", "/Game/SkillTest/ue-mesh/SM_Nanite")
print("before", sme().get_nanite_settings(m).enabled)
print("after", set_nanite(m, True, fallback_percent=0.5), sme().get_nanite_settings(m).fallback_percent_triangles)
assert sme().get_nanite_settings(m).enabled
assert set_nanite(m, False) is False
-->

Nanite: on for dense opaque/masked static geometry (rocks, architecture, scatter). Off for translucent materials, tiny props, meshes that need classic LODs or vertex-animated WPO at a distance. Nanite meshes ignore the LOD chain for rendering (only the fallback / collision uses it).

### 3. LODs
```python
def set_reduction_lods(mesh, lods, auto_screen_size=False):
    """lods = [(percent_triangles, screen_size), ...]; entry 0 is the base (1.0, 1.0). Returns LOD count."""
    o = unreal.StaticMeshReductionOptions()
    o.set_editor_property("auto_compute_lod_screen_size", auto_screen_size)
    o.set_editor_property("reduction_settings", [unreal.StaticMeshReductionSettings(p, s) for p, s in lods])
    n = sme().set_lods(mesh, o)
    if not auto_screen_size:   # set_lods alone leaves get_lod_screen_sizes at 0.0 in 5.7 -> set explicitly
        sme().set_lod_screen_sizes(mesh, [s for _, s in lods])
    return n


def lod_report(mesh):
    n = sme().get_lod_count(mesh)
    return {"tris": [mesh.get_num_triangles(i) for i in range(n)],
            "screen": [round(s, 3) for s in sme().get_lod_screen_sizes(mesh)]}
```
<!-- ue-check:
m = working_copy("/Engine/BasicShapes/Sphere", "/Game/SkillTest/ue-mesh/SM_Lod")
print("set_lods ->", set_reduction_lods(m, [(1.0, 1.0), (0.5, 0.4), (0.2, 0.15)]), lod_report(m))
sme().set_lod_screen_sizes(m, [1.0, 0.3, 0.1])
r = sme().get_lod_reduction_settings(m, 1); r.percent_triangles = 0.3; sme().set_lod_reduction_settings(m, 1, r)
sme().set_lod_screen_sizes(m, [1.0, 0.3, 0.1])   # re-apply after any reduction edit
rep = lod_report(m); print("edited ->", rep)
assert len(rep["tris"]) == 3 and rep["tris"][1] < rep["tris"][0] and abs(rep["screen"][1] - 0.3) < 1e-3
sme().remove_lods(m); print("after remove_lods", lod_report(m))
-->

`get_lod_screen_sizes` returns 0.0 for every LOD after `set_lods` (auto or not) or `set_lod_reduction_settings` in 5.7; calling `set_lod_screen_sizes` afterwards sets and reads back correctly — always re-apply explicit sizes last.

Other LOD tools: `sme().set_lod_group(mesh, "LargeProp")` (project LOD groups: LevelArchitecture, SmallProp, LargeProp, Deco, Vista, Foliage, HighDetail), `sme().set_lod_from_static_mesh(dst, lod, src, src_lod, reuse_existing_material_slots)` / `import_lod(mesh, lod, file)` for hand-made LODs (e.g. Houdini PolyReduce outputs), `mesh.set_minimum_lod_for_platform(...)`.

### 4. Collision
```python
def set_simple_collision(mesh, shape="box"):
    """Replace collision with one simple primitive: box / sphere / capsule / kdop10x..kdop26."""
    kinds = {"box": unreal.ScriptCollisionShapeType.BOX, "sphere": unreal.ScriptCollisionShapeType.SPHERE,
             "capsule": unreal.ScriptCollisionShapeType.CAPSULE, "kdop10x": unreal.ScriptCollisionShapeType.NDOP10_X,
             "kdop18": unreal.ScriptCollisionShapeType.NDOP18, "kdop26": unreal.ScriptCollisionShapeType.NDOP26}
    sme().remove_collisions(mesh)
    sme().add_simple_collisions(mesh, kinds[shape])
    return sme().get_simple_collision_count(mesh)


def set_convex_collision(mesh, hulls=8, max_verts=16, precision=100000):
    """Auto convex decomposition (V-HACD); replaces existing simple collision."""
    sme().set_convex_decomposition_collisions(mesh, hulls, max_verts, precision)
    return sme().get_convex_collision_count(mesh)


COMPLEXITY = {"default": unreal.CollisionTraceFlag.CTF_USE_DEFAULT,
              "simple_and_complex": unreal.CollisionTraceFlag.CTF_USE_SIMPLE_AND_COMPLEX,
              "simple_as_complex": unreal.CollisionTraceFlag.CTF_USE_SIMPLE_AS_COMPLEX,
              "complex_as_simple": unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE}


def set_collision_complexity(mesh, mode):
    mesh.get_editor_property("body_setup").set_editor_property("collision_trace_flag", COMPLEXITY[mode])
    return sme().get_collision_complexity(mesh)
```
<!-- ue-check:
m = working_copy("/Engine/BasicShapes/Sphere", "/Game/SkillTest/ue-mesh/SM_Col")
print("box shapes", set_simple_collision(m, "box"))
assert sme().get_simple_collision_count(m) == 1
print("convex hulls", set_convex_collision(m, hulls=4), "simple after", sme().get_simple_collision_count(m))
assert sme().get_convex_collision_count(m) >= 1
print("complexity", set_collision_complexity(m, "complex_as_simple"))
assert sme().get_collision_complexity(m) == unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE
-->

`complex_as_simple` = per-poly collision (static environment only; not for simulating bodies). Convex decomposition takes seconds on dense meshes — reduce first or author `UCX_` hulls in Houdini (imported with the mesh, see **ue-import**). `enable_section_collision(mesh, lod, section, False)` excludes a section from complex collision.

### 5. UV channels and lightmap UVs
```python
def add_box_uv(mesh, size_cm=100.0, lod=0):
    """Append a UV channel with box projection (world-scale tiling); returns its index."""
    sme().add_uv_channel(mesh, lod)
    ch = sme().get_num_uv_channels(mesh, lod) - 1
    sme().generate_box_uv_channel(mesh, lod, ch, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0),
                                  unreal.Vector(size_cm, size_cm, size_cm))
    return ch


def ensure_lightmap_uv(mesh, src_channel=0):
    """Generate lightmap UVs (from src_channel) into a new channel after the authored ones and point the mesh at it.
    Call AFTER adding other UV channels: the generated channel exists only in the build output."""
    bs = sme().get_lod_build_settings(mesh, 0)
    bs.generate_lightmap_u_vs = True
    bs.src_lightmap_index = src_channel
    bs.dst_lightmap_index = sme().get_num_uv_channels(mesh, 0)
    sme().set_lod_build_settings(mesh, 0, bs)
    mesh.set_editor_property("light_map_coordinate_index", bs.dst_lightmap_index)
    return bs.dst_lightmap_index
```
<!-- ue-check:
m = working_copy("/Engine/BasicShapes/Sphere", "/Game/SkillTest/ue-mesh/SM_Uv")
before = sme().get_num_uv_channels(m, 0)
ch = add_box_uv(m, 50.0)
print("authored channels", before, "-> box uv in", ch, "total", sme().get_num_uv_channels(m, 0))
lm = ensure_lightmap_uv(m)
bs = sme().get_lod_build_settings(m, 0)
print("lightmap generated", bs.generate_lightmap_u_vs, "src", bs.src_lightmap_index, "dst", bs.dst_lightmap_index, "coord index", m.get_editor_property("light_map_coordinate_index"))
assert ch == before and sme().get_num_uv_channels(m, 0) == before + 1
assert bs.generate_lightmap_u_vs and bs.dst_lightmap_index == lm == ch + 1 == m.get_editor_property("light_map_coordinate_index")
-->

`get_num_uv_channels` counts authored (source) channels only; a generated lightmap channel is not counted, so a later `add_uv_channel` would land on the lightmap index — generate lightmaps last. Also: `sme().set_generate_lightmap_uv(mesh, bool)`, `generate_planar_uv_channel` / `generate_cylindrical_uv_channel`, `insert_uv_channel`, `remove_uv_channel`. Lightmap UVs only matter for baked (static) lighting; with Lumen they are unused.

### 6. Material slots
```python
def slot_names(mesh):
    return [str(s.material_slot_name) for s in mesh.get_editor_property("static_materials")]


def set_slot_material(mesh, slot, material):
    """slot: index or slot name. Sets the default material stored on the asset."""
    i = mesh.get_material_index(slot) if isinstance(slot, str) else slot
    mesh.set_material(i, material)
    return mesh.get_material(i)
```
<!-- ue-check:
m = working_copy("/Engine/BasicShapes/Cube", "/Game/SkillTest/ue-mesh/SM_Mat")
print("slots", slot_names(m), "count", sme().get_number_materials(m))
basic = unreal.load_asset("/Engine/BasicShapes/BasicShapeMaterial")
print("set ->", set_slot_material(m, slot_names(m)[0], basic).get_name())
assert m.get_material(0) == basic
-->

Per-actor overrides: `actor.static_mesh_component.set_material(i, mat)`; swap one material everywhere on a set of actors: `sme().replace_mesh_components_materials_on_actors(actors, old_mat, new_mat)`; swap meshes: `sme().replace_mesh_components_meshes_on_actors(actors, old_mesh, new_mesh)`.

### 7. Spawn static mesh actors
```python
def spawn_mesh(mesh, location=(0, 0, 0), yaw=0.0, scale=1.0, label=None, folder=None):
    a = actors_ss().spawn_actor_from_object(mesh, unreal.Vector(*location), unreal.Rotator(roll=0, pitch=0, yaw=yaw))
    a.set_actor_scale3d(unreal.Vector(scale, scale, scale))
    if label:
        a.set_actor_label(label)
    if folder:
        a.set_folder_path(folder)
    return a


def actors_with_label_prefix(prefix):
    return [a for a in actors_ss().get_all_level_actors() if a.get_actor_label().startswith(prefix)]
```
<!-- ue-check:
cube = unreal.load_asset("/Engine/BasicShapes/Cube")
acts = [spawn_mesh(cube, (i * 150, 0, 0), yaw=15 * i, label="SkillTestSpawn_%d" % i, folder="SkillTest") for i in range(3)]
print([(a.get_class().get_name(), a.get_actor_label(), round(a.get_actor_rotation().yaw, 1)) for a in acts])
assert len(actors_with_label_prefix("SkillTestSpawn_")) >= 3 and acts[0].static_mesh_component.static_mesh == cube
material_swap = unreal.load_asset("/Engine/EngineMaterials/DefaultMaterial")
sme().replace_mesh_components_materials_on_actors(acts, acts[0].static_mesh_component.get_material(0), material_swap)
assert acts[2].static_mesh_component.get_material(0) == material_swap
-->

### 8. Merge (one new mesh asset) / join (one actor, components kept)
```python
def merge_actors(actors, package_path, label="Merged", merge_materials=False, destroy_sources=False):
    """Bake actors into ONE static mesh asset + actor. NOTE: UE prefixes the asset name with 'SM_'
    (package '/Game/X/Rocks' -> '/Game/X/SM_Rocks')."""
    o = unreal.MergeStaticMeshActorsOptions()
    o.set_editor_property("base_package_name", package_path)
    o.set_editor_property("spawn_merged_actor", True)
    o.set_editor_property("destroy_source_actors", destroy_sources)
    o.set_editor_property("new_actor_label", label)
    ms = o.get_editor_property("mesh_merging_settings")
    ms.set_editor_property("merge_materials", merge_materials)   # True = bake an atlas material (slow)
    o.set_editor_property("mesh_merging_settings", ms)
    return sme().merge_static_mesh_actors(actors, o)


def join_actors(actors, label="Joined", destroy_sources=False):
    """Group actors' mesh components under one new actor (no new asset)."""
    o = unreal.JoinStaticMeshActorsOptions()
    o.set_editor_property("destroy_source_actors", destroy_sources)
    o.set_editor_property("new_actor_label", label)
    return sme().join_static_mesh_actors(actors, o)
```
<!-- ue-check:
cube = unreal.load_asset("/Engine/BasicShapes/Cube")
acts = [spawn_mesh(cube, (i * 150, 1000, 0), label="SkillTestMerge_%d" % i) for i in range(3)]
merged = merge_actors(acts, "/Game/SkillTest/ue-mesh/merge/Row", label="SkillTestMerged")
mm = merged.static_mesh_component.static_mesh
print("merged asset", mm.get_path_name(), "size", mm.get_bounding_box().max - mm.get_bounding_box().min)
assert mm.get_name() == "SM_Row" and abs((mm.get_bounding_box().max.x - mm.get_bounding_box().min.x) - 400) < 0.01
joined = join_actors(acts, label="SkillTestJoined")
print("joined components", len(joined.get_components_by_class(unreal.StaticMeshComponent)))
assert len(joined.get_components_by_class(unreal.StaticMeshComponent)) == 3
-->

Merge: the source actors must be in the same level. For HLOD-style proxies with simplification use `sme().create_proxy_mesh_actor` (not verified here).

### 9. Instancing from point data (ISM / HISM)
```python
import json, os


def houdini_point_to_ue(p_m, yaw_deg=0.0):
    """Houdini (Y-up, metres, right-handed) position/yaw -> UE location (cm) and yaw, same mapping UE's glTF import uses:
    (x, y, z) m -> (x, z, y) * 100 cm; a +yaw about Houdini +Y becomes -yaw in UE."""
    x, y, z = p_m
    return unreal.Vector(x * 100.0, z * 100.0, y * 100.0), -yaw_deg


def add_instance_component(actor, cls=unreal.HierarchicalInstancedStaticMeshComponent):
    """Add an (H)ISM component to a placed actor through the subobject system (shows in Details, saved with the level)."""
    sds = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
    root = sds.k2_gather_subobject_data_for_instance(actor)[0]
    sds.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=root, new_class=cls, blueprint_context=None))
    comps = actor.get_components_by_class(cls)
    return comps[-1]


def scatter_instances(mesh, points, label="Scatter", location=(0, 0, 0), hierarchical=True, custom_floats=()):
    """points: [{"p": [x, y, z] cm, "yaw": deg, "s": scale}, ...] (UE space).
    custom_floats: names of per-instance values taken from each point dict (read in the material with PerInstanceCustomData)."""
    actor = actors_ss().spawn_actor_from_class(unreal.Actor, unreal.Vector(*location))
    actor.set_actor_label(label)
    comp = add_instance_component(actor, unreal.HierarchicalInstancedStaticMeshComponent if hierarchical
                                  else unreal.InstancedStaticMeshComponent)
    comp.set_static_mesh(mesh)
    xf = [unreal.Transform(unreal.Vector(*pt["p"]), unreal.Rotator(roll=0, pitch=0, yaw=pt.get("yaw", 0.0)),
                           unreal.Vector(pt.get("s", 1.0), pt.get("s", 1.0), pt.get("s", 1.0))) for pt in points]
    ids = comp.add_instances(xf, True, False)      # local space of the component
    if custom_floats:
        comp.set_num_custom_data_floats(len(custom_floats))
        for i, pt in zip(ids, points):
            for k, name in enumerate(custom_floats):
                comp.set_custom_data_value(i, k, float(pt.get(name, 0.0)), False)
    return actor, comp
```
<!-- ue-check:
pts = json.load(open(os.path.join(FIXTURES, "points.json")))
for k, pt in enumerate(pts):
    pt["tint"] = k / float(len(pts))
cube = unreal.load_asset("/Engine/BasicShapes/Cube")
actor, comp = scatter_instances(cube, pts, label="SkillTestScatter", location=(0, 3000, 0), custom_floats=("tint",))
print(comp.get_class().get_name(), "instances", comp.get_instance_count(), "custom floats", comp.get_editor_property("num_custom_data_floats"))
t7 = comp.get_instance_transform(7, True)
print("instance 7 world", t7.translation, round(t7.rotation.rotator().yaw, 1), "data", list(comp.get_editor_property("per_instance_sm_custom_data"))[7])
assert comp.get_instance_count() == len(pts) and abs(t7.translation.y - (3000 + pts[7]["p"][1])) < 0.01
assert abs(list(comp.get_editor_property("per_instance_sm_custom_data"))[7] - pts[7]["tint"]) < 1e-5
ism_actor, ism = scatter_instances(cube, pts[:5], label="SkillTestISM", location=(0, 4000, 0), hierarchical=False)
ism.remove_instances([0, 1]); print("ISM after remove", ism.get_instance_count())
assert ism.get_instance_count() == 3
loc, yaw = houdini_point_to_ue((1.0, 2.0, 3.0), 30.0); print("houdini (1,2,3) m yaw 30 ->", loc, yaw)
-->

Edit existing instances: `comp.update_instance_transform(i, xf, world_space, mark_render_state_dirty=True, teleport=True)`, `comp.batch_update_instances_transforms(start, [xf...], world_space, True, True)`, `comp.clear_instances()`, `comp.set_cull_distances(start_cm, end_cm)`. Per-instance custom data needs `set_num_custom_data_floats` **before** writing values; the material reads slot k with *PerInstanceCustomData* (index k). For a whole Houdini export, write points as JSON (`P`, `orient`/yaw, `pscale`, custom attribs) and convert with `houdini_point_to_ue`.

### 10. Foliage (paintable, editable with the Foliage tool)
```python
def make_foliage_type(mesh, path, name):
    ft = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
        name, path, unreal.FoliageType_InstancedStaticMesh, unreal.FoliageType_InstancedStaticMeshFactory())
    ft.set_editor_property("mesh", mesh)
    return ft


def add_foliage(foliage_type, transforms):
    """World-space transforms into the level's InstancedFoliageActor; returns that type's instance count."""
    unreal.InstancedFoliageActor.add_instances(editor_world(), foliage_type, transforms)
    n = 0
    for a in actors_ss().get_all_level_actors():
        if isinstance(a, unreal.InstancedFoliageActor):
            for c in a.get_components_by_class(unreal.FoliageInstancedStaticMeshComponent):
                if c.static_mesh == foliage_type.get_editor_property("mesh"):
                    n += c.get_instance_count()
    return n
```
<!-- ue-check:
mesh = working_copy("/Engine/BasicShapes/Cone", "/Game/SkillTest/ue-mesh/SM_FolCone")
ft = make_foliage_type(mesh, "/Game/SkillTest/ue-mesh", "FT_Cone")
n = add_foliage(ft, [unreal.Transform(unreal.Vector(i * 120.0, 6000, 0)) for i in range(12)])
print("foliage instances", n)
assert n == 12
unreal.InstancedFoliageActor.remove_all_instances(editor_world(), ft)
-->

### When to use which
| Use | Pick |
|---|---|
| a few unique props, need per-actor overrides / physics / Blueprint logic | StaticMeshActor (Recipe 7) |
| many copies, Nanite mesh (5.x default for scatter) | **ISM** — GPU-driven culling/LOD; HISM's CPU cluster tree adds nothing for Nanite |
| many copies, non-Nanite mesh with LODs, large spread (forests, debris fields) | **HISM** — per-cluster culling + LOD |
| artists must keep painting/erasing, density scaling, foliage culling settings | **Foliage** (FoliageType + InstancedFoliageActor, which uses HISM internally) |
| procedural rules in-engine | PCG (separate skill) |
| static set that never changes, few draw calls wanted | Merge (Recipe 8) |

## Pitfalls & limits
- Deprecated, do not use: `unreal.EditorStaticMeshLibrary.*` (all 40 functions → same names on StaticMeshEditorSubsystem), most of `unreal.EditorLevelLibrary` (→ EditorActorSubsystem / LevelEditorSubsystem / UnrealEditorSubsystem), `EditorScriptingMeshReductionOptions/Settings` (→ `StaticMeshReductionOptions/Settings`), `reimport_all_custom_lo_ds` (→ `reimport_all_custom_lods`).
- `unreal.Rotator(a, b, c)` positional order is **(roll, pitch, yaw)** — always pass keywords.
- `add_instances(transforms, return_indices, world_space)` defaults to component-local space.
- `Actor` has no Python `add_component`; add components to placed actors with SubobjectDataSubsystem (Recipe 9). `PrimitiveComponent.mark_render_state_dirty` is not exposed — the instance setters take a `mark_render_state_dirty` flag instead.
- `merge_static_mesh_actors` prefixes `SM_` to the asset name; `merge_materials=True` bakes textures and is slow.
- `set_lods` / `set_nanite_settings` / convex decomposition rebuild the mesh synchronously — batch heavy meshes and show progress (see **ue-editor-core**).
- Editing `/Engine/...` content is possible but pollutes the engine install — always `working_copy` first.
- Not verified here: `create_proxy_mesh_actor`, `import_lod`, `set_lod_from_static_mesh`, Nanite fallback quality on real assets.
