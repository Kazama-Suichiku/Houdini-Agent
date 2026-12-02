---
name: sop-modeling
description: Houdini SOP modeling node reference — polyextrude, polybevel, boolean, polyfill, subdivide, remesh, polyreduce, fuse, clean, clip, blast, carve, groups, edit tools, with exact parameter semantics and output-group behavior, per official SideFX docs. Use when modeling hard-surface or organic meshes, fixing topology, or creating/editing polygon geometry.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: SOP context
---

# SOP Modeling Reference (SideFX official)

## Poly Extrude 2.0 (`polyextrude`)

Extrudes faces/edges. Back = originals, front = transformed copy, sides =
bridge polygons.

Key params:

- `group`: faces or edges to extrude (prim/edge group name).
- **Divide Into**: `Connected components` (adjacent faces = ONE extrusion)
  vs `Individual Elements` (each face its own). **Split group**: separates
  adjacent elements — faces extruded → split by EDGE group; edges extruded →
  split by POINT group (inverted convention, easy to get wrong).
- **Extrusion Mode**: `Primitive/Edge Normal` (faces along normals; edges
  smart — interior uses normals, boundary uses surface direction) or
  `Point Normal`.
- `distance` (negative pushes opposite), `inset` (dilates front; edges: no
  effect), `twist` (rotates front around spine), `divisions` (rows).
- **Spine Shape**: `Straight` / `Curved` (smooth orientation interpolation;
  front/back magnitude + stiffness shape it) / `Curve from second input`
  (wire curve into input 2).
- **Transform Extruded Front**: full TRS+shear on the front — IN ADDITION to
  distance/twist (set those 0 to use transform). Translate Z = extrude
  amount.
- **Output geometry & groups**: `output_front`/`output_back`/`output_side`
  toggles + `front_group`/`back_group`/`side_group` names + front/back
  boundary edge groups. Turn off output_front for sides-only extrudes.
  Preserve Groups / Copy Edge|Point|Primitive Groups.
- **Limit Insetting** (leave ON): prevents pinch-through-and-invert.
- Normals: `add_vertex_normals` + `cusp_angle` (face-normal diff threshold
  for hard edges) + cusp-all-front/back-boundary toggles.
- UVs: `generate_unwrapped` produces side UVs only when input already has
  UVs; styles unit square / rectangular / proportional + scaling modes.
- Local Control: per-element variation lives in ATTRIBUTES (this node has
  NO local variables/per-prim expressions): `distance_scale`-style float
  attrs + `xdirection`/`zdirection`/`center` vector attrs (z overrides
  normal).

## PolyBevel 2.0 (`polybevel`)

Chamfers edges/vertices. v2 defaults to **Offset mode** (uniform width)
vs legacy Inset.

- `group`: edges (or points) to bevel.
- **Bevel Type**: `Offset` (distance along adjoining faces) /
  `Width` (absolute width) — choose per intent; inconsistent adjacency can
  clamp widths.
- `fraction`/`depth` semantics differ per type; `divisions` per chamfer
  (1 = flat chamfer, >1 = round); profile ramp for shape.
- Output: `bevel_group`; output pattern per original face sections.
- Sliding/subdivision3 style toggles differ per version — read node help if
  a param is missing.

## Boolean (`boolean`)

Two-input polygon booleans; also computes intersection curves only
(A/B intersect ops without output faces).

- Ops: union / intersect / subtract A-B / keep-away etc. via `operation` /
  `boolean_ops` multi-parm (per-pair op).
- **H13/H20 engine choice**: legacy native engine vs **Houdini Engine
  (H20+ boolean2 core)** — the new core is much more robust on coplanar/
  near-coincident faces; enable when classic booleans produce artifacts.
- `removeinlinepoints`, tolerant collision tolerances under Advanced.
- Outputs: `A`, `B`, `intersection` group toggles per result element sets.
- Common failures: coincident faces → enable new engine / nudge tolerance;
  performance on dense meshes → pre-cull small features; Winding rule —
  closed solids expected (use PolyExtrude outputs, not open shells).

## PolyFill (`polyfill`)

Fills holes/edge loops with N-gon or quad strips: `fill_type`
(`ngon` fastest / `quad` structured / `mixed`), boundary `edge_group`;
`use_2d_mode` improves planar fills; output group `filled_prims`.

## Subdivide (`subdivide`)

`subdivision_algorithm`: `cooked_subdiv`-style CATMULL-CLARK (smooth) vs
`linear`; `iterations`, `crease_weight` (edge creases via creasedges attr),
`create_centers`, output `subdivision_group`.
Linear subdiv = topology-only (no smoothing) — the right choice for
topology edits; Catmull-Clark for smooth modeling.

## Remesh (`remesh`)

Rebuilds topology to target sizes: `target_size` (edge length),
`methone`-style algorithms (regular/adaptive): `adaptation` (0 uniform …
1 feature-preserving density), `smooth_divisions`-style iterations.
Output: `interpolated_mesh` toggle keeps shape vs repositioned.
For quad-dominant retopo prefer Labs tools (see run_skill("labs-nodes")).

## PolyReduce (`polyreduce`)

Decimates to target: `reduce_group`, target by
`percentage`/`edge_count`/`total_quads` style — the modern parm family:
`reduction_percentage` (0-1), `preserve` toggles: borders (`border_weight`),
materials (groups preserved separately), `uv_smoothing`-family,
`point_color`-family preservation. Quality knob: `quality`-family
(iterations/weights). Output group: `kept_prims`.

## Fuse (`fuse`)

Welds coincident points. Modes: `consolidate` (weld within distance),
`unique` (snap separate), `snaptolinestyle`-family. `distance` threshold +
`snapping_type` (fixed/qnearest). `consolidate_all_points`-style toggles;
`alu_group`-style pattern targeting. Outputs `fused` group.

## Clean (`clean`)

One-stop cleanup: `remove_degenerate`-family (degenerate prims,
`degenerate_weight`), `remove_duplicate`-family (duplicate prims/points),
`unshared_edges`-fix toggles, `fix_polysoup`-family (polygon soup → proper
shared-vertex polygons — FIRST tool for imported soup meshes), normal
repair toggles.

## Clip (`clip`)

Slices geometry with a plane: `origin` + `direction` (plane normal);
`clip_action`: keep-above / keep-below / split-into-groups;
`group` outputs (`above`/`below`); `close_geometry` caps the cut
(fan/N-gon strategy); `crease`-style option creases along the plane
instead of cutting.

## Blast (`blast`)

Deletes selected/`:group` elements by `group` + `group_type`
(prims/points/edges/breakpoints) + `delete_non_selected` toggle.
The generic "remove elements" workhorse; prefer over delete-then-fix.

## Carve (`carve`)

Slices/extracts cross-sections along primitive domains: `domain` u-range
for extraction, `keep_outside`-family toggles, output cross-section curves
option; works on curves (u) and surfaces (uv).

## Groups family (group / groupexpression / groupexpand / grouptransfer…)

- `group`: interactive/procedural group creation (`base_group` name,
  entity type, pattern).
- `groupexpression` — VEX-snippet-driven group membership (`vex_snippet`
  returning 1/0; entity per `group_type`).
- `groupexpand`, `grouptransfer`-family, `grouppaint`, `groupdelete`,
  `grouprename` — compose freely; group names are the primary "selection"
  mechanism for ALL downstream node `group` params.
- `@group_<name>` VEX binding (see run_skill("vex-language")).

## Transform / edit / placement

- `xform` / `transform` — TRS on a group (pivot `pivot_translate`,
  `transform_order` TRS/TSR…, pre-transform family).
- `edit` — legacy interactive edit (deform + capture crumbs); prefer
  softtransform/xform for static ops.
- `softtransform` / `softpeak` / `brush` — falloff-driven edits
  (`falloff_kernel`-style, radius, mix).
- `mirror` — axis/plane mirror + `direction` vector mirror;
  `reflectionxform`-style precise mirroring; results re-welded via Fuse.
- `matchsize`-style placement (center/bbox), `xform`-from-attributes via
  attribtransformcompute (KineFX — see run_skill("kinefx")).

## Primitives (generators)

`box` (`size`/`center`, `division_sizes` — per-axis segments!),
`tube` (rows/cols/caps/end caps, radius/furrows),
`line` (`origin`/`direction`/`length`),
`grid` (`rows`/`columns`/`size` + `orientation` XZ/XY/YZ),
`circle` (prim type polygon/NURBS + arc sweep),
`sphere` (poly-sphere vs primitive sphere — mesh vs quadric!),
`torus`, `platonic`-family, `file` (geo in),
`null` (tagging waypoint), `add` (points/polygons from patterns).

## Common modeling chains (project-verified)

- Hard-surface edit: `polyextrude` (with front/side groups) →
  `polybevel` (offset mode) → `normal` SOP (`cusp_angle`-style) —
  bevel after extrude keeps groups intact.
- Boolean cleanup: `boolean` (H20+ engine) → `fuse` (weld tolerance) →
  `clean` (fix soup) → `normal`.
- Soup fix: `clean (fix_polysoup)` → `fuse` → `remesh` only if needed.
- For Labs-accelerated variants (fast_remesh, connectivity_and_segmentation,
  boxcutter, polycut…), see run_skill("labs-nodes").

## Cross-references

- Node pages: sidefx.com/docs/houdini/nodes/sop/<name>.html
- Attribute-level work → run_skill("sop-attributes")
- Copy/instance patterns → run_skill("sop-scatter-copy")
- VEX on attributes → run_skill("vex-language")
- Labs accelerated variants → run_skill("labs-nodes")
- Exact param pages via `get_houdini_node_doc(node_type)` when a param is
  missing from this reference.
