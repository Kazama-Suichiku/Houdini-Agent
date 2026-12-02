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
- **Divide Into** (`splittype`): `components` (adjacent faces = ONE extrusion)
  vs `elements` (each face its own). **Split group** (`splitgroup`): separates
  adjacent elements — faces extruded → split by EDGE group; edges extruded →
  split by POINT group (inverted convention, easy to get wrong).
- **Extrusion Mode** (`extrusionmode`): `primnormal` (faces along normals; edges
  smart — interior uses normals, boundary uses surface direction) or
  `pointnormal`.
- `dist` (negative pushes opposite), `inset` (dilates front; edges: no
  effect), `twist` (rotates front around spine), `divs` (rows).
- **Spine Shape** (`spinetype`): `straight` / `curved` (smooth orientation interpolation;
  `frontmagnitude`/`backmagnitude` + `frontstiffness`/`backstiffness` shape it) / `external`
  (wire curve into input 2).
- **Transform Extruded Front** (`xformfront`): full TRS+shear on the front — IN ADDITION to
  distance/twist (set those 0 to use transform). Translate Z = extrude
  amount.
- **Output geometry & groups**: `outputfront`/`outputback`/`outputside`
  toggles + `frontgrp`/`backgrp`/`sidegrp` names + front/back
  boundary edge groups (`frontseamgrp`/`backseamgrp`). Turn off `outputfront` for sides-only extrudes.
  Preserve Groups (`preservegroups`).
- **Limit Insetting** (`limitinset`, leave ON): prevents pinch-through-and-invert.
- Normals: `addvertexnomrals` (sic — real parm name) + `cuspangle` (face-normal diff threshold
  for hard edges) + `cuspfront`/`cuspback` toggles.
- UVs: `genuvs` produces side UVs only when input already has
  UVs; `uvstyle` unit square / rectangular / proportional + `uvscaling` modes.
- Local Control: per-element variation lives in ATTRIBUTES (this node has
  NO local variables/per-prim expressions): `uselocalzscaleattrib` + `localzscaleattrib`
  (Distance Scale) / `localinsetscaleattrib` / `localtwistscaleattrib` float
  attrs + `localxattrib`/`localzattirb` (sic)/`localctrattrib` vector attrs (z overrides
  normal).

## PolyBevel 3.0 (`polybevel`, type `polybevel::3.0`)

Chamfers edges/points/faces (`grouptype`).

- `group`: edges (or points) to bevel.
- `offset` (Distance) — bevel width; `sliding` (Slide on Ring Edges) and
  `limit` (Stop Loops) + `stopatcollisions`/`stopatpinches` control clamping
  when adjacency is inconsistent. (Legacy `polybevel::2.0` has `offsetmode`
  fixeddist/fixedwidth; 3.0 has no such switch.)
- `filletshape` (none/solid/crease/chamfer/round); `divisions` per chamfer
  (1 = flat chamfer, >1 = round); `profilesource` + `profileramp` for shape.
- Output groups: `edgeprims` (Edge Fillet Polygons), `ptfilletgroup`,
  `offsetedges`/`offsetpoints` — each enabled by its `use*` toggle.
- Read node help (`get_houdini_node_doc`) if a param is missing.

## Boolean (`boolean`, type `boolean::2.0`)

Two-input polygon booleans; also computes intersection curves only
(`seam` op, no output faces).

- Ops: `booleanop` = union / intersect / subtract / shatter / custom / seam /
  detect / resolve; `subtractchoices` (aminusb / bminusa / both).
- `asurface`/`bsurface` (Treat As solid/surface) and `resolvea`/`resolveb`
  (resolve self-intersections) per input.
- `removeinlinepoints`, `collapsetinyedges` + `lengththreshold`, `detriangulate`.
- Output groups: `ainsideb`/`aoutsideb`/`binsidea`/`boutsidea`/`abseamedges`
  etc., each enabled by its `use*` toggle.
- Common failures: coincident faces → nudge one input / enable `resolvea`/`resolveb`;
  performance on dense meshes → pre-cull small features; Winding rule —
  closed solids expected (use PolyExtrude outputs, not open shells).

## PolyFill (`polyfill`)

Fills holes/edge loops with N-gon or quad strips: `fillmode`
(none = single N-gon fastest / tris / trifan / quadfan / quads / gridquads structured),
boundary `group`; `completeloops` auto-completes boundaries; `smoothtoggle`/`smoothstrength`
+ `subdivtoggle` shape the patch; output group `patchgroup` (`patchgrouptoggle`).

## Subdivide (`subdivide`)

`algorithm`: `houdini` / `osdcc` (OpenSubdiv Catmull-Clark, smooth) / `osdloop` /
`osdbilinear` (linear); `iterations` (Depth), `overridecrease` + `creaseweight`
(edge creases via creaseweight attr), `outputcrease` + `outcreasegroup`; group parm is `subdivide`.
Bilinear subdiv = topology-only (no smoothing) — the right choice for
topology edits; Catmull-Clark for smooth modeling.

## Remesh (`remesh`)

Rebuilds topology to target sizes (type `remesh::2.0`): `targetsize` (edge length),
`sizing` (uniform/adaptive): `gradation` (0 uniform …
1 feature-preserving density), `density`, `iterations` + `smoothing`.
Keep features with `hard_edges`/`hard_points` groups; `recomputenormals`.
For quad-dominant retopo prefer Labs tools (see run_skill("labs-nodes")).

## PolyReduce (`polyreduce`)

Decimates to target (type `polyreduce::2.0`): `group`, `target`
(poly_percent / pt_percent / poly_count / pt_count) with
`percentage` (Percent To Keep) or `finalcount`; preservation weights: borders (`boundaryweight`),
UV/attribute seams (`vattribseamweight` + `seamattribs`), `hardfeatureedges`/`hardfeaturepoints`,
`retainattrib` + `retainattribweight`, `silhouetteweight`; `preservequads`, `equalizelengths`.
Quality: `reducepassedtarget` + `qualitytolerance`.

## Fuse (`fuse`)

Welds coincident points (type `fuse::2.0`). `snaptype`: distancesnap (weld within distance) /
gridsnap / specified. `tol3d` (Snap Distance) threshold +
`algorithm` (lowest/closest). `consolidatesnappedpoints` (Fuse Snapped Points) toggle;
`querygroup`/`targetgroup` targeting. Output group: `createsnappedgroup` + `snappedgroupname`.

## Clean (`clean`)

One-stop cleanup: `deldegengeo` (degenerate prims, `degentol`),
`fusepts` + `fusedist` (consolidate points → shared-vertex polygons — FIRST tool
for imported unwelded "soup" meshes), `fixoverlap`/`deleteoverlap` (overlapping prims),
`orientpoly` (consistent winding), `delunusedpts`, `delnans`, `make_manifold`.
(Polygon-soup primitives → `convert` SOP or `unpack` with `convertpolysoup`.)

## Clip (`clip`)

Slices geometry with a plane (type `clip::2.0`): `origin` + `dir` (plane normal);
`clipop`: above / below / both;
output groups `aboveprims`/`belowprims`/`clipedges` (with `use*` toggles); `dofill` caps the cut;
`dosplit` splits connectivity along the plane.

## Blast (`blast`)

Deletes selected/`:group` elements by `group` + `grouptype`
(prims/points/edges/breakpoints) + `negate` (Delete Non Selected) toggle.
The generic "remove elements" workhorse; prefer over delete-then-fix.

## Carve (`carve`)

Slices/extracts cross-sections along primitive domains: `domainu1`/`domainu2`
(+ `firstu`/`secondu` toggles; `domainv1`/`domainv2` for v) range, `keepin`/`keepout`
toggles, `extractop` (xisoparm/xpoint/xprofile) cross-section output; works on curves (u) and surfaces (uv).

## Groups family (groupcreate / groupexpression / groupexpand / grouptransfer…)

- `groupcreate`: interactive/procedural group creation (`groupname`,
  `grouptype`, `basegroup` pattern + `groupbase` toggle; bounding/normal/edge/random sections).
- `groupexpression` — VEX-snippet-driven group membership (multiparm `groupname#` +
  `snippet#` returning 1/0, `mergeop#`; entity per `grouptype`).
- `groupexpand`, `grouptransfer`-family, `grouppaint`, `groupdelete`,
  `grouprename` — compose freely; group names are the primary "selection"
  mechanism for ALL downstream node `group` params.
- `@group_<name>` VEX binding (see run_skill("vex-language")).

## Transform / edit / placement

- `xform` (Transform SOP) — TRS on a group (`t`/`r`/`s`, pivot `p`,
  `xOrd` srt/trs…, `rOrd`).
- `edit` — legacy interactive edit (deform + capture crumbs); prefer
  softxform/xform for static ops.
- `softxform` / `softpeak` / `sculpt` — falloff-driven edits
  (`rad` Soft Radius, `type` linear/quadratic/cubic/meta, `distmetric`).
- `mirror` — plane mirror: `origin` + `dir` (`dirtype` direction/xform), `keepOriginal`;
  seam re-weld built in (`consolidatepts` + `consolidatetol`).
- `matchsize` placement (`justify_x/y/z`, `doscale`), `xform`-from-attributes via
  attribtransformcompute (KineFX — see run_skill("kinefx")).

## Primitives (generators)

`box` (`size`/`t` center, `dodivs` + `divs` — per-axis segments!),
`tube` (`rows`/`cols`/`cap`, `rad`/`height`),
`line` (`origin`/`dir`/`dist` = length, `points`),
`grid` (`rows`/`cols`/`size` + `orient` zx(=XZ)/xy/yz),
`circle` (`type` poly/NURBS + `arc`/`angle` sweep),
`sphere` (`type` polymesh vs prim — mesh vs quadric!),
`torus`, `platonic`-family, `file` (geo in),
`null` (tagging waypoint), `add` (points/polygons from patterns).

## Common modeling chains (project-verified)

- Hard-surface edit: `polyextrude` (with front/side groups) →
  `polybevel` → `normal` SOP (`cuspangle`) —
  bevel after extrude keeps groups intact.
- Boolean cleanup: `boolean` → `fuse` (weld tolerance) →
  `clean` → `normal`.
- Soup fix: `clean` (`fusepts` ON) → `fuse` → `remesh` only if needed.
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
