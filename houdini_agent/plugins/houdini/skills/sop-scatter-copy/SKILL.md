---
name: sop-scatter-copy
description: "Houdini copy/instance/scatter SOP reference — copytopoints (full instance-attribute conventions: pscale/orient/scale/quaternion/N+up/pivot), instance SOP, packing, packonpoint, for-each loops, connectivity/copy-extract chains, per official SideFX docs. Use when copying geometry onto points, instancing, scattering, or assembling packed hierarchies."
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: SOP context
---

# SOP Copy / Instance / Scatter Reference (SideFX official)

## Copy to Points (`copytopoints`) — THE instance attribute contract

Copies source geometry (input 1) onto target points (input 2), ONE COPY PER
POINT, transformed by point attributes. The full binding table (official
instancing attribute semantics):

| Attribute (point) | Type | Effect |
|---|---|---|
| `P` | vector | Position (mandatory) |
| `pscale` | float | Uniform scale (treated as 1 if absent) |
| `scale` | vector | Non-uniform scale (applied after pscale) |
| `orient` | quaternion (vector4) | FULL orientation — overrides N/up entirely |
| `N` + `up` | vectors | Orientation from normal + up (if no orient) |
| `N` alone | vector | Orient to normal with automatic up |
| `v` | vector | If no N, velocity used as normal |
| `rot` | quaternion | Additional rotation AFTER the above |
| `pivot` | vector | Local pivot (translate before rotation) |
| `trans` | vector | Extra translation |
| `id`, `variant`, `lod`-family attrs | int | With packed/variant sources selects per-point source piece |
| `piece` / `sourceprimnum`-family | — | From scatter workflows (attribute from pieces) |

**Order of operations (official)**: translate to P → apply pivot → scale
(pscale then scale) → rotate (orient, or N/up, or N) → apply rot → trans.

Common failures:
- Copies all at origin scale-1 → target points missing (check input 2).
- Everything tiny → `pscale` too small (e.g. written by scatter `useoutputradiusattrib`) — write
  `f@pscale = 1.0;` explicitly.
- Copies all pointing +Z → no orient/N attrs — add `v@N` from surface
  (`normal` SOP) or compute quaternions.
- Random orientations: `orient` via quaternions
  (`quaternion(radians, axis)` in VEX — see run_skill("vex-language")).

Key node params (`copytopoints::2.0`): `transform` (Transform Using Target Point
Orientations) + `useimplicitn`, `useidattrib` + `idattrib` (Piece Attribute) **variant
selection** (point attr naming which source piece), `sourcegroup`/`targetgroup` filters,
`pack` (Pack and Instance) + `pivot`, `targetattribs` multiparm (copy/apply target attrs).
Stamping per-point values: point attrs on the
TARGET automatically vary each copy (no explicit "stamp" needed — every
source prim sees target point attrs through the bindings above when
`transform` is on; else use For-Each
loops).

## Scatter (`scatter`)

Scatters points on surfaces/volumes (`scatter::2.0`): `forcetotal` + `npts` (exact count) vs
`densityscale`, `generateby` (bydensity/countperprimitive/texturespace),
density ATTRIBUTES (`usedensityattrib` + `densityattrib`; `density` attr scales local density; paintable),
`seed` (deterministic), `relaxpoints`; outputs via `useprimnumattrib`/`useprimuvwattrib`:
`sourceprim`/`sourceprimuv` attrs on scattered points (used to copy UVs /
sample textures back).

## Pack / unpack / packed instancing

- `pack` — turns geo into ONE packed prim (retain proxy/render reprs,
  `pivot` placement, name). Packed = cheap transforms, memory-shared.
- `unpack` — reverse (into real geometry).
- `copytopoints` with `pack` ON — pack directly ONTO points of another geo
  (instancing-like, but real packed prims).
- `packededit` (Packed Properties) edits
- Packed prims keep `name`/`instancefile` intrinsics; `instancefile`
  points to external geometry files (delayed-load instancing — see
  run_skill("game-engine-export") for engine parity).

## For-each loops (Block Begin / End)

- `block_begin` (`method`: `input` fetch input geo per iteration,
  `feedback` accumulate across iterations, `piece` piece loops, `metadata`)
  + `block_end` — wraps the looped sub-network.
- Auto-detects piece attributes (`iterate` over pieces via `piece`/`name`
  attrs) or explicit `Num Iterations`/attribute-per-iteration modes.
- Compile blocks (`compile_begin`/`compile_end`) — a parallel-execution
  flavor with restrictions (no DOPs/sims inside; VEX-heavy chains run
  multithreaded — big speedups for repeated ops).
- In-VEX alternative: many per-piece loops are faster as single wrangles
  with `@connectivity`/`@class`-style group logic — prefer loops only when
  node-level state (cooks, sims, pack/unpack) is needed.

## Connectivity / piece workflows

- `connectivity` — assigns `class` attr (`attribname`) per connected island (by point or
  prim adjacency); `connecttype` (point/prim), optional
  `byuv` + `uvattrib` UV-island mode.
- `assemble` — after boolean-fracture/blast: cleans pieces, creates `name`
  attr per piece, builds groups (connectivity-based) — the standard
  "make pieces addressable" step.
- `attribfrompieces` — assigns per-point piece-picking attrs (random /
  by rules) for copy workflows.
- `sort` (by attr/adjacency), `enumerate` — renumbers piece ids.

## Placement / instance helpers

- `instance` SOP — node-level instancing via points (older path; copytopoints
  + packed preferred today).
- `object_merge` — pull other objects' SOP geometry
  into this network (multiparm `objpath#`, `xformtype`).
- `matchsize`/`xform`-placement for static layout (see run_skill("sop-modeling")).
- Labs instance/scatter helpers — run_skill("labs-nodes").

## Common chains (project-verified)

- Scatter-with-orientation: `scatter` → `normal` (ensure N) →
  `attribrandomize` (pscale/orient jitter) → `copytopoints`.
- Per-piece ops: `assemble` (name attr) → for-each(piece, metadata
  piece mode) → ops → `block_end` → merge implicit.
- Variant instancing: multiple source prims + `variant` int attr on points →
  copytopoints selects source per point.
- Dense instancing for render: pack sources → `instancefile`-style disk
  instancing (see run_skill("game-engine-export")).

## Cross-references

- Attribute creation/manipulation → run_skill("sop-attributes")
- VEX bindings (pscale/orient math) → run_skill("vex-language")
- Labs scatter/instance accelerators → run_skill("labs-nodes")
- Exact param pages: sidefx.com/docs/houdini/nodes/sop/copytopoints.html etc.
