---
name: sop-attributes
description: Houdini attribute SOP reference — attribcreate / attribpromote (level-combine rules), attribtransfer, attribvop/wrangle family, attribnoise/randomize/remap/blur/cast, name/prim attribute conventions, per official SideFX docs. Use when creating, promoting, transferring, modifying, or deleting geometry attributes.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: SOP context
---

# SOP Attributes Reference (SideFX official)

Attribute classes: **detail** (whole geo), **prim**, **point**,
**vertex** — class determines lifetime and transfer behavior. Common
conventions: `P` position (point), `Cd` color, `N` normal, `uv` UVs
(vertex), `name`/`piece` (prim/point — assembly/instancing keys), `id`
(particles), `pscale`/`orient` (instancing — see run_skill("sop-scatter-copy")).

## attribcreate

- `name` + `class` (point/prim/vert/detail) + `type` (float/int/string/
  vector/vector2/vector4/matrix/matrix3/dict) + `size` (components).
- Value sources: constant (`value`/`vector_value`…), expression, VEX snippet
  (`local_variable`-style), ramp for floats.
- `write_values` toggle (create-without-write for declarations),
  `add_attribute`-style existence toggles per component.

## attribpromote — the combine-rule minefield

Promotes/demotes between classes. Two decisions per promote:

1. **Original class → New class** (e.g. point→prim).
2. **Combine Method** — how multiple source elements collapse into one
   target element (prim has 4 points → which value wins?):
   - `First` / `Last` (element order dependent — fragile)
   - `Min` / `Max` / `Mean` (Average) / `Median` / `Sum`
   - `Root Mean Square` / `Variance` / `Standard Deviation`
   - `Mode` (most common — strings)
   - `And` / `Or` (int/bool)
   - `Array` (no collapse — target stores ALL values as an array attr)
3. `overwrite_existing_attribs` toggle; demote side has per-element
   sampling (e.g. detail→point replicates the value to every point).

Common failures: promoting `name`/`piece` string attrs with Mean (nonsense
for strings — use Mode/First); forgetting that point→prim with Average
smooths values (use Min/Max for sharp features).

## attribtransfer / attribtransferbyuv / attribmirror

- `attribtransfer`: transfer point/prim/vert attrs from reference geometry
  (input 2) onto the working geo via proximity. Params: `attribs` pattern,
  transfer **classes** (point/prim) + `distance`-based sampling
  (`max_search_distance`), `blend_factor` (0-1), condition
  (`cutoff`-distance falloff kernel).
- `attribtransferbyuv` — transfers via matching UVs (texture workflows).
- `attribmirror` — copies+flips attrs across a mirror plane.

## The VEX family (attribute writing)

- `attribwrangle` — VEX snippet per point/prim/vertex/detail (binding
  syntax → run_skill("vex-language")). `run_over` selects the class.
- `attribvop` — same, VOP network instead of snippet.
- `attribexpression` — legacy simple VEX expressions per attribute.

## attribnoise / attribrandomize / attribremap / attribblur / attribdelete / attribcast

- `attribnoise`: noise types + element-space (point/prim) or texture-space;
  writes into any attr; amplitude/frequency/offset, `element_size` analog.
- `attribrandomize`: distributions (uniform / gaussian / disk / ball /
  isosurface styles) with dimension control; `max/min` via magnitude.
- `attribremap`: source range → target range (clamped), per component.
- `attribblur`: smooths values across connectivity (`strength`,
  iterations, `condition`-mask support).
- `attribdelete`: name patterns (`^keep_this` style), classes.
- `attribcast`: change storage type/precision (float→half → smaller
  caches; int→float for math).
- `attribsort` (order elements by attr), `attribswap` (move/copy/swap),
  `attribreorient` (recompute from target shape), `attribstringedit`
  (regex/string ops), `attribcombine` (multi-attr → new attr via
  expressions), `attribcomposite` (blend between two inputs),
  `attribinterpolate` (weighted interpolation along prims/weights),
  `attribfill` (PDE solves across point cloud — gap filling),
  `attribfrommap` (sample image → attr), `attribfromvolume` (volume →
  attr with remap), `attribfromparm` (node params → dict attr),
  `attribpromote`-adjacent `attribwrangle` alternative: `attribcopy`
  (copy between groups), `attribadjustfloat/vector/color/integer/array/dict`
  (interactive adjust via ramp/curve).

## Group ↔ attribute interplay

- `groupbyattribute` / `groupexpression` / `groupbyrange` — build groups
  from attr values (the read side of attribute work).
- `@group_<name>` VEX binding reads/writes membership (run_skill("vex-language")).
- Groups and prims/points: a "group" is NOT an attribute — it's a named
  selection stored separately; promote-from-group counts need
  groupexpand-style workflows.

## Convention checks (project)

- `pscale` is SCALAR; use `pscale`+`orient` quaternion, or `scale` vector
  (copysto points reads both — see run_skill("sop-scatter-copy")).
- `id` must be unique per point for stable sim/retiming; generate via
  id-related SOPs or `i@id = @ptnum` only for STATIC geometry.
- String attrs on prims (`name`, `piece`) drive assemble/blast/explode
  workflows — create via attribcreate(string) or assemble nodes.

## Cross-references

- VEX bindings/functions → run_skill("vex-language")
- Instancing attribute conventions → run_skill("sop-scatter-copy")
- Exact param pages: sidefx.com/docs/houdini/nodes/sop/attrib*.html
