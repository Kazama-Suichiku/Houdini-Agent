---
name: game-asset-pipeline
description: 'End-to-end game asset preparation in Houdini 21 — intake of imported or Meshy-generated meshes, cleanup and repair (Clean, PolyDoctor, Fuse), real-world scale, axis and pivot (Match Size, Match Axis), LOD chains with PolyReduce 2.0 percentages and _LOD0/_LOD1 naming, collision meshes (Convex Decomposition → UCX_ hulls, Bound boxes, Shrinkwrap), Houdini Engine collision/LOD groups, UVs and texel density hand-off, high-to-low baking with Labs Simple Baker / Maps Baker / Games Baker, naming and hierarchy for FBX/glTF export, and a validation checklist. Every node type and parameter name is verified against Houdini 21.0. Use for game-ready, real-time, LOD, collision, UCX, low poly, polycount budget, pivot, bake normal map, Unreal/Unity prop, or "make this Meshy model engine-ready" tasks.'
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "21.0"
compatibility: 'Houdini 21.0 SOP context with SideFX Labs installed for the baking/LOD helpers. Exporter details live in the game-engine-export skill.'
---

# Game Asset Pipeline (Houdini 21)

Target state of a finished prop: clean manifold triangles/quads, real-world size in metres, pivot at the base centre, sensible normals, non-overlapping UVs at a consistent texel density, a LOD chain, simple collision, PBR textures baked or carried over, and predictable names. Build it as one SOP chain inside the asset's geo node:

**IN → cleanup → scale/axis/pivot → (UVs) → LOD0 … LODn → collision → names/path → merge → OUT → exporter**

Exporter parameters, axis/unit conversion and format choice: run_skill("game-engine-export"). UV details: run_skill("uv-native"). Modelling fixes: run_skill("sop-modeling").

## 1. Intake (incl. Meshy assets)

`import_3d_asset` creates `/obj/<name>` with a `gltf` SOP (GLB/glTF) or `file` SOP (FBX/OBJ) and, when textures are given, a `principledshader::2.0` in `/mat` assigned on the object. Meshy GLBs arrive as one triangulated mesh, Y-up, with vertex `uv`, `N` and `tangentu`, points already welded by the glTF importer (`pointconsolidatedist`), usually at an arbitrary scale and not resting on the ground.

First, collect facts with `get_geometry_info`: point/prim counts, bounding box (size = real size?), attributes present (`uv` vertex?, `N`?, a `name` per part?), and `check_errors`. Then `capture_viewport`.

## 2. Cleanup and repair

| Node | Use | Key parms |
|---|---|---|
| `clean` | Remove degenerates, unused points, NaNs; optional weld/orient | `fusepts` + `fusedist`, `deldegengeo`, `delunusedpts`, `orientpoly` (consistent winding), `make_manifold`, `delete_small` + `prim_count` |
| `polydoctor` | Detect/repair ill-formed, non-planar, self-intersecting, tiny polygons; mark with groups | `illformed`, `nonconvex`, `intersect`, `glosmallarea`, `nonmanifoldpt` (each ignore / mark / repair) |
| `fuse::2.0` | Weld split points (FBX/OBJ often unwelded) | `tol3d` (start 0.0001 m) |
| `polycap` / `polyfill` | Close holes (needed for convex decomposition, baking cages) | |
| `divide` | Triangulate or make convex (`usemaxsides`, `numsides` 3) | |
| `normal` | Clean shading normals | `type` (vertex), `cuspangle` 30–60 for hard-surface |
| `attribdelete` | Strip junk attributes before export | `ptdel`, `vtxdel`, `primdel`, `dtldel` |
| `labs::gameres::3.0` | One-node "make game res" (reduce + UV + bake) when the user wants speed over control | `finalcount` |

Remove interior/hidden geometry (`blast` by group, or `labs::lod_create::2.0` `bRemoveInsides`) before reducing — it wastes budget and breaks bakes.

## 3. Scale, axis, pivot

Houdini units are metres and Y is up, which matches glTF; FBX/Unreal conversion is handled at export (game-engine-export).

| Node | Use |
|---|---|
| `matchsize` | Pivot and size: `justify_x`/`justify_z` "center", `justify_y` "min" puts the base on y = 0 at the origin; `doscale` + `scale_axis` + `size` scales to a target size (e.g. a 0.9 m tall crate) |
| `xform` | Explicit scale (`scale`), rotation (`r`), `p` pivot; `invertxform` |
| `matchaxis` | Rotate so vector `from` maps to `to` (e.g. a Z-up import: `from` (0,0,1) → `to` (0,1,0)) |
| `bound` | Bounding box/oriented box (`orientedbbox`) for measuring or simple collision |

Real-world reference sizes beat guesses: door 2.1 m, table 0.75 m, chair seat 0.45 m, crate 0.6–1 m, character 1.7–1.8 m. Forward axis: keep the asset's "front" facing +Z unless the user's engine convention differs.

## 4. LOD chain

`polyreduce::2.0` (triangulates its output; input 1 = mesh, optional input 2 = rest geometry, input 3 = view geometry for front-facing weighting):

| Parm | Meaning |
|---|---|
| `target` | "poly_percent" (default), "pt_percent", "poly_count", "pt_count" |
| `percentage` / `finalcount` | Amount to keep |
| `boundaryweight`, `vattribseamweight` + `seamattribs` | Protect open borders and UV/normal seams (keep at ≥ 1) |
| `silhouetteweight`, `frontfacingweight` | Protect silhouette / view-facing detail |
| `hardfeatureedges`, `softfeatureedges` | Edge groups never/rarely collapsed |
| `useretainattrib` + `retainattrib` | Point float that protects areas (paint 1 on the face of a character) |
| `preservequads` | Prefer quads (LOD0 only) |

Typical chain from LOD0: LOD1 50 %, LOD2 25 %, LOD3 12 %, (LOD4 5–6 % or an impostor). Branch every LOD from the **same LOD0** (not chained) so errors don't compound, then reuse LOD0's UVs and textures. Recompute `normal` after each reduce.

Naming conventions:
- **Unreal (FBX import)**: LODs as separate meshes named `<Mesh>_LOD0`, `_LOD1`… under one parent, or one FBX per LOD and import as LODs; collision meshes `UCX_<Mesh>_00`, `UCX_<Mesh>_01`… (convex), `UBX_` (box), `USP_` (sphere), `UCP_` (capsule) — collision names must reference the render mesh name.
- **Unity (FBX import)**: children named `<Mesh>_LOD0`, `<Mesh>_LOD1`… become a LODGroup automatically.
- **Houdini Engine** (HDA used inside the engine): primitive groups named "lod0", "lod1"… (alphabetical order = LOD order) and collision groups such as "collision_geo_ucx", "collision_geo_simple_box", "rendered_collision_geo"; Unity reads detail float array "lod_screensizes".

Labs helpers: `labs::lod_create::2.0` (multiparm `lods` with `fPercentTriangles#`; can bake per-LOD maps and export FBX via `btnExport`) and `labs::lod_hierarchy` (OBJ-level: merges LOD objects into an FBX LOD group, `sMeshName`, `sopoutput`).

## 5. Collision

| Method | Nodes |
|---|---|
| Convex hulls (best general case) | `polyreduce::2.0` to ~10–20 % first → `convexdecomposition`: `maxconcavity` (lower = more, tighter hulls; start 0.05–0.1 m), `usepieceattrib` off unless parts are named, `geometryoutput` "hulls", writes prim int `segment` per hull → name each hull `UCX_<Mesh>_##` from `segment`. Optionally `polyreduce::2.0` each hull (engines cap hull vertices, e.g. 255 in PhysX) |
| Single box | `bound` (`orientedbbox` for rotated props) → `UBX_<Mesh>_00` |
| Single convex shell | `shrinkwrap::2.0` (convex hull of the input) |
| Complex (per-poly) | the render mesh or a low LOD; engine-side setting, no extra geometry |

Hull count: 1–8 for props, more only for hollow or walkable shapes. Holes break convex decomposition: `polycap` first, keep `treatassolid` on.

## 6. UVs, texel density, baking hand-off

- UVs must exist on LOD0 before LODs are built; LODs inherit them (keep `vattribseamweight` high). Lightmap UVs (second set, no overlaps) only if the engine needs them — run_skill("uv-native").
- Texel density: pick a project value (e.g. 512 px/m for props at 2K, 1024 px/m hero) and verify it (Labs `labs::texel_density` or the VEX check in uv-native).
- **Baking high → low** (Labs; run with `run_rop` on the SOP node path, it presses `execute` in a background hython):
  - `labs::simple_baker::2.0` — input 1 = LOW (UV'd), input 2 = HIGH. Toggles `bake_basecolor`, `bake_Nt` (tangent normal), `bake_Oc` (AO), more under custom channels; resolution via `uvresmenu`; output pattern `base_path` (default "$HIP/render/${HIPNAME}_$(CHANNEL).tga").
  - `labs::maps_baker::5.0` — input 1 = LOW, 2 = HIGH, 3 = CAGE (optional); more channels (curvature, thickness, height, position, world normal), `i2Resolution`, `sOutputFile`, `fMaxTraceDist`.
  - `labs::games_baker::2.0` — the ROP version (in /out) behind the above.
  - Ray misses: raise trace distance or supply a cage (pushed copy of LOW via `peak`). Flipped green channel: Unreal expects DirectX-style normals (flip Y), Unity OpenGL-style.
- Meshy assets already carry PBR textures; keep them (no re-bake) unless the mesh was re-topologised — then bake the original (HIGH) onto the new LOW.

More bake channels and Labs details: run_skill("labs-uv-texturing").

## 7. Naming, hierarchy, export

- One primitive string attribute decides object names in the file:
  - FBX (`rop_fbx` SOP ROP): set `path` per primitive (e.g. "SM_Crate/SM_Crate_LOD0", "SM_Crate/UCX_SM_Crate_00") and turn on `buildfrompath` (`pathattrib` default `path`) — each value becomes a node in the FBX. Without `buildfrompath` everything exports as one mesh named after the SOP.
  - glTF (`rop_gltf`): a SOP-level export becomes one mesh; for separate LOD files export one GLB per LOD (switch + `file` per LOD), or export separate geo objects from OBJ level (`objects`).
- Prefixes: `SM_` static mesh, `SK_` skeletal, `T_` textures with suffixes `_BC`/`_N`/`_ORM`, `M_`/`MI_` materials — follow the user's project if it has one.
- Keep materials as `shop_materialpath` (one per material slot); merge parts with the same material to cut draw calls.
- End the chain with a `null` named OUT (or `OUT_<Mesh>`) and point the exporter at it.

## Validation checklist (run before export)

1. `get_geometry_info` on OUT: triangle count per LOD within budget; LOD ratios as planned.
2. No degenerate or unused geometry (`clean` changes nothing; `polydoctor` "mark" finds nothing).
3. Bounding box min y = 0, centred in x/z (or the agreed pivot); size plausible in metres.
4. Vertex `uv` present, in 0–1 (or intended UDIMs), no overlaps except intentional stacking.
5. `N` present; hard edges look right in `capture_viewport`.
6. Collision exists, names match the render mesh, hull count sane.
7. Every primitive has the intended `path`/`name`; material paths resolve.
8. Export, then re-import the file (`file` or `gltf` SOP) and compare counts and bbox — catches unit/axis mistakes.

## Failure diagnosis

| Symptom | Cause / fix |
|---|---|
| Reduced LOD has holes or torn UVs | Unwelded input: `fuse::2.0` first; raise `vattribseamweight`/`boundaryweight` |
| Convex decomposition makes hundreds of hulls | Open/noisy mesh or `maxconcavity` too small: cap, reduce first, raise `maxconcavity` |
| Warning about missing `name` on Convex Decomposition | `usepieceattrib` on without a `name` attribute — turn it off |
| Engine shows 100× size | FBX unit mismatch: fix at export (game-engine-export), not by scaling geometry |
| Black/odd bake | LOW without UVs or overlapping UVs; HIGH and LOW not aligned; trace distance too small |
| Pivot wrong in engine | Geometry not moved to the origin; object-level transform not frozen — keep `/obj` transforms identity |

## Agent cautions

- Never overwrite the source: branch from the import node, keep the original reachable for re-bakes.
- Show the user poly counts per LOD and a viewport capture of LOD0 vs the lowest LOD before exporting.
- Baking and exporting are long jobs: use `run_rop` (background) and confirm output files exist afterwards.
- Make a reusable tool out of a finished chain with `save_as_hda` when the user wants to process many assets.
