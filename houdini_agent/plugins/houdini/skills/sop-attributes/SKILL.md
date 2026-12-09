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

## attribcreate (type `attribcreate::2.0`, multiparm `numattr`)

- Per entry `#`: `name#` + `class#` (detail/primitive/point/vertex) + `type#`
  (float/int/vector/index = string/floatarray/intarray/stringarray/dict/dictarray)
  + `size#` (components; vector2/vector4/matrix = float with size 2/4/9/16 +
  `typeinfo#` qualifier) + `precision#`.
- Values: `value#v1..4` (numeric), `string#` (string), `default#v…`;
  `uselocal#` allows local-variable expressions (`createvarmap#` + `varname#`).
- `writevalues#` toggle (create-without-write for declarations),
  `existing#` (error/warn/replace/better) when the attribute already exists.

## attribpromote — the combine-rule minefield

Promotes/demotes between classes (`inname` attribute). Two decisions per promote:

1. **Original class → New class** (`inclass` → `outclass`, e.g. point→primitive).
2. **Promotion Method** (`method`) — how multiple source elements collapse into one
   target element (prim has 4 points → which value wins?):
   - `first` / `last` (element order dependent — fragile)
   - `min` / `max` / `mean` (Average) / `median` / `sum`
   - `sumsquare` / `rms` (Root Mean Square)
   - `mode` (most common — strings)
   - `array` (no collapse — target stores ALL values as an array attr)
3. `deletein` (Delete Original) toggle, `useoutname` + `outname` to rename,
   `usepieceattrib` + `pieceattrib` to promote per piece; demote side has per-element
   sampling (e.g. detail→point replicates the value to every point).

Common failures: promoting `name`/`piece` string attrs with Mean (nonsense
for strings — use Mode/First); forgetting that point→prim with Average
smooths values (use Min/Max for sharp features).

## attribtransfer / attribtransferbyuv / attribmirror

- `attribtransfer`: transfer point/prim/vert attrs from reference geometry
  (input 2) onto the working geo via proximity. Params: per-class toggles +
  patterns (`pointattribs`/`pointattriblist`, `primitiveattribs`/`primattriblist`,
  `vertexattribs`/`vertexattriblist`, `detailattribs`/`detailattriblist`),
  `srcgroups`/`dstgroups`, distance cutoff (`threshold` + `thresholddist`),
  `blendwidth`, falloff `kernel` + `kernelradius` + `maxsamplecount`.
- `attribtransferbyuv` — transfers via matching UVs (texture workflows).
- `attribmirror` — copies+flips attrs across a mirror plane.

## The VEX family (attribute writing)

- `attribwrangle` — VEX snippet per point/prim/vertex/detail (binding
  syntax → run_skill("vex-language")). `class` (Run Over) selects the class; code in `snippet`.
- `attribvop` — same, VOP network instead of snippet.
- `attribexpression` — legacy simple VEX expressions per attribute.

## attribnoise / attribrandomize / attribremap / attribblur / attribdelete / attribcast

- `attribnoise` (`attribnoise::2.0`): `attribs` + `class`, noise `basis`,
  `operation` (set/add/…); `amplitude`, `elementsize`, `offset`, `fractal`/`oct`, `animated`.
- `attribrandomize`: `name` + `class`, `distribution` (constant / uniform /
  uniformorient / uniformball / normal / exponential / lognormal / …) with `dimensions`;
  `min`/`max` (uniform), `seed`.
- `attribremap`: `inname`, `inputmin`/`inputmax` → `outputmin`/`outputmax`
  (`clamptype`), optional `useramp` + `remap` ramp.
- `attribblur`: smooths values across connectivity (`attributes`, `iterations`,
  `mode`, `stepsize`, `weightattrib` mask).
- `attribdelete`: name patterns per class (`ptdel`/`primdel`/`vtxdel`/`dtldel`;
  `^keep_this` style), `negate` = delete non-selected.
- `attribcast`: change storage precision (multiparm `class#`/`attribs#`/`precision#`,
  e.g. fpreal32→fpreal16 → smaller caches).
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

- `groupexpression` (e.g. `@foo > 0.5`) / `groupsfromname` / `partition` /
  `grouprange` — build groups from attr values or index ranges (the read side of attribute work).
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
