---
name: ue-geometry-script
description: Editor-time procedural geometry in Unreal from Python with Geometry Script — DynamicMesh objects and pools, primitives (box, sphere, cylinder, polygon extrude, revolve), transforms, booleans, plane cut / mirror, simplify / remesh, normals, UV box projection, polygroups; baking a DynamicMesh to a new StaticMesh asset, reading a StaticMesh into a DynamicMesh to edit and write back; generating simple collision; building meshes from Houdini point/triangle arrays (Y-up m to Z-up cm, winding); live preview with DynamicMeshActor. Load for any mesh you construct or edit inside UE instead of importing. Verified on UE 5.7.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# UE Geometry Script (procedural meshes from Python)

## When to use / prerequisites
- Building or editing geometry inside UE (blockouts, booleans, cut / mirror, cleanup, collision) without a DCC round trip. Settings of an existing static mesh (Nanite, LODs, UV channels, material slots, instancing) are in **ue-mesh**; file imports in **ue-import**.
- Needs the **GeometryScripting** plugin: `hasattr(unreal, "GeometryScript_Primitives")` must be True. If not, enable it with `ue_set_plugins` and restart the editor.

## Rules
- `unreal.DynamicMesh()` is a transient, editable mesh (not an asset). Every `unreal.GeometryScript_*` function takes it as `target_mesh`, edits it **in place** and returns it (some return a tuple `(mesh, extra...)`). Units are UE's: cm, Z up.
- Functions do not raise on bad input: they log a warning and leave the mesh unchanged or return `outcome == GeometryScriptOutcomePins.FAILURE`. Always read back counts / bounds / outcome.
- The same functions also exist as methods (`mesh.append_box(...)`); prefer the library form used here.
- Options are structs (`unreal.GeometryScript*Options()`); each function wants its own struct type — e.g. `set_simple_collision_of_static_mesh` takes `GeometryScriptSetSimpleCollisionOptions`, not the `...CollisionFromMeshOptions` used to generate.
- Write new assets under `/Game/...`; to change engine content, read it into a DynamicMesh and bake a new asset, never write back to `/Engine`.

## Entry points
| Need | Library |
|---|---|
| primitives, extrude, revolve, sweep | `GeometryScript_Primitives` |
| raw vertices / triangles, append one mesh to another | `GeometryScript_MeshEdits` |
| translate / rotate / scale / full transform | `GeometryScript_MeshTransforms` |
| boolean, plane cut, mirror, self-union | `GeometryScript_MeshBooleans` |
| simplify, remesh, weld / repair | `GeometryScript_MeshSimplification`, `GeometryScript_Remeshing`, `GeometryScript_MeshRepair` |
| normals / tangents, UVs, polygroups | `GeometryScript_Normals`, `GeometryScript_UVs`, `GeometryScript_PolyGroups` |
| counts, bounds, volume, closed? | `GeometryScript_MeshQueries` |
| new StaticMesh asset / copy from-to existing | `GeometryScript_NewAssetUtils`, `GeometryScript_AssetUtils` |
| simple collision | `GeometryScript_Collision` |
| copy, split | `GeometryScript_MeshDecomposition` |

## Recipes

### 1. Meshes, pools, stats
```python
Q = unreal.GeometryScript_MeshQueries


def new_mesh(pool=None):
    """Empty DynamicMesh; take it from a pool when one call builds many temporaries (pool.return_all_meshes() after)."""
    return pool.request_mesh() if pool else unreal.DynamicMesh()


def copy_mesh(src, dst=None):
    dst = dst or unreal.DynamicMesh()
    unreal.GeometryScript_MeshDecomposition.copy_mesh_to_mesh(src, dst)
    return dst


def mesh_stats(mesh):
    b = Q.get_mesh_bounding_box(mesh)
    area, volume = Q.get_mesh_volume_area(mesh)   # signed: negative = inside-out
    r = lambda v: (round(v.x, 2), round(v.y, 2), round(v.z, 2))
    return {"verts": Q.get_vertex_count(mesh), "tris": Q.get_num_triangle_i_ds(mesh), "min": r(b.min), "max": r(b.max),
            "closed": Q.get_is_closed_mesh(mesh), "volume": round(volume, 1)}
```
<!-- ue-check:
pool = unreal.GeometryScript_SceneUtils.create_dynamic_mesh_pool()
a, b = new_mesh(pool), new_mesh(pool)
print(type(a).__name__, a is not b, mesh_stats(a))
assert Q.get_vertex_count(a) == 0 and a is not b
pool.return_all_meshes()
-->

### 2. Primitives, extrude, revolve
```python
P = unreal.GeometryScript_Primitives


def prim_opts(per_face_groups=True):
    o = unreal.GeometryScriptPrimitiveOptions()
    o.polygroup_mode = (unreal.GeometryScriptPrimitivePolygroupMode.PER_FACE if per_face_groups
                        else unreal.GeometryScriptPrimitivePolygroupMode.SINGLE_GROUP)
    return o


def xf(loc=(0, 0, 0), yaw=0.0, scale=(1, 1, 1)):
    return unreal.Transform(unreal.Vector(*loc), unreal.Rotator(roll=0, pitch=0, yaw=yaw), unreal.Vector(*scale))


def add_box(mesh, size=(100, 100, 100), loc=(0, 0, 0), centered=False):
    """centered=False puts the box base at loc (origin BASE is the default for box / cylinder / extrude)."""
    origin = unreal.GeometryScriptPrimitiveOriginMode.CENTER if centered else unreal.GeometryScriptPrimitiveOriginMode.BASE
    return P.append_box(mesh, prim_opts(), xf(loc), size[0], size[1], size[2], origin=origin)


def add_sphere(mesh, radius=50.0, loc=(0, 0, 0), steps=16):
    return P.append_sphere_lat_long(mesh, prim_opts(), xf(loc), radius, steps, steps * 2)


def add_cylinder(mesh, radius=50.0, height=100.0, loc=(0, 0, 0), sides=24):
    return P.append_cylinder(mesh, prim_opts(), xf(loc), radius, height, sides)


def add_extrude(mesh, outline_xy, height, loc=(0, 0, 0)):
    """Closed 2D outline [(x, y) cm, counter-clockwise, last point not repeated] extruded along +Z."""
    return P.append_simple_extrude_polygon(mesh, prim_opts(), xf(loc), [unreal.Vector2D(x, y) for x, y in outline_xy], height)


def add_revolve(mesh, profile_xy, degrees=360.0, steps=24, loc=(0, 0, 0)):
    """Lathe a closed profile around local Z: x = distance from the axis, y = height. Counter-clockwise, else inside-out."""
    ro = unreal.GeometryScriptRevolveOptions()
    ro.revolve_degrees = degrees
    return P.append_revolve_polygon(mesh, prim_opts(), xf(loc), [unreal.Vector2D(x, y) for x, y in profile_xy], ro, 0.0, steps)
```
<!-- ue-check:
s = mesh_stats(add_box(new_mesh(), (200, 100, 50))); print("box", s)
assert s["tris"] == 12 and s["max"] == (100.0, 50.0, 50.0) and s["min"][2] == 0.0 and s["closed"]
print("sphere", mesh_stats(add_sphere(new_mesh(), 50, (0, 0, 100))))
print("cylinder", mesh_stats(add_cylinder(new_mesh(), 30, 200, sides=16)))
s = mesh_stats(add_extrude(new_mesh(), [(0, 0), (300, 0), (300, 100), (100, 100), (100, 300), (0, 300)], 50)); print("L extrude", s)
assert s["closed"] and abs(s["volume"] - 50000 * 50) < 1
s = mesh_stats(add_revolve(new_mesh(), [(40, 0), (50, 0), (50, 100), (40, 100)], steps=32)); print("tube revolve", s)
assert s["closed"] and s["volume"] > 0 and abs(s["max"][2] - 100) < 0.01
-->

Also in `GeometryScript_Primitives`: `append_cone`, `append_torus`, `append_capsule`, `append_disc`, `append_rectangle_xy`, `append_linear_stairs` / `append_curved_stairs`, `append_sweep_polygon` (profile along a path), `append_revolve_path` (open profile), `append_triangulated_polygon`.

### 3. Transforms and booleans
```python
T = unreal.GeometryScript_MeshTransforms
BOOL_OPS = {"union": unreal.GeometryScriptBooleanOperation.UNION,
            "subtract": unreal.GeometryScriptBooleanOperation.SUBTRACT,
            "intersect": unreal.GeometryScriptBooleanOperation.INTERSECTION}


def boolean(target, tool, op="subtract", tool_xf=None):
    """Result lands in target (tool is unchanged). tool_xf places the tool relative to target."""
    return unreal.GeometryScript_MeshBooleans.apply_mesh_boolean(
        target, unreal.Transform(), tool, tool_xf or unreal.Transform(), BOOL_OPS[op], unreal.GeometryScriptMeshBooleanOptions())
```
<!-- ue-check:
block = add_box(new_mesh(), (100, 100, 100), centered=True)
hole = add_cylinder(new_mesh(), 20, 200, loc=(0, 0, -100), sides=24)
v0 = mesh_stats(block)["volume"]
s = mesh_stats(boolean(block, hole, "subtract")); print("box - cylinder", s)
assert s["closed"] and v0 - s["volume"] > 0.9 * 3.14159 * 20 * 20 * 100
other = add_sphere(new_mesh(), 40)
T.translate_mesh(other, unreal.Vector(60, 0, 0))
T.rotate_mesh(other, unreal.Rotator(roll=0, pitch=0, yaw=90), unreal.Vector(0, 0, 0))   # about the origin
s = mesh_stats(boolean(block, other, "union")); print("union with rotated sphere", s)
assert s["closed"] and s["max"][1] > 99 and s["max"][0] < 51
-->

`translate_mesh(mesh, Vector)`, `rotate_mesh(mesh, Rotator, origin Vector)`, `scale_mesh(mesh, Vector scale, Vector origin)`, `transform_mesh(mesh, Transform)` bake the transform into the vertices. `GeometryScript_MeshEdits.append_mesh(target, other, Transform)` combines without a boolean (overlaps stay).

### 4. Plane cut, mirror, simplify, remesh
```python
def plane(origin, normal):
    """Frame whose local +Z is the plane normal (cut / mirror planes use the frame's Z)."""
    return unreal.GeometryScript_Transform.make_transform_from_z_axis(unreal.Vector(*origin), unreal.Vector(*normal))


def plane_cut(mesh, origin=(0, 0, 0), normal=(0, 0, 1), fill=True):
    """Deletes the part on the +normal side; fill=True caps the opening."""
    o = unreal.GeometryScriptMeshPlaneCutOptions()
    o.fill_holes = fill
    return unreal.GeometryScript_MeshBooleans.apply_mesh_plane_cut(mesh, plane(origin, normal), o)


def mirror(mesh, origin=(0, 0, 0), normal=(1, 0, 0), weld=True):
    """Cuts away the +normal side, then mirrors the remaining half across the plane (symmetric result)."""
    o = unreal.GeometryScriptMeshMirrorOptions()
    o.apply_plane_cut = True
    o.weld_along_plane = weld
    return unreal.GeometryScript_MeshBooleans.apply_mesh_mirror(mesh, plane(origin, normal), o)


def simplify_to(mesh, tris):
    return unreal.GeometryScript_MeshSimplification.apply_simplify_to_triangle_count(
        mesh, tris, unreal.GeometryScriptSimplifyMeshOptions())


def remesh_uniform(mesh, edge_length_cm):
    u = unreal.GeometryScriptUniformRemeshOptions()
    u.target_type = unreal.GeometryScriptUniformRemeshTargetType.TARGET_EDGE_LENGTH
    u.target_edge_length = edge_length_cm
    return unreal.GeometryScript_Remeshing.apply_uniform_remesh(mesh, unreal.GeometryScriptRemeshOptions(), u)
```
<!-- ue-check:
m = add_box(new_mesh(), (100, 100, 100), centered=True)
s = mesh_stats(plane_cut(copy_mesh(m), (0, 0, 10), (0, 0, 1))); print("cut above z=10", s)
assert s["max"][2] == 10.0 and s["closed"] and abs(s["volume"] - 600000) < 1
s = mesh_stats(mirror(copy_mesh(m), (20, 0, 0), (-1, 0, 0))); print("mirror keep x>20", s)
assert s["min"][0] == 20.0 - 30.0 and s["max"][0] == 50.0 and abs(s["volume"] - 600000) < 1
sp = add_sphere(new_mesh(), 50, steps=16); n0 = Q.get_num_triangle_i_ds(sp)
print("simplify", n0, "->", Q.get_num_triangle_i_ds(simplify_to(sp, 200)))
assert Q.get_num_triangle_i_ds(sp) <= 200
print("remesh 10cm ->", Q.get_num_triangle_i_ds(remesh_uniform(sp, 10.0)))
-->

`simplify_to` keeps silhouette (QEM); `apply_simplify_to_planar` only merges coplanar faces (good after booleans); `GeometryScript_MeshRepair.weld_mesh_edges` / `remove_small_components` / `fill_all_mesh_holes` clean imported data.

### 5. Polygroups, normals, UVs, tangents (finish before baking)
```python
def finish(mesh, hard_angle=45.0, uv_world_cm=100.0):
    """Polygroups by crease angle, hard edges above hard_angle, world-scale box-projected UV0, MikkT tangents."""
    layer = unreal.GeometryScriptGroupLayer()
    unreal.GeometryScript_PolyGroups.compute_polygroups_from_angle_threshold(mesh, layer, hard_angle)
    so = unreal.GeometryScriptSplitNormalsOptions()
    so.split_by_opening_angle = True
    so.opening_angle_deg = hard_angle
    unreal.GeometryScript_Normals.compute_split_normals(mesh, so, unreal.GeometryScriptCalculateNormalsOptions())
    box = unreal.Transform(unreal.Vector(0, 0, 0), unreal.Rotator(), unreal.Vector(uv_world_cm, uv_world_cm, uv_world_cm))
    unreal.GeometryScript_UVs.set_mesh_u_vs_from_box_projection(mesh, 0, box, unreal.GeometryScriptMeshSelection())
    unreal.GeometryScript_Normals.compute_tangents(mesh, unreal.GeometryScriptTangentsOptions())
    return mesh


def polygroup_count(mesh):
    _, ids = unreal.GeometryScript_PolyGroups.get_polygroup_i_ds_in_mesh(mesh, unreal.GeometryScriptGroupLayer(), unreal.GeometryScriptIndexList())
    return unreal.GeometryScript_List.get_index_list_length(ids)
```
<!-- ue-check:
m = add_cylinder(new_mesh(), 50, 200, sides=24)
finish(m)
uvbox, ok, empty = Q.get_uv_set_bounding_box(m, 0)
print("groups", polygroup_count(m), "uv0", uvbox.min, uvbox.max, "tangents", unreal.GeometryScript_Normals.get_mesh_has_tangents(m)[1])
assert polygroup_count(m) == 3 and ok and not empty and unreal.GeometryScript_Normals.get_mesh_has_tangents(m)[1]
-->

Smooth shading instead: `GeometryScript_Normals.recompute_normals(mesh, GeometryScriptCalculateNormalsOptions())`; flat: `set_per_face_normals`. Planar UVs: `set_mesh_u_vs_from_planar_projection(mesh, 0, plane_xf, selection)`; automatic unwrap: `auto_generate_x_atlas_mesh_u_vs`. `get_mesh_has_tangents` returns `(mesh, bool)`.

### 6. DynamicMesh → new StaticMesh asset; StaticMesh → edit → write back
```python
ASSETS = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)


def bake_static_mesh(mesh, asset_path, collision=True, nanite=False, material=None, save=True):
    """Create (or overwrite) a StaticMesh at asset_path ('/Game/Dir/SM_Name') from a DynamicMesh."""
    o = unreal.GeometryScriptCreateNewStaticMeshAssetOptions()
    o.enable_collision = collision
    o.enable_nanite = nanite
    sm, outcome = unreal.GeometryScript_NewAssetUtils.create_new_static_mesh_asset_from_mesh(mesh, asset_path, o)
    if outcome != unreal.GeometryScriptOutcomePins.SUCCESS:
        raise RuntimeError("create_new_static_mesh_asset_from_mesh failed for " + asset_path)
    if material:
        sm.set_material(0, material)
    if save:
        ASSETS.save_loaded_asset(sm)
    return sm


def read_static_mesh(sm, lod=0):
    m = unreal.DynamicMesh()
    lod_sel = unreal.GeometryScriptMeshReadLOD()
    lod_sel.lod_index = lod
    _, outcome = unreal.GeometryScript_AssetUtils.copy_mesh_from_static_mesh_v2(
        sm, m, unreal.GeometryScriptCopyMeshFromAssetOptions(), lod_sel)
    if outcome != unreal.GeometryScriptOutcomePins.SUCCESS:
        raise RuntimeError("could not read " + sm.get_path_name())
    return m


def write_static_mesh(mesh, sm, lod=0, save=True):
    """Replace one LOD's source geometry of an existing (project) StaticMesh; materials/collision setup are kept."""
    w = unreal.GeometryScriptMeshWriteLOD()
    w.lod_index = lod
    _, outcome = unreal.GeometryScript_AssetUtils.copy_mesh_to_static_mesh(mesh, sm, unreal.GeometryScriptCopyMeshToAssetOptions(), w)
    if outcome == unreal.GeometryScriptOutcomePins.SUCCESS and save:
        ASSETS.save_loaded_asset(sm)
    return outcome == unreal.GeometryScriptOutcomePins.SUCCESS
```
<!-- ue-check:
m = finish(boolean(add_box(new_mesh(), (200, 200, 100), centered=True), add_cylinder(new_mesh(), 40, 300, loc=(0, 0, -150))))
sm = bake_static_mesh(m, "/Game/SkillTest/ue-geometry-script/SM_Block", material=unreal.load_asset("/Engine/BasicShapes/BasicShapeMaterial"))
bb = sm.get_bounding_box()
print(sm.get_path_name(), "tris", sm.get_num_triangles(0), "bounds", bb.min, bb.max, "mat", sm.get_material(0).get_name())
assert ASSETS.does_asset_exist("/Game/SkillTest/ue-geometry-script/SM_Block") and abs(bb.max.x - 100) < 0.01
cone = read_static_mesh(unreal.load_asset("/Engine/BasicShapes/Cone")); print("engine cone", mesh_stats(cone))
edit = read_static_mesh(sm)
T.scale_mesh(edit, unreal.Vector(1, 1, 3), unreal.Vector(0, 0, 0))
assert write_static_mesh(edit, sm)
print("after write-back z extent", sm.get_bounding_box().max.z)
assert abs(sm.get_bounding_box().max.z - 150) < 0.01
-->

`create_new_static_mesh_asset_from_mesh` on an existing path overwrites that asset (same object, new geometry) and still returns SUCCESS — check `ASSETS.does_asset_exist` first if that matters, or get a free name with `GeometryScript_NewAssetUtils.create_unique_new_asset_path_name(folder, base, GeometryScriptUniqueAssetNameOptions())`. Material IDs on triangles map to material slots in order. Multiple LODs: `create_new_static_mesh_asset_from_mesh_lods`.

### 7. Simple collision from a mesh
```python
COL = unreal.GeometryScript_Collision


def fit_collision(mesh, sm, method="convex", max_hulls=4, detect_primitives=True):
    """Fit simple collision to `mesh` and store it on StaticMesh `sm` (replaces existing simple collision).
    method: convex / boxes / oriented_boxes / spheres / capsules / min_volume / swept. Returns the shape count."""
    methods = {"convex": unreal.GeometryScriptCollisionGenerationMethod.CONVEX_HULLS,
               "boxes": unreal.GeometryScriptCollisionGenerationMethod.ALIGNED_BOXES,
               "oriented_boxes": unreal.GeometryScriptCollisionGenerationMethod.ORIENTED_BOXES,
               "spheres": unreal.GeometryScriptCollisionGenerationMethod.MINIMAL_SPHERES,
               "capsules": unreal.GeometryScriptCollisionGenerationMethod.CAPSULES,
               "min_volume": unreal.GeometryScriptCollisionGenerationMethod.MIN_VOLUME_SHAPES,
               "swept": unreal.GeometryScriptCollisionGenerationMethod.SWEPT_HULLS}
    o = unreal.GeometryScriptCollisionFromMeshOptions()
    o.method = methods[method]
    o.max_convex_hulls_per_mesh = max_hulls
    o.auto_detect_spheres = o.auto_detect_boxes = o.auto_detect_capsules = detect_primitives
    col = COL.generate_collision_from_mesh(mesh, o)
    COL.set_simple_collision_of_static_mesh(col, sm, unreal.GeometryScriptSetSimpleCollisionOptions())
    return COL.get_simple_collision_shape_count(COL.get_simple_collision_from_static_mesh(sm))
```
<!-- ue-check:
sme = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
L = add_extrude(new_mesh(), [(0, 0), (300, 0), (300, 100), (100, 100), (100, 300), (0, 300)], 50)
sm = bake_static_mesh(L, "/Game/SkillTest/ue-geometry-script/SM_L")
n = fit_collision(L, sm, "convex", max_hulls=4, detect_primitives=False)
print("convex shapes", n, "hulls on asset", sme.get_convex_collision_count(sm))
assert n >= 2 and sme.get_convex_collision_count(sm) == n
n = fit_collision(add_sphere(new_mesh(), 50), sm, "min_volume")
print("sphere fit ->", n, "simple", sme.get_simple_collision_count(sm), "convex", sme.get_convex_collision_count(sm))
assert n == 1 and sme.get_simple_collision_count(sm) == 1 and sme.get_convex_collision_count(sm) == 0
-->

With the default `auto_detect_*=True` a mesh that is (nearly) a sphere / box / capsule gets that primitive even when `method` is convex. One call `COL.set_static_mesh_collision_from_mesh(mesh, sm, options)` does generate + set. Per-poly collision instead: complexity `complex_as_simple` (see **ue-mesh** recipe 4).

### 8. Houdini → DynamicMesh from point / primitive arrays
Houdini side (Python SOP or shell, `hou`): promote `uv` to points first (Attribute Promote, or split points along seams).
```text
import json, hou
geo = hou.node("/obj/geo1/OUT").geometry()
has_uv = geo.findPointAttrib("uv") is not None
data = {"P": [list(p.position()) for p in geo.points()],
        "prims": [[v.point().number() for v in pr.vertices()] for pr in geo.prims()],
        "uv": [list(p.attribValue("uv"))[:2] for p in geo.points()] if has_uv else None}
json.dump(data, open("C:/tmp/mesh.json", "w"))
```
```python
def houdini_to_ue(p):
    """Houdini Y-up metres -> UE Z-up centimetres."""
    return unreal.Vector(p[0] * 100.0, p[2] * 100.0, p[1] * 100.0)


def mesh_from_houdini(data, mesh=None):
    """data = {"P": [[x, y, z] m], "prims": [[pt, ...]], "uv": [[u, v]] per point or None}.
    Polygons are fan-triangulated; winding is reversed because the axis swap mirrors the mesh."""
    mesh = mesh or unreal.DynamicMesh()
    buf = unreal.GeometryScriptSimpleMeshBuffers()
    buf.vertices = [houdini_to_ue(p) for p in data["P"]]
    buf.triangles = [unreal.IntVector(poly[0], poly[k + 1], poly[k])
                     for poly in data["prims"] for k in range(1, len(poly) - 1)]
    if data.get("uv"):
        buf.uv0 = [unreal.Vector2D(u, 1.0 - v) for u, v in data["uv"]]   # UE UV origin is top-left
    unreal.GeometryScript_MeshEdits.append_buffers_to_mesh(mesh, buf)
    unreal.GeometryScript_Normals.recompute_normals(mesh, unreal.GeometryScriptCalculateNormalsOptions())
    return mesh
```
<!-- ue-check:
# unit cube on the ground in Houdini (Y-up, m), quads wound clockwise seen from outside (Houdini's convention)
cube = {"P": [[-0.5, 0, -0.5], [0.5, 0, -0.5], [0.5, 0, 0.5], [-0.5, 0, 0.5], [-0.5, 1, -0.5], [0.5, 1, -0.5], [0.5, 1, 0.5], [-0.5, 1, 0.5]],
        "prims": [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]],
        "uv": [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0], [1, 0], [1, 1], [0, 1]]}
m = mesh_from_houdini(cube); s = mesh_stats(m); print("houdini cube", s)
assert s["tris"] == 12 and s["closed"] and abs(s["volume"] - 1e6) < 1 and s["max"][2] == 100.0
n, ok = Q.get_triangle_face_normal(m, 0); print("bottom face normal", n)
assert ok and n.z < -0.99
sm = bake_static_mesh(finish(m), "/Game/SkillTest/ue-geometry-script/SM_FromHoudini")
print("asset tris", sm.get_num_triangles(0))
-->

Check the cube orientation once per pipeline: positive `mesh_stats()["volume"]` = outward faces (Houdini's own winding, reversed by the function). Houdini's default winding: a front face's points run clockwise. Per-point normals: set `buf.normals` (same axis swap, no ×100) and skip `recompute_normals`. For instancing many copies from points use **ue-mesh** recipe 9 instead.

### 9. Live preview with DynamicMeshActor
```python
def preview_actor(mesh, label="GS_Preview", loc=(0, 0, 0), material=None):
    """Spawn (or refresh) a DynamicMeshActor showing a copy of mesh. Needs a real RHI (see Pitfalls)."""
    if "-nullrhi" in unreal.SystemLibrary.get_command_line().lower():
        raise RuntimeError("DynamicMeshActor crashes UE 5.7 under -nullrhi; bake_static_mesh() instead")
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    try:        # World Partition: load an unloaded actor with this label instead of spawning a second one
        unreal.WorldPartitionBlueprintLibrary.load_actors([d.get_editor_property("guid") for d in unreal.WorldPartitionBlueprintLibrary.get_actor_descs() or []
                                                           if str(d.get_editor_property("label")) == label])
    except Exception:
        pass
    actor = next((a for a in actors.get_all_level_actors() if a.get_actor_label() == label), None)
    if actor is None:
        actor = actors.spawn_actor_from_class(unreal.DynamicMeshActor, unreal.Vector(*loc))
        actor.set_actor_label(label)
    comp = actor.dynamic_mesh_component
    copy_mesh(mesh, comp.get_dynamic_mesh())       # editing the component's mesh updates the viewport
    if material:
        comp.set_material(0, material)
    return actor
```
<!-- ue-check:
if "-nullrhi" in unreal.SystemLibrary.get_command_line().lower():
    try:
        preview_actor(add_box(new_mesh()))
        raise AssertionError("guard missing")
    except RuntimeError as e:
        print("skipped under -nullrhi:", e)
else:
    act = preview_actor(add_sphere(new_mesh(), 80), "GS_Preview", (0, 0, 200), unreal.load_asset("/Engine/BasicShapes/BasicShapeMaterial"))
    act2 = preview_actor(add_box(new_mesh(), (50, 50, 50)), "GS_Preview")
    dm = act2.dynamic_mesh_component.get_dynamic_mesh()
    print(act2.get_actor_label(), act is act2, mesh_stats(dm))
    assert act is act2 and Q.get_num_triangle_i_ds(dm) == 12
    sm = bake_static_mesh(dm, "/Game/SkillTest/ue-geometry-script/SM_FromPreview")
    assert sm.get_num_triangles(0) == 12
-->

Use the actor while iterating (cheap to rebuild); bake with `bake_static_mesh(comp.get_dynamic_mesh(), ...)` when done, then destroy the preview. For per-poly collision on the preview: `comp.set_complex_as_simple_collision_enabled(True)`.

## Pitfalls & limits
- **`DynamicMeshActor` / `DynamicMeshComponent` spawn crashes the editor under `-nullrhi`** (UE 5.7, EXCEPTION_INT_DIVIDE_BY_ZERO in Engine during spawn); fine with a real RHI (normal editor, `-RenderOffscreen`). In headless runs bake to StaticMesh instead.
- Deprecated, do not use: `append_rectangle` / `append_round_rectangle` (→ `append_rectangle_xy` / `append_round_rectangle_xy`), `apply_mesh_extrude*` (→ `GeometryScript_MeshModeling.apply_mesh_linear_extrude_faces`), `apply_perlin_noise_to_mesh` (→ `apply_perlin_noise_to_mesh2`), `create_new_static_mesh_asset_from_mesh_lo_ds` (→ `..._lods`), `get_num_static_mesh_lo_ds_of_type`. Prefer `copy_mesh_from_static_mesh_v2` (takes a `GeometryScriptMeshReadLOD`).
- Cut / mirror planes: the frame's local **+Z** is the plane normal and the +Z side is removed; build frames with `GeometryScript_Transform.make_transform_from_z_axis`, not a Rotator guess.
- An empty mesh's bounding box is inverted (min = +1.8e308, max = -1.8e308); test `get_num_triangle_i_ds` before using bounds.
- `get_mesh_volume_area` is signed — negative volume means inverted winding (fix with `GeometryScript_Normals.flip_normals`).
- Several queries return tuples: `get_mesh_volume_area → (area, volume)`, `get_triangle_face_normal → (Vector, valid)`, `get_uv_set_bounding_box → (Box2D, valid, empty)`, `get_polygroup_i_ds_in_mesh → (mesh, IndexList)`.
- Booleans need closed inputs for clean results; check `mesh_stats()["closed"]` and run `apply_simplify_to_planar` afterwards to remove sliver triangles.
- Long ops (remesh, booleans on dense meshes, convex decomposition) block the game thread — keep each `ue_execute_python` call bounded (see **ue-editor-core**).
- Not verified here: skeletal-mesh paths (`copy_mesh_to_skeletal_mesh`), baking textures (`GeometryScript_Bake`), `create_new_volume_from_mesh`.
