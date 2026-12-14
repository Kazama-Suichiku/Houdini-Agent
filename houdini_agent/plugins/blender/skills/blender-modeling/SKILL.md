---
name: blender-modeling
description: Mesh modeling in Blender from Python — building and editing geometry with bmesh (extrude, inset, bevel, subdivide, merge, normals, triangulate, dissolve), the common modifiers and their key properties (Bevel, Subdivision, Array, Mirror, Solidify, Boolean, Weld, Decimate, Remesh, Smooth by Angle, Displace, Weighted Normal, Triangulate), applying modifiers, origins and applying transforms with the data API, smooth/flat shading, game-asset cleanup checks, join and separate. Load before creating or editing mesh geometry.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_blender: "4.2"
---

# Blender — mesh modeling

Primitives with a material and modifiers: `blender_create_object(primitive=..., add_modifiers=[...])`; anything custom: `blender_execute_python` with **bmesh in OBJECT mode**. Core rules (modes, evaluated data, ops context): `blender-editor-core`. Check results with `blender_get_object` (counts, modifiers) and `blender_capture_view(frame=[name])`.

## bmesh workflow

```python
me = D.meshes.new("Crate"); ob = D.objects.new("Crate", me); C.collection.objects.link(ob)
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1.0)
top = [f for f in bm.faces if f.normal.z > 0.9]
bmesh.ops.inset_region(bm, faces=top, thickness=0.08, depth=0.0)            # -> {'faces'} (new rim faces); `top` stays the inner face
ext = bmesh.ops.extrude_face_region(bm, geom=top)                           # -> {'geom'}
bmesh.ops.delete(bm, geom=top, context='FACES')                              # extrude keeps the original faces: remove them
bmesh.ops.translate(bm, verts=[e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)], vec=(0, 0, -0.05))
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
bm.to_mesh(me); bm.free(); me.update()
```
- Existing mesh: `bm = bmesh.new(); bm.from_mesh(ob.data)` … `bm.to_mesh(ob.data); bm.free()`. Edit mode: `bmesh.from_edit_mesh(me)` … `bmesh.update_edit_mesh(me)` (no free).
- Index access after adding/removing elements: `bm.verts.ensure_lookup_table()` (same for edges/faces). Normals after moving verts: `bm.normal_update()`.
- `extrude_face_region` returns the new geometry but does **not** move it, and it **keeps the original faces** (unlike the UI tool): delete them (`context='FACES'`) or the mesh gets internal faces and goes non-manifold.
- Coordinates in bmesh are object-local.

| Op (bmesh.ops.*) | Key args → return |
|---|---|
| `create_cube(bm, size)`, `create_grid(x_segments, y_segments, size)`, `create_uvsphere(u_segments, v_segments, radius)`, `create_icosphere(subdivisions, radius)`, `create_circle(segments, radius, cap_ends)`, `create_cone(segments, radius1, radius2, depth, cap_ends)`; all take `matrix=`, `calc_uvs=` | → `{'verts'}` |
| `extrude_face_region(geom)` / `extrude_discrete_faces(faces)` / `extrude_edge_only(edges)` / `extrude_vert_indiv(verts)` | → new `geom` / `faces` / `geom` / `verts` |
| `translate(verts, vec)`, `scale(verts, vec)`, `rotate(verts, cent, matrix)`, `transform(verts, matrix)` | in place |
| `inset_region(faces, thickness, depth, use_even_offset)`, `inset_individual(faces, thickness, depth)` | → `faces` |
| `bevel(geom, offset, segments, profile=0.5, affect='EDGES'|'VERTICES', offset_type='OFFSET'|'WIDTH'|'DEPTH'|'PERCENT'|'ABSOLUTE', clamp_overlap, harden_normals)` | → `faces`, `edges`, `verts`. Default `affect` is `'VERTICES'`; pass `segments>=1` and `profile=0.5` |
| `subdivide_edges(edges, cuts, use_grid_fill=True, smooth)` | → `geom_inner`, `geom_split`, `geom` |
| `remove_doubles(verts, dist)` | merge by distance, in place |
| `dissolve_limit(angle_limit, verts, edges, delimit)` | limited dissolve (n-gon cleanup) |
| `dissolve_degenerate(edges, dist)`, `delete(geom, context='VERTS'|'EDGES'|'FACES'|'FACES_ONLY'|'EDGES_FACES'|'FACES_KEEP_BOUNDARY')` | cleanup |
| `recalc_face_normals(faces)`, `reverse_faces(faces)` | consistent outward / flip |
| `triangulate(faces, quad_method='BEAUTY', ngon_method='BEAUTY')` | → `faces`, `face_map` |
| `bisect_plane(geom, plane_co, plane_no, clear_inner, clear_outer)`, `bridge_loops(edges)`, `grid_fill(edges)`, `holes_fill(edges, sides)`, `solidify(geom, thickness)`, `spin(geom, cent, axis, angle, steps)`, `convex_hull(input)` | |

Unsure of an argument: `print(bmesh.ops.bevel.__doc__)` shows the full signature in this Blender.

## Modifiers
Add via tools: `add_modifiers=[{"type": "BEVEL", "name": "Bevel", "props": {"width": 0.02, "segments": 3}}]`; Python: `md = ob.modifiers.new("Bevel", 'BEVEL')`. Reorder: `ob.modifiers.move(from_index, to_index)`. Toggle: `show_viewport`, `show_render`. Typical game-asset stack order: Mirror → Boolean → Bevel → Weighted Normal → Triangulate.

| Type id | Key properties |
|---|---|
| `BEVEL` | `width`, `segments`, `profile`, `affect` `'EDGES'`/`'VERTICES'`, `offset_type`, `limit_method` `'NONE'`/`'ANGLE'`/`'WEIGHT'`/`'VGROUP'`, `angle_limit` (rad), `harden_normals`, `use_clamp_overlap`, `miter_outer` |
| `SUBSURF` | `levels` (viewport), `render_levels`, `subdivision_type` `'CATMULL_CLARK'`/`'SIMPLE'`, `quality`, `uv_smooth`, `boundary_smooth`, `use_creases`, `use_limit_surface` |
| `ARRAY` | `count`, `fit_type` `'FIXED_COUNT'`/`'FIT_LENGTH'`/`'FIT_CURVE'`, `use_relative_offset` + `relative_offset_displace` [x,y,z], `use_constant_offset` + `constant_offset_displace` (m), `use_object_offset` + `offset_object`, `use_merge_vertices`, `merge_threshold`, `start_cap`/`end_cap` |
| `MIRROR` | `use_axis` [x,y,z], `use_bisect_axis`, `use_bisect_flip_axis`, `mirror_object`, `use_clip`, `use_mirror_merge`, `merge_threshold` |
| `SOLIDIFY` | `thickness`, `offset` (−1 inward … 1), `use_even_offset`, `use_rim`, `use_flip_normals`, `solidify_mode` `'EXTRUDE'`/`'NON_MANIFOLD'` |
| `BOOLEAN` | `operation` `'DIFFERENCE'`/`'UNION'`/`'INTERSECT'`, `operand_type` `'OBJECT'`/`'COLLECTION'`, `object`/`collection`, `solver` `'EXACT'` (robust, slow), `'FAST'` (UI "Float"), `'MANIFOLD'` (4.5+, fast, needs closed manifold input), `use_self`, `use_hole_tolerant` (Exact) |
| `WELD` | `merge_threshold`, `mode` `'ALL'`/`'CONNECTED'` |
| `DECIMATE` | `decimate_type` `'COLLAPSE'` (`ratio`, `use_symmetry`, `symmetry_axis`, `use_collapse_triangulate`) / `'UNSUBDIV'` (`iterations`) / `'DISSOLVE'` (`angle_limit`, `delimit`); `face_count` read-only result |
| `REMESH` | `mode` `'VOXEL'` (`voxel_size`, `adaptivity`) / `'BLOCKS'`/`'SMOOTH'`/`'SHARP'` (`octree_depth`, `scale`); `use_smooth_shade`, `use_remove_disconnected` |
| `DISPLACE` | `texture` (a `bpy.data.textures` block, e.g. `D.textures.new("N", 'CLOUDS')`), `strength`, `mid_level`, `direction` `'NORMAL'`/`'X'`/…, `texture_coords` `'LOCAL'`/`'GLOBAL'`/`'OBJECT'`/`'UV'` |
| `WEIGHTED_NORMAL` | `mode` `'FACE_AREA'`/`'CORNER_ANGLE'`/`'FACE_AREA_WITH_ANGLE'`, `weight`, `keep_sharp`, `use_face_influence` |
| `TRIANGULATE` | `quad_method` `'BEAUTY'`/`'FIXED'`/`'SHORTEST_DIAGONAL'`/…, `ngon_method` `'BEAUTY'`/`'CLIP'`, `min_vertices`, `keep_custom_normals` |
| `EDGE_SPLIT` | `split_angle`, `use_edge_angle`, `use_edge_sharp` |

Angles in Python and `properties` are radians (`math.radians(30)` = 0.5236).

### Smooth by Angle (replaces Auto Smooth since 4.1)
It is a Geometry Nodes modifier from the Essentials asset library. In the UI session: `bpy.ops.object.shade_auto_smooth(use_auto_smooth=True, angle=math.radians(30))` with `temp_override(object=ob, active_object=ob, selected_editable_objects=[ob])` — returns `{'CANCELLED'}` when the asset cannot load. Data-API route:
```python
import os
ng = D.node_groups.get("Smooth by Angle")
if ng is None:
    path = os.path.join(bpy.utils.system_resource('DATAFILES'), "assets", "geometry_nodes", "smooth_by_angle.blend")
    with D.libraries.load(path) as (src, dst): dst.node_groups = ["Smooth by Angle"]
    ng = D.node_groups["Smooth by Angle"]
md = ob.modifiers.new("Smooth by Angle", 'NODES'); md.node_group = ng
md["Input_1"] = math.radians(30)          # Angle; "Socket_1" = Ignore Sharpness (bool)
```
Destructive alternative (no modifier): `ob.data.set_sharp_from_angle(angle=math.radians(30))` then shade smooth.

### Applying modifiers
- Single modifier, keeps the rest of the stack:
```python
with C.temp_override(object=ob, active_object=ob):
    bpy.ops.object.modifier_apply(modifier="Bevel")
# A non-first modifier is applied to the original mesh, ignoring the ones above it (warning) — apply top-down.
# Shared (multi-user) mesh data: pass single_user=True.
```
- Whole stack via data API (no ops, works on shared data too):
```python
dg = C.evaluated_depsgraph_get()
new = D.meshes.new_from_object(ob.evaluated_get(dg))
old = ob.data; ob.modifiers.clear(); ob.data = new
if old.users == 0: D.meshes.remove(old)
```

## Origins and transforms (data API)
```python
from mathutils import Matrix, Vector
# Apply all transforms (like Ctrl+A) — only for single-user data; children need matrix_parent_inverse fixed
me = ob.data; me.transform(ob.matrix_basis); ob.matrix_basis = Matrix.Identity(4)
# Origin to bounding-box centre (keep world position)
lo = Vector(map(min, *(v.co for v in me.vertices))); hi = Vector(map(max, *(v.co for v in me.vertices)))
c = (lo + hi) / 2
me.transform(Matrix.Translation(-c)); ob.matrix_world = ob.matrix_world @ Matrix.Translation(c)
# Origin to bottom centre (game props): c = Vector(((lo.x+hi.x)/2, (lo.y+hi.y)/2, lo.z))
```
Ops equivalents: `bpy.ops.object.transform_apply(location=, rotation=, scale=)`, `bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY'|'ORIGIN_CURSOR'|'ORIGIN_CENTER_OF_MASS'|'ORIGIN_CENTER_OF_VOLUME'|'GEOMETRY_ORIGIN')` — need `selected_editable_objects` in the override. Apply scale before Bevel / Solidify / export so widths are in metres.

## Normals and shading
- Smooth / flat: `me.shade_smooth()` / `me.shade_flat()` (whole mesh), per face `poly.use_smooth`, bmesh `face.smooth`. Hard edges: `edge.use_edge_sharp` / bmesh `edge.smooth = False` (stored as `sharp_edge` attribute) — respected when faces are smooth.
- Inverted faces: `bmesh.ops.recalc_face_normals`; read normals from `me.polygons[i].normal`, `me.corner_normals` (final split normals, read-only).
- Custom normals: `me.normals_split_custom_set(list_per_loop)` / `normals_split_custom_set_from_vertices(...)`; `me.has_custom_normals`. Weighted Normal modifier is the non-destructive way.

## Game-asset cleanup checklist
```python
bm = bmesh.new(); bm.from_mesh(ob.data)
tris = sum(len(f.verts) - 2 for f in bm.faces)
ngons = sum(1 for f in bm.faces if len(f.verts) > 4)
non_manifold = sum(1 for e in bm.edges if not e.is_manifold)
boundary = sum(1 for e in bm.edges if e.is_boundary)
loose = sum(1 for v in bm.verts if not v.link_edges)
degenerate = sum(1 for f in bm.faces if f.calc_area() < 1e-10)
_result = dict(tris=tris, ngons=ngons, non_manifold=non_manifold, boundary=boundary, loose=loose, degenerate=degenerate,
               volume=bm.calc_volume() if not boundary else None)
bm.free()
```
- Budget in triangles (`tris`), not faces. Reduce: `DECIMATE` (`COLLAPSE` ratio, or `DISSOLVE` for planar areas) then check silhouette with `blender_capture_view`.
- Fix: `remove_doubles(dist=1e-4)`, `dissolve_degenerate`, `recalc_face_normals`, delete loose verts, `triangulate` n-gons if the target engine needs control over triangulation.
- UVs exist? `ob.data.uv_layers` (new: `me.uv_layers.new(name="UVMap")`). Scale applied? `ob.scale == (1,1,1)`.

## Join and separate
```python
with C.temp_override(active_object=target, selected_editable_objects=[target, *others]):
    bpy.ops.object.join()                                    # others are merged into target and removed
with C.temp_override(object=ob, active_object=ob, selected_editable_objects=[ob], selected_objects=[ob]):
    bpy.ops.mesh.separate(type='LOOSE')                      # 'LOOSE' | 'MATERIAL' | 'SELECTED'
```
Pure bmesh join: `bm.from_mesh(a.data)`; for each other mesh `m = o.data.copy(); m.transform(a.matrix_world.inverted() @ o.matrix_world); bm.from_mesh(m)` — material indices are not remapped, prefer the operator when materials differ.
